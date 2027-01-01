"""Electrode geometry base class.

An electrode contributes three things to the safety and field calculations:

1. **Geometric surface area** -- normalises charge into charge density, which is one of
   the two axes of the Shannon criterion and the basis of every published
   charge-injection limit.
2. **Access (spreading) resistance** -- the ohmic resistance from the electrode surface
   out into bulk tissue, which sets the compliance voltage a stimulator must supply.
3. **A characteristic radius** -- the length scale the point-source field and activation
   models fall back on when the exact geometry has no closed-form solution.

Real surface area is deliberately *not* modelled. Roughness factors are electrode- and
process-specific; assuming one would silently inflate every limit. Where a published
limit is normalised to real area (Cogan 2008 marks these), applying it to a geometric
area computed here is conservative for smooth electrodes and wrong for porous ones.
"""

from __future__ import annotations

import math
import numbers
from abc import ABC, abstractmethod
from typing import ClassVar, Literal

from ..units import um2_to_cm2, um_to_m

Environment = Literal["half_space", "full_space"]
"""Which space the electrode injects into (fix plan D4).

``half_space``: flush in an insulating plane, so current fills a half-space -- disc,
ring, rectangle, hemisphere. ``full_space``: surrounded by tissue on every side -- sphere,
cylindrical band, microwire. It sets both the point-source field factor (``2 pi`` or
``4 pi``) and which equal-area substitute stands in for a geometry with no exact access
resistance (Newman's disc or the sphere). One property read by both, so the compliance
budget and the field cannot disagree about the same electrode again (ledger 17).
"""

ENVIRONMENTS: tuple[Environment, ...] = ("half_space", "full_space")


class Electrode(ABC):
    """Base class for all electrode geometries.

    Subclasses provide :attr:`area_um2` and may override
    :meth:`access_resistance_ohm` where an exact analytic solution exists.

    Deliberately *not* a dataclass: concrete geometries declare their own fields with
    ``material`` last, so that positional construction reads
    ``RingElectrode(outer, inner, material)`` rather than putting the material first.
    """

    material: str
    environment: Environment
    """See :data:`Environment`. An instance field with a class-appropriate default, not a
    class property, because presets model immersed electrodes as equal-area discs
    (physics M5)."""

    # --- geometry ------------------------------------------------------------

    @property
    @abstractmethod
    def area_um2(self) -> float:
        """Geometric (electrochemically exposed) surface area in square micrometres."""

    @property
    def area_cm2(self) -> float:
        """Geometric surface area in square centimetres."""
        return um2_to_cm2(self.area_um2)

    @property
    def equivalent_radius_um(self) -> float:
        """Radius of a disc having the same geometric area.

        The characteristic length scale of a half-space geometry with no exact closed
        form, and the one the field-panel start uses. The Butterwick size correction takes
        the larger of its diameter and :attr:`largest_dimension_um` (ledger 186).
        """
        return math.sqrt(self.area_um2 / math.pi)

    @property
    def largest_dimension_um(self) -> float:
        """The body's largest linear extent, in um: the diameter of the smallest sphere
        about its centre that contains it (ledger 186).

        One definition for every shape. It is the Feret (caliper) diameter for a disc,
        ring, rectangle, sphere, hemisphere, band and flat-tipped microwire, and a slight
        overestimate for a capped microwire tip. Its use is the Butterwick size regime,
        where a larger size only lowers the threshold, so overestimating is the
        conservative side. :func:`neurostim.safety.compliance` measures its overlap guard
        with the same sphere.
        """
        return 2.0 * self._enclosing_radius_um()

    largest_dimension_kind: ClassVar[str] = "largest dimension"
    """What :attr:`largest_dimension_um` is for this shape, as a detail prints it."""

    def _enclosing_radius_um(self) -> float:
        """Radius of the smallest sphere about the centre that contains the body."""
        return self.equivalent_radius_um

    @property
    def equivalent_sphere_radius_um(self) -> float:
        """Radius of a sphere having the same geometric area, ``4 pi a^2 = A``."""
        return math.sqrt(self.area_um2 / (4.0 * math.pi))

    # --- electrical ----------------------------------------------------------

    def access_resistance_ohm(self, sigma_S_per_m: float = 0.35) -> float:
        """Ohmic access (spreading) resistance into bulk tissue, in ohms.

        The default is an equal-area substitute chosen by :attr:`environment`. A
        half-space geometry takes Newman's flush disc, ``R = 1/(4 sigma a)`` (Newman 1966).
        A full-space geometry takes the sphere, ``R = 1/(4 pi sigma a)`` with
        ``4 pi a^2 = A``. Subclasses with an exact solution override this.

        **Why the sphere, not the disc, for an immersed body** (ledger 20). The disc is a
        half-space result, and tissue on every side lowers the resistance a long way below
        it. A converged finite-volume solve of a band on an insulating shaft
        (``tests/oracles/fd_band``) puts the clinical DBS contact at 327.6 ohm. The
        equal-area sphere gives 329.5 (+0.6 %) and the half-space disc 517.5 (+58 %). The
        sphere is **high at every aspect solved**, so it errs toward a larger compliance
        requirement: +0.3 to +1.2 % from aspect 1 to 2, +7 to +10 % at aspect 0.39-0.5,
        and +17 to +23 % at aspects 10 and 0.2 (ledger 127 corrected an earlier,
        unconverged "within 2 %"). The immersed-cylinder ``ln(2L/r)`` form proposed instead
        is negative below aspect 0.25, non-monotone, and 21.5 % low (anti-conservative) at
        aspect 0.39 (ledger 80), so it is not used. No exact band formula exists here,
        which is ledger 16, documented rather than fixed.

        The default tissue conductivity of 0.35 S/m is the homogeneous grey-matter value
        used by Elwassif et al. (2006).
        """
        _check_conductivity(sigma_S_per_m)
        if self.environment == "full_space":
            a_m = um_to_m(self.equivalent_sphere_radius_um)
            return 1.0 / (4.0 * math.pi * sigma_S_per_m * a_m)
        a_m = um_to_m(self.equivalent_radius_um)
        return 1.0 / (4.0 * sigma_S_per_m * a_m)

    @property
    def access_resistance_is_exact(self) -> bool:
        """Whether :meth:`access_resistance_ohm` is exact or an equal-area substitution."""
        return False

    @property
    def substitute_name(self) -> str:
        """The equal-area body :meth:`access_resistance_ohm` substitutes, when inexact."""
        return "equal-area sphere" if self.environment == "full_space" else "equal-area disc"

    # --- reporting -----------------------------------------------------------

    @property
    def shape_name(self) -> str:
        """Human-readable shape name."""
        return type(self).__name__.replace("Electrode", "")

    def dimensions(self) -> dict[str, float]:
        """Defining dimensions in micrometres, for reports and serialisation."""
        return {}

    def describe(self) -> str:
        """One-line human-readable summary."""
        dims = ", ".join(f"{k}={v:g} um" for k, v in self.dimensions().items())
        exact = (
            "exact" if self.access_resistance_is_exact else f"{self.substitute_name} approx."
        )
        material_label = getattr(self.material, "key", self.material)
        return (
            f"{self.shape_name} [{material_label}] {dims} -> "
            f"area {self.area_cm2:.4g} cm^2, "
            f"R_access {self.access_resistance_ohm():.0f} ohm ({exact})"
        )


