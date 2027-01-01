"""Regression tests for the 3-layer audit (physics, edge-case, and verification findings).

Every assertion pins an external physical formula, closed-form bound, or the independent
binary-search oracle rather than recomputing the package's own expression.
"""

from __future__ import annotations

import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import matplotlib.pyplot as plt
import numpy as np
import pytest
from oracles import drift as drift_oracle
from oracles.fail_ceiling import LIMIT_BEARING as ORACLE_LIMIT_BEARING
from oracles.fail_ceiling import fail_ceiling_uA

from neurostim import (
    CylindricalBandElectrode,
    DiscElectrode,
    HemisphericalElectrode,
    MicrowireElectrode,
    RectangularElectrode,
    RingElectrode,
    SafetyCalculator,
    SphericalElectrode,
    StimProtocol,
    _repro,
    audit,
    get_material,
    transient,
    with_measured_cic,
)
from neurostim.data import cogan2016
from neurostim.io import (
    FEMField,
    assess_batch,
    current_sweep,
    electrode_from_dict,
    load_field,
    read_batch_csv,
    report_to_json,
)
from neurostim.io.report import _settings_rows
from neurostim.materials import MeasuredRange, WaterWindow
from neurostim.models import strength_duration as sd
from neurostim.safety import charge as charge_mod
from neurostim.safety import compliance as compliance_mod
from neurostim.safety import water_window as ww
from neurostim.uncertainty import Interval
from neurostim.viz import plots, style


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


