"""Phase 4 -- provenance: every constant says where it came from, and whether it is confirmed.

The package's claim is traceable provenance. These tests pin the places where a constant's
origin or its verified flag was lost on the way to a result or a report.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import pytest

from neurostim import DiscElectrode, SafetyCalculator, StimProtocol, get_material
from neurostim.materials import MATERIALS, ChronicThreshold, MeasuredRange, with_measured_cic


class TestAMeasuredRangeRefusesBoundsThatAreNotNumbers:
    """Ledger 24. ``if self.high < self.low`` is False for NaN, so a NaN bound constructed,
    and ``with_measured_cic(Pt, 100, high=nan).cic_uC_cm2("optimistic")`` returned nan;
    ``high=inf`` returned inf; ``MeasuredRange(-5, 1).value("conservative")`` returned -5."""

    @pytest.mark.parametrize(
        ("low", "high"),
        [(1.0, math.nan), (math.nan, 1.0), (1.0, math.inf), (-5.0, 1.0), (0.0, 1.0)],
    )
    def test_a_bound_that_is_not_a_positive_finite_number_raises(self, low, high):
        with pytest.raises(ValueError, match="MeasuredRange"):
            MeasuredRange(low=low, high=high, units="uC/cm2", reference="user_measurement")

    @pytest.mark.parametrize("high", [math.nan, math.inf, -1.0])
    def test_with_measured_cic_checks_its_high_end_too(self, high):
        with pytest.raises(ValueError):
            with_measured_cic(get_material("Pt"), 100.0, high)

    @pytest.mark.parametrize(
        ("low", "high"), [(1.0, math.nan), (math.nan, 1.0), (1.0, math.inf), (-1.0, 1.0)]
    )
    def test_a_chronic_threshold_refuses_them_too(self, low, high):
        with pytest.raises(ValueError, match="ChronicThreshold"):
            ChronicThreshold(low, high, mechanism="x", reference="rose_robblee1990")

    def test_every_shipped_material_still_constructs(self):
        """The premise: no shipped range is non-finite or non-positive."""
        assert len(MATERIALS) == 9


class TestAChronicThresholdCarriesItsOwnVerifiedFlag:
    """Ledger 30. ``Material.verified`` rolled up the CIC and the water window but not the
    chronic threshold, which had no ``verified`` field at all. The flag now exists, rolls
    into ``Material.verified``, and reaches ``describe()``, the JSON and the PDF's
    provenance rows."""

    @staticmethod
    def _pt_with_unverified_threshold():
        pt = get_material("Pt")
        assert pt.verified and pt.chronic_threshold is not None  # the premise
        return replace(
            pt, chronic_threshold=replace(pt.chronic_threshold, verified=False)
        )

    def test_it_rolls_into_the_material(self):
        assert self._pt_with_unverified_threshold().verified is False

    def test_every_shipped_threshold_is_verified(self):
        for material in MATERIALS.values():
            if material.chronic_threshold is not None:
                assert material.chronic_threshold.verified is True, material.key
            assert material.verified is True, material.key

    def test_describe_says_provisional(self):
        threshold = self._pt_with_unverified_threshold().chronic_threshold
        assert "PROVISIONAL" in threshold.describe()
        shipped = get_material("Pt").chronic_threshold
        assert shipped is not None
        assert "PROVISIONAL" not in shipped.describe()

    def test_the_json_carries_each_constants_reference_and_flag(self):
        import json

        from neurostim.io.tabular import report_to_json

        protocol = StimProtocol(80.0, 200.0, 130.0, 1.0)
        payload = json.loads(
            report_to_json(
                SafetyCalculator(
                    DiscElectrode(100.0, "Pt"), protocol,
                    material=self._pt_with_unverified_threshold(),
                )
            )
        )
        provenance = payload["provenance"]
        assert provenance["material_verified"] is False
        # C4.4 (ledger 59) added peer_reviewed and note to each entry.
        assert {k: provenance["chronic_threshold"][k] for k in (
            "reference", "verified", "inherited_from", "peer_reviewed"
        )} == {
            "reference": "rose_robblee1990", "verified": False, "inherited_from": None,
            "peer_reviewed": True,
        }
        assert provenance["cic"]["verified"] is True
        clean = json.loads(
            report_to_json(SafetyCalculator(DiscElectrode(100.0, "Pt"), protocol))
        )["provenance"]
        assert clean["material_verified"] is True
        assert clean["chronic_threshold"]["verified"] is True

    def test_the_pdf_provenance_rows_include_the_threshold(self):
        from neurostim.io.report import _provenance_rows

        protocol = StimProtocol(80.0, 200.0, 130.0, 1.0)
        calc = SafetyCalculator(
            DiscElectrode(100.0, "Pt"), protocol, material=self._pt_with_unverified_threshold()
        )
        rows = dict(_provenance_rows(calc, calc.assess()))
        assert "rose_robblee1990" in rows["Chronic degradation threshold"]
        assert "PROVISIONAL" in rows["Chronic degradation threshold"]
        clean = SafetyCalculator(DiscElectrode(100.0, "Pt"), protocol)
        clean_rows = dict(_provenance_rows(clean, clean.assess()))
        assert "PROVISIONAL" not in clean_rows["Chronic degradation threshold"]
        titanium = SafetyCalculator(DiscElectrode(100.0, "TiN"), protocol)
        assert "no chronic threshold on record" in dict(
            _provenance_rows(titanium, titanium.assess())
        )["Chronic degradation threshold"]


class TestAUserMeasurementInheritsOnlyWhatItSays:
    """Ledger 25, by user decision option (c). ``with_measured_cic`` replaced only the CIC,
    so the base material's water window, chronic threshold and note survived and were
    presented as the user material's own: "[PASS] Chronic degradation: ... below the 20
    uC/cm^2 platinum dissolution threshold (platinum dissolution, rose_robblee1990)".

    Dropping them would satisfy the letter of the plan's first test ("absence of
    rose_robblee1990") but remove the platinum dissolution limit, the less conservative
    direction. So they are kept by default, labelled as inherited, and never presented as
    the user material's own. Keyword arguments replace or drop each one, and a drop is
    recorded where the limit goes missing.
    """

    PROTOCOL = StimProtocol(80.0, 200.0, 130.0, 1.0)
    LABEL = "not measured on this electrode"

    def _assess(self, material):
        return SafetyCalculator(DiscElectrode(100.0, "Pt"), self.PROTOCOL, material=material).assess()

    def test_by_default_the_published_limits_stay_in_force_labelled_inherited(self):
        user = with_measured_cic(get_material("Pt"), 100.0)
        assert user.chronic_threshold is not None and user.water_window is not None
        assert user.chronic_threshold.reference == "rose_robblee1990"
        assert user.chronic_threshold.inherited_from == "Platinum"
        assert user.water_window.inherited_from == "Platinum"
        assert user.chronic_threshold.verified is True  # the label carries the caveat
        assert (
            "published for Platinum (rose_robblee1990), not measured on this electrode"
            in user.chronic_threshold.describe()
        )
        assert (
            "published for Platinum (cogan2008), not measured on this electrode"
            in user.water_window.describe()
        )
        assert user.note.startswith("User-measured charge-injection limit on Platinum")

        chronic = next(
            c for c in self._assess(user).checks if c.name == "Chronic degradation"
        )
        assert chronic.status.value != "NOT_EVALUATED"  # the Pt dissolution limit applies
        assert self.LABEL in chronic.summary

    def test_a_published_reference_is_never_presented_as_the_users_own(self):
        """Every line of every render that names an inherited reference carries the label."""
        import json

        from neurostim.io.report import _provenance_rows
        from neurostim.io.tabular import report_to_json

        user = with_measured_cic(get_material("Pt"), 100.0)
        calc = SafetyCalculator(DiscElectrode(100.0, "Pt"), self.PROTOCOL, material=user)
        assessment = calc.assess()
        texts = assessment.describe().splitlines()
        texts += [f"{k}: {v}" for k, v in _provenance_rows(calc, assessment)]
        texts += [c.summary for c in assessment.checks]
        named = [line for line in texts if "rose_robblee1990" in line or "cogan2008" in line]
        assert named, "the premise: the inherited references are rendered"
        assert all(self.LABEL in line for line in named), [
            line for line in named if self.LABEL not in line
        ]
        provenance = json.loads(report_to_json(calc))["provenance"]
        assert provenance["chronic_threshold"]["inherited_from"] == "Platinum"
        assert provenance["water_window"]["inherited_from"] == "Platinum"
        assert provenance["cic"]["inherited_from"] is None

    def test_a_replaced_constant_is_the_users_and_cites_the_user(self):
        user = with_measured_cic(
            get_material("Pt"), 100.0, chronic_threshold=(10.0, 30.0),
            water_window=(-0.5, 0.7),
        )
        assert user.chronic_threshold is not None and user.water_window is not None
        assert user.chronic_threshold.reference == "user_measurement"
        assert user.chronic_threshold.verified is False
        assert user.chronic_threshold.inherited_from == ""
        assert (user.chronic_threshold.low_uC_cm2, user.chronic_threshold.high_uC_cm2) == (10.0, 30.0)
        assert user.water_window.reference == "user_measurement"
        assert (user.water_window.cathodic_V, user.water_window.anodic_V) == (-0.5, 0.7)
        assert "rose_robblee1990" not in user.chronic_threshold.describe()
        chronic = next(
            c for c in self._assess(user).checks if c.name == "Chronic degradation"
        )
        # 80 uA x 200 us on a 100 um disc is 203.7 uC/cm^2, past the user's 30.
        assert chronic.status.value == "FAIL"
        assert "30 uC/cm^2" in chronic.summary

    @pytest.mark.parametrize(
        ("keyword", "check", "phrase"),
        [
            ("chronic_threshold", "Chronic degradation", "chronic threshold"),
            ("water_window", "Water window", "water window"),
        ],
    )
    def test_a_dropped_constant_is_recorded_where_the_limit_goes_missing(
        self, keyword, check, phrase
    ):
        dropped: dict[str, Any] = {keyword: None}
        user = with_measured_cic(get_material("Pt"), 100.0, **dropped)
        assert getattr(user, keyword) is None
        assessment = self._assess(user)
        result = next(c for c in assessment.checks if c.name == check)
        assert result.status.value == "NOT_EVALUATED"
        assert f"{phrase} was dropped" in result.summary
        assert assessment.limits_incomplete is True
        assert check in assessment.limits_incomplete_note()
        assert f"{phrase} was dropped" in assessment.limits_incomplete_note()

    def test_no_shipped_constant_is_marked_inherited(self):
        for material in MATERIALS.values():
            assert material.dropped == ()
            for constant in (material.water_window, material.chronic_threshold):
                if constant is not None:
                    assert constant.inherited_from == "", material.key


class TestTheWindowSeedReadsTheWindowItIsGiven:
    """Ledger 150, found at C4.1b. The water-window seed looked the material up by key
    (``max_charge_density_in_window_uC_cm2(result.material_key, ...)``), so a Material
    instance with its own window -- ``replace(Pt, water_window=...)``, or since C4.1b
    ``with_measured_cic(..., water_window=(c, a))`` -- was seeded from the shipped window,
    far from its own boundary, and ``assess()`` raised ``LimitDidNotSettle``."""

    @pytest.mark.parametrize("window", [(-0.5, 0.7), (-0.3, 0.9), (-0.9, 0.2)])
    @pytest.mark.parametrize("anodic_first", [False, True])
    def test_a_material_with_its_own_window_assesses_on_its_boundary(self, window, anodic_first):
        from neurostim.materials import WaterWindow
        from neurostim.safety import assessment as assessment_mod

        cathodic_V, anodic_V = window
        material = replace(
            get_material("Pt"),
            water_window=WaterWindow(cathodic_V, anodic_V, reference="cogan2008"),
        )
        calc = SafetyCalculator(
            DiscElectrode(100.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0, anodic_first=anodic_first),
            material=material,
        )
        assessment = calc.assess()
        ceiling = next(c for c in assessment.checks if c.name == "Water window").ceiling_uA
        search = assessment_mod._water_window_search(
            assessment.water_window, calc.p, calc.e.area_cm2
        )
        assert search.passes(ceiling)
        assert not search.passes(math.nextafter(ceiling, math.inf))


class TestAnUnverifiedLimitMarksEverythingDerivedFromIt:
    """Ledgers 19 and 60 (T7). An unverified ``with_measured_cic`` value sets the interfacial
    capacitance, and through it the water-window excursion, the peak potential and the
    compliance polarisation. Raising the user CIC 100 -> 500 uC/cm^2 moved C 250 -> 833 and
    loosened the water window, and only the Charge injection row said PROVISIONAL.

    Asserted by dependency, not by a list: every limit-bearing check whose ceiling moves
    when only the unverified number moves must be provisional.
    """

    PROTOCOL = StimProtocol(80.0, 200.0, 130.0, 1.0)

    def _assess(self, cic, protocol=None, **kwargs):
        return SafetyCalculator(
            DiscElectrode(100.0, "Pt"), protocol or self.PROTOCOL,
            material=with_measured_cic(get_material("Pt"), cic), compliance_V=10.0, **kwargs,
        ).assess()

    @pytest.mark.parametrize(
        "protocol",
        [
            StimProtocol(80.0, 200.0, 130.0, 1.0),
            StimProtocol(20.0, 200.0, 130.0, 1.0, anodic_first=True),
            StimProtocol(20.0, 200.0, 130.0, 1.0, charge_recovery_ratio=0.9),
        ],
    )
    def test_every_check_that_depends_on_the_unverified_number_is_provisional(self, protocol):
        low, high = self._assess(100.0, protocol), self._assess(500.0, protocol)
        dependent = [
            a.name for a, b in zip(low.checks, high.checks, strict=True)
            if a.ceiling_uA != b.ceiling_uA
        ]
        assert "Water window" in dependent and "Compliance voltage" in dependent
        for assessment in (low, high):
            flags = {c.name: c.provisional for c in assessment.checks}
            assert all(flags[name] for name in dependent), (dependent, flags)

    def test_the_water_window_detail_says_so(self):
        text = self._assess(500.0).water_window.describe()
        assert "PROVISIONAL" in text
        assert "PROVISIONAL" not in SafetyCalculator(
            DiscElectrode(100.0, "Pt"), self.PROTOCOL
        ).assess().water_window.describe()

    def test_the_compliance_detail_says_so(self):
        assert "PROVISIONAL" in self._assess(500.0).compliance.describe()

    def test_the_pdf_rows_derived_from_it_say_so(self):
        from neurostim.io.report import _computed_rows, _provenance_rows

        calc = SafetyCalculator(
            DiscElectrode(100.0, "Pt"), self.PROTOCOL,
            material=with_measured_cic(get_material("Pt"), 62.0), compliance_V=10.0,
        )
        assessment = calc.assess()
        provenance = dict(_provenance_rows(calc, assessment))
        computed = dict(_computed_rows(calc, assessment))
        assert "PROVISIONAL" in provenance["Interface model"]
        assert "unverified" in provenance["Water window"]
        assert "PROVISIONAL" in computed["Peak electrode potential"]
        assert "PROVISIONAL" in computed["Required compliance"]

    def test_a_measured_capacitance_is_labelled_measured_not_derived(self):
        """The interface line said "derived from the material's own CIC" whatever the
        caller passed."""
        result = SafetyCalculator(
            DiscElectrode(100.0, "Pt"), self.PROTOCOL, capacitance_uF_cm2=300.0
        ).assess().water_window
        assert "derived" not in result.interface_model
        assert "supplied" in result.interface_model

    def test_shipped_materials_carry_no_such_flag(self):
        for key in ("Pt", "SIROF", "TiN"):
            assessment = SafetyCalculator(
                DiscElectrode(100.0, key), self.PROTOCOL, compliance_V=10.0
            ).assess()
            assert "PROVISIONAL" not in assessment.water_window.interface_model

    def test_an_unverified_chronic_threshold_makes_its_check_provisional(self):
        """Ledger 30 gave the threshold a flag; the check now reads it."""
        pt = get_material("Pt")
        assert pt.chronic_threshold is not None
        material = replace(pt, chronic_threshold=replace(pt.chronic_threshold, verified=False))
        assessment = SafetyCalculator(
            DiscElectrode(100.0, "Pt"), self.PROTOCOL, material=material
        ).assess()
        chronic = next(c for c in assessment.checks if c.name == "Chronic degradation")
        assert chronic.provisional is True


class TestADriftBoundLimitIsProvisional:
    """Ledger 118 (Phase 2 review F16). A Water window limit set by the drift clause rests
    on a no-leak capacitor the code itself calls a lower bound; Merrill 2005 sec 2.4
    describes imbalanced trains reaching a steady state. It was not flagged."""

    def test_drift_binding_is_provisional_and_says_no_leak_bound(self):
        assessment = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 1.0, charge_recovery_ratio=0.9),
        ).assess()
        window = next(c for c in assessment.checks if c.name == "Water window")
        balanced = next(
            c for c in SafetyCalculator(
                DiscElectrode(500.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 1.0)
            ).assess().checks if c.name == "Water window"
        )
        assert window.ceiling_uA < balanced.ceiling_uA  # the premise: the drift binds
        assert window.provisional is True
        assert "no-leak bound" in window.summary
        assert balanced.provisional is False

    def test_an_unbalanced_train_whose_peak_binds_is_not_marked_for_the_drift(self):
        """Drift participates but does not bind: a short over-recovering train heads for the
        far edge with nothing riding on it. (Under-recovery spends the riding charge first,
        ledger 105, so its drift term binds even for a very short train.)"""
        assessment = SafetyCalculator(
            DiscElectrode(500.0, "Pt"),
            StimProtocol(80.0, 200.0, 130.0, 0.01, charge_recovery_ratio=1.001),
        ).assess()
        window = next(c for c in assessment.checks if c.name == "Water window")
        balanced = next(
            c for c in SafetyCalculator(
                DiscElectrode(500.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 0.01)
            ).assess().checks if c.name == "Water window"
        )
        assert window.ceiling_uA == balanced.ceiling_uA  # the premise: the peak binds
        assert window.provisional is False
        assert "no-leak bound" not in window.summary


class TestAProvisionalBindingLimitIsMarkedWhereTheLimitIsShown:
    """Ledger 128 (Phase 3 review H2). ``Check.provisional`` reached only the JSON checks
    list. When a provisional check binds -- dbs_3389 at 3000 uA / 60 us / 130 Hz, 10 V,
    where Shannon binds and is provisional -- describe(), the PDF header, the GUI headline
    and the figure showed the limiting current with no caveat."""

    @staticmethod
    def _calc(current=3000.0):
        from neurostim.electrodes import electrode

        return SafetyCalculator(
            electrode("dbs_3389"), StimProtocol(current, 60.0, 130.0, 1.0), compliance_V=10.0
        )

    def test_the_premise(self):
        assessment = self._calc().assess()
        binding = next(c for c in assessment.checks if c.name == assessment.limiting_mechanism)
        assert binding.provisional is True
        assert assessment.limiting_current_uA is not None

    def test_every_headline_surface_says_provisional(self):
        pytest.importorskip("PyQt6.QtWidgets", exc_type=ImportError)  # ledger 175
        from neurostim.gui.app import headline_text
        from neurostim.io.report import _headline_html

        calc = self._calc()
        assessment = calc.assess()
        note = assessment.provisional_limit_note()
        assert note.startswith("PROVISIONAL")
        assert "Shannon criterion" in note
        # The headline block: the "Limiting current" line and its indented lines.
        lines = assessment.describe().splitlines()
        start = next(i for i, line in enumerate(lines) if line.startswith("Limiting current:"))
        block = [lines[start]]
        for line in lines[start + 1:]:
            if not line.startswith("  "):
                break
            block.append(line)
        assert any(note in line for line in block)
        assert "PROVISIONAL" in headline_text(assessment)
        assert "PROVISIONAL" in _headline_html(assessment)

    def test_the_figure_annotation_says_provisional(self):
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        from neurostim.viz.plots import safety_summary

        fig, _ = safety_summary(self._calc())
        texts = [t.get_text() for t in fig.findobj(matplotlib.text.Text)]
        plt.close(fig)
        assert any("binding limit" in t and "provisional" in t.lower() for t in texts)

    def test_a_non_provisional_binding_limit_is_not_marked(self):
        pytest.importorskip("PyQt6.QtWidgets", exc_type=ImportError)  # ledger 175
        from neurostim.gui.app import headline_text

        assessment = SafetyCalculator(
            DiscElectrode(100.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 1.0), compliance_V=10.0
        ).assess()
        binding = next(c for c in assessment.checks if c.name == assessment.limiting_mechanism)
        assert binding.provisional is False  # the premise
        assert assessment.provisional_limit_note() == ""
        assert "PROVISIONAL" not in headline_text(assessment)

    def test_the_monotonicity_caps_binder_is_read_when_the_cap_binds(self):
        """The inherited limit is the biphasic counterpart's; its binder's flag is the one
        that applies."""
        from dataclasses import replace as dc_replace

        calc = self._calc()
        mono = SafetyCalculator(
            calc.e, dc_replace(calc.p, waveform="monophasic"), compliance_V=10.0
        ).assess()
        if mono.monotonicity_capped:
            assert mono.limit_is_provisional == mono.biphasic_provisional
        assert isinstance(mono.biphasic_provisional, bool)


SETTINGS_KEYS = {
    "k": "shannon_k", "policy": "cic_policy", "medium": "medium",
    "tissue_conductivity_S_per_m": "tissue_conductivity_S_per_m",
    "lead_resistance_ohm": "lead_resistance_ohm", "compliance_V": "compliance_V",
    "measured_impedance_ohm": "measured_impedance_ohm",
    "resting_potential_V": "resting_potential_V", "capacitance_uF_cm2": "capacitance_uF_cm2",
    "counter_electrode": "counter_electrode", "counter_separation_um": "counter_separation_um",
}


class TestTheReportsCarryEverySettingAndTheirOwnProvenance:
    """Ledgers 54, 59 and 126. The PDF recorded no package version, no digest and 4 of the
    11 settings, so two reports that differed only in resting_potential_V (0.0 against
    0.35) rendered identical settings with different peak potentials. report_to_json kept
    4 settings, no version, and none of the provenance flags the PDF carries. Neither
    carried the counter electrode."""

    def _calc(self, **kwargs):
        return SafetyCalculator(
            DiscElectrode(200.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 1.0), **kwargs
        )

    def test_every_calculator_argument_has_a_settings_key(self):
        """Against the live signature, not a list: a setting added later without a
        settings key fails here."""
        import inspect

        parameters = set(inspect.signature(SafetyCalculator.__init__).parameters)
        recorded_elsewhere = {"self", "electrode", "protocol", "material"}
        assert parameters - recorded_elsewhere == set(SETTINGS_KEYS)

    def test_the_json_settings_are_complete_and_carry_the_counter(self):
        import json

        from neurostim.io.tabular import report_to_json

        counter = DiscElectrode(900.0, "Pt")
        payload = json.loads(report_to_json(self._calc(
            compliance_V=10.0, resting_potential_V=0.35, lead_resistance_ohm=2000.0,
            counter_electrode=counter, counter_separation_um=20000.0,
        )))
        settings = payload["settings"]
        assert set(settings) == set(SETTINGS_KEYS.values())
        assert settings["resting_potential_V"] == 0.35
        assert settings["lead_resistance_ohm"] == 2000.0
        assert settings["counter_electrode"]["diameter_um"] == 900.0
        assert settings["counter_separation_um"] == 20000.0
        assert json.loads(report_to_json(self._calc()))["settings"]["counter_electrode"] is None

    def test_the_json_carries_the_version_and_every_provenance_flag(self):
        import json

        from neurostim import __version__
        from neurostim.io.tabular import report_to_json

        user = with_measured_cic(get_material("Pt"), 62.0, note="EIS batch 2026-03")
        payload = json.loads(report_to_json(self._calc(material=user)))
        assert payload["package_version"] == __version__
        cic = payload["provenance"]["cic"]
        assert cic == {
            "reference": "user_measurement", "verified": False, "inherited_from": None,
            "peer_reviewed": False, "note": "EIS batch 2026-03",
        }
        published = json.loads(report_to_json(self._calc()))["provenance"]["cic"]
        assert published["peer_reviewed"] is True
        assert published["reference"] == "rose_robblee1990"

    def test_two_pdfs_that_differ_only_in_a_setting_render_different_settings(self):
        from neurostim.io.report import _reproducibility_rows, _settings_rows

        for field, (a, b) in {
            "resting_potential_V": (0.0, 0.35),
            "lead_resistance_ohm": (0.0, 2000.0),
            "medium": ("saline", "in_vivo"),
            "measured_impedance_ohm": (None, 5000.0),
        }.items():
            first, second = self._calc(**{field: a}), self._calc(**{field: b})
            assert _settings_rows(first) != _settings_rows(second), field
            assert dict(_reproducibility_rows(first))["Digest"] != dict(
                _reproducibility_rows(second)
            )["Digest"], field

    def test_the_pdf_names_the_version_the_digest_and_the_counter(self):
        from neurostim import __version__, audit
        from neurostim.io.report import _reproducibility_rows, _settings_rows

        calc = self._calc(
            compliance_V=10.0, counter_electrode=DiscElectrode(900.0, "Pt"),
            counter_separation_um=20000.0,
        )
        rows = dict(_reproducibility_rows(calc))
        assert rows["Package version"] == __version__
        assert rows["Digest"] == audit.record(calc).digest
        settings = dict(_settings_rows(calc))
        assert "900" in settings["Counter electrode"]
        assert "20000" in settings["Counter electrode"]


class TestTheAuditRecordIsStrictJSON:
    """Ledgers 149 and 126. ``AuditRecord.to_json`` wrote ``Infinity`` for a continuous train,
    the invalid JSON C3.20 removed from report_to_json, and its settings had no counter.
    The digest must stay reproducible: a stored record's digest is computed over the same
    canonical payload as before, and a record with no counter has the same settings keys."""

    @staticmethod
    def _refuse(constant):
        raise ValueError(f"non-JSON constant {constant}")

    def _calc(self, train=math.inf, **kwargs):
        return SafetyCalculator(
            DiscElectrode(200.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, train), **kwargs
        )

    def test_a_continuous_record_is_strict_and_loads_back(self):
        import json

        from neurostim import audit

        record = audit.record(self._calc())
        text = record.to_json()
        payload = json.loads(text, parse_constant=self._refuse)
        assert payload["protocol"]["train_duration_s"] is None
        assert "continuous" in payload["null_reasons"]["protocol.train_duration_s"]
        loaded = audit.load(text)
        assert loaded.protocol["train_duration_s"] == math.inf
        assert loaded.digest_matches
        assert loaded.digest == record.digest
        assert audit.reproduces(loaded, self._calc())[0]

    def test_a_record_written_before_the_change_still_loads_and_matches(self):
        """The old form wrote Infinity; Python's json reads it back."""
        import json
        from dataclasses import asdict

        from neurostim import audit

        record = audit.record(self._calc())
        old_text = json.dumps(asdict(record), indent=2, default=str)
        assert "Infinity" in old_text  # the premise: the old form
        loaded = audit.load(old_text)
        assert loaded.digest_matches
        assert audit.reproduces(loaded, self._calc())[0]

    def test_without_a_counter_the_settings_keys_are_unchanged(self):
        """So a stored no-counter record's digest still reproduces."""
        from neurostim import audit

        settings = audit.record(self._calc(train=1.0)).settings
        assert set(settings) == {
            "shannon_k", "cic_policy", "medium", "tissue_conductivity_S_per_m",
            "lead_resistance_ohm", "compliance_V", "measured_impedance_ohm",
            "resting_potential_V", "capacitance_uF_cm2",
        }

    def test_with_a_counter_the_record_carries_it(self):
        from neurostim import audit

        with_counter = audit.record(self._calc(
            train=1.0, counter_electrode=DiscElectrode(900.0, "Pt"),
            counter_separation_um=20000.0,
        ))
        assert with_counter.settings["counter_electrode"]["diameter_um"] == 900.0
        assert with_counter.settings["counter_separation_um"] == 20000.0
        assert with_counter.digest != audit.record(self._calc(train=1.0)).digest