def _is_bool_scalar(value: object) -> bool:
    return isinstance(value, bool) or (
        type(value).__module__ == "numpy" and type(value).__name__ in ("bool", "bool_")
    )


def _coerce_bool(name: str, value: object) -> bool:
    """Coerce a boolean scalar (builtin ``bool`` or ``numpy.bool_``) to builtin ``bool``.

    Rejects strings (e.g. ``"False"``), floats (including ``NaN``), and integers so
    non-boolean values never silently invert polarity via ``bool(...)``.
    """
    if _is_bool_scalar(value):
        return bool(value)
    raise TypeError(f"{name} must be a bool, got {type(value).__name__} ({value!r})")


def _coerce_float(name: str, value: object) -> float:
    """Coerce a real numeric scalar (including NumPy scalars) to builtin ``float``.

    Rejects booleans (``bool`` and ``numpy.bool_``) and non-real values so NumPy scalars
    never leak into dataclass fields, JSON serialisation or ``Decimal`` formatting
    (ledger 198). Converts ``OverflowError`` from huge integers to ``ValueError`` and
    normalises ``-0.0`` to ``0.0`` so signed-zero inputs yield identical audit digests.
    """
    if _is_bool_scalar(value):
        raise TypeError(f"{name} must be a real number, not bool ({value!r})")
    if isinstance(value, numbers.Real):
        try:
            result = float(value)
        except OverflowError as exc:
            raise ValueError(f"{name} overflows float: {value!r}") from exc
        return 0.0 if result == 0.0 else result
    raise TypeError(
        f"{name} must be a real number, got {type(value).__name__} ({value!r})"
    )


def _check_positive(name: str, value: float) -> None:
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite, got {value!r}")
    if value <= 0:
        raise ValueError(f"{name} must be > 0 um, got {value!r}")


def _check_conductivity(sigma_S_per_m: float) -> None:
    if not math.isfinite(sigma_S_per_m) or sigma_S_per_m <= 0:
        raise ValueError(
            f"Tissue conductivity must be a positive finite S/m value, "
            f"got {sigma_S_per_m!r}"
        )


def _check_environment(value: str) -> None:
    if value not in ENVIRONMENTS:
        raise ValueError(
            f"environment must be one of {ENVIRONMENTS}, got {value!r}"
        )


def _check_material(material: object) -> None:
    """Refuse non-string / non-Material objects at electrode construction."""
    if isinstance(material, str):
        if not material.strip():
            raise ValueError("material must be a non-empty string or Material instance")
        return
    from ..materials import Material

    if isinstance(material, Material):
        return
    raise TypeError(
        f"material must be a material name (str) or Material instance, "
        f"got {type(material).__name__} ({material!r})"
    )
