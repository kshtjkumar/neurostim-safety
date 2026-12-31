"""Release-hardening regression tests (ledgers 22, 197, 198, 199)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest

from neurostim import (
    ArraySite,
    CylindricalBandElectrode,
    DiscElectrode,
    ElectrodeArray,
    HemisphericalElectrode,
    MicrowireElectrode,
    RectangularElectrode,
    RingElectrode,
    SafetyCalculator,
    SphericalElectrode,
    StimProtocol,
    audit,
)
from neurostim.geometry import arrays as arrays_mod
from neurostim.io.report import build_report
from neurostim.io.tabular import report_to_json
from neurostim.models import strength_duration as sd_mod
from neurostim.safety._limits import format_floor_places, format_limit


class TestNumpyScalarCoercion:
    """Ledger 198: NumPy scalar inputs coerce to builtin floats/bools everywhere."""

    def test_numpy_scalars_end_to_end_match_python_floats(self, tmp_path: Path) -> None:
        ring_np = RingElectrode(
            cast(Any, np.int64(330)),
            cast(Any, np.int64(270)),
            "Pt",
        )
        proto_np = StimProtocol(
            cast(Any, np.float32(80)),
            cast(Any, np.int32(200)),
            cast(Any, np.float64(130)),
            cast(Any, np.int64(1)),
            anodic_first=cast(Any, np.bool_(False)),
        )
        calc_np = SafetyCalculator(
            ring_np,
            proto_np,
            k=cast(Any, np.float32(1.5)),
            compliance_V=cast(Any, np.float32(7)),
        )

        ring_py = RingElectrode(330.0, 270.0, "Pt")
        proto_py = StimProtocol(80.0, 200.0, 130.0, 1.0, anodic_first=False)
        calc_py = SafetyCalculator(ring_py, proto_py, k=1.5, compliance_V=7.0)

        assert type(ring_np.outer_diameter_um) is float
        assert type(ring_np.inner_diameter_um) is float
        assert type(proto_np.current_uA) is float
        assert type(proto_np.pulse_width_us) is float
        assert type(proto_np.frequency_hz) is float
        assert type(proto_np.train_duration_s) is float
        assert type(proto_np.anodic_first) is bool
        assert type(calc_np.k) is float
        assert type(calc_np.compliance_V) is float

        assessment = calc_np.assess()
        assert all(type(c.provisional) is bool for c in assessment.checks)
        assert assessment.limiting_current_uA == calc_py.assess().limiting_current_uA
        assert type(assessment.limiting_current_uA) is float

        rec_np = audit.record(calc_np)
        rec_py = audit.record(calc_py)
        assert rec_np.digest == rec_py.digest
        assert rec_np.digest_matches
        rec_json = rec_np.to_json()
        assert json.loads(rec_json)["digest"] == rec_py.digest

        report_json = report_to_json(calc_np)
        parsed = json.loads(report_json)
        assert parsed["results"]["limiting_current_uA"] == calc_py.report()["limiting_current_uA"]

        pdf_path = build_report(calc_np, tmp_path / "r.pdf")
        assert pdf_path.is_file() and pdf_path.stat().st_size > 0

        assert format_limit(cast(Any, np.float32(7.12345))) == format_limit(
            float(np.float32(7.12345))
        )
        assert format_floor_places(cast(Any, np.float32(7.12345)), 3) == format_floor_places(
            float(np.float32(7.12345)), 3
        )

    def test_all_geometries_and_calculator_settings_coerce_numpy_scalars(self) -> None:
        disc = DiscElectrode(cast(Any, np.float32(200.0)), "Pt")
        rect = RectangularElectrode(cast(Any, np.int32(100)), cast(Any, np.int64(250)), "Pt")
        band = CylindricalBandElectrode(
            cast(Any, np.int64(1270)), cast(Any, np.float64(1500.0)), "PtIr"
        )
        wire = MicrowireElectrode(
            cast(Any, np.float32(50.0)),
            cast(Any, np.int32(100)),
            tip_shape="conical",
            cone_height_um=cast(Any, np.float64(40.0)),
        )
        sphere = SphericalElectrode(cast(Any, np.int64(300)), "Pt")
        hemi = HemisphericalElectrode(cast(Any, np.float32(300.0)), "Pt")
        site = ArraySite(
            disc,
            cast(Any, np.int32(10)),
            cast(Any, np.float32(20.5)),
            cast(Any, np.float64(-5.0)),
        )
        proto = StimProtocol(
            cast(Any, np.float32(50.0)),
            cast(Any, np.int32(200)),
            cast(Any, np.float64(130.0)),
            cast(Any, np.int64(1)),
            interphase_gap_us=cast(Any, np.float32(20.0)),
            anodic_first=cast(Any, np.bool_(True)),
            return_phase_ratio=cast(Any, np.float32(1.0)),
            charge_recovery_ratio=cast(Any, np.float64(1.0)),
            train_duty_cycle=cast(Any, np.float32(1.0)),
        )
        calc_counter = SafetyCalculator(
            disc,
            proto,
            k=cast(Any, np.float32(1.5)),
            tissue_conductivity_S_per_m=cast(Any, np.float32(0.35)),
            lead_resistance_ohm=cast(Any, np.int32(50)),
            compliance_V=cast(Any, np.float32(10.0)),
            resting_potential_V=cast(Any, np.float32(0.0)),
            capacitance_uF_cm2=cast(Any, np.float32(250.0)),
            counter_electrode=DiscElectrode(cast(Any, np.float32(400.0)), "Pt"),
            counter_separation_um=cast(Any, np.int64(2000)),
        )
        calc_measured = SafetyCalculator(
            disc,
            proto,
            measured_impedance_ohm=cast(Any, np.float64(1200.0)),
        )

        for val in (
            disc.diameter_um,
            rect.width_um,
            rect.length_um,
            band.diameter_um,
            band.height_um,
            wire.diameter_um,
            wire.exposed_length_um,
            wire.cone_height_um,
            sphere.diameter_um,
            hemi.diameter_um,
            site.x_um,
            site.y_um,
            site.z_um,
            proto.interphase_gap_us,
            proto.return_phase_ratio,
            proto.charge_recovery_ratio,
            proto.train_duty_cycle,
            calc_counter.tissue_conductivity_S_per_m,
            calc_counter.lead_resistance_ohm,
            calc_counter.compliance_V,
            calc_measured.measured_impedance_ohm,
            calc_counter.resting_potential_V,
            calc_counter.capacitance_uF_cm2,
            calc_counter.counter_separation_um,
        ):
            assert type(val) is float
        assert type(proto.anodic_first) is bool and proto.anodic_first is True
        assert calc_counter.assess().limiting_current_uA is not None
        assert calc_measured.assess().limiting_current_uA is not None

    def test_audit_numbers_as_floats_handles_numpy_scalars_and_bools(self) -> None:
        raw = {
            "flag": np.bool_(True),
            "py_flag": False,
            "i": np.int64(5),
            "f": np.float32(2.5),
            "nested": (np.int32(1), [np.bool_(False), np.float64(3.0)]),
        }
        out = audit._numbers_as_floats(raw)
        assert out["flag"] is True and type(out["flag"]) is bool
        assert out["py_flag"] is False and type(out["py_flag"]) is bool
        assert out["i"] == 5.0 and type(out["i"]) is float
        assert out["f"] == 2.5 and type(out["f"]) is float
        assert out["nested"][0] == 1.0 and type(out["nested"][0]) is float
        assert out["nested"][1][0] is False and type(out["nested"][1][0]) is bool
        assert out["nested"][1][1] == 3.0 and type(out["nested"][1][1]) is float
        json.dumps(out)

    @pytest.mark.parametrize("bad_bool", [True, False, np.bool_(True), np.bool_(False)])
    def test_bool_and_numpy_bool_rejected_on_numeric_fields(self, bad_bool: Any) -> None:
        with pytest.raises(TypeError):
            DiscElectrode(bad_bool)
        with pytest.raises(TypeError):
            RingElectrode(bad_bool, 100.0)
        with pytest.raises(TypeError):
            RingElectrode(200.0, bad_bool)
        with pytest.raises(TypeError):
            RectangularElectrode(bad_bool, 100.0)
        with pytest.raises(TypeError):
            CylindricalBandElectrode(bad_bool, 100.0)
        with pytest.raises(TypeError):
            MicrowireElectrode(bad_bool)
        with pytest.raises(TypeError):
            MicrowireElectrode(50.0, 10.0, "conical", cone_height_um=bad_bool)
        with pytest.raises(TypeError):
            SphericalElectrode(bad_bool)
        with pytest.raises(TypeError):
            HemisphericalElectrode(bad_bool)
        with pytest.raises(TypeError):
            ArraySite(DiscElectrode(100.0), x_um=bad_bool)
        with pytest.raises(TypeError):
            StimProtocol(bad_bool, 200.0, 130.0, 1.0)
        with pytest.raises(TypeError):
            SafetyCalculator(
                DiscElectrode(200.0),
                StimProtocol(50.0, 200.0, 130.0, 1.0),
                k=bad_bool,
            )
        with pytest.raises(TypeError):
            SafetyCalculator(
                DiscElectrode(200.0),
                StimProtocol(50.0, 200.0, 130.0, 1.0),
                compliance_V=bad_bool,
            )


class TestArraysDocstringHonesty:
    """Ledger 22: arrays.py does not overclaim multi-site safety modelling."""

    def test_module_docstring_states_field_superposition_and_no_array_safety(self) -> None:
        doc = " ".join((arrays_mod.__doc__ or "").split()).lower()
        assert "neurostim.models.field" in doc
        assert "superposition" in doc
        assert "not" in doc and "multi-site" in doc and "safety" in doc
        assert "positions matter for two things this package models" not in doc

    def test_total_area_docstring_warns_against_single_site_safety_checks(self) -> None:
        prop = ElectrodeArray.total_area_cm2
        doc = " ".join((prop.__doc__ or "").split()).lower()
        assert "do **not**" in doc or "do not" in doc
        assert "single-site safety checks" in doc
        assert "summed area" in doc


class TestStaleDocstringsAndMutationJudgements:
    """Ledgers 197 and 199: stale Lapicque prose removed and overflow premise fixed."""

    def test_strength_duration_docstrings_drop_stale_unweighted_figures(self) -> None:
        combined = " ".join(
            f"{sd_mod.StrengthDurationFit.__doc__} {sd_mod.fit_lapicque.__doc__}".split()
        )
        for stale in ("0.82", "0.85", "0.90"):
            assert stale not in combined
        assert "0.69-1.00" in combined
        assert "8x" in combined
        assert "under-cover" in combined