class TestTheDigestCoversEveryConditionAndOldRecordsStillVerify:
    """Ledger 77/S-10 (literature audit F-40), user decision (ii). The digest's constants were
    low/high/units/reference/pulse width only: the verified flag, area basis, waveform,
    bias, medium, temperature, measured area, polarity sub-ranges and recommended policy
    were outside it. They join under a versioned payload, so a record made before keeps
    computing, and verifying, the old way."""

    V2_FIELDS = {
        "cic_verified", "cic_area_basis", "cic_waveform", "cic_bias", "cic_medium",
        "cic_temperature_C", "cic_measured_area_cm2", "cic_anodic_first_range",
        "cic_cathodic_first_range", "cic_recommended_policy",
    }

    def _calc(self, material=None):
        kwargs = {} if material is None else {"material": material}
        return SafetyCalculator(
            DiscElectrode(200.0, "Pt"), StimProtocol(80.0, 200.0, 130.0, 1.0), **kwargs
        )

    def test_a_new_record_digests_the_conditions(self):
        from neurostim import audit

        record = audit.record(self._calc())
        # G12, changed at C4b.1 (ledger 155): record() now writes version 3, which keeps
        # version 2's conditions and adds the answer and the model constants. G12 again
        # (C5.0, ledger 160): version 4 adds the interval and the by-kind table. G12 again
        # (C8b.4, ledger 195): version 5 hashes version 4's payload with numbers as floats.
        # G12 again (pre-push audit D20): version 6 adds water_window and chronic_threshold
        # provenance flags under constants_v6 while keeping v1-v5 historical records valid.
        assert record.payload_version == 6
        assert set(record.constants_v2) == self.V2_FIELDS
        assert "constants_v2" in record.payload()
        assert record.digest_matches

    def test_a_condition_outside_the_old_digest_now_moves_it(self):
        """The verified flag alone differs; the old payload could not see it."""
        from neurostim import audit

        pt = get_material("Pt")
        unverified = replace(pt, cic=replace(pt.cic, verified=False))
        first, second = audit.record(self._calc()), audit.record(self._calc(unverified))
        assert first.constants == second.constants  # the premise: v1 constants agree
        assert first.digest != second.digest

    def test_an_old_format_record_still_verifies_and_reproduces(self):
        """A record as written before the change: no payload_version, no constants_v2."""
        import json
        from dataclasses import asdict

        from neurostim import audit

        fresh = audit.record(self._calc(), payload_version=1)
        body = asdict(fresh)
        body.pop("payload_version")
        body.pop("constants_v2")
        old_text = json.dumps(body)
        loaded = audit.load(old_text)
        assert loaded.payload_version == 1
        assert loaded.digest_matches
        assert audit.reproduces(loaded, self._calc())[0]
        assert "constants_v2" not in loaded.payload()


