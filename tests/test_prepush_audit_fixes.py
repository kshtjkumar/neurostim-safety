"""Regression tests for all 19 BLOCKER_BUG and 8 MINOR_POLISH items from the
0.16.1 pre-push audit (D1-D27).
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import matplotlib.pyplot as plt
import numpy as np
import pytest
from oracles.fail_ceiling import LIMIT_BEARING as ORACLE_LIMIT_BEARING
from oracles.fail_ceiling import fail_ceiling_uA

from neurostim import (
    DiscElectrode,
    HemisphericalElectrode,
    Interval,
    RingElectrode,
    SafetyCalculator,
    Status,
    StimProtocol,
    _repro,
    audit,
    get_material,
    transient,
    with_measured_cic,
)
from neurostim.data import butterwick2007
from neurostim.geometry import arrays as arrays_mod
from neurostim.geometry.base import _coerce_float
from neurostim.io import (
    FEMField,
    assess_batch,
    build_report,
    current_sweep,
    electrode_from_dict,
    load_field,
    protocol_from_dict,
    read_batch_csv,
    report_to_json,
)
from neurostim.materials import ChronicThreshold, MeasuredRange, WaterWindow
from neurostim.models import field as field_mod
from neurostim.models import strength_duration as sd_mod
from neurostim.models import thermal as thermal_mod
from neurostim.models import vta as vta_mod
from neurostim.safety import compliance as compliance_mod
from neurostim.safety import shannon as shannon_mod
from neurostim.safety import water_window as ww_mod
from neurostim.viz import plots, style


class TestD1SinglePulseOverRecoveryWaterWindow:
    """D1: Single-pulse over-recovery (r_a > 1) must catch Pulse-1 return-phase breach."""

    def test_single_pulse_over_recovery_fails_water_window_and_matches_oracle(self) -> None:
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(1227.18, 200.0, 1.0, 0.001, charge_recovery_ratio=5.0),
        )
        assessment = calc.assess()
        ww_check = next(c for c in assessment.checks if c.name == "Water window")
        assert ww_check.status is Status.FAIL
        assert assessment.water_window is not None
        assert not assessment.water_window.passes
        assert assessment.water_window.return_peak_potential_V is not None
        assert assessment.water_window.return_peak_potential_V > 0.8

        # Analytic check: Pt cathodic-first rest 0.0 V, anodic limit +0.8 V,
        # anodic C_eff = optimistic_anodic_CIC / 0.8 = 100 / 0.8 = 125 uF/cm^2,
        # net return overshoot = (5 - 1) = 4x Q/A, so
        # Q_max = 0.8 * 125 * area / 4 => I_max = Q_max / 200e-6 ~ 245.437 uA.
        area_cm2 = DiscElectrode(500.0, "Pt").area_cm2
        expected_uA = (100.0 * area_cm2 / 4.0) / 200e-6
        assert ww_check.ceiling_uA == pytest.approx(expected_uA, rel=1e-9)
        oracle_uA = fail_ceiling_uA(calc, names=frozenset({"Water window"}))
        assert ww_check.ceiling_uA == pytest.approx(oracle_uA, rel=1e-9)

    def test_anodic_first_single_pulse_over_recovery_catches_cathodic_return_breach(self) -> None:
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(
                600.0, 200.0, 1.0, 0.001, anodic_first=True, charge_recovery_ratio=5.0
            ),
        )
        assessment = calc.assess()
        ww_check = next(c for c in assessment.checks if c.name == "Water window")
        assert ww_check.status is Status.FAIL
        oracle_uA = fail_ceiling_uA(calc, names=frozenset({"Water window"}))
        assert ww_check.ceiling_uA == pytest.approx(oracle_uA, rel=1e-9)

    def test_multi_pulse_r_a_le_1_behavior_preserved(self) -> None:
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0, charge_recovery_ratio=0.9),
        )
        assessment = calc.assess()
        assert assessment.water_window is not None
        assert assessment.water_window.return_excursion_V == 0.0
        assert assessment.water_window.return_peak_potential_V is None


class TestD2AndD3ComplianceBoundaryAndFormatting:
    """D2: Compliance ceiling settles near offset_cap_V without crashing or lying.
    D3: Passing compliance text never prints available < required from 3-sig-fig flooring.
    """

    def test_near_offset_cap_settles_without_crash_and_matches_oracle(self) -> None:
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(100.0, 200.0, 130.0, 1e8, charge_recovery_ratio=0.5),
            compliance_V=0.6 + 1e-8,
        )
        assessment = calc.assess()
        comp_check = next(c for c in assessment.checks if c.name == "Compliance voltage")
        assert comp_check.ceiling_uA > 0.0
        oracle_uA = fail_ceiling_uA(calc, names=frozenset({"Compliance voltage"}))
        assert comp_check.ceiling_uA == pytest.approx(oracle_uA, rel=1e-9)

    def test_at_exact_offset_cap_continuous_fails_with_zero_ceiling(self) -> None:
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(1e-15, 200.0, 130.0, math.inf, charge_recovery_ratio=0.5),
            compliance_V=0.6,
        )
        assessment = calc.assess()
        assert assessment.compliance is not None
        assert not assessment.compliance.passes
        assert assessment.compliance.max_current_uA == 0.0
        comp_check = next(c for c in assessment.checks if c.name == "Compliance voltage")
        assert comp_check.status is Status.FAIL
        assert comp_check.ceiling_uA == 0.0

    def test_d3_passing_compliance_never_prints_available_below_required(self) -> None:
        # Build a real passing compliance evaluation where 3-sig-fig / 3-place floor of
        # available_V would otherwise drop strictly below required_V.
        elec = DiscElectrode(500.0, "Pt")
        proto = StimProtocol(500.0, 200.0, 130.0, 1.0)
        base = SafetyCalculator(elec, proto, compliance_V=10.0).assess().compliance
        assert base is not None
        req = base.required_V
        # Pick available_V slightly above req whose 3-decimal floor is below req
        # (e.g. req = 1.1965, avail = 1.1968 -> 3-place floor is 1.196 < 1.1965).
        avail = req + 1e-4
        calc = SafetyCalculator(elec, proto, compliance_V=avail)
        assessment = calc.assess()
        assert assessment.compliance is not None and assessment.compliance.passes

        # Check ComplianceResult.describe() does not print available < required.
        desc = assessment.compliance.describe()
        avail_line = next(line for line in desc.splitlines() if "available" in line)
        assert float(avail_line.split("available")[1].split("V")[0].strip()) >= req

        # Check SafetyCalculator._compliance_check summary does not print available < required.
        check = next(c for c in assessment.checks if c.name == "Compliance voltage")
        assert check.status in (Status.PASS, Status.CAUTION)
        parts = check.summary.split(" V of ")
        assert len(parts) == 2
        req_str = parts[0].strip()
        avail_str = parts[1].split(" V")[0].strip()
        assert float(avail_str) >= float(req_str)


class TestD4AndD5OverRecoveryActiveAndCounterChecks:
    """D4/D5: Over-recovery (r_a > 1) evaluates larger return-phase charge across active
    and counter checks, including return polarity and width, and matches the oracle.
    """

    @pytest.mark.parametrize("anodic_first", [False, True])
    @pytest.mark.parametrize("material", ["Pt", "AIROF", "SIROF"])
    @pytest.mark.parametrize("r_a", [1.5, 3.0])
    def test_active_and_counter_over_recovery_match_oracle_and_monotone(
        self, anodic_first: bool, material: str, r_a: float
    ) -> None:
        elec = DiscElectrode(1000.0, material)
        counter = DiscElectrode(300.0, material)
        bal = SafetyCalculator(
            elec,
            StimProtocol(100.0, 200.0, 50.0, 1.0, anodic_first=anodic_first),
            counter_electrode=counter,
            counter_separation_um=2000.0,
        )
        over = SafetyCalculator(
            elec,
            StimProtocol(
                100.0,
                200.0,
                50.0,
                1.0,
                anodic_first=anodic_first,
                charge_recovery_ratio=r_a,
                return_phase_ratio=2.0,
            ),
            counter_electrode=counter,
            counter_separation_um=2000.0,
        )
        bal_a = bal.assess()
        over_a = over.assess()

        # Monotone: over-recovery cannot relax any active or counter charge ceiling.
        expected_finite = {
            "Charge injection limit",
            "Counter charge injection",
            "Shannon criterion",
        }
        if material == "Pt":
            expected_finite.add("Chronic degradation")
        for name in (
            "Charge injection limit",
            "Counter charge injection",
            "Shannon criterion",
            "Chronic degradation",
        ):
            c_bal = next(c for c in bal_a.checks if c.name == name)
            c_over = next(c for c in over_a.checks if c.name == name)
            if name in expected_finite:
                assert math.isfinite(c_bal.ceiling_uA) and c_bal.ceiling_uA > 0.0, (name, material)
                assert math.isfinite(c_over.ceiling_uA) and c_over.ceiling_uA > 0.0, (
                    name,
                    material,
                    r_a,
                )
                assert c_over.ceiling_uA <= c_bal.ceiling_uA + 1e-12, (name, material, r_a)
            else:
                assert math.isinf(c_bal.ceiling_uA) and math.isinf(c_over.ceiling_uA)

        # Headline and per-check ceilings match the independent binary-search oracle.
        oracle_all = fail_ceiling_uA(over, names=ORACLE_LIMIT_BEARING)
        assert over_a.limiting_current_uA == pytest.approx(oracle_all, rel=1e-9)
        for name in sorted(expected_finite):
            chk = next(c for c in over_a.checks if c.name == name)
            assert math.isfinite(chk.ceiling_uA) and chk.ceiling_uA > 0.0
            oracle_c = fail_ceiling_uA(over, names=frozenset({name}))
            assert chk.ceiling_uA == pytest.approx(oracle_c, rel=1e-9), (
                name,
                material,
                anodic_first,
                r_a,
            )

        # Counter detail and counter_charge.max_current_uA stay consistent with check.ceiling_uA.
        assert over_a.counter_charge is not None
        cc = next(c for c in over_a.checks if c.name == "Counter charge injection")
        assert over_a.counter_charge.max_current_uA == pytest.approx(cc.ceiling_uA, rel=1e-12)
        from neurostim.safety._limits import format_limit

        assert f"max current {format_limit(cc.ceiling_uA)} uA" in cc.detail

        # Headline limiting_current_uA stays inside limiting_current_interval_uA.
        assert over_a.limiting_current_uA is not None
        assert over_a.limiting_current_interval_uA is not None
        lo = over_a.limiting_current_interval_uA.low
        hi = over_a.limiting_current_interval_uA.high
        assert lo <= over_a.limiting_current_uA + 1e-9
        assert over_a.limiting_current_uA <= hi + 1e-9

    def test_microelectrode_charge_per_phase_scales_by_r_a(self) -> None:
        bal = SafetyCalculator(
            RingElectrode(330.0, 270.0, "Pt"),
            StimProtocol(10.0, 200.0, 130.0, 1.0, charge_recovery_ratio=1.0),
        ).assess()
        over = SafetyCalculator(
            RingElectrode(330.0, 270.0, "Pt"),
            StimProtocol(10.0, 200.0, 130.0, 1.0, charge_recovery_ratio=2.5),
        )
        over_a = over.assess()
        bal_micro = next(c for c in bal.checks if c.name == "Microelectrode charge/phase")
        over_micro = next(c for c in over_a.checks if c.name == "Microelectrode charge/phase")
        assert over_micro.ceiling_uA == pytest.approx(bal_micro.ceiling_uA / 2.5, rel=1e-12)
        oracle_uA = fail_ceiling_uA(over, names=frozenset({"Microelectrode charge/phase"}))
        assert over_micro.ceiling_uA == pytest.approx(oracle_uA, rel=1e-9)

    def test_return_width_provisional_derating_surfaces_when_return_binds(self) -> None:
        # Anodic-first Pt with pulse_width_us=200 and return_phase_ratio=0.25 -> return
        # is cathodic 50 us (< 100 us Leung derating reference, so derating_provisional=True).
        # At r_a=4.0, return phase carries 4x charge (100/4 = 25) binding over leading (50).
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(
                50.0,
                200.0,
                130.0,
                1.0,
                anodic_first=True,
                charge_recovery_ratio=4.0,
                return_phase_ratio=0.25,
            ),
            medium="in_vivo",
        )
        assessment = calc.assess()
        assert assessment.charge is not None
        assert assessment.charge.polarity == "cathodic-first"
        assert assessment.charge.derating_provisional


class TestD6ZeroRecoveryAndSubnormalChargeBalance:
    """D6: Zero-recovery biphasic behaves as monophasic for CIC; subnormal current does
    not flip Charge balance from CAUTION to FAIL.
    """

    def test_zero_recovery_biphasic_marks_cic_not_evaluated(self) -> None:
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(100.0, 200.0, 130.0, 1.0, charge_recovery_ratio=0.0),
            counter_electrode=DiscElectrode(300.0, "Pt"),
            counter_separation_um=1500.0,
        )
        assessment = calc.assess()
        cic = next(c for c in assessment.checks if c.name == "Charge injection limit")
        counter_cic = next(c for c in assessment.checks if c.name == "Counter charge injection")
        cb = next(c for c in assessment.checks if c.name == "Charge balance")
        assert cic.status is Status.NOT_EVALUATED
        assert counter_cic.status is Status.NOT_EVALUATED
        assert cb.status is Status.FAIL
        assert calc.report()["max_current_cic_uA"] is None

    def test_subnormal_current_charge_balance_is_amplitude_independent(self) -> None:
        normal = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(100.0, 200.0, 130.0, 1.0, charge_recovery_ratio=0.2),
        ).assess()
        subnormal = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(5e-320, 200.0, 130.0, 1.0, charge_recovery_ratio=0.2),
        ).assess()
        cb_normal = next(c for c in normal.checks if c.name == "Charge balance")
        cb_sub = next(c for c in subnormal.checks if c.name == "Charge balance")
        assert cb_normal.status is Status.CAUTION
        assert cb_sub.status is Status.CAUTION


class TestD7AndD8EnvelopeAndShannonGuards:
    """D7: Out-of-range electrode area makes Validated envelope CAUTION.
    D8: Conservative 20 Hz frequency gives consistent PASS; extreme |k| raises ValueError.
    """

    def test_d7_out_of_range_area_gives_envelope_caution(self) -> None:
        calc = SafetyCalculator(
            DiscElectrode(1000.0, "Pt"),
            StimProtocol(50.0, 400.0, 50.0, 7.0 * 3600.0),
        )
        assessment = calc.assess()
        env = next(c for c in assessment.checks if c.name == "Validated envelope")
        sh = next(c for c in assessment.checks if c.name == "Shannon criterion")
        assert sh.status is Status.CAUTION
        assert env.status is Status.CAUTION
        assert "area" in env.summary.lower()

    def test_d8_20hz_conservative_frequency_is_consistent_pass(self) -> None:
        # DiscElectrode(2000, "SIROF") has area 0.0314 cm^2 (inside McCreery 0.01-0.5 cm^2),
        # pulse_width 400 us (matched), train 7 h (matched), frequency 20 Hz (lower = conservative).
        calc = SafetyCalculator(
            DiscElectrode(2000.0, "SIROF"),
            StimProtocol(20.0, 400.0, 20.0, 7.0 * 3600.0),
        )
        assessment = calc.assess()
        sh = next(c for c in assessment.checks if c.name == "Shannon criterion")
        env = next(c for c in assessment.checks if c.name == "Validated envelope")
        assert sh.status is Status.PASS
        assert env.status is Status.PASS

    def test_d8_extreme_k_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="k"):
            shannon_mod.validate_k(400.0)
        with pytest.raises(ValueError, match="k"):
            shannon_mod.validate_k(-400.0)
        with pytest.raises(ValueError, match="k"):
            SafetyCalculator(
                DiscElectrode(1000.0, "Pt"),
                StimProtocol(50.0, 200.0, 50.0, 1.0),
                k=400.0,
            )


class TestD9ButterwickCeilAndValidation:
    """D9: Use math.ceil(n_pulses) for Butterwick and validate butterwick2007 inputs."""

    def test_partial_second_pulse_uses_ceil_not_floor(self) -> None:
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(100.0, 200.0, 100.0, 0.0199),
        )
        assessment = calc.assess()
        j_check = next(c for c in assessment.checks if c.name == "Current density")
        expected_j = butterwick2007.threshold_A_per_cm2(
            200.0, n_pulses=2, diameter_um=500.0
        )
        expected_uA = expected_j * calc.e.area_cm2 * 1e6
        assert j_check.ceiling_uA == pytest.approx(expected_uA, rel=1e-9)

    def test_butterwick2007_validation(self) -> None:
        with pytest.raises(ValueError, match="tissue"):
            butterwick2007.threshold_A_per_cm2(200.0, tissue=cast(Any, "brain"))
        with pytest.raises(ValueError):
            butterwick2007.threshold_A_per_cm2(math.nan)
        with pytest.raises(ValueError):
            butterwick2007.threshold_A_per_cm2(200.0, n_pulses=0)
        with pytest.raises(TypeError):
            butterwick2007.threshold_A_per_cm2(200.0, n_pulses=True)
        with pytest.raises(ValueError):
            butterwick2007.size_regime(math.nan)
        with pytest.raises(ValueError):
            butterwick2007.size_regime(-10.0)


class TestD10AndD11MaterialTypesAndHemisphereReach:
    """D10: NumPy float32 CIC and Material-typed counter_electrode.material work cleanly.
    D11: HemisphericalElectrode uses physical radius a in counter separation validation.
    """

    def test_float32_measured_cic_assesses_without_settling_crash(self) -> None:
        custom = with_measured_cic(
            get_material("Pt"),
            cast(Any, np.float32(125.0)),
            note="Bench CV",
        )
        assert type(custom.cic.low) is float
        assert type(custom.cic.high) is float
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(100.0, 200.0, 130.0, 1.0),
            material=custom,
        )
        assessment = calc.assess()
        assert assessment.limiting_current_uA is not None
        assert assessment.limiting_current_uA > 0.0

    def test_bool_rejected_on_material_dataclasses(self) -> None:
        with pytest.raises(TypeError):
            MeasuredRange(cast(Any, True), 100.0, "uC/cm2", "s", verified=False)
        with pytest.raises(TypeError):
            WaterWindow(cast(Any, False), 0.8, reference="s", verified=False)
        with pytest.raises(TypeError):
            ChronicThreshold(cast(Any, True), 100.0, mechanism="m", reference="s")
        with pytest.raises(TypeError):
            with_measured_cic(get_material("Pt"), cast(Any, True))

    def test_material_typed_counter_electrode_material_works_end_to_end(
        self, tmp_path: Path
    ) -> None:
        custom_counter_mat = with_measured_cic(
            get_material("Pt"), 120.0, note="Bench counter"
        )
        counter = DiscElectrode(300.0, cast(Any, custom_counter_mat))
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0),
            compliance_V=10.0,
            counter_electrode=counter,
            counter_separation_um=1500.0,
        )
        assessment = calc.assess()
        assert assessment.counter_charge is not None
        assert assessment.counter_charge.cic_limit_uC_cm2 == 120.0
        parsed = json.loads(report_to_json(calc))
        assert parsed["provenance"]["counter"]["material"] == "Pt"
        pdf_path = build_report(calc, tmp_path / "counter_mat.pdf")
        assert pdf_path.is_file() and pdf_path.stat().st_size > 0

    def test_d11_hemisphere_counter_reach_is_physical_radius(self) -> None:
        a = HemisphericalElectrode(500.0, "Pt")  # radius 250 um
        b = HemisphericalElectrode(500.0, "Pt")  # radius 250 um
        # Just clear of touching (501 > 250 + 250; old sqrt(2)*a rejected <= 707.1 um).
        compliance_mod.validate_counter(a, b, 501.0)
        with pytest.raises(ValueError, match="overlap"):
            compliance_mod.validate_counter(a, b, 500.0)


class TestD12OptionalReportlabIsolation:
    """D12: Core, tabular, FEM, and audit work with reportlab blocked; build_report fails
    cleanly naming neurostim-safety[report].
    """

    def test_imports_and_audit_work_without_reportlab(self) -> None:
        code = """
