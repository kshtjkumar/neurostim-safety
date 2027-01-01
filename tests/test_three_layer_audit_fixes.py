"""Regression tests for the 3-layer audit (physics, edge-case, and verification findings).

Every assertion pins an external physical formula, closed-form bound, or the independent
binary-search oracle rather than recomputing the package's own expression.
"""

from __future__ import annotations

import math
from typing import Any, cast

import numpy as np
import pytest
from oracles.fail_ceiling import LIMIT_BEARING as ORACLE_LIMIT_BEARING
from oracles.fail_ceiling import fail_ceiling_uA

from neurostim import (
    DiscElectrode,
    SafetyCalculator,
    StimProtocol,
    get_material,
    transient,
    with_measured_cic,
)
from neurostim.data import cogan2016
from neurostim.materials import MeasuredRange, WaterWindow
from neurostim.models import strength_duration as sd
from neurostim.safety import charge as charge_mod
from neurostim.safety import compliance as compliance_mod
from neurostim.safety import water_window as ww


class TestLayer1PhysicsBlockersAndPolish:
    """B1, B2, B3, phys-M1..M5."""

    def test_b1_transient_without_prepulse_requires_explicit_resting_potential(self) -> None:
        """B1: No pre-pulse samples must not silently assume resting_potential_V = 0 V."""
        rest = 0.3
        i_uA = -100.0
        w_us = 200.0
        area = 1e-3
        r_ohm = 1000.0
        c_uF = 40.0
        t = np.arange(0.0, 200.5, 0.5)
        # Step starts at t > 0; t == 0 sits at rest.
        v_step = np.where(
            t == 0.0,
            rest,
            rest + (i_uA * 1e-6) * r_ohm + (i_uA * 1e-6) * (t * 1e-6) / (c_uF * 1e-6 * area),
        )
        # Without pre-pulse samples or explicit resting_potential_V, refuse loudly.
        with pytest.raises(ValueError, match="no pre-pulse samples"):
            transient.analyse(t, v_step, current_uA=i_uA, pulse_width_us=w_us, area_cm2=area)

        # With explicit resting_potential_V=0.3, recovers truth (~40 uF/cm^2, ~36 uC/cm^2).
        res = transient.analyse(
            t,
            v_step,
            current_uA=i_uA,
            pulse_width_us=w_us,
            area_cm2=area,
            resting_potential_V=rest,
        )
        assert res.resting_potential_V == pytest.approx(rest)
        assert res.access_resistance_ohm == pytest.approx(r_ohm, rel=0.06)
        assert res.max_polarisation_V == pytest.approx(0.5, rel=0.02)
        assert res.effective_capacitance_uF_cm2 == pytest.approx(c_uF, rel=0.02)
        cic = transient.charge_injection_limit_uC_cm2(res, water_window_limit_V=-0.6)
        # Analytic truth: available = 0.3 - (-0.6) = 0.9 V -> 0.9 * 40 = 36 uC/cm^2.
        assert cic == pytest.approx(36.0, rel=0.02)

        # Passing an inconsistent resting_potential_V = 0.0 yields opposite-sign V_a vs peak
        # and is refused rather than collapsing |peak| - |V_a|.
        with pytest.raises(ValueError, match="opposite signs"):
            transient.analyse(
                t,
                v_step,
                current_uA=i_uA,
                pulse_width_us=w_us,
                area_cm2=area,
                resting_potential_V=0.0,
            )

        # Non-finite resting_potential_V rejected.
        with pytest.raises(ValueError, match="resting_potential_V"):
            transient.analyse(
                t,
                v_step,
                current_uA=i_uA,
                pulse_width_us=w_us,
                area_cm2=area,
                resting_potential_V=math.nan,
            )

        # High-C case (C=100) with wrong resting_potential_V=0.0 cannot misread anodic CIC.
        v_hi_c = np.where(
            t == 0.0,
            rest,
            rest + (i_uA * 1e-6) * r_ohm + (i_uA * 1e-6) * (t * 1e-6) / (100.0 * 1e-6 * area),
        )
        res_hi_c_bad = transient.analyse(
            t,
            v_hi_c,
            current_uA=i_uA,
            pulse_width_us=w_us,
            area_cm2=area,
            resting_potential_V=0.0,
        )
        assert res_hi_c_bad.max_polarisation_V == 0.0
        with pytest.raises(ValueError, match="no polarisation"):
            transient.charge_injection_limit_uC_cm2(res_hi_c_bad, water_window_limit_V=0.8)

    def test_b2_sirof_effective_capacitance_accounts_for_0p6v_interpulse_bias(self) -> None:
        """B2: SIROF 5 mC/cm^2 measured from +0.6 V bias to -0.6 V -> 1.2 V swing."""
        sirof = get_material("SIROF")
        assert sirof.cic.cathodic_bias_V == pytest.approx(0.6)
        c_eff = ww.effective_capacitance_uF_cm2(sirof, anodic_first=False)
        assert c_eff == pytest.approx(5000.0 / 1.2, rel=1e-12)

        # At its measured +0.6 V bias, max charge density equals the measured 5000 uC/cm^2
        # (not double-counted to 10000 uC/cm^2).
        max_at_bias = ww.max_charge_density_in_window_uC_cm2(
            sirof, anodic_first=False, resting_potential_V=0.6
        )
        assert max_at_bias == pytest.approx(5000.0, rel=1e-12)

        # Unbiased (0 V), cathodic headroom is 0.6 V -> 2500 uC/cm^2.
        max_unbiased = ww.max_charge_density_in_window_uC_cm2(
            sirof, anodic_first=False, resting_potential_V=0.0
        )
        assert max_unbiased == pytest.approx(2500.0, rel=1e-12)

        # Repro: DiscElectrode(50, "SIROF") at rest=-0.58 V, 400 us -> 4.0906 uA ceiling.
        calc = SafetyCalculator(
            DiscElectrode(50.0, "SIROF"),
            StimProtocol(1.0, 400.0, 50.0, 1.0),
            resting_potential_V=-0.58,
        )
        ww_chk = next(c for c in calc.assess().checks if c.name == "Water window")
        area = math.pi * (25.0e-4) ** 2
        expected_uA = (0.02 * (5000.0 / 1.2) * area) / 400e-6
        assert ww_chk.ceiling_uA == pytest.approx(expected_uA, rel=1e-9)
        assert ww_chk.ceiling_uA == pytest.approx(4.0906154, rel=1e-5)
        assert ww_chk.ceiling_uA == pytest.approx(
            fail_ceiling_uA(calc, names=frozenset({"Water window"})), rel=1e-9
        )

        # Non-finite bias on MeasuredRange rejected.
        with pytest.raises(ValueError, match="cathodic_bias_V"):
            MeasuredRange(1.0, 5.0, "mC/cm2", "cogan2008", cathodic_bias_V=math.nan)

    def test_b3_in_vivo_medium_derates_water_window_and_compliance_capacitance(self) -> None:
        """B3: Water-window and compliance C_eff honor medium='in_vivo'."""
        derating = cogan2016.PT_IN_VIVO_DERATING
        assert ww.effective_capacitance_uF_cm2("Pt", anodic_first=False, medium="in_vivo") == (
            pytest.approx(250.0 / derating, rel=1e-12)
        )
        assert ww.effective_capacitance_uF_cm2("Pt", anodic_first=None, medium="in_vivo") == (
            pytest.approx(125.0 / derating, rel=1e-12)
        )

        # Repro: DiscElectrode(500, "Pt"), 50 uA, 200 us, rest=-0.5 V, in_vivo.
        elec = DiscElectrode(500.0, "Pt")
        proto = StimProtocol(50.0, 200.0, 130.0, 1.0)
        saline = SafetyCalculator(elec, proto, resting_potential_V=-0.5, medium="saline")
        in_vivo = SafetyCalculator(elec, proto, resting_potential_V=-0.5, medium="in_vivo")

        s_a = saline.assess()
        iv_a = in_vivo.assess()
        s_ww = next(c for c in s_a.checks if c.name == "Water window")
        iv_ww = next(c for c in iv_a.checks if c.name == "Water window")
        assert iv_ww.ceiling_uA == pytest.approx(s_ww.ceiling_uA / derating, rel=1e-9)
        assert iv_a.compliance.polarisation_V == pytest.approx(
            s_a.compliance.polarisation_V * derating, rel=1e-12
        )
        assert "in-vivo derated" in iv_a.water_window.interface_model
        assert iv_a.limiting_current_uA == pytest.approx(
            fail_ceiling_uA(in_vivo, names=ORACLE_LIMIT_BEARING), rel=1e-9
        )

        # Explicit user capacitance is NOT derated.
        measured = SafetyCalculator(
            elec, proto, resting_potential_V=-0.5, medium="in_vivo", capacitance_uF_cm2=200.0
        ).assess()
        assert measured.water_window.capacitance_uF_cm2 == pytest.approx(200.0)
        assert measured.compliance.capacitance_uF_cm2 == pytest.approx(200.0)

        # Invalid medium rejected across direct APIs.
        with pytest.raises(ValueError, match="medium"):
            ww.effective_capacitance_uF_cm2("Pt", medium="tissue")
        with pytest.raises(ValueError, match="medium"):
            ww.evaluate("Pt", 10.0, medium="tissue")
        with pytest.raises(ValueError, match="medium"):
            ww.max_charge_density_in_window_uC_cm2("Pt", medium="tissue")
        with pytest.raises(ValueError, match="medium"):
            compliance_mod.evaluate(elec, proto, medium="tissue")

    def test_phys_m1_unidentifiable_note_distinguishes_below_vs_above_chronaxie(self) -> None:
        """phys-M1: Short-pulse regime (all widths << tau) says 'far below', not 'far above'."""
        w_short = np.array([10.0, 20.0, 40.0, 80.0, 160.0])
        note_short = sd._unidentifiable_note(w_short, rheobase=1.0, tau=1e9)
        assert "far below" in note_short
        assert "far above" not in note_short

        w_long = np.array([2000.0, 4000.0, 8000.0])
        note_long = sd._unidentifiable_note(w_long, rheobase=20.0, tau=5.0)
        assert "far above" in note_long
        assert "far below" not in note_long

        # Huge x = w/tau > 700 must not produce NaN in SVD.
        note_huge = sd._unidentifiable_note(w_long, rheobase=20.0, tau=1e-6)
        assert "far above" in note_huge

    def test_phys_m2_fit_weiss_ci_is_never_negative(self) -> None:
        """phys-M2: Weiss 95 % chronaxie CI is strictly positive (or withheld when vacuous)."""
        rng = np.random.default_rng(123)
        w = np.array([200.0, 400.0, 800.0, 1600.0])
        truth = 20.0 * (1.0 + 30.0 / w)
        checked = 0
        withheld = 0
        for _ in range(300):
            noisy = truth * (1.0 + 0.05 * rng.standard_normal(w.size))
            try:
                fit = sd.fit_weiss(w, noisy)
            except ValueError:
                continue
            checked += 1
            if fit.chronaxie_ci95_us is None:
                withheld += 1
                assert "does not bound the chronaxie" in fit.uncertainty_note
                assert fit.chronaxie_se_us is None and fit.rheobase_se_uA is None
            else:
                low, high = fit.chronaxie_ci95_us
                assert low > 0.0
                assert low < fit.chronaxie_us < high
                assert high <= sd.VACUOUS_RATIO * low
        assert checked > 100
        assert withheld > 0

    def test_phys_m3_ss316lvm_relative_window_stays_symmetric_with_resting_potential(
        self,
    ) -> None:
        """phys-M3: SS316LVM +/-1.2 V polarisation window is relative to resting_potential_V."""
        ss = get_material("SS316LVM")
        assert ss.water_window is not None and ss.water_window.relative_to_rest

        # Non-zero resting potential gives symmetric 1.20 V headroom in both polarities.
        assert ww.drift_headroom_V(ss.water_window, -0.3, anodic=False) == pytest.approx(1.2)
        assert ww.drift_headroom_V(ss.water_window, -0.3, anodic=True) == pytest.approx(1.2)

        q_cath = ww.max_charge_density_in_window_uC_cm2(
            ss, anodic_first=False, resting_potential_V=-0.3
        )
        q_anod = ww.max_charge_density_in_window_uC_cm2(
            ss, anodic_first=True, resting_potential_V=-0.3
        )
        assert q_cath == pytest.approx(q_anod, rel=1e-12)
        assert q_cath == pytest.approx(40.0, rel=1e-12)

        # Ceiling at rest=-0.3 equals ceiling at rest=0.0 and matches oracle.
        elec = DiscElectrode(500.0, "SS316LVM")
        proto = StimProtocol(10.0, 200.0, 50.0, 1.0)
        c0 = SafetyCalculator(elec, proto, resting_potential_V=0.0)
        c_shift = SafetyCalculator(elec, proto, resting_potential_V=-0.3)
        ww0 = next(c for c in c0.assess().checks if c.name == "Water window")
        wws = next(c for c in c_shift.assess().checks if c.name == "Water window")
        assert wws.ceiling_uA == pytest.approx(ww0.ceiling_uA, rel=1e-12)
        assert wws.ceiling_uA == pytest.approx(
            fail_ceiling_uA(c_shift, names=frozenset({"Water window"})), rel=1e-9
        )
        assert c_shift.assess().water_window.headroom_V == pytest.approx(
            c0.assess().water_window.headroom_V, rel=1e-12
        )

        # Invalid relative_to_rest window not straddling 0 V is refused.
        with pytest.raises(ValueError, match="straddle 0 V"):
            WaterWindow(0.1, 1.2, reference="riedy_walter1996", relative_to_rest=True)

    def test_phys_m4_with_measured_cic_in_vivo_is_not_double_derated(self) -> None:
        """phys-M4: User CIC measured in vivo is not derated again by 9.11x under in_vivo."""
        pt = get_material("Pt")
        in_vivo_user = with_measured_cic(pt, 20.0, medium="in_vivo")
        res_iv = charge_mod.evaluate(
            in_vivo_user, 0.005, 0.001, 200.0, policy="conservative", medium="in_vivo"
        )
        assert res_iv.derating_applied == pytest.approx(1.0)
        assert res_iv.cic_limit_uC_cm2 == pytest.approx(20.0)
        assert "already measured in vivo" in res_iv.derating_note
        assert ww.effective_capacitance_uF_cm2(
            in_vivo_user, anodic_first=False, medium="in_vivo"
        ) == pytest.approx(20.0 / 0.6, rel=1e-12)

        # Unspecified or explicit saline bench measurement still derates conservatively
        # under medium="in_vivo", with guidance when medium was left blank.
        saline_user = with_measured_cic(pt, 20.0)
        res_s = charge_mod.evaluate(
            saline_user, 0.005, 0.001, 200.0, policy="conservative", medium="in_vivo"
        )
        assert res_s.derating_applied == pytest.approx(cogan2016.PT_IN_VIVO_DERATING)
        assert "medium='in_vivo'" in res_s.derating_note

        with pytest.raises(ValueError, match="medium"):
            with_measured_cic(pt, 20.0, medium=cast(Any, "invivo"))

    def test_phys_m5_196_to_199_um_discs_align_with_butterwick_200_um_boundary(self) -> None:
        """phys-M5: 195-199 um discs are all microelectrodes (20 uA), no 3.8x jump at 196."""
        proto = StimProtocol(10.0, 200.0, 50.0, 1.0)
        for d in (195.0, 196.0, 199.0):
            elec = DiscElectrode(d, "Pt")
            assert cogan2016.is_microelectrode(elec.area_cm2)
            assert not cogan2016.in_regime_transition(elec.area_cm2)
            a = SafetyCalculator(elec, proto).assess()
            assert a.limiting_current_uA == pytest.approx(20.0, rel=1e-12)
            assert a.limiting_mechanism == "Microelectrode charge/phase"

        # 200 um disc enters the transition band in both cogan2016 and butterwick2007.
        d200 = DiscElectrode(200.0, "Pt")
        assert not cogan2016.is_microelectrode(d200.area_cm2)
        assert cogan2016.in_regime_transition(d200.area_cm2)
        # 300 um disc stays in transition; 301 um exits to macro.
        assert cogan2016.in_regime_transition(DiscElectrode(300.0, "Pt").area_cm2)
        assert not cogan2016.in_regime_transition(DiscElectrode(301.0, "Pt").area_cm2)
