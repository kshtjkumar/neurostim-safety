"""Extract electrode parameters from a measured voltage transient.

This is the measurement that replaces the literature. Every charge-injection limit in
this package was obtained this way by its original authors, and Rose & Robblee say so
plainly: "the only certain way to determine a particular electrode's reversible charge
injection limit is by measurement of its potential excursions."

The method
----------
Drive a constant-current pulse and record the electrode potential against a reference.
The trace has two parts that must be separated:

- an **access voltage** ``V_a``, the ohmic ``iR`` drop through the electrolyte. It
  appears and disappears instantaneously with the current step, and is *not* part of the
  electrode potential.
- a **polarisation**, the interfacial excursion that accumulates during the pulse. This
  is what must stay inside the water window.

Subtracting ``V_a`` from the peak gives the true maximum polarisation, which is what
Rose & Robblee plot and what defines the charge-injection limit. Failing to subtract it
overestimates the excursion, and the size of the error grows with electrolyte resistance
-- Cogan notes that naive compensation for access resistance "may create hazards".

What this gives you
-------------------
Three numbers the package otherwise has to assume:

- **access resistance**, replacing the geometric estimate and the tissue-conductivity
  choice that dominates the sensitivity analysis;
- **interfacial capacitance**, replacing the value derived from a published CIC;
- **your own charge-injection limit**, via :func:`charge_injection_limit_uC_cm2`,
  replacing the literature value entirely.

Conventions and limits
----------------------
Sign convention follows the recorded trace: a cathodic-first pulse produces a negative
excursion. Both are handled by magnitude.

The access voltage is estimated from the step immediately after current onset. That
requires the sampling interval to resolve it -- Rose & Robblee used 0.9 us resolution on
a 0.2 ms pulse. Too coarse a trace will fold part of the polarisation into ``V_a`` and
understate the excursion, so :class:`TransientResult` reports the number of samples the
estimate rested on.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .geometry.base import _coerce_float


@dataclass(frozen=True)
class TransientResult:
    """Electrode parameters extracted from one measured pulse."""

    current_uA: float
    pulse_width_us: float
    area_cm2: float
    access_voltage_V: float
    peak_potential_V: float
    max_polarisation_V: float
    resting_potential_V: float
    samples_in_access_estimate: int
    sample_interval_us: float

    def __post_init__(self) -> None:
        current = _coerce_float("current_uA", self.current_uA)
        pw = _coerce_float("pulse_width_us", self.pulse_width_us)
        area = _coerce_float("area_cm2", self.area_cm2)
        access_v = _coerce_float("access_voltage_V", self.access_voltage_V)
        peak_v = _coerce_float("peak_potential_V", self.peak_potential_V)
        max_pol_v = _coerce_float("max_polarisation_V", self.max_polarisation_V)
        rest_v = _coerce_float("resting_potential_V", self.resting_potential_V)
        if not math.isfinite(current) or current == 0.0:
            raise ValueError(f"current_uA must be finite and non-zero, got {self.current_uA!r}")
        if not math.isfinite(pw) or pw <= 0.0:
            raise ValueError(f"pulse_width_us must be finite and > 0, got {self.pulse_width_us!r}")
        if not math.isfinite(area) or area <= 0.0:
            raise ValueError(f"area_cm2 must be finite and > 0, got {self.area_cm2!r}")
        for name, val in (
            ("access_voltage_V", access_v),
            ("peak_potential_V", peak_v),
            ("max_polarisation_V", max_pol_v),
            ("resting_potential_V", rest_v),
        ):
            if not math.isfinite(val):
                raise ValueError(f"{name} must be finite, got {val!r}")
        if max_pol_v < 0.0:
            raise ValueError(
                f"max_polarisation_V must be >= 0, got {self.max_polarisation_V!r}"
            )
        object.__setattr__(self, "current_uA", current)
        object.__setattr__(self, "pulse_width_us", pw)
        object.__setattr__(self, "area_cm2", area)
        object.__setattr__(self, "access_voltage_V", access_v)
        object.__setattr__(self, "peak_potential_V", peak_v)
        object.__setattr__(self, "max_polarisation_V", max_pol_v)
        object.__setattr__(self, "resting_potential_V", rest_v)

    @property
    def access_resistance_ohm(self) -> float:
        """``V_a / I`` -- the measured ohmic path, replacing the geometric estimate."""
        return abs(self.access_voltage_V) / (abs(self.current_uA) * 1e-6)

    @property
    def charge_density_uC_cm2(self) -> float:
        """Charge density delivered by this pulse."""
        return (
            abs(self.current_uA) * self.pulse_width_us * 1e-6 / self.area_cm2
        )

    @property
    def effective_capacitance_uF_cm2(self) -> float:
        """``(Q/A) / dV`` -- the interfacial capacitance this electrode actually shows.

        Compare against the value :mod:`neurostim.safety.water_window` derives from the
        published limit. A large disagreement means the literature electrode is not
        yours.
        """
        if self.max_polarisation_V <= 0:
            return math.inf
        return self.charge_density_uC_cm2 / self.max_polarisation_V

    @property
    def access_estimate_is_well_resolved(self) -> bool:
        """Whether enough samples supported the access-voltage step estimate.

        Fewer than three samples inside the first 2 % of the pulse means the trace is
        too coarse to separate the ohmic step from the polarisation cleanly.
        """
        return self.samples_in_access_estimate >= 3

    def describe(self) -> str:
        """Multi-line summary."""
        lines = [
            "Measured voltage transient",
            f"  pulse           {self.current_uA:g} uA x {self.pulse_width_us:g} us "
            f"on {self.area_cm2:.4g} cm^2",
            f"  charge density  {self.charge_density_uC_cm2:.4g} uC/cm^2",
            f"  access voltage  {self.access_voltage_V:+.4f} V "
            f"-> R_access {self.access_resistance_ohm:.0f} ohm",
            f"  peak potential  {self.peak_potential_V:+.4f} V",
            f"  polarisation    {self.max_polarisation_V:.4f} V "
            f"(peak minus access, from a resting {self.resting_potential_V:+.4f} V)",
            f"  C_eff           {self.effective_capacitance_uF_cm2:.1f} uF/cm^2",
        ]
        if not self.access_estimate_is_well_resolved:
            lines.append(
                f"  CAUTION: access voltage estimated from only "
                f"{self.samples_in_access_estimate} sample(s) at "
                f"{self.sample_interval_us:g} us resolution. Part of the polarisation "
                f"may be folded into it, which understates the excursion."
            )
        return "\n".join(lines)


def analyse(
    time_us: np.ndarray,
    voltage_V: np.ndarray,
    *,
    current_uA: float,
    pulse_width_us: float,
    area_cm2: float,
    pulse_start_us: float = 0.0,
    access_window_fraction: float = 0.02,
    resting_potential_V: float | None = None,
) -> TransientResult:
    """Separate access voltage from polarisation in a measured transient.

    Parameters
    ----------
    time_us, voltage_V:
        The recorded trace. ``voltage_V`` is the electrode potential against the
        reference, not the compliance voltage across the whole circuit.
    pulse_start_us:
        When the current step begins, in the trace's own time base.
    access_window_fraction:
        Fraction of the pulse width over which the ohmic step is taken to be complete.
        The default of 2 % follows the usual practice of reading ``V_a`` immediately
        after onset, before appreciable interfacial charging.
    resting_potential_V:
        Known open-circuit resting potential (V) before the pulse. When omitted
        (``None``), it is measured as the mean of all strictly pre-pulse samples
        (``time_us < pulse_start_us``). If the trace contains no pre-pulse samples,
        ``resting_potential_V`` must be supplied explicitly rather than silently
        assuming 0 V, which would fold an offset resting potential into ``V_a`` and
        understate polarisation.
    """
    current_uA = _coerce_float("current_uA", current_uA)
    pulse_width_us = _coerce_float("pulse_width_us", pulse_width_us)
    area_cm2 = _coerce_float("area_cm2", area_cm2)
    pulse_start_us = _coerce_float("pulse_start_us", pulse_start_us)
    access_window_fraction = _coerce_float("access_window_fraction", access_window_fraction)
    if resting_potential_V is not None:
        resting_potential_V = _coerce_float("resting_potential_V", resting_potential_V)
        if not math.isfinite(resting_potential_V):
            raise ValueError(
                f"resting_potential_V must be finite, got {resting_potential_V!r}"
            )

    t_raw = np.asarray(time_us)
    v_raw = np.asarray(voltage_V)
    if np.issubdtype(t_raw.dtype, np.bool_) or np.issubdtype(v_raw.dtype, np.bool_):
        raise TypeError("time_us and voltage_V must contain real numbers, not bool")
    t = np.asarray(t_raw, dtype=float)
    v = np.asarray(v_raw, dtype=float)
    if t.ndim != 1 or v.ndim != 1:
        raise ValueError(
            f"time_us and voltage_V must be 1-D arrays, got shapes {t.shape} and {v.shape}"
        )
    if t.shape != v.shape:
        raise ValueError(
            f"time_us and voltage_V must have the same shape, got {t.shape} and {v.shape}"
        )
    if t.size < 4:
        raise ValueError(f"need at least 4 samples, got {t.size}")
    if not (np.all(np.isfinite(t)) and np.all(np.isfinite(v))):
        raise ValueError("time_us and voltage_V must contain only finite values")
    if np.any(np.diff(t) < 0):
        raise ValueError("time_us must be sorted in non-decreasing order")
    if not math.isfinite(current_uA) or current_uA == 0.0:
        raise ValueError(f"current_uA must be finite and non-zero, got {current_uA!r}")
    if not math.isfinite(pulse_width_us) or pulse_width_us <= 0:
        raise ValueError(f"pulse_width_us must be finite and > 0, got {pulse_width_us!r}")
    if not math.isfinite(area_cm2) or area_cm2 <= 0:
        raise ValueError(f"area_cm2 must be finite and > 0, got {area_cm2!r}")
    if not math.isfinite(pulse_start_us):
        raise ValueError(f"pulse_start_us must be finite, got {pulse_start_us!r}")
    if not math.isfinite(access_window_fraction) or not 0 < access_window_fraction < 1:
        raise ValueError(
            f"access_window_fraction must be finite and in (0, 1), "
            f"got {access_window_fraction!r}"
        )

    pre = t < pulse_start_us
    if resting_potential_V is not None:
        resting = resting_potential_V
    else:
        if not np.any(pre):
            raise ValueError(
                "no pre-pulse samples (time_us < pulse_start_us) to determine "
                "resting_potential_V; include pre-pulse baseline samples before "
                "pulse_start_us or pass resting_potential_V explicitly"
            )
        resting = float(np.mean(v[pre]))

    # Strictly after pulse_start_us so a sample recorded at the step boundary (still at
    # resting potential before the hardware current step settles) does not dilute V_a.
    during = (t > pulse_start_us) & (t <= pulse_start_us + pulse_width_us)
    if not np.any(during):
        raise ValueError(
            "no samples fall inside the pulse; check pulse_start_us and the time base"
        )

    access_end = pulse_start_us + access_window_fraction * pulse_width_us
    access_mask = (t > pulse_start_us) & (t <= access_end)
    n_access = int(np.count_nonzero(access_mask))
    if n_access == 0:
        # Trace too coarse to resolve the window; fall back to the first in-pulse sample.
        first = int(np.argmax(during))
        access_voltage = float(v[first] - resting)
        n_access = 1
    else:
        access_voltage = float(np.mean(v[access_mask]) - resting)

    # Peak is the largest excursion from rest after the access window settles (falling back
    # to the whole pulse only when every in-pulse sample lies inside the access window).
    # Restricting to t > access_end prevents the first sample of a downward-sloping trace
    # (when resting_potential_V is wrong) from reading above the access-window mean and
    # fabricating spurious polarisation of the wrong polarity.
    post = during & (t > access_end)
    peak_mask = post if np.any(post) else during
    excursions = v[peak_mask] - resting
    peak_index = int(np.argmax(np.abs(excursions)))
    peak_excursion = float(excursions[peak_index])
    peak_potential = float(v[peak_mask][peak_index])

    if access_voltage != 0.0 and peak_excursion != 0.0 and access_voltage * peak_excursion < 0.0:
        n_pre = int(np.count_nonzero(pre))
        baseline_se = (
            float(np.std(v[pre], ddof=1)) * math.sqrt(1.0 / n_pre + 1.0 / n_access)
            if n_pre >= 2
            else 0.0
        )
        noise_tol = max(4.0 * baseline_se, 0.02 * abs(peak_excursion))
        if abs(access_voltage) > noise_tol:
            raise ValueError(
                f"onset access voltage ({access_voltage:+.4g} V) and peak excursion "
                f"({peak_excursion:+.4g} V) relative to resting_potential_V = {resting:+.4g} V "
                f"have opposite signs; check resting_potential_V and pulse_start_us"
            )
        # Small opposite-sign fluctuation on a low/zero-R_access noisy trace: ohmic R >= 0
        # cannot oppose the pulse polarity, so clamp V_a to 0 rather than crashing or
        # inflating polarisation.
        access_voltage = 0.0
    direction = 1.0 if peak_excursion >= 0.0 else -1.0
    polarisation = (peak_excursion - access_voltage) * direction
    interval = float(np.median(np.diff(t))) if t.size > 1 else math.nan

    return TransientResult(
        current_uA=current_uA,
        pulse_width_us=pulse_width_us,
        area_cm2=area_cm2,
        access_voltage_V=access_voltage,
        peak_potential_V=peak_potential,
        max_polarisation_V=max(polarisation, 0.0),
        resting_potential_V=resting,
        samples_in_access_estimate=n_access,
        sample_interval_us=interval,
    )


def charge_injection_limit_uC_cm2(
    result: TransientResult, water_window_limit_V: float
) -> float:
    """Extrapolate this electrode's charge-injection limit from one measured pulse.

    Scales the measured charge density by the ratio of available potential (measured in
    the polarity direction of the pulse excursion) to the polarisation actually produced,
    which assumes the interface stays linear between the two. That assumption is good for
    a capacitive electrode and optimistic for a strongly faradaic one, where the response
    flattens as reactions saturate.

    Raises ``ValueError`` when ``resting_potential_V`` already sits at or past
    ``water_window_limit_V`` in the pulse's excursion direction, or when
    ``water_window_limit_V`` lies on the opposite side of rest from the measured pulse.

    Measure at several charge densities and check the polarisation really is
    proportional before relying on a single-pulse extrapolation.
    """
    water_window_limit_V = _coerce_float("water_window_limit_V", water_window_limit_V)
    if not math.isfinite(water_window_limit_V):
        raise ValueError(
            f"water_window_limit_V must be finite, got {water_window_limit_V!r}"
        )
    if result.max_polarisation_V <= 0:
        raise ValueError(
            "no polarisation was resolved in this transient; cannot extrapolate a limit"
        )
    excursion = result.peak_potential_V - result.resting_potential_V
    if excursion == 0.0:
        raise ValueError(
            "peak_potential_V equals resting_potential_V; pulse polarity is undefined"
        )
    direction = 1.0 if excursion > 0.0 else -1.0
    available = (water_window_limit_V - result.resting_potential_V) * direction
    if available <= 0.0:
        polarity = "anodic (+)" if direction > 0 else "cathodic (-)"
        raise ValueError(
            f"no headroom toward water_window_limit_V = {water_window_limit_V:+g} V from "
            f"resting_potential_V = {result.resting_potential_V:+g} V for this {polarity} "
            f"pulse (resting potential already violates the rail or the limit is on the "
            f"opposite polarity)"
        )
    return result.charge_density_uC_cm2 * available / result.max_polarisation_V