class TestLayer2EdgeCaseBlockersAndPolish:
    """B4, edge-M1..M11."""

    def test_b4_fem_trailing_comma_extra_col_and_all_nan_rejected(self, tmp_path: Path) -> None:
        """B4: index_col=False keeps columns aligned; <4 finite rows rejected."""
        trailing = tmp_path / "trailing.csv"
        trailing.write_text(
            "x,y,z,V\n"
            "0,0,0,1.0,\n"
            "10,0,0,2.0,\n"
            "0,10,0,3.0,\n"
            "0,0,10,4.0,\n",
            encoding="utf-8",
        )
        field = load_field(trailing)
        assert np.allclose(field.points_um[:, 0], [0.0, 10.0, 0.0, 0.0])
        assert np.allclose(field.potential_V, [1.0, 2.0, 3.0, 4.0])

        comsol_trailing = tmp_path / "comsol_trailing.csv"
        comsol_trailing.write_text(
            "% x, y, z, V\n"
            "0,0,0,1.0,\n"
            "10,0,0,2.0,\n"
            "0,10,0,3.0,\n"
            "0,0,10,4.0,\n",
            encoding="utf-8",
        )
        field2 = load_field(comsol_trailing)
        assert np.allclose(field2.potential_V, [1.0, 2.0, 3.0, 4.0])

        # All-NaN or fewer than 4 finite potentials / positions refused.
        pts = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
        with pytest.raises(ValueError, match="at least 4 finite"):
            FEMField(pts, np.full(4, np.nan))
        with pytest.raises(ValueError, match="at least 4 finite"):
            FEMField(pts, np.array([1.0, 2.0, 3.0, np.inf]))

    def test_edge_m1_custom_material_round_trips_and_bad_electrode_material_refused(
        self,
    ) -> None:
        """edge-M1: report_to_json -> electrode_from_dict restores custom Material; bad types fail."""
        custom = with_measured_cic(
            get_material("Pt"), 125.0, high_uC_cm2=150.0, pulse_width_us=200.0, note="bench"
        )
        elec = DiscElectrode(500.0, cast(Any, custom))
        proto = StimProtocol(50.0, 200.0, 130.0, 1.0)
        calc = SafetyCalculator(elec, proto)

        payload = json.loads(report_to_json(calc))
        rebuilt = electrode_from_dict(payload["electrode"])
        assert rebuilt == elec
        assert SafetyCalculator(rebuilt, proto).report() == calc.report()

        # Arbitrary dict or int material fails immediately at construction across geometries.
        for factory in (
            lambda m: DiscElectrode(500.0, m),
            lambda m: RingElectrode(330.0, 270.0, m),
            lambda m: RectangularElectrode(100.0, 200.0, m),
            lambda m: CylindricalBandElectrode(1270.0, 1500.0, m),
            lambda m: MicrowireElectrode(50.0, 100.0, material=m),
            lambda m: SphericalElectrode(500.0, m),
            lambda m: HemisphericalElectrode(500.0, m),
        ):
            with pytest.raises(TypeError, match="material"):
                factory(cast(Any, {"not": "material"}))
            with pytest.raises(TypeError, match="material"):
                factory(cast(Any, 123))
            with pytest.raises(ValueError, match="material"):
                factory("   ")

    def test_edge_m2_report_settings_rows_never_round_permissively(self) -> None:
        """edge-M2: _settings_rows uses format_setting, not :g."""
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(50.0, 200.0, 130.0, 1.0),
            k=1.7499999,
            compliance_V=9.9999996,
        )
        rows = dict(_settings_rows(calc))
        assert rows["Shannon k"] == "1.7499999"
        assert rows["Compliance voltage"] == "9.9999996 V"

    def test_edge_m3_fem_npz_empty_current_and_str_current_rejected_cleanly(
        self, tmp_path: Path
    ) -> None:
        """edge-M3: Empty .npz current_uA raises ValueError; string current_uA raises TypeError."""
        pts = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
        vals = np.array([1.0, 2.0, 3.0, 4.0])
        empty_npz = tmp_path / "empty_cur.npz"
        np.savez(empty_npz, points_um=pts, potential_V=vals, current_uA=np.array([]))
        with pytest.raises(ValueError, match="current_uA"):
            load_field(empty_npz)

        valid_npz = tmp_path / "valid.npz"
        np.savez(valid_npz, points_um=pts, potential_V=vals, current_uA=np.array([100.0]))
        with pytest.raises(TypeError, match="current_uA"):
            load_field(valid_npz, current_uA=cast(Any, "10"))

    def test_edge_m4_save_publication_tiff_accepts_numpy_int_dpi(
        self, tmp_path: Path
    ) -> None:
        """edge-M4: NumPy integer dpi works in Pillow TIFF serialisation."""
        fig, ax = style.subplots()
        ax.plot([0, 1], [0, 1])
        written = style.save_publication(
            fig, tmp_path / "np_dpi", formats=("tiff",), dpi=cast(Any, np.int64(72)), close=True
        )
        assert len(written) == 1 and written[0].is_file()
        fig2, ax2 = style.subplots()
        ax2.plot([0, 1], [1, 0])
        written_f = style.save_publication(
            fig2, tmp_path / "float_dpi", formats=("svg",), dpi=72.5, close=True
        )
        assert len(written_f) == 1 and written_f[0].is_file()
        with pytest.raises(ValueError, match="dpi"):
            style.save_publication(fig2, tmp_path / "zero_dpi", dpi=0)
        with pytest.raises(TypeError, match="dpi"):
            style.save_publication(fig2, tmp_path / "bool_dpi", dpi=cast(Any, True))

    def test_edge_m5_gui_export_figure_closes_figure_on_save_error(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """edge-M5: export_figure never leaks an open Matplotlib figure when export fails."""
        pytest.importorskip("PyQt6.QtWidgets", exc_type=ImportError)
        from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox

        from neurostim.gui.app import SafetyWindow

        _app = QApplication.instance() or QApplication([])
        window = SafetyWindow()
        before = set(plt.get_fignums())

        monkeypatch.setattr(
            QFileDialog,
            "getSaveFileName",
            lambda *a, **k: (str(tmp_path / "fail.svg"), "SVG (*.svg)"),
        )
        shown: list[str] = []
        monkeypatch.setattr(
            QMessageBox, "critical", lambda _p, _t, msg: shown.append(msg)
        )

        def boom(*_args: Any, **_kwargs: Any) -> list[Path]:
            raise OSError("disk full")

        monkeypatch.setattr(style, "save_publication", boom)
        window.export_figure()
        assert shown and "disk full" in shown[0]
        assert set(plt.get_fignums()) == before

    def test_edge_m6_interval_overflow_midpoint_zero_inf_and_negative_rendering(self) -> None:
        """edge-M6: Interval overflow, midpoint, 0*inf, fold_range<0, and negative describe."""
        huge = Interval.from_mean_sd(0.0, 1e308, 10.0)
        assert huge == Interval(-math.inf, math.inf)

        big = Interval(1e308, 1.7e308)
        assert math.isfinite(big.midpoint)
        assert big.contains(big.midpoint)
        assert Interval(-math.inf, math.inf).midpoint == 0.0

        assert Interval(0.0, 1.0) * Interval(1.0, math.inf) == Interval(0.0, math.inf)
        assert Interval(1.0, math.inf) * 0.0 == Interval(0.0, 0.0)
        assert 0.0 * Interval(1.0, math.inf) == Interval(0.0, 0.0)

        neg = Interval(-5.55, -1.0)
        desc = neg.describe(floor=True)
        assert "--" not in desc
        assert desc == "-5.550 to -1.000"
        with pytest.raises(ValueError, match="non-negative"):
            _ = neg.fold_range
        with pytest.raises(ValueError, match="non-negative"):
            _ = Interval(-1.0, 2.0).fold_range

    def test_edge_m7_table_numbers_and_source_date_epoch_reject_underscores_and_non_ascii(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """edge-M7: Reject Python numeric underscores and non-ASCII digits."""
        for bad in ("2_00", "\u0662\u0660\u0660", "\uff11\uff10"):
            with pytest.raises(ValueError):
                electrode_from_dict({"shape": "disc", "diameter_um": bad, "material": "Pt"})
        for bad_epoch in (
            " 1234567890",
            "1234567890\n",
            "1_234_567",
            "\u0661\u0662\u0663\u0664\u0665",
            "+123",
            "-10",
        ):
            monkeypatch.setenv("SOURCE_DATE_EPOCH", bad_epoch)
            with pytest.raises(ValueError, match="SOURCE_DATE_EPOCH"):
                _repro.source_date_epoch()

    def test_edge_m8_sweeps_reject_booleans(self) -> None:
        """edge-M8: current_sweep and current_limit_sweep reject bool values."""
        elec = DiscElectrode(500.0, "Pt")
        proto = StimProtocol(50.0, 200.0, 130.0, 1.0)
        with pytest.raises(TypeError, match="bool"):
            current_sweep(elec, proto, cast(Any, [True]))
        with pytest.raises(TypeError, match="bool"):
            plots.current_limit_sweep(elec, proto, cast(Any, [True, 2.0]))
        with pytest.raises(TypeError, match="bool"):
            plots.current_limit_sweep(elec, proto, cast(Any, np.array([True, False])))
        plt.close("all")

    def test_edge_m9_plots_validate_empty_widths_and_charge_range(self) -> None:
        """edge-M9: strength_duration and shannon_safe_operating_area validate ranges cleanly."""
        before = set(plt.get_fignums())
        with pytest.raises(ValueError, match="pulse_widths_us"):
            plots.strength_duration(100.0, 200.0, pulse_widths_us=np.array([]))
        with pytest.raises(ValueError, match="charge_range_uC"):
            plots.shannon_safe_operating_area(charge_range_uC=(0.0, 1.0))
        with pytest.raises(ValueError, match="charge_range_uC"):
            plots.shannon_safe_operating_area(charge_range_uC=(10.0, 1.0))
        with pytest.raises(TypeError, match="charge_range_uC"):
            plots.shannon_safe_operating_area(charge_range_uC=cast(Any, (True, 10.0)))
        # Validation fails before opening figures, so zero leaked figures.
        assert set(plt.get_fignums()) == before

    def test_edge_m10_assess_batch_non_mapping_and_read_batch_csv_trailing_comma(
        self, tmp_path: Path
    ) -> None:
        """edge-M10: assess_batch handles non-mapping rows; read_batch_csv sets index_col=False."""
        with pytest.warns(UserWarning):
            df = assess_batch(cast(Any, [[1, 2]]), stop_on_error=False)
        assert list(df["status"]) == ["ERROR"]
        assert "mapping" in str(df["error"].iloc[0])
        with pytest.raises(TypeError, match="mapping"):
            assess_batch(cast(Any, [[1, 2]]), stop_on_error=True)

        csv = tmp_path / "trailing.csv"
        csv.write_text(
            "shape,diameter_um,material,current_uA,pulse_width_us,frequency_hz,train_duration_s\n"
            "disc,500,Pt,50,200,130,1,\n",
            encoding="utf-8",
        )
        res = read_batch_csv(csv)
        assert list(res["status"]) != ["ERROR"]
        assert res["area_cm2"].iloc[0] == pytest.approx(DiscElectrode(500.0, "Pt").area_cm2)

    def test_edge_m11_audit_load_validates_note_and_operator_types(self) -> None:
        """edge-M11: audit.load validates note and operator are str | None."""
        calc = SafetyCalculator(DiscElectrode(500.0, "Pt"), StimProtocol(50.0, 200.0, 130.0, 1.0))
        raw = json.loads(audit.record(calc).to_json())

        # null note/operator normalize to "" cleanly.
        raw_null = {**raw, "note": None, "operator": None}
        loaded = audit.load(json.dumps(raw_null))
        assert loaded.note == "" and loaded.operator == ""

        for field in ("note", "operator"):
            bad = {**raw, field: 123}
            with pytest.raises(ValueError, match=field):
                audit.load(json.dumps(bad))


REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str) -> Any:
    path = REPO_ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_test_{name}", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"_test_{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


class TestLayer3VerificationAndGates:
    """verif-M1..M15."""

    def test_verif_m1_m2_verify_transcriptions_whitespace_and_digit_boundaries(self) -> None:
        """verif-M1 & M2: Space-stripped forms match; bare numbers cannot match substrings."""
        vt = _load_script("verify_transcriptions")
        # M1: space-stripped forms now match.
        assert vt.check(vt.Claim("50 Hz", "freq", "x"), "stimulated at 50Hz continuously")
        assert vt.check(vt.Claim("0.5 cm2", "area", "x"), "electrode area 0.5cm2")

        # M2: bare numbers do not false-match inside larger numbers.
        assert not vt.check(vt.Claim("2", "k", "x"), "published in 2006 with value 1.2 or 2.5")
        assert not vt.check(vt.Claim("800", "density", "x"), "value was 1800 or 8000 uC/cm2")
        assert not vt.check(vt.Claim("0.37", "slope", "x"), "ratio 10.375 was observed")
        assert vt.check(vt.Claim("2", "k", "x"), "damage observed at k = 2.")
        assert vt.check(vt.Claim("800", "density", "x"), "reached 800 uC/cm2")
        assert vt.check(vt.Claim("0.37", "slope", "x"), "slope 0.37 per unit")

    def test_verif_m3_ledger_check_verifies_multi_hash_cells(self) -> None:
        """verif-M3: Multi-hash cells are parsed and verified, rejecting fabricated pairs."""
        lc = _load_script("ledger_check")
        assert lc.commit_hashes("de4052e, c71d4b8") == ["de4052e", "c71d4b8"]
        assert lc.commit_hashes("pending") == []

        plan = "## 9. Ledger coverage\n| 1 | HIGH | x | p | fixed |\n## 10. Exit\n"
        bad_ledger = (
            "| # | Date | Severity | File:line | Defect | Fix | Commit |\n"
            "|---|------|----------|-----------|--------|-----|--------|\n"
            "| 1 | 2027-01-01 | HIGH | a.py | bug | fixed | deadbee, cafef00 |\n"
        )
        outcome = lc.check(bad_ledger, plan)
        assert len(outcome.failures) == 2
        assert any("deadbee" in f for f in outcome.failures)
        assert any("cafef00" in f for f in outcome.failures)

    def test_verif_m4_branch_floor_fails_on_zero_branch_points(self, tmp_path: Path) -> None:
        """verif-M4: Empty coverage report with 0 points exits non-zero (exit 2)."""
        bf = _load_script("branch_floor")
        assert bf.percent(0, 0) == 0.0
        empty = tmp_path / "empty.json"
        empty.write_text(
            json.dumps({"meta": {"branch_coverage": True}, "files": {}, "totals": {}}),
            encoding="utf-8",
        )
        res = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "branch_floor.py"),
                "--json",
                str(empty),
                "--min",
                "0.0",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 2
        assert "0 branch points" in res.stderr

    def test_verif_m7_m8_m11_m15_ci_workflows_and_readme_metadata(self) -> None:
        """verif-M7, M8, M11, M15: CI lints/typechecks scripts, README lists pillow, packaging."""
        ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        assert "ruff check neurostim tests examples scripts" in ci
        assert "mypy neurostim tests scripts" in ci
        assert "SetuptoolsDeprecationWarning" in ci

        mut_yml = (REPO_ROOT / ".github" / "workflows" / "mutation.yml").read_text(
            encoding="utf-8"
        )
        assert "31a8db4" in mut_yml and "SCOPE" in mut_yml

        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        assert "numpy, scipy, matplotlib, pandas, pillow" in readme

    def test_verif_m12_provenance_audit_help_and_non_strict_regression_warning(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """verif-M12: Non-strict mode warns instead of printing 'not regressions' on new gaps."""
        pa = _load_script("provenance_audit")
        monkeypatch.setattr(pa, "audit", lambda: [*pa.KNOWN_GAPS, "Pt: synthetic new gap"])
        rc = pa.main([])
        out = capsys.readouterr().out
        assert rc == 0
        assert "WARNING: new gap not in KNOWN_GAPS" in out
        assert "not regressions" not in out

    def test_verif_m13_mutation_exit_codes_and_harness_test_validation(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """verif-M13: Only returncode == 1 or timeout kills; 2/3/4/5 are errors; HARNESS_TESTS validated."""
        mut = _load_script("mutation")
        mut.validate_harness_tests(REPO_ROOT)

        # Missing HARNESS_TESTS node ID raises ValueError.
        monkeypatch.setattr(mut, "HARNESS_TESTS", ("tests/test_build_gates.py::NoSuchClass",))
        with pytest.raises(ValueError, match="could not be collected"):
            mut.validate_harness_tests(REPO_ROOT)

        # Non-kill pytest exit codes (2, 3, 4) record status='error', not 'killed'.
        work = tmp_path / "work"
        (work / "neurostim").mkdir(parents=True)
        (work / "tests").mkdir(parents=True)
        target = work / "neurostim" / "demo.py"
        target.write_text("x = 1 + 2\n", encoding="utf-8")
        mutant = mut.Mutant("M1", "neurostim/demo.py", "1 + 2", "1 - 2", "test")

        for err_code in (2, 3, 4):
            monkeypatch.setattr(mut, "_pytest", lambda *_a, _c=err_code, **_k: (_c, 0.1))
            outcome = mut.run_one(mutant, work, timeout=10.0)
            assert outcome.status == "error"
            assert outcome.exit_code == err_code

        # Exit code 1 is a genuine kill; timeout (None) is 'timeout'.
        monkeypatch.setattr(mut, "_pytest", lambda *_a, **_k: (1, 0.1))
        assert mut.run_one(mutant, work, timeout=10.0).status == "killed"
        monkeypatch.setattr(mut, "_pytest", lambda *_a, **_k: (None, 0.1))
        assert mut.run_one(mutant, work, timeout=10.0).status == "timeout"

        # gate() rejects generated mutants with status='error'.
        bad_report = {
            "named": [{"id": m.id, "status": "killed", "description": ""} for m in mut.NAMED],
            "generated": [{"id": "0", "status": "error"}]
            + [{"id": str(i), "status": "killed"} for i in range(1, 160)],
        }
        assert any("errored" in r for r in mut.gate(bad_report))

    def test_verif_m14_drift_oracle_uses_consistent_strict_exit_boundary(self) -> None:
        """verif-M14: drift_time_s and partial_recovery_exit_time_s agree on exact window edge."""
        # Exactly 1.0 V after 2 pulses (0.5 V per pulse) into a 1.0 V closed window:
        # pulse 2 lands exactly on the boundary (still inside); pulse 3 strictly exits (> 1.0 V).
        area = 1e-3  # cm^2
        cap = 100.0  # uF/cm^2 -> C = 1e-7 F; 50 nC per pulse -> 0.5 V per pulse
        t_mono = drift_oracle.drift_time_s(
            current_uA=250.0,
            pulse_width_us=200.0,
            frequency_hz=10.0,
            area_cm2=area,
            capacitance_uF_cm2=cap,
            window_V=1.0,
        )
        t_partial = drift_oracle.partial_recovery_exit_time_s(
            current_uA=250.0,
            pulse_width_us=200.0,
            recovered_fraction=0.0,
            frequency_hz=10.0,
            area_cm2=area,
            capacitance_uF_cm2=cap,
            leading_window_V=1.0,
            opposite_window_V=1.0,
        )
        assert t_mono == pytest.approx(3.0 / 10.0)
        assert t_mono == pytest.approx(t_partial)