class TestTheDigestCoversTheAnswerAndTheModel:
    """Ledger 155 (Phase 4 review M1), C4b.1. A record made at c89fdf4 of a 500 um Pt disc
    in vivo, limiting current 70.12483601762932 uA, "reproduced" at 507ab91 as (True, [])
    though the answer had moved to 112.84456370652995 uA (C4.5). The digest covered inputs
    and base material constants only: not the results, not the model constants."""

    FIXTURE = "fixtures/audit_c89fdf4_pt500_in_vivo.json"

    @staticmethod
    def _pt500_in_vivo():
        return SafetyCalculator(
            DiscElectrode(500, "Pt"), StimProtocol(50, 200, 130, 1), medium="in_vivo"
        )

    def _old(self):
        from pathlib import Path

        from neurostim import audit

        return audit.load((Path(__file__).parent / self.FIXTURE).read_text())

    def test_the_reviewers_record_loads_and_still_verifies(self):
        old = self._old()
        assert old.payload_version == 1
        assert old.package_version == "0.15.0"
        assert old.digest_matches
        assert old.results["limiting_current_uA"] == 70.12483601762932

    def test_the_reviewers_record_no_longer_reproduces_and_names_the_limit(self):
        from neurostim import audit

        ok, diffs = audit.reproduces(self._old(), self._pt500_in_vivo())
        assert not ok
        assert (
            # G12 (C4b.2, ledger 156): the answer moved again, to Leung's 35/3.84.
            "results.limiting_current_uA: 70.12483601762932 -> 107.71174812307864" in diffs
        )

    def test_a_new_record_digests_the_answer_and_the_model_constants(self):
        from neurostim import audit

        rec = audit.record(self._pt500_in_vivo())
        body = rec.payload()
        # G12 (C5.0, ledger 160): version 4. G12 (C8b.4, ledger 195): version 5, the
        # same payload with its numbers hashed as floats. G12 (pre-push audit D20):
        # version 6 adds water_window and chronic_threshold provenance under constants_v6.
        assert rec.payload_version == 6
        answer = body["answer"]
        # G12 (C4b.2, ledger 156): 112.84456370652995 at 8.7x, 107.71174812307864 at 35/3.84.
        assert answer["limiting_current_uA"] == 107.71174812307864
        assert answer["limiting_mechanism"] == "Charge injection limit"
        checks = answer["checks"]
        assert checks["Charge injection limit"]["ceiling_uA"] == 107.71174812307864
        assert set(checks) == {c.name for c in self._pt500_in_vivo().assess().checks}
        assert {"status", "ceiling_uA", "provisional"} == set(checks["Shannon criterion"])
        assert set(body["model_constants"]) == set(audit.MODEL_CONSTANT_MODULES)
        # Tampering with the stored answer breaks the digest.
        forged = replace(rec, answer={**rec.answer, "limiting_current_uA": 1.0})
        assert not forged.digest_matches

    def test_a_moved_model_constant_fails_and_names_its_module(self, monkeypatch):
        from neurostim import audit
        from neurostim.data import butterwick2007

        rec = audit.record(self._pt500_in_vivo())
        monkeypatch.setattr(butterwick2007, "PREPARATION", "moved")
        ok, diffs = audit.reproduces(rec, self._pt500_in_vivo())
        assert not ok
        assert any(d.startswith("model_constants.neurostim.data.butterwick2007:") for d in diffs)

    def test_a_moved_answer_fails_even_when_every_constant_agrees(self, monkeypatch):
        from neurostim import audit
        from neurostim.safety import assessment

        rec = audit.record(self._pt500_in_vivo())
        real = assessment.SafetyCalculator.report

        def shifted(self):
            out = real(self)
            return {**out, "status": "FAIL"}

        monkeypatch.setattr(assessment.SafetyCalculator, "report", shifted)
        ok, diffs = audit.reproduces(rec, self._pt500_in_vivo())
        assert not ok
        assert any(d.startswith("results.status:") for d in diffs)

    def test_the_same_answer_under_another_version_still_reproduces(self):
        """The version is recorded, and a version difference alone is not a failure: the
        inputs, the constants, the model constants and the answer all agree."""
        from neurostim import audit

        rec = audit.record(self._pt500_in_vivo())
        older = replace(rec, package_version="0.0.1")
        assert older.package_version != rec.package_version
        older = replace(older, digest=older.compute_digest())
        assert audit.reproduces(older, self._pt500_in_vivo()) == (True, [])

    def test_the_model_modules_cover_every_data_module_the_checks_read(self):
        import importlib
        import pkgutil
        import types

        import neurostim.safety
        from neurostim import audit

        referenced = set()
        for info in pkgutil.iter_modules(neurostim.safety.__path__):
            module = importlib.import_module(f"neurostim.safety.{info.name}")
            for value in vars(module).values():
                if isinstance(value, types.ModuleType) and value.__name__.startswith(
                    "neurostim.data."
                ):
                    referenced.add(value.__name__)
        assert referenced
        assert referenced <= set(audit.MODEL_CONSTANT_MODULES)

    def test_every_model_constant_canonicalises(self):
        from neurostim import audit

        hashes = audit.model_constants()
        assert all(len(h) == 64 for h in hashes.values())
        assert hashes == audit.model_constants()

    def test_a_strict_json_round_trip_keeps_a_v3_record_verifying(self):
        from neurostim import audit

        rec = audit.record(self._pt500_in_vivo())
        loaded = audit.load(rec.to_json())
        assert loaded.digest_matches and loaded == rec
        assert audit.reproduces(loaded, self._pt500_in_vivo()) == (True, [])