import sys
from importlib.abc import MetaPathFinder

class BlockReportlab(MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname == "reportlab" or fullname.startswith("reportlab."):
            raise ModuleNotFoundError("No module named 'reportlab'", name="reportlab")
        return None

sys.meta_path.insert(0, BlockReportlab())

from neurostim import DiscElectrode, SafetyCalculator, StimProtocol, audit
from neurostim.io import assess_batch, build_report, fem, tabular
assert "reportlab" not in sys.modules
calc = SafetyCalculator(DiscElectrode(500, "Pt"), StimProtocol(80, 200, 130, 1))
rec = audit.record(calc)
assert rec.digest_matches
assert "reportlab" not in sys.modules
try:
    build_report(calc, "/tmp/should_not_exist.pdf")
except ImportError as exc:
    assert "neurostim-safety[report]" in str(exc)
else:
    raise AssertionError("build_report should have raised ImportError without reportlab")
"""
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr + proc.stdout


class TestD13BatchCsvAndBoolCoercion:
    """D13: Blank/NaN cells and strict booleans in protocol and batch CSV paths."""

    def test_stimprotocol_rejects_string_anodic_first(self) -> None:
        with pytest.raises(TypeError, match="anodic_first"):
            StimProtocol(100.0, 200.0, 130.0, 1.0, anodic_first=cast(Any, "False"))
        with pytest.raises(TypeError, match="anodic_first"):
            StimProtocol(100.0, 200.0, 130.0, 1.0, anodic_first=cast(Any, float("nan")))

    def test_protocol_from_dict_strict_booleans_and_blank_anodic_first(self) -> None:
        p_blank = protocol_from_dict(
            {
                "current_uA": 100,
                "pulse_width_us": 200,
                "frequency_hz": 130,
                "train_duration_s": 1,
                "anodic_first": float("nan"),
            }
        )
        assert p_blank.anodic_first is False
        assert protocol_from_dict(
            {
                "current_uA": 100,
                "pulse_width_us": 200,
                "frequency_hz": 130,
                "train_duration_s": 1,
                "anodic_first": "False",
            }
        ).anodic_first is False
        assert protocol_from_dict(
            {
                "current_uA": 100,
                "pulse_width_us": 200,
                "frequency_hz": 130,
                "train_duration_s": 1,
                "anodic_first": "1",
            }
        ).anodic_first is True
        with pytest.raises(ValueError, match="anodic_first"):
            protocol_from_dict(
                {
                    "current_uA": 100,
                    "pulse_width_us": 200,
                    "frequency_hz": 130,
                    "train_duration_s": 1,
                    "anodic_first": "maybe",
                }
            )

    def test_mixed_shape_csv_with_blank_optional_columns_succeeds(
        self, tmp_path: Path
    ) -> None:
        csv_path = tmp_path / "mixed.csv"
        csv_path.write_text(
            "label,shape,diameter_um,outer_diameter_um,inner_diameter_um,material,"
            "current_uA,pulse_width_us,frequency_hz,train_duration_s,anodic_first,"
            "interphase_gap_us,k,policy,counter_shape,counter_diameter_um,"
            "counter_material,counter_separation_um\n"
            "disc_row,disc,500,,,AIROF,100,200,130,1,,50,1.6,conservative,disc,600,Pt,2000\n"
            "ring_row,ring,,330,270,Pt,80,200,130,1,False,,,, , , ,\n"
        )
        frame = read_batch_csv(csv_path, stop_on_error=True)
        assert list(frame["status"]) != ["ERROR", "ERROR"]
        assert frame.attrs["rows_failed"] == []
        # Blank anodic_first on AIROF must stay cathodic-first (not inverted to anodic 2.1x).
        ai_row = frame.loc[frame["label"] == "disc_row"].iloc[0]
        expected_ai = SafetyCalculator(
            DiscElectrode(500.0, "AIROF"),
            StimProtocol(100.0, 200.0, 130.0, 1.0, anodic_first=False, interphase_gap_us=50.0),
            k=1.6,
            counter_electrode=DiscElectrode(600.0, "Pt"),
            counter_separation_um=2000.0,
        ).report()
        assert ai_row["cic_limit_uC_cm2"] == pytest.approx(expected_ai["cic_limit_uC_cm2"])

    def test_whitespace_compliance_falls_back_while_nan_stays_error(self) -> None:
        base = {
            "shape": "disc",
            "diameter_um": 500,
            "material": "Pt",
            "current_uA": 80,
            "pulse_width_us": 200,
            "frequency_hz": 130,
            "train_duration_s": 1,
        }
        frame_ok = assess_batch([{**base, "compliance_V": "  "}], compliance_V=10.0)
        assert frame_ok.iloc[0]["status"] != "ERROR"
        assert electrode_from_dict(
            {"shape": "disc", "diameter_um": 500, "outer_diameter_um": float("nan"), "material": "Pt"}
        ).area_um2 == pytest.approx(DiscElectrode(500.0, "Pt").area_um2)


class TestD14AndD15PdfEscapingAndConsistency:
    """D14: XML-reserved characters in dynamic PDF fields do not crash or strip text.
    D15: Monophasic/zero-recovery Charge recovery, Net DC, CIC (not applied), and counter
    provenance match between PDF and JSON.
    """

    def test_d14_special_xml_chars_in_report_fields(self, tmp_path: Path) -> None:
        custom = with_measured_cic(
            get_material("Pt"),
            110.0,
            note="measured at pH < 7.4 & T > 37 C",
        )
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt", stands_in_for="Pt < 10% Ir & oxide"),
            StimProtocol(80.0, 200.0, 130.0, 1.0),
            material=custom,
        )
        pdf_path = build_report(
            calc,
            tmp_path / "escaped.pdf",
            title="Report <v1> & Bench > 0",
            author="A & B <lab>",
            notes="Note: I < 100 uA & V > 0.1 V",
        )
        assert pdf_path.is_file() and pdf_path.stat().st_size > 0
        pdftotext = shutil.which("pdftotext")
        if pdftotext is not None:
            text = subprocess.check_output([pdftotext, str(pdf_path), "-"], text=True)
            assert "Report <v1> & Bench > 0" in text
            assert "A & B <lab>" in text
            assert "I < 100 uA & V > 0.1 V" in text
            assert "pH < 7.4 & T > 37 C" in text

    def test_d15_monophasic_net_dc_and_counter_provenance(self, tmp_path: Path) -> None:
        mono = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0, waveform="monophasic"),
            counter_electrode=DiscElectrode(300.0, "SIROF"),
            counter_separation_um=1500.0,
        )
        pdf_mono = build_report(mono, tmp_path / "mono.pdf")
        parsed_json = json.loads(report_to_json(mono))
        assert parsed_json["provenance"]["counter"]["material"] == "SIROF"

        near_bal = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0, charge_recovery_ratio=1.0 - 5e-13),
        )
        assert near_bal.p.is_charge_balanced
        pdf_bal = build_report(near_bal, tmp_path / "near_bal.pdf")

        pdftotext = shutil.which("pdftotext")
        if pdftotext is not None:
            mono_text = subprocess.check_output([pdftotext, str(pdf_mono), "-"], text=True)
            assert "0.0 %" in mono_text
            assert "not applied" in mono_text
            assert "Counter charge-injection limit" in mono_text
            assert "SIROF" in mono_text

            bal_text = subprocess.check_output([pdftotext, str(pdf_bal), "-"], text=True)
            assert re.search(r"Net DC\s+0(?:\.0+)?\s*(?:µA|uA|\xb5A)", bal_text), bal_text


class TestD16D17D18D19VisualisationAndStyle:
    """D16-D19: Material comparison, safety_summary suptitle, current_limit_sweep shading,
    large electrodes, case-insensitive formats, empty current_sweep columns.
    """

    def test_d16_material_comparison_respects_medium_polarity_and_custom_material(
        self,
    ) -> None:
        # In-vivo Pt at 80 uA, 200 us on 500 um disc: Q/A = 8.15 uC/cm^2, in-vivo Pt limit ~10.97
        # Use 120 uA -> Q/A = 12.22 > 10.97 (in-vivo FAIL) while saline limit is 100 (PASS).
        elec = DiscElectrode(500.0, "Pt")
        proto = StimProtocol(120.0, 200.0, 130.0, 1.0)
        ax_invivo = plots.material_comparison(
            elec, proto, materials=[get_material("Pt")], medium="in_vivo"
        )
        patch_invivo = ax_invivo.patches[0]
        assert patch_invivo.get_facecolor()[:3] == pytest.approx(
            plt.matplotlib.colors.to_rgb(style.STATUS_COLOURS["FAIL"])
        )
        plt.close("all")

        # Worked example: RingElectrode(330, 270, "Pt") at 80 uA -> 56.59 uC/cm^2 <= 100 -> PASS.
        worked = SafetyCalculator(
            RingElectrode(330.0, 270.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 1.0)
        )
        fig, axes = plots.safety_summary(worked)
        ax_c = axes[1, 0]
        pt_idx = [lbl.get_text() for lbl in ax_c.get_yticklabels()].index("Pt")
        assert ax_c.patches[pt_idx].get_facecolor()[:3] == pytest.approx(
            plt.matplotlib.colors.to_rgb(style.STATUS_COLOURS["PASS"])
        )
        plt.close(fig)

        # compliance_V override updates suptitle to match panel (b).
        fig2, _ = plots.safety_summary(worked, compliance_V=0.1)
        assert fig2._suptitle is not None
        assert "FAIL" in fig2._suptitle.get_text()
        plt.close(fig2)

    def test_d17_current_limit_sweep_no_green_above_binding_and_empty_rejected(self) -> None:
        elec = RingElectrode(330.0, 270.0, "Pt")
        proto = StimProtocol(80.0, 200.0, 130.0, 1.0)
        # Binding limit is 20 uA; pass currents strictly above 20 uA.
        ax = plots.current_limit_sweep(elec, proto, currents_uA=[50.0, 100.0, 200.0])
        assert len(ax.collections) == 0
        plt.close("all")

        with pytest.raises(ValueError, match="non-empty"):
            plots.current_limit_sweep(elec, proto, currents_uA=[])
        with pytest.raises(ValueError, match="> 0"):
            plots.current_limit_sweep(elec, proto, currents_uA=[-10.0, 50.0])

    def test_d18_large_electrode_plots_without_crash(self) -> None:
        big = SafetyCalculator(
            DiscElectrode(15000.0, "Pt"), StimProtocol(500.0, 200.0, 50.0, 1.0)
        )
        ax = plots.radial_field_profile(500.0, big.e)
        assert ax.get_xlim()[1] > big.e.equivalent_radius_um
        plt.close("all")
        fig, _ = plots.safety_summary(big)
        plt.close(fig)

    def test_d19_polish_items(self, tmp_path: Path) -> None:
        # Case-insensitive formats in save_publication.
        fig, ax = style.subplots()
        ax.plot([1, 2], [1, 2])
        paths = style.save_publication(
            fig, tmp_path / "upper", formats=("SVG", "TIFF"), close=True
        )
        assert [p.suffix for p in paths] == [".svg", ".tiff"]

        # show_data=False omits McCreery points credit.
        ax_sh = plots.shannon_safe_operating_area(show_data=False)
        assert not any("McCreery 1990" in t.get_text() for t in ax_sh.texts)
        plt.close("all")

        # Empty current_sweep preserves all report columns.
        empty = current_sweep(
            DiscElectrode(500.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 1.0), []
        )
        assert empty.empty
        assert "limiting_current_uA" in empty.columns
        assert "status" in empty.columns


class TestD20AndD21AuditProvenanceAndPaper:
    """D20: Audit integrity, SOURCE_DATE_EPOCH, v6 provenance flags, -0.0 normalization.
    D21: paper.md coverage figure & word count, provenance_audit checks.
    """

    def test_d20_reproduces_rejects_tampered_digest_empty_results_and_bool_int_mismatch(
        self,
    ) -> None:
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 1.0)
        )
        rec = audit.record(calc)
        assert audit.reproduces(rec, calc)[0]

        # Tampered digest fails reproduces().
        tampered = replace(rec, digest="0" * 64)
        ok, diffs = audit.reproduces(tampered, calc)
        assert not ok and any("digest" in d for d in diffs)

        # Empty results fails reproduces().
        empty_res = replace(rec, results={})
        empty_res = replace(empty_res, digest=empty_res.compute_digest())
        ok_empty, diffs_empty = audit.reproduces(empty_res, calc)
        assert not ok_empty and any("no results" in d for d in diffs_empty)

        # 0 vs False is detected as a difference by _diff.
        diffs_bool = audit._diff("root", {"flag": False}, {"flag": 0})
        assert len(diffs_bool) == 1

        # Invalid payload_version fails cleanly.
        with pytest.raises(ValueError, match="payload_version"):
            audit.record(calc, payload_version=99)
        with pytest.raises(ValueError, match="payload_version"):
            audit.record(calc, payload_version=0)
        with pytest.raises(ValueError, match="payload_version"):
            audit.record(calc, payload_version=cast(Any, True))

    def test_d20_source_date_epoch_signed_zero_and_v6_provenance_flags(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
        calc_pos = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0),
            resting_potential_V=0.0,
        )
        calc_neg = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0),
            resting_potential_V=-0.0,
        )
        r_pos, r_neg = audit.record(calc_pos), audit.record(calc_neg)
        assert r_pos.timestamp_utc == "2023-11-14T22:13:20+00:00"
        assert r_pos.digest == r_neg.digest

        # Flipping water_window.verified or chronic_threshold.verified moves v6 digest.
        pt = get_material("Pt")
        assert pt.water_window is not None and pt.chronic_threshold is not None
        ww_unver = replace(pt, water_window=replace(pt.water_window, verified=False))
        ct_unver = replace(pt, chronic_threshold=replace(pt.chronic_threshold, verified=False))
        r_ww = audit.record(
            SafetyCalculator(DiscElectrode(500.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 1.0), material=ww_unver)
        )
        r_ct = audit.record(
            SafetyCalculator(DiscElectrode(500.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 1.0), material=ct_unver)
        )
        assert r_ww.digest != r_pos.digest
        assert r_ct.digest != r_pos.digest

        # Malformed JSON and overflowing SOURCE_DATE_EPOCH raise clean ValueError.
        with pytest.raises(ValueError, match="invalid audit record JSON"):
            audit.load("{bad json")
        monkeypatch.setenv("SOURCE_DATE_EPOCH", "999999999999999999")
        with pytest.raises(ValueError, match="SOURCE_DATE_EPOCH"):
            _repro.source_date_epoch()

    def test_d21_paper_coverage_and_word_count(self) -> None:
        paper = (Path(__file__).resolve().parents[1] / "paper.md").read_text()
        assert "86.18 %" in paper
        body = paper.split("---", 2)[2]
        words = len(body.split())
        assert 250 <= words <= 1000


class TestD22FemImportHardening:
    """D22: COMSOL %-header parsing, duplicate columns, validation, and coplanar QhullError."""

    def test_comsol_percent_header_loads_cleanly(self, tmp_path: Path) -> None:
        # Both comma-separated and COMSOL's default whitespace-delimited .txt formats.
        f_comma = tmp_path / "comsol_comma.txt"
        f_comma.write_text(
            "% Model: electrode.mph\n"
            "% Version: COMSOL 6.2\n"
            "% x, y, z, V\n"
            "0, 0, 0, 1.0\n"
            "100, 0, 0, 0.5\n"
            "0, 100, 0, 0.5\n"
            "0, 0, 100, 0.5\n"
        )
        field_comma = load_field(f_comma, current_uA=100.0)
        assert field_comma.n_points == 4
        assert math.isfinite(field_comma.interpolate_V(np.array([[25.0, 25.0, 25.0]]))[0])

        f_ws = tmp_path / "comsol_ws.txt"
        f_ws.write_text(
            "% Model: electrode.mph\n"
            "% x [um]   y [um]   z [um]   V\n"
            "0   0   0   1.0\n"
            "100   0   0   0.5\n"
            "0   100   0   0.5\n"
            "0   0   100   0.5\n"
        )
        field_ws = load_field(f_ws, current_uA=100.0)
        assert field_ws.n_points == 4
        assert math.isfinite(field_ws.interpolate_V(np.array([[25.0, 25.0, 25.0]]))[0])

    def test_case_duplicate_columns_and_invalid_args_rejected(self, tmp_path: Path) -> None:
        dup = tmp_path / "dup.csv"
        dup.write_text("x,X,y,z,V\n0,1,0,0,1.0\n1,2,0,0,0.5\n")
        with pytest.raises(ValueError, match="ambiguous"):
            load_field(dup)

        with pytest.raises(ValueError, match="current_uA"):
            FEMField(
                points_um=np.zeros((4, 3)),
                potential_V=np.zeros(4),
                current_uA=0.0,
            )

        # Coplanar 3-D points raise clean ValueError instead of raw QhullError.
        coplanar = FEMField(
            points_um=np.array(
                [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0], [10.0, 10.0, 0.0]]
            ),
            potential_V=np.array([1.0, 0.5, 0.5, 0.25]),
            current_uA=100.0,
        )
        with pytest.raises(ValueError, match="coplanar"):
            coplanar.interpolate_V(np.array([[5.0, 5.0, 0.0]]))
        with pytest.raises(ValueError, match="step_um"):
            coplanar.gradient_magnitude_V_per_m(np.array([[5.0, 5.0, 0.0]]), step_um=0.0)


class TestD23D24D25D26D27NumericsAndGuards:
    """D23-D27: Interval, thermal, strength-duration, transient, and defensive guards."""

    def test_d23_interval_underflow_nan_and_bool_guards(self) -> None:
        sq = Interval(1e-200, 1e-200).square()
        assert sq.low == 0.0 and sq.high >= 0.0
        assert Interval(0.0, 1.0) * Interval(1.0, math.inf) == Interval(0.0, math.inf)
        assert Interval(1.0, math.inf) * Interval(0.0, 1.0) == Interval(0.0, math.inf)
        with pytest.raises(ValueError):
            _ = Interval(math.inf, math.inf) + Interval(-math.inf, -math.inf)
        with pytest.raises(ValueError):
            _ = Interval(-math.inf, -math.inf) + Interval(math.inf, math.inf)
        with pytest.raises(TypeError):
            Interval(cast(Any, True), 2.0)

    def test_d24_thermal_validation_and_post_clamp_warning(self) -> None:
        with pytest.raises(ValueError, match="NaN"):
            thermal_mod.pennes_steady_state_sphere(
                100.0, 200.0, distance_um=np.array([200.0, math.nan])
            )
        with pytest.raises(ValueError, match="finite"):
            thermal_mod.pennes_transient_sphere(100.0, 200.0, times_s=np.array([math.inf]))
        with pytest.raises(ValueError, match="finite"):
            thermal_mod.pennes_transient_sphere(100.0, 200.0, times_s=np.array([math.nan]))
        with pytest.raises(ValueError, match="max_cells"):
            thermal_mod.pennes_transient_sphere(
                100.0, 200.0, times_s=np.array([1.0]), max_cells=1
            )

        # Clamped microelectrode: a = 5 um, R_max = 10000 um, max_cells = 400 -> dr = 25 um,
        # effective_cells = 0.2 (far below requested 8), so early t=1e-4 s MUST warn.
        with pytest.warns(thermal_mod.ThermalResolutionWarning):
            thermal_mod.pennes_transient_sphere(
                100.0, 5.0, times_s=np.array([1e-4, 1.0]), cells_per_radius=8, max_cells=400
            )

    def test_d25_strength_duration_precision_and_covariance(self) -> None:
        # Tiny w/tau avoids catastrophic cancellation in 1 - exp(-w/tau).
        tau = 100.0
        i_th = sd_mod.lapicque_threshold_uA(1e-9, rheobase_uA=10.0, membrane_tau_us=tau)
        expected = 10.0 / (1e-9 / tau)
        assert i_th == pytest.approx(expected, rel=1e-9)

        # Huge pulse widths keep fit_weiss covariance accurate (not near-singular).
        ws = np.array([1e5, 2e5, 5e5, 1e6])
        ys = 10.0 * (1.0 + 100.0 / ws) + np.array([0.001, -0.001, 0.0005, -0.0005])
        fit_w = sd_mod.fit_weiss(ws, ys)
        assert fit_w.rheobase_se_uA is not None
        assert fit_w.chronaxie_se_us is not None
        assert math.isfinite(fit_w.rheobase_se_uA) and fit_w.rheobase_se_uA > 0.0
        assert math.isfinite(fit_w.chronaxie_se_us) and fit_w.chronaxie_se_us > 0.0

        # Tiny pulse widths do not crash fit_lapicque initial guess bounds.
        ws_tiny = np.array([1e-5, 2e-5, 5e-5, 1e-4])
        ys_tiny = np.asarray(sd_mod.lapicque_threshold_uA(ws_tiny, 10.0, 1e-4), dtype=float)
        fit_l = sd_mod.fit_lapicque(ws_tiny, ys_tiny)
        assert fit_l.rheobase_uA == pytest.approx(10.0, rel=1e-2)

    def test_d26_transient_polarity_validation_and_onset_exclusion(self) -> None:
        # Synthetic cathodic pulse: t == 0 still at resting 0.0 V, t > 0 steps to -0.5 V
        # then ramps to -0.8 V at t = 200 us.
        t = np.array([-20.0, -10.0, 0.0, 1.0, 2.0, 3.0, 100.0, 200.0])
        v = np.array([0.0, 0.0, 0.0, -0.5, -0.5, -0.5, -0.65, -0.8])
        res = transient.analyse(
            t, v, current_uA=-100.0, pulse_width_us=200.0, area_cm2=1e-3, pulse_start_us=0.0
        )
        # Resting sample at t == 0 must not dilute V_a below -0.5 V.
        assert res.access_voltage_V == pytest.approx(-0.5, rel=1e-12)
        assert res.max_polarisation_V == pytest.approx(0.3, rel=1e-12)

        # Polarity-aware CIC limit: cathodic excursion requires water_window_limit_V < rest.
        cic = transient.charge_injection_limit_uC_cm2(res, water_window_limit_V=-0.6)
        assert cic == pytest.approx(res.charge_density_uC_cm2 * (0.6 / 0.3), rel=1e-12)
        with pytest.raises(ValueError, match="opposite polarity"):
            transient.charge_injection_limit_uC_cm2(res, water_window_limit_V=+0.8)

        # Resting potential already past limit raises ValueError.
        bad_rest = replace(res, resting_potential_V=-0.7)
        with pytest.raises(ValueError):
            transient.charge_injection_limit_uC_cm2(bad_rest, water_window_limit_V=-0.6)

        # current_uA=0 and 2-D / NaN arrays rejected.
        with pytest.raises(ValueError, match="current_uA"):
            transient.analyse(t, v, current_uA=0.0, pulse_width_us=200.0, area_cm2=1e-3)
        with pytest.raises(ValueError, match="1-D"):
            transient.analyse(
                t.reshape(2, 4), v.reshape(2, 4), current_uA=-100.0, pulse_width_us=200.0, area_cm2=1e-3
            )
        v_nan = v.copy()
        v_nan[0] = math.nan
        with pytest.raises(ValueError, match="finite"):
            transient.analyse(t, v_nan, current_uA=-100.0, pulse_width_us=200.0, area_cm2=1e-3)

    def test_d27_defensive_guards(self) -> None:
        with pytest.raises(ValueError, match="overflows"):
            _coerce_float("x", 10**400)
        with pytest.raises(TypeError):
            arrays_mod.linear_array(DiscElectrode(50.0, "Pt"), 4, cast(Any, True))
        with pytest.raises(ValueError, match="current_uA"):
            field_mod.distance_for_potential_um(-50.0, 0.1)
        with pytest.raises(ValueError, match="distinct"):
            vta_mod.fit_current_distance(
                np.array([100.0, 100.0, 100.0]), np.array([10.0, 12.0, 11.0])
            )


class TestEdgeCaseValidationCoverage:
    """Exercise error/boundary branches introduced across D1-D27."""

    def test_materials_validation_branches(self) -> None:
        pt = get_material("Pt")
        with pytest.raises(ValueError, match="pulse_width_us"):
            MeasuredRange(0.1, 0.2, "mC/cm2", "user_measurement", pulse_width_us=-1.0)
        with pytest.raises(ValueError, match="temperature_C"):
            MeasuredRange(0.1, 0.2, "mC/cm2", "user_measurement", temperature_C=math.nan)
        with pytest.raises(ValueError, match="measured_area_cm2"):
            MeasuredRange(0.1, 0.2, "mC/cm2", "user_measurement", measured_area_cm2=0.0)
        with pytest.raises(ValueError, match="anodic_first_range"):
            MeasuredRange(
                0.1, 0.2, "mC/cm2", "user_measurement", anodic_first_range=cast(Any, (0.1,))
            )
        with pytest.raises(ValueError, match="finite"):
            WaterWindow(math.nan, 0.8, reference="user_measurement")
        with pytest.raises(ValueError, match="cathodic limit"):
            WaterWindow(0.8, -0.6, reference="user_measurement")
        with pytest.raises(ValueError, match="finite"):
            ChronicThreshold(math.nan, 100.0, mechanism="m", reference="user_measurement")
        with pytest.raises(ValueError, match="low"):
            ChronicThreshold(100.0, 50.0, mechanism="m", reference="user_measurement")
        with pytest.raises(TypeError, match="Material"):
            with_measured_cic(cast(Any, "Pt"), 100.0)
        with pytest.raises(ValueError, match="2 elements"):
            with_measured_cic(pt, 100.0, water_window=cast(Any, (-0.6,)))
        with pytest.raises(TypeError, match="water_window"):
            with_measured_cic(pt, 100.0, water_window=cast(Any, "bad"))
        with pytest.raises(ValueError, match="2 elements"):
            with_measured_cic(pt, 100.0, chronic_threshold=cast(Any, (50.0,)))
        with pytest.raises(TypeError, match="chronic_threshold"):
            with_measured_cic(pt, 100.0, chronic_threshold=cast(Any, "bad"))
        # Tuple and explicit instance overrides work and coerce float32 cleanly.
        m_tup = with_measured_cic(
            pt,
            100.0,
            150.0,
            pulse_width_us=200.0,
            water_window=(-0.5, 0.7),
            chronic_threshold=(40.0, 80.0),
        )
        assert m_tup.water_window is not None and m_tup.water_window.cathodic_V == -0.5
        assert m_tup.chronic_threshold is not None and m_tup.chronic_threshold.low_uC_cm2 == 40.0
        m_obj = with_measured_cic(
            pt,
            100.0,
            water_window=WaterWindow(-0.5, 0.7, reference="user_measurement", verified=False),
            chronic_threshold=ChronicThreshold(
                40.0, 80.0, mechanism="m", reference="user_measurement", verified=False
            ),
        )
        assert m_obj.water_window is not None and m_obj.chronic_threshold is not None
        # Material without chronic threshold using tuple fallback mechanism.
        sirof_ct = with_measured_cic(get_material("SIROF"), 500.0, chronic_threshold=(40.0, 80.0))
        assert sirof_ct.chronic_threshold is not None

    def test_audit_load_and_diff_edge_cases(self) -> None:
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 1.0)
        )
        with pytest.raises(ValueError, match="object"):
            audit.load("[]")
        with pytest.raises(ValueError, match="null_reasons"):
            audit.load(json.dumps({"null_reasons": 123}))
        with pytest.raises(ValueError, match="protocol"):
            audit.load(json.dumps({"protocol": 123}))
        with pytest.raises(ValueError, match="unknown"):
            audit.load(json.dumps({"bogus_field": 1}))
        with pytest.raises(ValueError, match="missing required"):
            audit.load(json.dumps({"note": "only note"}))

        # v1 record missing core keys and having extra keys fails reproduces().
        rec_v1 = audit.record(calc, payload_version=1)
        reduced = dict(rec_v1.results)
        reduced.pop("status")
        reduced["extra_bogus"] = 42
        bad_v1 = replace(rec_v1, results=reduced)
        bad_v1 = replace(bad_v1, digest=bad_v1.compute_digest())
        ok, diffs = audit.reproduces(bad_v1, calc)
        assert not ok
        assert any("results.status" in d for d in diffs)
        assert any("results.extra_bogus" in d for d in diffs)

        # _strict_equal and _diff treat JSON-array-equivalent list/tuple sequences as equal
        # while distinguishing lengths and bool vs int/float (0 != False, 1 != True).
        assert audit._strict_equal([1, 2], [1, 2])
        assert audit._strict_equal([1, 2], (1, 2))
        assert not audit._strict_equal([1, 2], [1, 2, 3])
        assert not audit._strict_equal([1, 2], [1, True])
        assert not audit._strict_equal({"a": 1}, {"b": 1})
        diffs_dict = audit._diff("r", {"a": 1}, {"b": 2})
        assert len(diffs_dict) == 2

    def test_fem_extra_formats_and_validation_branches(self, tmp_path: Path) -> None:
        # TSV and tab-delimited .txt with COMSOL % header, plus explicit read_kwargs.
        tsv = tmp_path / "f.tsv"
        tsv.write_text(
            "% x\ty\tz\tV\n"
            "0\t0\t0\t1.0\n"
            "100\t0\t0\t0.5\n"
            "0\t100\t0\t0.5\n"
            "0\t0\t100\t0.5\n"
        )
        assert load_field(tsv).n_points == 4
        txt_tab = tmp_path / "f_tab.txt"
        txt_tab.write_text(tsv.read_text())
        assert load_field(txt_tab).n_points == 4

        # Single-space separated header and body in .txt (no double-space alignment).
        txt_sp = tmp_path / "f_sp.txt"
        txt_sp.write_text(
            "% x y z V\n0 0 0 1.0\n100 0 0 0.5\n0 100 0 0.5\n0 0 100 0.5\n"
        )
        assert load_field(txt_sp).n_points == 4

        # Custom read_kwargs bypasses % pre-scan cleanly.
        csv_hash = tmp_path / "hash.csv"
        csv_hash.write_text(
            "# comment\nx,y,z,V\n0,0,0,1.0\n100,0,0,0.5\n0,100,0,0.5\n0,0,100,0.5\n"
        )
        assert load_field(csv_hash, comment="#").n_points == 4

        # Case-duplicate keys in .npz rejected, and invalid position_scale_to_um rejected.
        npz_dup = tmp_path / "dup.npz"
        np.savez(
            npz_dup,
            x=np.zeros(4),
            X=np.ones(4),
            y=np.zeros(4),
            z=np.zeros(4),
            V=np.zeros(4),
        )
        with pytest.raises(ValueError, match="ambiguous"):
            load_field(npz_dup)
        with pytest.raises(ValueError, match="position_scale_to_um"):
            load_field(csv_hash, position_scale_to_um=0.0)

        field = load_field(tsv, current_uA=100.0)
        with pytest.raises(ValueError, match="current_uA"):
            field.scale_to_current(0.0)
        with pytest.raises(ValueError, match="shape"):
            field.gradient_magnitude_V_per_m(np.array([1.0, 2.0, 3.0]))

    def test_tabular_and_transient_and_butterwick_validation_branches(self) -> None:
        # DictReader-style string rows + numeric string compliance_V + strict bool parsing.
        row = {
            "shape": "disc",
            "diameter_um": "500",
            "material": " Pt ",
            "current_uA": "80",
            "pulse_width_us": "200",
            "frequency_hz": "130",
            "train_duration_s": "1",
            "waveform": " biphasic ",
            "anodic_first": 0,
            "k": "1.6",
            "compliance_V": "10.0",
        }
        frame = assess_batch([row], stop_on_error=True)
        assert frame.iloc[0]["status"] != "ERROR"
        with pytest.raises(ValueError, match="diameter_um"):
            electrode_from_dict({"shape": "disc", "diameter_um": "abc", "material": "Pt"})
        with pytest.raises(TypeError, match="diameter_um"):
            electrode_from_dict({"shape": "disc", "diameter_um": True, "material": "Pt"})
        with pytest.raises(ValueError, match="anodic_first"):
            protocol_from_dict(
                {
                    "current_uA": 80,
                    "pulse_width_us": 200,
                    "frequency_hz": 130,
                    "train_duration_s": 1,
                    "anodic_first": 2,
                }
            )
        with pytest.raises(TypeError, match="anodic_first"):
            protocol_from_dict(
                {
                    "current_uA": 80,
                    "pulse_width_us": 200,
                    "frequency_hz": 130,
                    "train_duration_s": 1,
                    "anodic_first": object(),
                }
            )

        # TransientResult & analyse defensive branches.
        with pytest.raises(ValueError, match="current_uA"):
            transient.TransientResult(0.0, 200.0, 1e-3, -0.5, -0.8, 0.3, 0.0, 3, 1.0)
        with pytest.raises(ValueError, match="pulse_width_us"):
            transient.TransientResult(-100.0, 0.0, 1e-3, -0.5, -0.8, 0.3, 0.0, 3, 1.0)
        with pytest.raises(ValueError, match="area_cm2"):
            transient.TransientResult(-100.0, 200.0, 0.0, -0.5, -0.8, 0.3, 0.0, 3, 1.0)
        t = np.array([-10.0, 1.0, 2.0, 100.0])
        v = np.array([0.0, -0.5, -0.6, -0.8])
        with pytest.raises(ValueError, match="same shape"):
            transient.analyse(t, v[:3], current_uA=-100.0, pulse_width_us=200.0, area_cm2=1e-3)
        with pytest.raises(ValueError, match="at least 4"):
            transient.analyse(t[:3], v[:3], current_uA=-100.0, pulse_width_us=200.0, area_cm2=1e-3)
        with pytest.raises(ValueError, match="non-decreasing"):
            transient.analyse(
                np.array([0.0, 2.0, 1.0, 100.0]),
                v,
                current_uA=-100.0,
                pulse_width_us=200.0,
                area_cm2=1e-3,
            )
        with pytest.raises(ValueError, match="pulse_width_us"):
            transient.analyse(t, v, current_uA=-100.0, pulse_width_us=0.0, area_cm2=1e-3)
        with pytest.raises(ValueError, match="area_cm2"):
            transient.analyse(t, v, current_uA=-100.0, pulse_width_us=200.0, area_cm2=0.0)
        with pytest.raises(ValueError, match="pulse_start_us"):
            transient.analyse(
                t, v, current_uA=-100.0, pulse_width_us=200.0, area_cm2=1e-3, pulse_start_us=math.nan
            )
        with pytest.raises(ValueError, match="access_window_fraction"):
            transient.analyse(
                t,
                v,
                current_uA=-100.0,
                pulse_width_us=200.0,
                area_cm2=1e-3,
                access_window_fraction=1.5,
            )
        res_ok = transient.analyse(
            t, v, current_uA=-100.0, pulse_width_us=200.0, area_cm2=1e-3, pulse_start_us=0.0
        )
        with pytest.raises(ValueError, match="water_window_limit_V"):
            transient.charge_injection_limit_uC_cm2(res_ok, water_window_limit_V=math.nan)
        res_zero_pol = replace(res_ok, max_polarisation_V=0.0)
        with pytest.raises(ValueError, match="no polarisation"):
            transient.charge_injection_limit_uC_cm2(res_zero_pol, -0.6)
        # Anodic pulse polarity check succeeds toward positive rail.
        res_anodic = transient.analyse(
            t, -v, current_uA=+100.0, pulse_width_us=200.0, area_cm2=1e-3, pulse_start_us=0.0
        )
        assert transient.charge_injection_limit_uC_cm2(res_anodic, +0.8) > 0.0

        # Butterwick2007 defensive branches.
        assert butterwick2007.threshold_A_per_cm2(200.0, tissue="cam") > 0.0
        with pytest.raises(ValueError):
            butterwick2007.threshold_A_per_cm2(-10.0)
        with pytest.raises(ValueError):
            butterwick2007.threshold_A_per_cm2(200.0, n_pulses=cast(Any, math.inf))
        with pytest.raises(ValueError):
            butterwick2007.threshold_A_per_cm2(200.0, diameter_um=-1.0)
        with pytest.raises(ValueError):
            butterwick2007.threshold_A_per_cm2(200.0, exponent=math.nan)
        with pytest.raises(ValueError):
            butterwick2007.compare(-1.0, 200.0)

    def test_water_window_describe_and_extra_viz_branches(self) -> None:
        # Water window describe() with single-pulse return overshoot (both polarities).
        for anodic in (False, True):
            calc = SafetyCalculator(
                DiscElectrode(500.0, "Pt"),
                StimProtocol(
                    500.0, 200.0, 1.0, 0.001, anodic_first=anodic, charge_recovery_ratio=5.0
                ),
            )
            assessment = calc.assess()
            assert assessment.water_window is not None
            assert "return peak" in assessment.water_window.describe()

        # Thermal profile on large electrode auto-expands max_distance_um.
        big = DiscElectrode(15000.0, "Pt")
        with pytest.warns(thermal_mod.ThermalResolutionWarning):
            ax_r, _ax_t = plots.thermal_profile(1e-3, big.equivalent_radius_um)
        assert ax_r.get_xlim()[1] > big.equivalent_radius_um * 1e-3
        plt.close("all")

        # safety_summary with custom non-shipped material key.
        custom_mat = replace(get_material("Pt"), key="PtCustom")
        calc_custom = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0),
            material=custom_mat,
        )
        fig, _ = plots.safety_summary(calc_custom)
        plt.close(fig)


class TestReviewHardeningRegressions:
    """Regressions uncovered by adversarial review of the D1-D27 pre-push fixes."""

    @pytest.mark.parametrize("td", [1e14, 1e15, 1e16, math.inf])
    @pytest.mark.parametrize("ra,anodic", [(0.5, False), (1.5, False), (1.5, True)])
    @pytest.mark.parametrize("use_counter", [False, True])
    def test_d2_compliance_kink_near_cap_settles_without_crash(
        self, td: float, ra: float, anodic: bool, use_counter: bool
    ) -> None:
        e = DiscElectrode(500.0, "Pt")
        ce = DiscElectrode(500.0, "Pt") if use_counter else None
        sep = 2000.0 if use_counter else None
        cap = 0.8 if (anodic != (ra > 1.0)) else 0.6
        for ulps in (-1, 0, 1, 2):
            cv = cap + ulps * math.ulp(cap)
            p = StimProtocol(1e-15, 200.0, 130.0, td, anodic_first=anodic, charge_recovery_ratio=ra)
            res = compliance_mod.evaluate(
                e, p, compliance_V=cv, counter_electrode=ce, counter_separation_um=sep
            )
            ceil = res.max_current_uA
            assert math.isfinite(ceil) and ceil >= 0.0
            assert not (res.passes and ceil == 0.0)
            if ceil > 0.0:
                assert res.required_V_at(ceil) <= cv
                assert res.required_V_at(math.nextafter(ceil, math.inf)) > cv

    def test_d1_double_breach_summary_and_overshoot_validation(self) -> None:
        # When both leading and return peaks breach the water window, the summary must
        # name the peak whose headroom matches abs(result.headroom_V).
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(10000.0, 200.0, 1.0, 0.001, charge_recovery_ratio=5.0),
        )
        assessment = calc.assess()
        ww_chk = next(c for c in assessment.checks if c.name == "Water window")
        assert ww_chk.status is Status.FAIL
        assert ww_chk.summary.startswith("return-phase peak")
        assert assessment.water_window is not None
        assert assessment.water_window.return_peak_potential_V is not None
        assert f"{assessment.water_window.return_peak_potential_V:+.2f} V" in ww_chk.summary

        for bad in (float("nan"), math.inf, -0.5):
            with pytest.raises(ValueError, match="return_overshoot_fraction"):
                ww_mod.evaluate("Pt", 10.0, return_overshoot_fraction=bad)
        with pytest.raises(TypeError, match="return_overshoot_fraction"):
            ww_mod.evaluate("Pt", 10.0, return_overshoot_fraction=cast(Any, True))

    def test_d4_d5_asymmetric_return_width_warning_not_dropped(self) -> None:
        # Anodic-first Pt at r_a = 1.5 with a 10 us return phase (20x shorter than 200 us):
        # leading anodic (50 uC/cm^2) binds the ceiling, but the return phase's 20x width
        # mismatch must still surface as CAUTION rather than silent PASS.
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(
                10.0, 200.0, 10.0, 1.0,
                anodic_first=True,
                charge_recovery_ratio=1.5,
                return_phase_ratio=0.05,
            ),
        )
        cic_chk = next(c for c in calc.assess().checks if c.name == "Charge injection limit")
        assert cic_chk.status is Status.CAUTION
        assert "return phase:" in cic_chk.detail

    def test_d10_d20_material_typed_electrodes_audit_describe_and_provisionality(
        self, tmp_path: Path
    ) -> None:
        custom_pt = with_measured_cic(get_material("Pt"), np.float32(125.0), note="bench")
        custom_counter = with_measured_cic(get_material("SIROF"), np.float32(250.0), note="cnt")
        active = DiscElectrode(500.0, cast(Any, custom_pt))
        counter = DiscElectrode(500.0, cast(Any, custom_counter))
        assert "[Pt]" in active.describe() and "Material(" not in active.describe()

        calc = SafetyCalculator(
            active,
            StimProtocol(80.0, 200.0, 130.0, 1.0),
            compliance_V=10.0,
            counter_electrode=counter,
            counter_separation_um=2000.0,
        )
        rec = audit.record(calc)
        loaded = audit.load(rec.to_json())
        ok, diffs = audit.reproduces(loaded, calc)
        assert ok, f"reproduces failed on Material-typed electrodes: {diffs}"

        # Unverified counter alone marks compliance capacitance provisional.
        calc_cnt_only = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0),
            compliance_V=10.0,
            counter_electrode=counter,
            counter_separation_um=2000.0,
        )
        assert calc_cnt_only.assess().compliance.capacitance_provisional is True

        # current_limit_sweep title uses material key, not dataclass repr, and handles
        # unsorted current arrays cleanly.
        ax = plots.current_limit_sweep(
            active, StimProtocol(80.0, 200.0, 130.0, 1.0), [100.0, 1.0, 10.0]
        )
        assert ax.get_title() == "Amplitude limits, Pt"
        plt.close(ax.figure)

        # audit.load rejects non-dict/non-str field types cleanly with ValueError.
        raw = json.loads(rec.to_json())
        for key, bad_val in [("results", []), ("constants", []), ("digest", 123)]:
            with pytest.raises(ValueError):
                audit.load(json.dumps({**raw, key: bad_val}))

    def test_d13_read_batch_csv_handles_blank_compliance_while_rejecting_explicit_nan(
        self, tmp_path: Path
    ) -> None:
        csv_ok = tmp_path / "blank_comp.csv"
        csv_ok.write_text(
            "label,shape,diameter_um,outer_diameter_um,inner_diameter_um,material,"
            "current_uA,pulse_width_us,frequency_hz,train_duration_s,compliance_V\n"
            "set,disc,200,,,Pt,50,200,130,1,10.0\n"
            "blank,ring,,330,270,Pt,50,200,130,1,\n",
            encoding="utf-8",
        )
        frame = read_batch_csv(csv_ok, stop_on_error=True)
        assert list(frame["label"]) == ["set", "blank"]
        assert all(frame["status"] != "ERROR")

        csv_nan = tmp_path / "explicit_nan_comp.csv"
        csv_nan.write_text(
            "label,shape,diameter_um,material,current_uA,pulse_width_us,frequency_hz,"
            "train_duration_s,compliance_V\n"
            "ok,disc,100,Pt,80,200,130,1,10.0\n"
            "nan_cell,disc,100,Pt,80,200,130,1,nan\n",
            encoding="utf-8",
        )
        with pytest.warns(UserWarning, match="rows failed to build"):
            frame_nan = read_batch_csv(csv_nan)
        by_lbl = {r["label"]: r for _, r in frame_nan.iterrows()}
        assert by_lbl["ok"]["status"] != "ERROR"
        assert by_lbl["nan_cell"]["status"] == "ERROR"
        assert "compliance_V" in by_lbl["nan_cell"]["error"]

    def test_d15_pdf_over_recovery_uses_binding_polarity_and_shows_return_peak(
        self, tmp_path: Path
    ) -> None:
        if shutil.which("pdftotext") is None:
            pytest.skip("pdftotext not available")
        calc = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(100.0, 200.0, 1.0, 0.001, charge_recovery_ratio=5.0),
        )
        pdf_path = tmp_path / "ra5_prov.pdf"
        build_report(calc, pdf_path)
        text = subprocess.check_output(["pdftotext", str(pdf_path), "-"], text=True)
        assert "anodic-first 50-100 uC/cm2 applied" in text
        assert "return peak" in text

    def test_d22_fem_utf8_bom_comsol_units_and_exact_duplicate_columns(
        self, tmp_path: Path
    ) -> None:
        bom_csv = tmp_path / "bom.csv"
        bom_csv.write_bytes(
            b"\xef\xbb\xbf% Model: test.mph\n% x, y, z, V\n"
            b"0,0,0,1.0\n100,0,0,0.5\n0,100,0,0.5\n0,0,100,0.5\n"
        )
        assert load_field(bom_csv).points_um.shape == (4, 3)

        units_txt = tmp_path / "units.txt"
        units_txt.write_text(
            "% Model: test.mph\n% X (um)   Y (um)   Z (um)   V (V)\n"
            "0 0 0 1.0\n100 0 0 0.5\n0 100 0 0.5\n0 0 100 0.5\n",
            encoding="utf-8",
        )
        assert load_field(units_txt).points_um.shape == (4, 3)

        for name, body in (
            ("dup.csv", "x,x,y,z,V\n0,9,0,0,1\n1,9,0,0,1\n0,9,1,0,1\n0,9,0,1,1\n"),
            ("comsol_dup.csv", "% x, x, y, z, V\n0,9,0,0,1\n1,9,0,0,1\n0,9,1,0,1\n0,9,0,1,1\n"),
        ):
            p = tmp_path / name
            p.write_text(body, encoding="utf-8")
            with pytest.raises(ValueError, match="ambiguous"):
                load_field(p)

    def test_d8_d23_d24_d25_d26_hardening_guards(self) -> None:
        # D8: Shannon validate_k rejects bool.
        with pytest.raises(TypeError):
            shannon_mod.shannon_max_charge_uC(1e-2, cast(Any, True))

        # D23: Interval contains rejects bool; __pow__ accepts np.integer and guards overflow.
        with pytest.raises(TypeError):
            Interval(0.0, 2.0).contains(cast(Any, True))
        assert (Interval(1.0, 2.0) ** cast(Any, np.int64(2))) == Interval(1.0, 4.0)
        assert Interval(1e200, 2e200).square().high == math.inf

        # D24: Thermal rejects inf/nan cells_per_radius and bool scalars.
        with pytest.raises(ValueError, match="cells_per_radius"):
            thermal_mod.pennes_transient_sphere(
                1e-3, 500.0, np.array([1.0]), cells_per_radius=cast(Any, math.inf)
            )
        with pytest.raises(TypeError):
            thermal_mod.pennes_transient_sphere(
                cast(Any, True), 500.0, np.array([1.0])
            )
        with pytest.raises(TypeError):
            thermal_mod.pennes_steady_state_sphere(cast(Any, True), 500.0)
        with pytest.raises(TypeError):
            thermal_mod.resolved_tau(cast(Any, True))

        # D25: fit_weiss rejects non-finite inputs before LAPACK.
        with pytest.raises(ValueError, match="finite"):
            sd_mod.fit_weiss(np.array([100.0, math.nan, 400.0]), np.array([10.0, 5.0, 3.0]))
        with pytest.raises(ValueError, match="finite"):
            sd_mod.fit_weiss(np.array([100.0, 200.0, 400.0]), np.array([10.0, math.inf, 3.0]))

        # D26: TransientResult rejects non-finite potentials directly.
        with pytest.raises(ValueError, match="resting_potential_V"):
            transient.TransientResult(
                current_uA=-100.0,
                pulse_width_us=200.0,
                area_cm2=1e-3,
                access_voltage_V=-0.2,
                peak_potential_V=-0.5,
                max_polarisation_V=0.3,
                resting_potential_V=math.nan,
                samples_in_access_estimate=2,
                sample_interval_us=1.0,
            )

