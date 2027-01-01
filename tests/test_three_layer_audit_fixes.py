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
import warnings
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
from neurostim.materials import Material, MeasuredRange, WaterWindow, is_in_vivo_measured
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


class TestThreeLayerReviewHardening:
    """Adversarial review fixes for 3-layer audit edge cases and physical consistency."""

    def test_relative_to_rest_window_is_exact_at_large_resting_potential_and_over_recovery(
        self,
    ) -> None:
        """SS316LVM relative_to_rest avoids float cancellation at huge resting_potential_V."""
        elec = DiscElectrode(500.0, "SS316LVM")
        proto_huge = StimProtocol(1e6, 200.0, 50.0, 1.0)
        c0 = SafetyCalculator(elec, proto_huge, resting_potential_V=0.0)
        c_big = SafetyCalculator(elec, proto_huge, resting_potential_V=1e20)
        a0 = c0.assess()
        a_big = c_big.assess()
        assert not a_big.water_window.passes
        assert a_big.water_window.headroom_V == pytest.approx(
            a0.water_window.headroom_V, rel=1e-12
        )
        ww0 = next(c for c in a0.checks if c.name == "Water window")
        ww_big = next(c for c in a_big.checks if c.name == "Water window")
        assert ww_big.status.value == "FAIL"
        assert ww_big.ceiling_uA == pytest.approx(ww0.ceiling_uA, rel=1e-12)
        assert ww_big.ceiling_uA == pytest.approx(
            fail_ceiling_uA(c_big, names=frozenset({"Water window"})), rel=1e-9
        )

        # Over-recovery (r_a > 1) on relative_to_rest matches oracle for both polarities.
        for anodic in (False, True):
            p_over = StimProtocol(
                500.0,
                200.0,
                1.0,
                0.001,
                waveform="biphasic",
                anodic_first=anodic,
                charge_recovery_ratio=3.0,
            )
            calc_o = SafetyCalculator(elec, p_over, resting_potential_V=1e20)
            a_o = calc_o.assess()
            ww_o = next(c for c in a_o.checks if c.name == "Water window")
            assert not a_o.water_window.passes
            assert ww_o.status.value == "FAIL"
            assert ww_o.ceiling_uA == pytest.approx(
                fail_ceiling_uA(calc_o, names=frozenset({"Water window"})), rel=1e-9
            )
            # Passing case with return_peak_potential_V present
            p_safe = StimProtocol(
                50.0,
                200.0,
                1.0,
                0.001,
                waveform="biphasic",
                anodic_first=anodic,
                charge_recovery_ratio=1.5,
            )
            a_s = SafetyCalculator(elec, p_safe, resting_potential_V=1e20).assess()
            assert a_s.water_window.passes
            assert a_s.water_window.headroom_V > 0.0

        # WaterWindow.contains_at handles relative_to_rest without shifting bounds twice.
        ss = get_material("SS316LVM")
        assert ss.water_window is not None
        assert ss.water_window.contains_at(-1.4, -0.3)
        assert not ss.water_window.contains_at(-1.6, -0.3)

        # Custom relative_to_rest material ignores bias in effective_capacitance_uF_cm2.
        rel_mat = Material(
            key="RelCustom",
            name="Relative Custom",
            mechanism="capacitive",
            cic=MeasuredRange(
                0.02, 0.04, "mC/cm2", "user_measurement", verified=False, cathodic_bias_V=0.6
            ),
            water_window=WaterWindow(
                -1.2, 1.2, reference="riedy_walter1996", relative_to_rest=True
            ),
        )
        assert ww.effective_capacitance_uF_cm2(rel_mat, anodic_first=False) == pytest.approx(
            40.0 / 1.2, rel=1e-12
        )
        assert ww.effective_capacitance_uF_cm2(rel_mat, anodic_first=True) == pytest.approx(
            40.0 / 1.2, rel=1e-12
        )

    def test_sirof_anodic_capacitance_does_not_exceed_measured_cathodic_capacitance(
        self,
    ) -> None:
        """SIROF anodic C_eff matches its measured 1.2 V cathodic swing (4166.7 uF/cm^2)."""
        assert ww.effective_capacitance_uF_cm2("SIROF", anodic_first=True) == pytest.approx(
            5000.0 / 1.2, rel=1e-12
        )
        assert ww.max_charge_density_in_window_uC_cm2(
            "SIROF", anodic_first=True, resting_potential_V=0.0
        ) == pytest.approx(0.8 * 5000.0 / 1.2, rel=1e-12)
        # Symmetric case: unsplit anodically-biased material (anodic_bias_V < 0) caps cathodic C_eff.
        anod_biased = Material(
            key="AnodBiased",
            name="Anodic Biased",
            mechanism="faradaic",
            cic=MeasuredRange(
                1.0, 5.0, "mC/cm2", "user_measurement", verified=False, anodic_bias_V=-0.4
            ),
            water_window=WaterWindow(-0.6, 0.8, reference="cogan2008"),
        )
        assert ww.effective_capacitance_uF_cm2(anod_biased, anodic_first=True) == pytest.approx(
            5000.0 / 1.2, rel=1e-12
        )
        assert ww.effective_capacitance_uF_cm2(anod_biased, anodic_first=False) == pytest.approx(
            5000.0 / 1.2, rel=1e-12
        )

    def test_in_vivo_derating_provisional_propagates_to_water_window_and_compliance(
        self,
    ) -> None:
        """Extrapolated in-vivo derating (< 100 us) marks Water window & Compliance provisional."""
        elec = DiscElectrode(500.0, "Pt")
        proto_50 = StimProtocol(50.0, 50.0, 130.0, 1.0)
        calc = SafetyCalculator(
            elec,
            proto_50,
            medium="in_vivo",
            resting_potential_V=-0.5,
            measured_impedance_ohm=500.0,
            compliance_V=1.0,
        )
        a = calc.assess()
        ww_chk = next(c for c in a.checks if c.name == "Water window")
        comp_chk = next(c for c in a.checks if c.name == "Compliance voltage")
        assert a.water_window.derating_provisional
        assert a.compliance.derating_provisional
        assert ww_chk.provisional
        assert comp_chk.provisional
        assert a.limiting_mechanism == "Water window"
        assert a.limit_is_provisional

        # Explicit user capacitance removes active derating_provisional.
        a_meas = SafetyCalculator(
            elec,
            proto_50,
            medium="in_vivo",
            resting_potential_V=-0.5,
            measured_impedance_ohm=500.0,
            compliance_V=1.0,
            capacitance_uF_cm2=200.0,
        ).assess()
        assert not a_meas.water_window.derating_provisional
        assert not a_meas.compliance.derating_provisional
        assert not next(c for c in a_meas.checks if c.name == "Water window").provisional
        assert not next(c for c in a_meas.checks if c.name == "Compliance voltage").provisional

        # Counter Pt electrode at 50 us in vivo marks Compliance provisional.
        a_cnt = SafetyCalculator(
            DiscElectrode(500.0, "TiN"),
            proto_50,
            medium="in_vivo",
            counter_electrode=DiscElectrode(500.0, "Pt"),
            counter_separation_um=2000.0,
            compliance_V=5.0,
        ).assess()
        assert a_cnt.compliance.derating_provisional
        assert next(c for c in a_cnt.checks if c.name == "Compliance voltage").provisional

    def test_b3_phys_m4_counter_over_recovery_json_and_audit_roundtrip(self) -> None:
        """Combined B3 + phys-M4 + counter + r_a > 1 matches oracle and audit.reproduces."""
        m_iv = with_measured_cic(
            get_material("Pt"), 20.0, medium="in_vivo", pulse_width_us=200.0
        )
        e_act = DiscElectrode(500.0, cast(Any, m_iv))
        e_cnt = DiscElectrode(600.0, cast(Any, m_iv))
        p_over = StimProtocol(
            30.0, 200.0, 50.0, 1.0, waveform="biphasic", charge_recovery_ratio=1.2
        )
        calc = SafetyCalculator(
            e_act,
            p_over,
            medium="in_vivo",
            resting_potential_V=-0.3,
            counter_electrode=e_cnt,
            counter_separation_um=2000.0,
            compliance_V=10.0,
        )
        a = calc.assess()
        assert a.limiting_current_uA == pytest.approx(
            fail_ceiling_uA(calc, names=ORACLE_LIMIT_BEARING), rel=1e-9
        )
        payload = json.loads(report_to_json(calc))
        rebuilt = SafetyCalculator(
            electrode_from_dict(payload["electrode"]),
            p_over,
            medium="in_vivo",
            resting_potential_V=-0.3,
            counter_electrode=electrode_from_dict(payload["settings"]["counter_electrode"]),
            counter_separation_um=2000.0,
            compliance_V=10.0,
        )
        rec = audit.record(calc)
        ok, diffs = audit.reproduces(audit.load(rec.to_json()), rebuilt)
        assert ok and diffs == []

    def test_is_in_vivo_measured_and_regime_check_prose(self) -> None:
        """is_in_vivo_measured handles hyphens and saline notes; _regime_check matches disc area."""
        for text, expected in (
            ("in_vivo", True),
            ("in vivo", True),
            ("in-vivo", True),
            ("In-Vivo (cat cortex)", True),
            ("", False),
            ("saline (not in vivo)", False),
            ("saline; lower in vivo", False),
            ("in vitro PBS", False),
        ):
            mat = Material(
                key="Pt",
                name="Pt",
                mechanism="faradaic",
                cic=MeasuredRange(
                    0.05, 0.15, "mC/cm2", "user_measurement", verified=False, medium=text
                ),
            )
            assert is_in_vivo_measured(mat) is expected, text

        a199 = SafetyCalculator(
            DiscElectrode(199.0, "Pt"), StimProtocol(10.0, 200.0, 50.0, 1.0)
        ).assess()
        rc199 = next(c for c in a199.checks if c.name == "Microelectrode charge/phase")
        assert "0.000314 cm^2" in rc199.detail and "3e-04 cm^2" not in rc199.detail

        a250 = SafetyCalculator(
            DiscElectrode(250.0, "Pt"), StimProtocol(10.0, 200.0, 50.0, 1.0)
        ).assess()
        rc250 = next(c for c in a250.checks if c.name == "Microelectrode charge/phase")
        assert "0.000314 to 0.000707 cm^2" in rc250.detail

    def test_transient_noisy_zero_r_access_clamps_and_rejects_bool_arrays(self) -> None:
        """Noisy R_access=0 clamps small opposite-sign onset fluctuation; bool arrays refused."""
        t = np.arange(-20.0, 200.5, 0.5)
        rest = 0.2
        v = np.where(t <= 0.0, rest, rest + (-100e-6) * (t * 1e-6) / (40e-6 * 1e-3))
        v_noisy = v.copy()
        v_noisy[(t > 0.0) & (t <= 4.0)] += 0.01  # +4.4 mV mean opposite-sign (< 2 % of 0.5 V)
        res = transient.analyse(t, v_noisy, current_uA=-100.0, pulse_width_us=200.0, area_cm2=1e-3)
        assert res.access_voltage_V == 0.0
        assert res.max_polarisation_V == pytest.approx(0.5, rel=1e-3)

        with pytest.raises(TypeError, match="bool"):
            transient.analyse(
                np.array([False, True, True, True]),
                np.array([0.0, 0.1, 0.2, 0.3]),
                current_uA=100.0,
                pulse_width_us=200.0,
                area_cm2=1e-3,
            )

    def test_fem_partial_nan_interpolation_extra_columns_and_npz_bool_current(
        self, tmp_path: Path
    ) -> None:
        """FEMField interpolates valid rows; extra non-empty columns and bool .npz refused."""
        pts_bad_pos = np.array(
            [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0], [0.0, 0.0, 10.0], [np.nan, 0.0, 0.0]]
        )
        vals = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        out1 = FEMField(pts_bad_pos, vals).interpolate_V(np.array([[2.0, 2.0, 2.0]]))
        assert np.allclose(out1, [2.2])

        pts_bad_v = np.array(
            [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0], [0.0, 0.0, 10.0], [5.0, 5.0, 5.0]]
        )
        vals_bad_v = np.array([1.0, 2.0, 3.0, 4.0, np.nan])
        out2 = FEMField(pts_bad_v, vals_bad_v).interpolate_V(np.array([[2.0, 2.0, 2.0]]))
        assert np.allclose(out2, [2.2])

        extra_csv = tmp_path / "extra.csv"
        extra_csv.write_text(
            "x,y,z,V\n0,0,0,1.0,999\n10,0,0,2.0,999\n0,10,0,3.0,999\n0,0,10,4.0,999\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="extra non-empty"):
            load_field(extra_csv)

        extra_ws = tmp_path / "extra.txt"
        extra_ws.write_text(
            "% x y z V\n0 0 0 1.0 999\n10 0 0 2.0 999\n0 10 0 3.0 999\n0 0 10 4.0 999\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="extra value"):
            load_field(extra_ws)

        # Trailing empty comma loads with zero ParserWarning.
        trailing = tmp_path / "trailing_clean.csv"
        trailing.write_text(
            "x,y,z,V\n0,0,0,1.0,\n10,0,0,2.0,\n0,10,0,3.0,\n0,0,10,4.0,\n",
            encoding="utf-8",
        )
        with warnings.catch_warnings(record=True) as wrec:
            warnings.simplefilter("always")
            assert load_field(trailing).n_points == 4
            assert len(wrec) == 0

        bool_npz = tmp_path / "bool_cur.npz"
        np.savez(
            bool_npz,
            points_um=pts_bad_pos[:4],
            potential_V=vals[:4],
            current_uA=np.array([True]),
        )
        with pytest.raises(TypeError, match="bool"):
            load_field(bool_npz)

        batch_extra = tmp_path / "batch_extra.csv"
        batch_extra.write_text(
            "shape,diameter_um,material,current_uA,pulse_width_us,frequency_hz,train_duration_s\n"
            "disc,500,Pt,50,200,130,1,EXTRA\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="extra non-empty"):
            read_batch_csv(batch_extra)

    def test_material_from_dict_interval_sd_plots_and_script_edge_cases(self) -> None:
        """Hardened _material_from_dict, Interval.from_mean_sd, SD SVD, plots, and scripts."""
        with pytest.raises(ValueError, match="aliases"):
            electrode_from_dict(
                {
                    "shape": "disc",
                    "diameter_um": 500.0,
                    "material": {
                        "key": "Pt",
                        "name": "Pt",
                        "mechanism": "faradaic",
                        "cic": {
                            "low": 0.1,
                            "high": 0.2,
                            "units": "mC/cm2",
                            "reference": "user_measurement",
                        },
                        "aliases": None,
                    },
                }
            )
        with pytest.raises(ValueError, match="Missing required MeasuredRange"):
            electrode_from_dict(
                {
                    "shape": "disc",
                    "diameter_um": 500.0,
                    "material": {
                        "key": "Pt",
                        "name": "Pt",
                        "mechanism": "faradaic",
                        "cic": {},
                    },
                }
            )

        # Interval.from_mean_sd with infinite mean and large sd/k never produces NaN.
        assert Interval.from_mean_sd(math.inf, 1e308, 10.0) == Interval(math.inf, math.inf)
        assert Interval.from_mean_sd(-math.inf, 1e308, 10.0) == Interval(-math.inf, -math.inf)
        with pytest.raises(ValueError, match="NaN"):
            Interval.from_mean_sd(math.nan, 1.0, 1.0)

        # _unidentifiable_note handles both underflow (x < 1e-12) and huge x without NaN/warnings.
        with warnings.catch_warnings(record=True) as wrec:
            warnings.simplefilter("always")
            assert "far below" in sd._unidentifiable_note(
                np.array([1e-20, 2e-20, 4e-20]), 1.0, 1e308
            )
            assert "far above" in sd._unidentifiable_note(
                np.array([10.0, 20.0, 40.0]), 1.0, 1e-305
            )
            assert len(wrec) == 0

        # shannon_safe_operating_area refuses non-sequence charge_range_uC and bool k_values.
        before = set(plt.get_fignums())
        with pytest.raises(ValueError, match="charge_range_uC"):
            plots.shannon_safe_operating_area(charge_range_uC=cast(Any, 5))
        with pytest.raises(TypeError, match="bool"):
            plots.shannon_safe_operating_area(k_values=cast(Any, [True]))
        assert set(plt.get_fignums()) == before

        # verify_transcriptions blocks .37, padded whitespace, and empty candidate.
        vt = _load_script("verify_transcriptions")
        assert not vt.check(vt.Claim("37", "k", "x"), "value is .37 mV")
        assert not vt.check(vt.Claim(" 50 ", "k", "x"), "value is 150 Hz")
        assert not vt.check(vt.Claim("", "k", "x"), "anything")

        # ledger_check extracts hashes from annotated and semicolon-separated Commit cells.
        lc = _load_script("ledger_check")
        assert lc.commit_hashes("deadbee, pending") == ["deadbee"]
        assert lc.commit_hashes("deadbee (partial)") == ["deadbee"]
        assert lc.commit_hashes("deadbee; cafef00") == ["deadbee", "cafef00"]


class TestRound2PolishFixes:
    """Regression tests for Round-2 Claude Opus 5.5 re-audit minor polish findings."""

    def test_shannon_accepts_1d_ndarray_and_rejects_bad_dtypes(self) -> None:
        before = set(plt.get_fignums())
        ax = plots.shannon_safe_operating_area(
            charge_range_uC=cast(Any, np.array([1e-3, 10.0]))
        )
        plt.close(ax.figure)
        assert set(plt.get_fignums()) == before

        with pytest.raises(ValueError, match="2-tuple"):
            plots.shannon_safe_operating_area(
                charge_range_uC=cast(Any, np.array([[1e-3, 10.0]]))
            )
        with pytest.raises(TypeError, match="bool"):
            plots.shannon_safe_operating_area(
                charge_range_uC=cast(Any, np.array([True, False]))
            )
        for bad_arr in (
            np.array(["10", "20"]),
            np.array([1 + 5j, 2 + 0j]),
            np.array(["2020-01-01", "2020-01-02"], dtype="datetime64"),
        ):
            with pytest.raises(TypeError, match="real numbers"):
                plots.current_limit_sweep(
                    DiscElectrode(500.0, "Pt"),
                    StimProtocol(50.0, 200.0, 50.0, 1.0),
                    currents_uA=cast(Any, bad_arr),
                )
        with pytest.raises(TypeError, match="real numbers"):
            plots.current_limit_sweep(
                DiscElectrode(500.0, "Pt"),
                StimProtocol(50.0, 200.0, 50.0, 1.0),
                currents_uA=cast(Any, "10"),
            )
        assert set(plt.get_fignums()) == before

    def test_no_figure_leaks_on_validation_and_panel_failures(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before = set(plt.get_fignums())
        e = DiscElectrode(500.0, "Pt")
        p = StimProtocol(50.0, 200.0, 50.0, 1.0)
        calc = SafetyCalculator(e, p)

        with pytest.raises(ValueError, match="medium"):
            plots.material_comparison(e, p, medium="bogus")
        with pytest.raises(ValueError, match="policy"):
            plots.material_comparison(e, p, policy="bogus")
        assert set(plt.get_fignums()) == before

        with pytest.raises(ValueError, match="width_mm"):
            plots.safety_summary(calc, width_mm=0.0)
        with pytest.raises(ValueError):
            plots.safety_summary(calc, compliance_V=-1.0)
        assert set(plt.get_fignums()) == before

        fig, _ = plt.subplots()
        with pytest.raises(ValueError, match="dpi"):
            style.save_publication(fig, tmp_path / "x", dpi=0, close=True)
        assert set(plt.get_fignums()) == before

        fig2, _ = plt.subplots()
        with pytest.raises(TypeError, match="formats"):
            style.save_publication(
                fig2, tmp_path / "x", formats=cast(Any, "svg"), close=True
            )
        assert set(plt.get_fignums()) == before

        fig3, _ = plt.subplots()
        with pytest.raises(ValueError, match="empty"):
            style.save_publication(fig3, tmp_path / "x", formats=(), close=True)
        assert set(plt.get_fignums()) == before

        fig4, _ = plt.subplots()
        with pytest.raises(TypeError, match="str"):
            style.save_publication(
                fig4, tmp_path / "x", formats=cast(Any, (123,)), close=True
            )
        assert set(plt.get_fignums()) == before

        fig5, _ = plt.subplots()
        with pytest.raises(ValueError, match="non-empty"):
            style.save_publication(fig5, tmp_path / "x", formats=("  ",), close=True)
        assert set(plt.get_fignums()) == before

        fig6, _ = plt.subplots()
        with pytest.raises(ValueError, match="dpi"):
            style.save_publication(
                fig6, tmp_path / "tiny", formats=("tiff",), dpi=1e-9, close=True
            )
        assert set(plt.get_fignums()) == before

        # Even if safety_summary fails partway through a mocked panel, no figure leaks.
        def _boom(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("panel boom")

        monkeypatch.setattr(plots, "radial_field_profile", _boom)
        with pytest.raises(RuntimeError, match="panel boom"):
            plots.safety_summary(calc)
        assert set(plt.get_fignums()) == before

    def test_fem_regex_sep_large_cell_and_array_dtypes(self, tmp_path: Path) -> None:
        re_file = tmp_path / "re.txt"
        re_file.write_text(
            "x;y;z;V\n0;0;0;1\n1;0;0;2\n0;1;0;3\n0;0;1;4\n7;7;7;7;999\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="extra non-empty"):
            load_field(re_file, sep=r"\s*;\s*")

        re_ok = tmp_path / "re_ok.txt"
        re_ok.write_text(
            "x;y;z;V\n0;0;0;1;\n1;0;0;2;\n0;1;0;3;\n0;0;1;4;\n",
            encoding="utf-8",
        )
        field_ok = load_field(re_ok, sep=r"\s*;\s*")
        assert len(field_ok.potential_V) == 4

        big_fem = tmp_path / "big_fem.csv"
        big_tag = "x" * 140_000
        big_fem.write_text(
            f"x,y,z,V,tag\n0,0,0,1,{big_tag}\n1,0,0,2,a\n0,1,0,3,b\n0,0,1,4,c\n",
            encoding="utf-8",
        )
        assert len(load_field(big_fem).potential_V) == 4

        pts = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
        for bad_v in (
            np.array([True, False, True, False]),
            np.array([1 + 2j, 2.0, 3.0, 4.0]),
            np.array(["1", "2", "3", "4"]),
            np.array(["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-04"], dtype="datetime64"),
            [True, 2.0, 3.0, 4.0],
            "1234",
        ):
            with pytest.raises(TypeError, match="real numbers"):
                FEMField(pts, cast(Any, bad_v))

    def test_batch_csv_large_cell_header_trailing_comma_and_blank_rows(
        self, tmp_path: Path
    ) -> None:
        big_csv = tmp_path / "big.csv"
        big_lbl = "a" * 140_000
        big_csv.write_text(
            "label,shape,diameter_um,material,current_uA,pulse_width_us,frequency_hz,train_duration_s\n"
            f"{big_lbl},disc,500,Pt,50,200,50,1\n",
            encoding="utf-8",
        )
        df_big = read_batch_csv(big_csv)
        assert len(df_big) == 1
        assert df_big.iloc[0]["status"] in ("PASS", "CAUTION", "FAIL")

        trailing_csv = tmp_path / "trailing.csv"
        trailing_csv.write_text(
            "label,shape,diameter_um,material,current_uA,pulse_width_us,frequency_hz,train_duration_s,\n"
            "r1,disc,500,Pt,50,200,50,1,\n"
            ",,,,,,,,\n",
            encoding="utf-8",
        )
        with warnings.catch_warnings(record=True) as ws:
            warnings.simplefilter("always")
            df_tr = read_batch_csv(trailing_csv)
        assert len(df_tr) == 1
        assert df_tr.iloc[0]["status"] in ("PASS", "CAUTION", "FAIL")
        assert not [w for w in ws if "failed to build" in str(w.message)]

    def test_material_strict_bool_and_str_validation(self) -> None:
        from neurostim.materials import ChronicThreshold

        c = SafetyCalculator(
            DiscElectrode(200.0, cast(Any, with_measured_cic(get_material("Pt"), 100.0))),
            StimProtocol(50.0, 200.0, 130.0, 1.0),
        )
        base_dict = json.loads(report_to_json(c))["electrode"]

        d_bool = json.loads(json.dumps(base_dict))
        d_bool["material"]["cic"]["verified"] = "false"
        with pytest.raises(TypeError, match="verified must be a bool"):
            electrode_from_dict(d_bool)

        d_med = json.loads(json.dumps(base_dict))
        d_med["material"]["cic"]["medium"] = 5
        with pytest.raises(TypeError, match="medium must be str"):
            electrode_from_dict(d_med)

        with pytest.raises(TypeError, match="verified must be a bool"):
            WaterWindow(-0.6, 0.8, reference="cogan2008", verified=cast(Any, "false"))
        with pytest.raises(TypeError, match="verified must be a bool"):
            ChronicThreshold(
                50.0, 50.0, "dissolution", "cogan2008", verified=cast(Any, "false")
            )
        with pytest.raises(ValueError, match="mechanism"):
            Material(
                key="X",
                name="Custom",
                mechanism=cast(Any, "bogus"),
                cic=get_material("Pt").cic,
            )
        with pytest.raises(TypeError, match="key must be str"):
            Material(
                key=cast(Any, 5),
                name="Custom",
                mechanism="capacitive",
                cic=get_material("Pt").cic,
            )
        with pytest.raises(ValueError, match="units"):
            MeasuredRange(0.1, 0.2, units="C/cm2", reference="cogan2008")
        with pytest.raises(ValueError, match="area_basis"):
            MeasuredRange(
                0.1, 0.2, units="mC/cm2", reference="cogan2008", area_basis=cast(Any, "other")
            )
        with pytest.raises(ValueError, match="recommended_policy"):
            MeasuredRange(
                0.1,
                0.2,
                units="mC/cm2",
                reference="cogan2008",
                recommended_policy=cast(Any, "bogus"),
            )
        with pytest.raises(TypeError, match="scale must be str"):
            WaterWindow(-0.6, 0.8, reference="cogan2008", scale=cast(Any, 123))
        with pytest.raises(TypeError, match="mechanism must be str"):
            ChronicThreshold(50.0, 50.0, cast(Any, 123), "cogan2008")
        with pytest.raises(ValueError, match="mechanism must be a non-empty"):
            ChronicThreshold(50.0, 50.0, "   ", "cogan2008")
        with pytest.raises(ValueError, match="key must be a non-empty"):
            Material(
                key="  ",
                name="Custom",
                mechanism="capacitive",
                cic=get_material("Pt").cic,
            )
        with pytest.raises(TypeError, match="mechanism must be str"):
            Material(
                key="X",
                name="Custom",
                mechanism=cast(Any, 1),
                cic=get_material("Pt").cic,
            )
        with pytest.raises(TypeError, match="cic must be MeasuredRange"):
            Material(key="X", name="Custom", mechanism="capacitive", cic=cast(Any, {}))
        with pytest.raises(TypeError, match="water_window must be WaterWindow"):
            Material(
                key="X",
                name="Custom",
                mechanism="capacitive",
                cic=get_material("Pt").cic,
                water_window=cast(Any, (-0.6, 0.8)),
            )
        with pytest.raises(TypeError, match="chronic_threshold must be ChronicThreshold"):
            Material(
                key="X",
                name="Custom",
                mechanism="capacitive",
                cic=get_material("Pt").cic,
                chronic_threshold=cast(Any, (50.0, 50.0)),
            )
        with pytest.raises(TypeError, match="note must be str"):
            Material(
                key="X",
                name="Custom",
                mechanism="capacitive",
                cic=get_material("Pt").cic,
                note=cast(Any, 123),
            )
        with pytest.raises(TypeError, match="aliases must be a tuple of str"):
            Material(
                key="X",
                name="Custom",
                mechanism="capacitive",
                cic=get_material("Pt").cic,
                aliases=cast(Any, (123,)),
            )

    def test_pdf_report_relative_to_rest_prints_signed_excursion(
        self, tmp_path: Path
    ) -> None:
        import shutil

        pdftotext = shutil.which("pdftotext")
        if pdftotext is None:
            pytest.skip("pdftotext not available")

        from neurostim.io.report import build_report

        c_ss = SafetyCalculator(
            DiscElectrode(500.0, "SS316LVM"),
            StimProtocol(50.0, 200.0, 50.0, 1.0),
            resting_potential_V=0.3,
        )
        pdf_path = tmp_path / "ss_rel.pdf"
        build_report(c_ss, pdf_path)
        text = " ".join(
            subprocess.check_output([pdftotext, str(pdf_path), "-"], text=True).split()
        )
        assert "-0.153 V of polarisation from rest" in text
        assert "absolute peak +0.147 V from +0.300 V rest" in text

        # Over-recovery return excursion also renders cleanly when relative_to_rest=True.
        c_over = SafetyCalculator(
            DiscElectrode(500.0, "SS316LVM"),
            StimProtocol(50.0, 200.0, 1.0, 0.001, charge_recovery_ratio=2.0),
            resting_potential_V=0.3,
        )
        pdf_over = tmp_path / "ss_over.pdf"
        build_report(c_over, pdf_over)
        text_over = " ".join(
            subprocess.check_output([pdftotext, str(pdf_over), "-"], text=True).split()
        )
        assert "return excursion +0.153 V" in text_over

        # Extreme resting_potential_V does not cancel signed excursion to +0.000 V.
        c_big = SafetyCalculator(
            DiscElectrode(500.0, "SS316LVM"),
            StimProtocol(50.0, 200.0, 1.0, 0.001, charge_recovery_ratio=2.0),
            resting_potential_V=1e20,
        )
        pdf_big = tmp_path / "ss_big.pdf"
        build_report(c_big, pdf_big)
        text_big = " ".join(
            subprocess.check_output([pdftotext, str(pdf_big), "-"], text=True).split()
        )
        assert "-0.153 V of polarisation from rest" in text_big
        assert "return excursion +0.153 V" in text_big


class TestFinalDebateFixes:
    """Regression tests for final 5-agent debate findings C1-C7 (ledger 235)."""

    def test_c1_whitespace_duplicate_columns_rejected(self, tmp_path: Path) -> None:
        """C1: Stripped-key collisions in CSV headers and assess_batch mappings raise/ERROR."""
        dup_csv = tmp_path / "dup_ws.csv"
        dup_csv.write_text(
            "shape,diameter_um,material,current_uA, current_uA ,pulse_width_us,"
            "frequency_hz,train_duration_s\n"
            "disc,500,Pt,5000,50,200,130,1\n"
        )
        with pytest.raises(ValueError, match="duplicate column"):
            read_batch_csv(dup_csv)

        blank_hdr = tmp_path / "blank_hdr.csv"
        blank_hdr.write_text(
            "shape,,diameter_um,material,current_uA,pulse_width_us,frequency_hz,train_duration_s\n"
            "disc,,500,Pt,80,200,130,1\n"
        )
        with pytest.raises(ValueError, match="blank column name"):
            read_batch_csv(blank_hdr)

        base_row = {
            "shape": "disc",
            "diameter_um": 500,
            "material": "Pt",
            "current_uA": 5000,
            " current_uA ": 50,
            "pulse_width_us": 200,
            "frequency_hz": 130,
            "train_duration_s": 1,
        }
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            frame = assess_batch([base_row])
        assert frame.iloc[0]["status"] == "ERROR"
        assert "duplicate column" in str(frame.iloc[0]["error"])
        assert caught

        with pytest.raises(ValueError, match="duplicate column"):
            assess_batch([base_row], stop_on_error=True)

        # Colliding label keys fall back to numeric index and still ERROR.
        lbl_row = {**base_row, "label": "a", " label ": "b"}
        lbl_row.pop(" current_uA ")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            frame_lbl = assess_batch([lbl_row])
        assert frame_lbl.iloc[0]["status"] == "ERROR"
        assert frame_lbl.iloc[0]["label"] == 0

        # Blank-value empty key is ignored; non-blank empty key fails as unrecognised.
        ok_trailing = {
            "shape": "disc",
            "diameter_um": 500,
            "material": "Pt",
            "current_uA": 80,
            "pulse_width_us": 200,
            "frequency_hz": 130,
            "train_duration_s": 1,
            "   ": "",
        }
        assert assess_batch([ok_trailing], stop_on_error=True).iloc[0]["status"] != "ERROR"
        bad_empty = {**ok_trailing, "   ": "stray"}
        with pytest.raises(ValueError, match="unrecognised column"):
            assess_batch([bad_empty], stop_on_error=True)

    def test_c2_and_c4_pdf_return_binding_compliance_and_phase_charge_density(self) -> None:
        """C2: Return-binding compliance row adds up. C4: PDF charge density names phase."""
        import re

        from neurostim.electrodes import electrode as get_electrode
        from neurostim.io.report import _computed_rows, _required_compliance_text

        # Monopolar return-binding case: r = 0.2 -> 5x ohmic on return phase.
        calc_ret = SafetyCalculator(
            get_electrode("dbs_3389"),
            StimProtocol(1000.0, 90.0, 130.0, 1.0, return_phase_ratio=0.2),
            compliance_V=10.0,
        )
        res_ret = calc_ret.assess().compliance
        txt_ret = _required_compliance_text(calc_ret, res_ret)
        assert "on return phase" in txt_ret
        m = re.match(
            r"([\d.]+) V on return phase \(([\d.]+) V ohmic \+ ([\d.]+) V overshoot polarisation",
            txt_ret,
        )
        assert m is not None, txt_ret
        total_v, ohmic_v, pol_v = (float(m.group(i)) for i in (1, 2, 3))
        assert total_v == pytest.approx(res_ret.required_V, abs=0.0015)
        assert ohmic_v + pol_v == pytest.approx(total_v, abs=0.002)

        # Counter-modelled return-binding with zero overshoot.
        calc_ret_ctr = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(200.0, 200.0, 130.0, 1.0, return_phase_ratio=0.2),
            compliance_V=10.0,
            counter_electrode=DiscElectrode(600.0, "Pt"),
            counter_separation_um=2000.0,
        )
        res_ret_ctr = calc_ret_ctr.assess().compliance
        txt_ret_ctr = _required_compliance_text(calc_ret_ctr, res_ret_ctr)
        assert "on return phase" in txt_ret_ctr
        assert "0.000 V counter overshoot polarisation" in txt_ret_ctr

        # Counter-modelled return-binding with overshoot AND return train DC offset.
        calc_over_ctr = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(
                200.0,
                200.0,
                100.0,
                0.05,
                charge_recovery_ratio=2.0,
                return_phase_ratio=0.5,
            ),
            compliance_V=10.0,
            counter_electrode=DiscElectrode(600.0, "Pt"),
            counter_separation_um=2000.0,
        )
        res_over_ctr = calc_over_ctr.assess().compliance
        txt_over_ctr = _required_compliance_text(calc_over_ctr, res_over_ctr)
        assert "on return phase" in txt_over_ctr
        assert "counter overshoot polarisation" in txt_over_ctr
        assert "train DC offset" in txt_over_ctr
        assert "on the return phase" in txt_over_ctr
        nums = [float(x) for x in re.findall(r"(\d+\.\d{3}) V", txt_over_ctr)]
        # nums: [required_V, ret_ohmic, ret_pol, ret_counter_pol, offset_V, counter_offset_V]
        assert len(nums) == 6, (nums, txt_over_ctr)
        assert sum(nums[1:]) == pytest.approx(nums[0], abs=0.003)

        # C4: Charge density row distinguishes balanced, 0% recovery, return-binding, leading.
        c_bal = SafetyCalculator(
            DiscElectrode(500.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 1.0)
        )
        assert "per phase" in dict(_computed_rows(c_bal, c_bal.assess()))["Charge density"]

        c_zero = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0, charge_recovery_ratio=0.0),
        )
        assert "0% charge recovery" in dict(_computed_rows(c_zero, c_zero.assess()))[
            "Charge density"
        ]

        # Cathodic-first Pt with r_a = 3.0 -> return anodic phase (50 uC/cm^2) binds.
        c_ret_cic = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0, charge_recovery_ratio=3.0),
        )
        row_ret = dict(_computed_rows(c_ret_cic, c_ret_cic.assess()))["Charge density"]
        assert "on binding return phase" in row_ret
        assert "leading phase" in row_ret

        # Under-recovery (r_a = 0.5) -> leading phase binds.
        c_under = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0, charge_recovery_ratio=0.5),
        )
        row_under = dict(_computed_rows(c_under, c_under.assess()))["Charge density"]
        assert "on leading phase" in row_under
        assert "return phase" in row_under

    def test_c3_material_comparison_zero_recovery_and_over_recovery(self) -> None:
        """C3: Zero-recovery renders NOT_EVALUATED grey; over-recovery never inflates CIC."""
        elec = DiscElectrode(500.0, "Pt")
        expected_grey = plt.matplotlib.colors.to_rgb(style.STATUS_COLOURS["NOT_EVALUATED"])

        for proto in (
            StimProtocol(80.0, 200.0, 130.0, 1.0, waveform="monophasic"),
            StimProtocol(80.0, 200.0, 130.0, 1.0, charge_recovery_ratio=0.0),
        ):
            ax = plots.material_comparison(elec, proto)
            assert "not evaluated" in ax.get_title().lower()
            for bar in ax.patches:
                assert bar.get_facecolor()[:3] == pytest.approx(expected_grey)
                assert bar.get_hatch() == ".."
            plt.close("all")

        # Anodic-first Pt with r_a = 1.5: anodic CIC is 50 uC/cm^2 (must NOT inflate to 75).
        proto_lead_bind = StimProtocol(
            50.0, 200.0, 130.0, 1.0, anodic_first=True, charge_recovery_ratio=1.5
        )
        ax_over = plots.material_comparison(
            elec, proto_lead_bind, materials=[get_material("Pt")]
        )
        assert ax_over.patches[0].get_width() == pytest.approx(50.0)
        assert "Effective leading-phase CIC limit" in ax_over.get_xlabel()
        plt.close("all")

        # Cathodic-first Pt with r_a = 3.0: return anodic (50) binds -> effective 50/3 uC/cm^2.
        proto_ret_bind = StimProtocol(
            50.0, 200.0, 130.0, 1.0, anodic_first=False, charge_recovery_ratio=3.0
        )
        ax_ret = plots.material_comparison(
            elec, proto_ret_bind, materials=[get_material("Pt")]
        )
        assert ax_ret.patches[0].get_width() == pytest.approx(50.0 / 3.0)
        plt.close("all")

    def test_c5_fem_precast_dtypes_and_nonfinite_distance_scale_band(
        self, tmp_path: Path
    ) -> None:
        """C5: Pre-cast bool/complex guards in FEM I/O + finite distance band in compare."""
        from neurostim.io.fem import compare_with_point_source
        from neurostim.models.field import potential_V

        # .npz bool points_um rejected before float multiplication.
        npz_bool = tmp_path / "bool_pts.npz"
        np.savez(
            npz_bool,
            points_um=np.array(
                [[True, False, False], [False, True, False], [False, False, True], [True, True, True]],
                dtype=bool,
            ),
            potential_V=np.array([1.0, 0.5, 0.5, 0.25]),
        )
        with pytest.raises(TypeError, match="bool"):
            load_field(npz_bool)

        # .npz x,y,z,v with bool x alongside float y,z,v rejected before column_stack.
        npz_xyz_bool = tmp_path / "xyz_bool.npz"
        np.savez(
            npz_xyz_bool,
            x=np.array([True, False, False, True], dtype=bool),
            y=np.array([0.0, 10.0, 0.0, 10.0]),
            z=np.array([0.0, 0.0, 10.0, 10.0]),
            v=np.array([1.0, 0.5, 0.5, 0.25]),
        )
        with pytest.raises(TypeError, match="bool"):
            load_field(npz_xyz_bool)

        # Delimited CSV with boolean column rejected.
        csv_bool = tmp_path / "bool_v.csv"
        csv_bool.write_text(
            "x,y,z,V\n"
            "0,0,0,True\n"
            "10,0,0,False\n"
            "0,10,0,True\n"
            "0,0,10,False\n"
        )
        with pytest.raises(TypeError, match="bool"):
            load_field(csv_bool)

        # Valid 3-D tetrahedron for interpolate_V / gradient_magnitude_V_per_m guards.
        valid_field = FEMField(
            points_um=np.array(
                [[0.0, 0.0, 0.0], [100.0, 0.0, 0.0], [0.0, 100.0, 0.0], [0.0, 0.0, 100.0]]
            ),
            potential_V=np.array([1.0, 0.5, 0.5, 0.5]),
        )
        with pytest.raises(TypeError, match="bool"):
            valid_field.interpolate_V(np.array([[True, False, False]], dtype=bool))
        with pytest.raises(TypeError, match="real numbers"):
            valid_field.gradient_magnitude_V_per_m(np.array([[1.0 + 2.0j, 0.0, 0.0]]))

        with pytest.raises(TypeError, match="check_scale"):
            compare_with_point_source(valid_field, 100.0, check_scale=cast(Any, "yes"))
        with pytest.raises(TypeError, match="bool"):
            compare_with_point_source(valid_field, cast(Any, True))
        with pytest.raises(ValueError, match="current_uA"):
            compare_with_point_source(valid_field, 0.0)
        with pytest.raises(ValueError, match="sigma_S_per_m"):
            compare_with_point_source(valid_field, 100.0, sigma_S_per_m=0.0)
        with pytest.raises(ValueError, match="min_distance_um"):
            compare_with_point_source(valid_field, 100.0, min_distance_um=-1.0)

        # 20 near-field points (ratio=1), 10 mid-field points (1000x error),
        # 5 outer points (ratio=1), PLUS one [inf, 0, 0] row must still catch 1000x error!
        near_r = np.linspace(2.0, 20.0, 20)
        mid_r = np.linspace(100.0, 450.0, 10)
        far_r = np.linspace(1000.0, 1500.0, 5)
        all_r = np.concatenate([near_r, mid_r, far_r])
        pts = np.column_stack([all_r, np.zeros_like(all_r), np.zeros_like(all_r)])
        pts[1, 1] = 1.0
        pts[2, 2] = 1.0
        r_true = np.linalg.norm(pts, axis=1)
        v_true = np.asarray(potential_V(100.0, r_true, 0.35), dtype=float)
        v_true[20:30] *= 1000.0
        pts_with_inf = np.vstack([pts, np.array([[math.inf, 0.0, 0.0]])])
        v_with_inf = np.concatenate([v_true, np.array([0.0])])
        field_inf = FEMField(points_um=pts_with_inf, potential_V=v_with_inf, current_uA=100.0)
        with pytest.raises(ValueError, match="far-field FEM/point-source ratio"):
            compare_with_point_source(field_inf, 100.0, 0.35)

        # When every point above min_distance_um is non-finite, check_scale still fails cleanly.
        with pytest.raises(ValueError, match="far-field FEM/point-source ratio"):
            compare_with_point_source(field_inf, 100.0, 0.35, min_distance_um=2000.0)

    def test_c6_worked_example_and_c7_asymmetric_return_derating_provisional(self) -> None:
        """C6: no_safe_amplitude_note used consistently. C7: <100 us return derating provisional."""
        from neurostim.io.report import _computed_rows, _provenance_rows

        root = Path(__file__).resolve().parents[1]
        worked_src = (root / "examples" / "worked_example.py").read_text()
        sens_src = (root / "neurostim" / "sensitivity.py").read_text()
        assert "unsafe_at_any_amplitude_note" not in worked_src
        assert "unsafe_at_any_amplitude_note" not in sens_src
        assert "no_safe_amplitude_note" in worked_src

        mono = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0, waveform="monophasic"),
        ).assess()
        assert mono.limiting_current_uA is None
        assert "no amplitude is safe" in mono.no_safe_amplitude_note()

        # Asymmetric over-recovery: leading 120 us (>=100), return 48 us (<100) in vivo.
        # Anodic-first Pt at r_a = 1.5 has leading phase bind (50 < 100/1.5) while return
        # phase is < 100 us -> all three checks must carry derating_provisional = True.
        calc_asym = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(
                50.0,
                120.0,
                130.0,
                1.0,
                anodic_first=True,
                charge_recovery_ratio=1.5,
                return_phase_ratio=0.4,
            ),
            medium="in_vivo",
            compliance_V=10.0,
        )
        ass_asym = calc_asym.assess()
        assert ass_asym.charge.derating_provisional is True
        assert ass_asym.water_window.derating_provisional is True
        assert ass_asym.compliance.derating_provisional is True
        assert "PROVISIONAL" in ass_asym.water_window.describe()
        assert "PROVISIONAL" in ass_asym.compliance.describe()

        comp_rows = dict(_computed_rows(calc_asym, ass_asym))
        assert "PROVISIONAL" in comp_rows["Peak electrode potential"]
        assert "PROVISIONAL" in comp_rows["Required compliance"]
        prov_rows = dict(_provenance_rows(calc_asym, ass_asym))
        assert "PROVISIONAL" in prov_rows["Water window"]

        # Both capacitance_provisional and derating_provisional together in Compliance.describe().
        unver_pt = with_measured_cic(get_material("Pt"), 100.0)
        calc_both = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(50.0, 50.0, 130.0, 1.0),
            material=unver_pt,
            medium="in_vivo",
            compliance_V=10.0,
        )
        comp_both = calc_both.assess().compliance
        assert comp_both.capacitance_provisional and comp_both.derating_provisional
        assert "unverified CIC; in-vivo derating extrapolated below 100 us" in comp_both.describe()