class TestThePackageVersionIsBumpedForPhasesOneToFour:
    """Ledger 155: __version__ stayed 0.15.0 through Phases 1-4 while numbers moved, and
    pyproject.toml and CITATION.cff said 0.13.0."""

    def test_the_version_agrees_everywhere(self):
        import re
        from pathlib import Path

        import neurostim

        root = Path(__file__).resolve().parents[1]
        # tomllib is 3.11+, and CI runs 3.10: read the one line.
        pyproject = re.search(
            r'^version = "([^"]+)"$', (root / "pyproject.toml").read_text(), re.M
        )
        assert pyproject is not None
        ver = pyproject.group(1)
        assert tuple(int(p) for p in ver.split(".")[:3]) >= (0, 16, 1)
        assert neurostim.__version__ == ver
        assert f"\nversion: {ver}\n" in (root / "CITATION.cff").read_text()
        assert f"\n## {ver} " in (root / "CHANGELOG.md").read_text()


class TestTheFlatReportCarriesTheProvisionalAndIncompleteFlags:
    """Ledger 158 (Phase 4 review M4), C4b.3. The PROVISIONAL marker reached describe, the
    GUI, the PDF and the JSON checks list, but not report() or the batch CSV, where
    limiting_current_uA is read by machine consumers; limits_incomplete was absent there
    too."""

    @staticmethod
    def _provisional():
        from neurostim.electrodes import electrode

        return SafetyCalculator(
            electrode("dbs_3389"), StimProtocol(3000.0, 60.0, 130.0, 1.0), compliance_V=10.0
        )

    @staticmethod
    def _firm():
        return SafetyCalculator(
            DiscElectrode(2000.0, "SIROF"), StimProtocol(20, 400, 50, 3600), compliance_V=10.0
        )

    def test_report_carries_both_flags(self):
        provisional = self._provisional()
        report = provisional.report()
        assert report["limit_is_provisional"] is True
        assert report["limits_incomplete"] is provisional.assess().limits_incomplete
        firm = self._firm()
        assert firm.assess().limiting_current_uA is not None
        assert firm.report()["limit_is_provisional"] is firm.assess().limit_is_provisional

    def test_no_limit_means_no_provisional_flag(self):
        monophasic = SafetyCalculator(
            DiscElectrode(200.0, "Pt"), StimProtocol(50, 200, 130, 1, waveform="monophasic")
        )
        assert monophasic.assess().limiting_current_uA is None
        assert monophasic.report()["limit_is_provisional"] is None

    def test_the_batch_csv_has_the_columns(self, tmp_path):
        from neurostim.io.tabular import assess_batch

        rows = [
            {"shape": "disc", "diameter_um": 200.0, "material": "Pt", "current_uA": 50,
             "pulse_width_us": 200, "frequency_hz": 130, "train_duration_s": 1},
            {"shape": "disc", "diameter_um": 200.0, "material": "Pt", "current_uA": 50,
             "pulse_width_us": 200, "frequency_hz": 130, "train_duration_s": 1,
             "waveform": "monophasic"},
            {"shape": "disc", "diameter_um": -1.0, "material": "Pt", "current_uA": 50,
             "pulse_width_us": 200, "frequency_hz": 130, "train_duration_s": 1},
        ]
        # G12 (C5.5a, ledger 61/M4): a batch with a failed row now warns.
        with pytest.warns(UserWarning, match="rows failed to build"):
            frame = assess_batch(rows)
        assert {"limit_is_provisional", "limits_incomplete"} <= set(frame.columns)
        flags = frame["limit_is_provisional"].tolist()
        assert isinstance(flags[0], bool)
        # No limit, and a row that failed to build: None, not NaN (ledgers 147, 158).
        assert flags[1] is None and flags[2] is None
        assert frame["status"].tolist()[2] == "ERROR"
        path = tmp_path / "batch.csv"
        frame.to_csv(path, index=False)
        header = path.read_text().splitlines()[0].split(",")
        assert "limit_is_provisional" in header and "limits_incomplete" in header

    def test_the_json_results_carry_them(self):
        import json

        from neurostim.io.tabular import report_to_json

        body = json.loads(report_to_json(self._provisional()))
        assert body["results"]["limit_is_provisional"] is True
        assert body["results"]["limits_incomplete"] == body["limits_incomplete"]


class TestTheAnswerCoversTheIntervalAndTheKinds:
    """Ledgers 160 and 161 (Phase 4b review N1, N2), C5.0. Function bodies are not hashed,
    so only the answer can see a code change, and the v3 answer left out
    limiting_current_interval_uA: with shannon.max_current_interval_uA halved, the dbs_3389
    interval moved from 19949.11-28061.90 to 11464.13-20386.43 uA and a v3 record still
    reproduced."""

    @staticmethod
    def _calc():
        from neurostim.electrodes import electrode

        return SafetyCalculator(
            electrode("dbs_3389"), StimProtocol(3000.0, 60.0, 130.0, 1.0), compliance_V=10.0
        )

    @staticmethod
    def _halve_shannon_band(monkeypatch):
        from neurostim.safety import shannon
        from neurostim.uncertainty import Interval

        real = shannon.max_current_interval_uA

        def halved(*args, **kwargs):
            band = real(*args, **kwargs)
            return Interval(band.low * 0.5, band.high * 0.5)

        monkeypatch.setattr(shannon, "max_current_interval_uA", halved)

    def test_a_v4_answer_carries_the_interval_and_the_kinds(self):
        from neurostim import audit

        calc = self._calc()
        assessment = calc.assess()
        answer = audit.record(calc).answer
        interval = assessment.limiting_current_interval_uA
        assert answer["limiting_current_interval_uA"] == [interval.low, interval.high]
        assert answer["limiting_current_by_kind"] == {
            kind: (None if math.isinf(v) else v)
            for kind, v in assessment.limiting_current_by_kind.items()
        }

    def test_the_reviewers_mutant_no_longer_reproduces(self, monkeypatch):
        from neurostim import audit

        rec = audit.record(self._calc())
        before = self._calc().assess().limiting_current_interval_uA
        self._halve_shannon_band(monkeypatch)
        after = self._calc().assess().limiting_current_interval_uA
        assert (after.low, after.high) != (before.low, before.high)  # the premise
        ok, diffs = audit.reproduces(rec, self._calc())
        assert not ok
        assert any(d.startswith("answer.limiting_current_interval_uA:") for d in diffs), diffs

    def test_a_v3_record_keeps_its_shape_and_reproduces(self):
        from neurostim import audit

        v3 = audit.record(self._calc(), payload_version=3)
        assert "limiting_current_interval_uA" not in v3.answer
        loaded = audit.load(v3.to_json())
        assert loaded.digest_matches
        assert audit.reproduces(loaded, self._calc()) == (True, [])

    def test_the_docstring_states_what_old_records_cannot_see(self):
        from neurostim import audit

        assert audit.reproduces.__doc__
        doc = " ".join(audit.reproduces.__doc__.split())
        assert "cannot see" in doc and "single check's status" in doc
        assert "version 1 and 2" in doc.lower()


class TestTheVersionHasOneSource:
    """Ledger 47, C7.2. __version__ said 0.15.0 while pyproject.toml, CITATION.cff and the
    installed distribution said 0.13.0. It is now read from the installed metadata, which
    pyproject.toml writes, so there is one place to change."""

    def test_version_is_read_from_the_distribution(self):
        import importlib.metadata
        from pathlib import Path

        import neurostim

        assert neurostim.__version__ == importlib.metadata.version("neurostim-safety")
        source = (Path(neurostim.__file__)).read_text()
        assert '__version__ = "' not in source


class TestTheDigestIgnoresHowANumberWasTyped:
    """Ledger 195 (Phase 8 review m4). StimProtocol(40, 100, 130, 2) with compliance_V=7
    and the same calculation typed as floats gave different digests. Payload version 5
    canonicalises every number to a float before hashing; records of versions 1-4 keep
    their own rule, so they still verify."""

    def test_int_and_float_inputs_give_one_digest(self):
        from neurostim import RingElectrode, audit

        as_ints = SafetyCalculator(
            RingElectrode(330, 215, "SS316LVM"), StimProtocol(40, 100, 130, 2), compliance_V=7
        )
        as_floats = SafetyCalculator(
            RingElectrode(330.0, 215.0, "SS316LVM"), StimProtocol(40.0, 100.0, 130.0, 2.0),
            compliance_V=7.0,
        )
        a, b = audit.record(as_ints), audit.record(as_floats)
        assert a.payload_version == b.payload_version == 6
        assert a.digest == b.digest and a.digest_matches and b.digest_matches
        # Version 4 keeps hashing stored numbers as typed (e.g. an int-typed record from
        # before 0.16.1, when inputs were not coerced to float on construction), whereas
        # versions 5 and 6 hash both identically.
        from dataclasses import replace

        b4 = audit.record(as_floats, payload_version=4)
        a4_raw = replace(b4, settings={**b4.settings, "compliance_V": 7})
        a4 = replace(a4_raw, digest=a4_raw.compute_digest())
        assert a4.digest != b4.digest and a4.digest_matches and b4.digest_matches
        a5_from_int = replace(a, settings={**a.settings, "compliance_V": 7})
        assert a5_from_int.compute_digest() == b.digest
        b5 = audit.record(as_floats, payload_version=5)
        a5_v5 = replace(b5, settings={**b5.settings, "compliance_V": 7})
        assert a5_v5.compute_digest() == b5.digest and b5.digest_matches

    def test_an_old_record_still_verifies(self):
        from pathlib import Path

        from neurostim import audit

        text = (Path(__file__).parent / "fixtures" / "audit_c89fdf4_pt500_in_vivo.json").read_text()
        old = audit.load(text)
        assert old.payload_version < 5 and old.digest_matches
