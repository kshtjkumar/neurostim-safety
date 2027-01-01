# neurostim-safety: electrode and tissue safety limits for neural stimulation, each traced to its source

Kshitij Kumar

Mehta Family Centre for Engineering in Medicine, Department of Biological Sciences and Bioengineering, Indian Institute of Technology Kanpur, Kanpur 208016, Uttar Pradesh, India

Corresponding author: kshtjkumariitk@gmail.com | ORCID: https://orcid.org/0009-0005-4185-7822

## Abstract

`neurostim-safety` is an open-source Python package that evaluates tissue-damage, electrochemical, and instrument limits for electrical neural stimulation. Given an electrode geometry, material, and pulse protocol, it runs nine core safety checks, adding a tenth when a counter electrode is supplied. It returns the highest current at which no limit-bearing check fails, floored to the printed precision, or an explicit refusal when no positive current is safe. Literature constants carry their primary or flagged secondary source and measurement conditions, with pulse-width, policy, geometry, and extrapolated in-vivo caveats marked provisional across text, PDF, JSON, CSV, figure, and PyQt6 outputs.

## Keywords

neural stimulation; charge injection; electrode safety; deep brain stimulation; Shannon criterion; Python

## Code metadata

| Nr | Code metadata description | Metadata |
|---|---|---|
| C1 | Current code version | v0.16.1 (https://github.com/kshtjkumar/neurostim-safety/releases/tag/v0.16.1) |
| C2 | Permanent link to code/repository used for this code version | https://github.com/kshtjkumar/neurostim-safety |
| C3 | Legal code license | MIT License |
| C4 | Code versioning system used | git |
| C5 | Software code languages, tools and services used | Python (≥ 3.10); NumPy, SciPy, Matplotlib, pandas, Pillow; optional PyQt6 (desktop GUI) and ReportLab (PDF reports); pytest, Ruff, mypy, pdoc and GitHub Actions for verification |
| C6 | Compilation requirements, operating environments and dependencies | Pure Python, no compilation. Tested in CI on Linux (Python 3.10–3.14) and macOS (Python 3.12); pure-Python runtime expected to run on Windows (not CI-tested). Install with `pip install -e ".[all]"` |
| C7 | If available, link to developer documentation/manual | https://github.com/kshtjkumar/neurostim-safety#readme (user manual and worked transcript); 53-page HTML API reference built from docstrings via `python scripts/build_api_docs.py` |
| C8 | Support email for questions | kshtjkumariitk@gmail.com; https://github.com/kshtjkumar/neurostim-safety/issues |

## 1. Motivation and significance

Safe electrical stimulation of neural tissue in deep brain stimulation, cortical and spinal microstimulation, and sensory prostheses is bounded by two coupled failure families. Tissue-damage criteria bound the charge and current density delivered to neurons, most commonly through the Shannon relation fitted to McCreery's cat-cortex experiments [1, 2]. Electrochemical criteria bound the charge an electrode interface can inject reversibly before water electrolysis, irreversible Faradaic reactions, or metal dissolution occur [3, 4]. Which family governs a protocol changes with electrode area: macroelectrodes follow the Shannon charge/charge-density trade-off or electrochemical charge-injection capacity (CIC), whereas microelectrodes transition below roughly 200 µm disc diameter to a charge-per-phase threshold near 4 nC/phase that the Shannon equation fails to capture [5, 6].

In practice, these thresholds are scattered across electrochemistry and neurophysiology papers and are frequently cited as single numbers without their measurement conditions. A charge-injection capacity measured in buffered saline at 200 µs and 50 Hz does not transfer unchanged to tissue at 50 µs: platinum's charge-injection capacity in vivo is 3.2-fold to 9.1-fold lower than in saline [7]. Checking a candidate protocol therefore requires hand calculations across several papers for each electrode geometry and material, making it easy to overlook polarity asymmetry, unbalanced-train DC drift, or condition mismatches.

`neurostim-safety` [8] consolidates these calculations into one reproducible, source-traced evaluation. A user specifies an electrode and stimulation protocol once; the software runs every applicable check, identifies the binding mechanism and maximum passing current, propagates published parameter spreads as intervals, and flags limits applied outside their verified regimes. Open gaps in the underlying literature (unrecorded pulse widths for TIROF and 316LVM stainless steel, or the absence of a water window for Ta₂O₅) are surfaced explicitly in the outputs. The package serves experimental neurophysiologists designing stimulation protocols, neural-interface engineers comparing electrode materials and geometries, and peer reviewers verifying safety calculations in methods sections.

Existing open-source stimulation toolboxes address spatial field distribution rather than electrochemical and tissue safety bounds. Lead-DBS localizes implanted DBS leads, models stimulation volumes, and maps structural and functional connectivity [9, 10]; OSS-DBS automates volume-conductor finite-element simulations of DBS fields and axonal activation with electrode–tissue interface modeling [11]; and FastField computes DBS electric fields rapidly by superposition [12]. None of those packages implements source-traced charge-injection, water-window, chronic-dissolution, and microelectrode safety checks. Commercial platforms such as Sim4Life couple anatomical electromagnetic solvers with biophysical neuron models for nerve-stimulation safety studies [13], and general finite-element environments such as COMSOL solve fields and heating, yet neither distributes an open-source, citation-traced implementation of published neural-electrode electrochemical and stimulation tissue-damage criteria. Closest in scope, Vatsyayan and Dayeh [14] developed a semi-empirical, impedance-informed model predicting electrochemical safety limits in vivo from geometry, separation, material, and pulse paradigm, published as a model rather than reusable software. Cisnal et al. [15] built an automated bench measurement setup for microelectrode CIC; `neurostim-safety` accepts scalar user-measured CIC values directly via `with_measured_cic` and extracts effective capacitance and CIC from recorded voltage transients via `neurostim.transient`.

## 2. Software description

### 2.1 Software architecture

The package is structured in five decoupled layers (Fig. 1).

*Inputs.* Seven single-contact electrode geometries (disc, ring, rectangle, cylindrical band, microwire, sphere, and hemisphere) compute geometric area and access resistance, using exact closed forms where available (such as Newman's flush-disc solution [16]) and flagged equal-area approximations otherwise. A separate `ElectrodeArray` helper stores multi-site layouts for geometric summaries and point-source field superposition (multi-contact safety coupling is outside `SafetyCalculator`). Nine built-in electrode materials (Pt, PtIr, AIROF, SIROF, TIROF, PEDOT, TiN, Ta₂O₅, and 316LVM stainless steel) store charge-injection ranges (polarity-split where reported in the literature), water windows, and chronic degradation thresholds where available. Users can attach locally measured CIC values via `with_measured_cic`, keeping the base material's other limits marked as inherited rather than misattributing citations. `StimProtocol` encodes leading current, pulse width per phase, frequency, train duration, train duty cycle, waveform (`biphasic` or `monophasic`), return-phase width ratio, and charge-recovery ratio.

*Safety core.* Every call to `assess()` runs nine checks: the Shannon criterion [1]; material charge-injection capacity [3, 4]; water-window excursion including capacitive DC drift under incomplete charge recovery and single-pulse overshoot; the validated data envelope of McCreery's fit [2]; current density against Butterwick's electroporation threshold [6] with Kuncel and Grill's clinical DBS reference [17]; the microelectrode charge-per-phase threshold [5]; chronic electrode degradation; charge balance [18]; and stimulator compliance voltage. Supplying a `counter_electrode` and separation adds mutual tissue resistance, counter-interface polarisation, and a tenth check on counter charge injection. Each check returns a status (`PASS`, `CAUTION`, `FAIL`, or `NOT_EVALUATED`), a failure ceiling in microamperes, an uncertainty interval, and a `provisional` flag.

*Result.* The headline `limiting_current_uA` is the minimum ceiling across limit-bearing checks that ran, settled to the floating-point boundary of the forward predicate and floored when formatted so that programming the printed amplitude always passes the checks it names. Published parameter bands (Shannon *k* from 1.5 to 2.0, material CIC bounds, and chronic thresholds) propagate to a limiting-current interval. `PROVISIONAL` flags limits resting on caveats (pulse width outside a 2× factor of the source or unrecorded, CIC policy above source recommendation, unverified user constants, in-vivo derating extrapolated below 100 µs, non-disc Shannon geometry, chick-tissue current-density thresholds, or monopolar compliance budgets), while `INCOMPLETE` (`limits_incomplete`) flags assessments where a limit-bearing check could not run (such as monophasic CIC or an absent chronic threshold). Whenever an amplitude-independent check fails (such as a monophasic waveform with zero charge recovery) or a limit-bearing ceiling drops to zero, `limiting_current_uA` is `None` and every surface prints a refusal naming the failing check.

*Supporting layers.* Literature data modules store constants alongside their bibliographic key, page reference, and experimental conditions. Standalone physical models provide steady-state and transient Pennes bioheat heating (with ISO 14708-3 2 K and CEM43 thermal checks), access resistance, Weiss and Lapicque strength–duration fits with confidence intervals, current–distance activation estimates, and outward-rounded interval arithmetic. An import module (`neurostim.io.fem`) loads scattered-point CSV, TSV, COMSOL `%`-header text, and `.npz` potential fields and checks them against analytic point-source scaling.

*Outputs.* Every assessment renders identically across plain-text summaries (`describe()`), methods-ready PDF reports with provenance tables and bibliographies (`build_report`), strict RFC 8259 JSON (`report_to_json`), SHA-256 audit records (`neurostim.audit`), batch CSV tables (`read_batch_csv`, `assess_batch`, `current_sweep`), Matplotlib figures exported to SVG, PDF, and 600 dpi LZW-compressed RGB TIFF (`save_publication`), and a PyQt6 desktop interface.

[Figure 1 here. Caption: Architecture of neurostim-safety. Sourced single-contact electrode, material, and protocol inputs pass through nine core safety checks (plus a tenth counter-electrode check when specified) to yield a single floored limiting current with uncertainty bounds and PROVISIONAL/INCOMPLETE flags, or an explicit refusal, rendered consistently across all output surfaces.]

### 2.2 Software functionalities

- **Unified safety assessment**: `SafetyCalculator(electrode, protocol, ...).assess()` evaluates all applicable limits together and reports the binding mechanism, margin, interval, and per-check caveats.
- **Source traceability**: `neurostim.bibliography()` exports every cited paper; each check detail names its constant, primary or flagged secondary citation, and original measurement conditions.
- **Condition checks and in-vivo derating**: limits applied outside their measured pulse width, geometry, or source-recommended policy, or extrapolated below 100 µs in vivo, are flagged `PROVISIONAL`. Setting `medium="in_vivo"` applies empirical saline-to-in-vivo derating across CIC, water-window capacitance, and compliance polarisation for the four materials with published in-vivo ratios (`Pt` from Leung et al. [7], `PtIr` assumed to follow `Pt`, `AIROF`, and `SIROF`), while the remaining five materials retain their published in-vitro/saline limits.
- **Uncertainty and sensitivity**: published constant ranges propagate via outward-rounded interval arithmetic, and `neurostim.sensitivity.analyse()` ranks how choices of *k*, CIC policy, medium, and tissue conductivity shift the limiting current.
- **Batch tables and FEM cross-checks**: CSV batch assessment reports malformed or duplicate-column rows as explicit `ERROR` entries rather than dropping or overwriting them silently, while `neurostim.io.fem` validates imported solver potentials against analytic far-field scaling.
- **Reproducible reporting and GUI**: PDF reports and SHA-256 audit records allow any safety calculation to be reproduced and verified across software versions; the PyQt6 desktop app exposes the workflow without coding.

### 2.3 Sample code snippet

```python
from neurostim import SafetyCalculator, StimProtocol, get_preset
from neurostim.io import build_report

contact = get_preset("dbs_3389").electrode          # 1.27 mm x 1.5 mm PtIr band
protocol = StimProtocol(3000, 60, 130, 1)           # uA, us per phase, Hz, s
calc = SafetyCalculator(contact, protocol, compliance_V=10.0, medium="in_vivo")
print(calc.describe())
build_report(calc, "dbs_report.pdf")
```

## 3. Illustrative examples

*Example 1: Deep brain stimulation macroelectrode in vivo.* Running the snippet above evaluates a Medtronic 3389-style cylindrical band contact (PtIr, 1.27 mm diameter, 1.5 mm height, geometric area 0.05985 cm²) driven with symmetric cathodic-first biphasic pulses at 3 mA, 60 µs per phase, 130 Hz, and 1 s duration under 10 V compliance in vivo. The assessment returns `CAUTION` with a limiting current of 10.94 mA (interval 10.94–16.41 mA across published ranges), bound by the in-vivo-derated PtIr charge-injection limit (applied 3.01 µC/cm² against 10.97 µC/cm², 27 % used; PtIr follows Pt's in-vivo derating [7] by assumption). The Shannon criterion passes with 7.64-fold headroom (`k = -0.27` vs threshold `1.50`), yet stays at `CAUTION` because 60 µs and 130 Hz lie outside McCreery's 400 µs, 50 Hz fit conditions and the contact is a cylindrical band rather than a flush disc. The headline limit is marked `PROVISIONAL` because Leung et al.'s [7] in-vivo derating factor was measured down to 100 µs and is extrapolated at 60 µs. Fig. 2 shows the four-panel summary figure generated directly from this calculator.

[Figure 2 here. Caption: Summary figure generated by neurostim-safety for a Medtronic 3389-style PtIr DBS contact (3 mA, 60 µs per phase, 130 Hz, 1 s, 10 V compliance, in vivo). (a) Operating point on the Shannon safe-operating plane with McCreery's data. (b) Current ceilings across limit-bearing checks and the binding limit. (c) Charge-injection limits (conservative CIC policy) under medium="in_vivo": in-vivo-derated for Pt, PtIr (assumed to follow Pt), AIROF, and SIROF, and un-derated saline/in-vitro limits for the five materials lacking published in-vivo ratios (TIROF, TiN, PEDOT, Ta₂O₅, SS316LVM). (d) Analytic potential and electric-field decay around the contact.]

*Example 2: Microelectrode regime transition, coating choice, and zero-recovery refusal.* Two standard intracortical microelectrode geometries illustrate how limits shift below the 31,416 µm² (200 µm disc, 0.000314 cm²) macro/micro boundary [5, 6] under an in-vivo 25 µA, 200 µs per phase, 50 Hz, 1 s biphasic train (`compliance_V=10.0`, `medium="in_vivo"`). First, for McCreery et al.'s [2] published penetrating activated-iridium (`AIROF`) microelectrode preset (`get_preset("mccreery_microelectrode")`, 6,504 µm² / 0.000065 cm²), misapplying the Shannon equation would read `k = -0.42` and suggest a 226.7 µA ceiling, while in-vivo-derated AIROF CIC (100.0 µC/cm²) and water window (-0.46 V peak, 0.14 V headroom) pass up to 32.51 µA. `neurostim-safety` marks the Shannon criterion `NOT_EVALUATED`, flags `FAIL` at 25 µA (5 nC/phase) with a binding `Microelectrode charge/phase` ceiling of 20.00 µA (4 nC/phase [5]), and sets `INCOMPLETE` (`limits_incomplete=True`) because AIROF has no chronic degradation threshold on record. Second, on a standard 50 µm flush micro-disc (`DiscElectrode(50.0, ...)`, 1,963 µm² / 0.0000196 cm², exact Newman half-space geometry [16]), bare platinum (`Pt`) is electrochemically starved in vivo at 1.077 µA (0.215 nC/phase, interval 1.077–1.615 µA, bound by 10.97 µC/cm² derated CIC, with water window at 1.615 µA and chronic dissolution [4] at 4.908 µA). Coating the same 50 µm disc with `SIROF` raises its conservative in-vivo CIC ceiling 22.8-fold to 24.54 µA (250.0 µC/cm²) and water window to 61.35 µA, shifting the bottleneck from electrode electrochemistry to tissue `Microelectrode charge/phase` at 20.00 µA (versus 124.5 µA, `k = 0.10`, from naive Shannon). Switching that 50 µm SIROF protocol to `waveform="monophasic"` (zero charge recovery) fails `Charge balance` at every amplitude (0.25 µA net DC) and drives `Water window` polarisation across the window edge in 0.049 s of on-time within the 1 s train, setting `limiting_current_uA = None` and rendering the same check-named refusal across text, JSON, PDF, figure, and GUI surfaces.

## 4. Impact

`neurostim-safety` replaces ad-hoc spreadsheet and hand-derived limit checks with a single, reproducible Python workflow usable across neural-stimulation modalities. Users can screen candidate geometries and all nine built-in electrode materials at once, incorporate bench-measured CIC values while preserving inherited base-material limits, audit multi-protocol CSV tables without silent row drops, and export methods-ready PDF reports stamped with SHA-256 audit digests so reviewers or collaborators can verify exact inputs, constants, and results later.

Before release, the codebase underwent multi-stage auditing and numerical verification documented openly in a 235-entry defect ledger (`CODE_MISTAKES_LOG.md`) and design record (`docs/audit/`). Public continuous integration runs on Linux (Python 3.10–3.14) and macOS (Python 3.12), passing 1,818 automated tests (28 additional source-PDF tests of 1,846 collected skip in public CI because copyrighted source papers are not redistributed). CI enforces 86.55 % branch-point coverage (927 of 1,071 branch points, floor 85.0 %), static type checking (`mypy` across 91 of 92 modules; the ReportLab PDF module is verified by runtime PDF tests), linting (`ruff`), API documentation builds (`pdoc`), and byte-for-byte transcript checks. Verification oracles check every headline limit to within one ULP by binary search over forward predicates and reproduce published benchmarks: 0.83 K steady-state Pennes bioheat peak rise versus the 0.82 K finite-element result of Elwassif et al. [19], Newman's exact disc resistance [16], and finite-difference cylindrical-band solutions. Locally against the reference PDF collection, `scripts/verify_transcriptions.py` confirms numeric-string presence for 88 transcribed claims. A mutation harness kills all 26 named audit mutants and 85.6 % (137/160) of pre-registered generated mutants (measured at baseline `31a8db4` across 851 AST sites; weekly CI gates ≥ 85 % across `v0.16.1`'s 1,101 sites).

`neurostim-safety` is a newly released MIT-licensed package built for general community adoption across experimental electrophysiology, neural-interface design, and peer review. No external-laboratory adoption is claimed at this initial release; pure-Python packaging, the optional desktop GUI, and self-contained audit reports are designed to support both programming and non-programming users.

### 4.1 Scope and open limitations

Open provenance and verification gaps are documented in the repository rather than hidden:

- **Secondary or table-sourced constants**: TiN's charge-injection limit is taken from Cogan [3] Table 2 without reading the underlying primary paper by Weiland et al. [20]; two 316LVM stainless-steel limits rest on secondary sources (their refs. 5 and 8) cited in Riedy and Walter [21]; and tissue thermal properties come from the IT'IS v4.2 database [22] (DOI resolving to IT'IS Foundation, 2024, cited as Hasgall et al., 2025).
- **Unrecorded literature conditions**: no measurement pulse width is recorded for TIROF or 316LVM CIC, and Ta₂O₅ has no water window on record; five materials lack published in-vivo derating factors and retain saline/in-vitro CICs under `medium="in_vivo"`.
- **Statistical and testing bounds**: Lapicque strength–duration confidence intervals can undercover chronaxie on pulse-width designs spanning less than an 8-fold range (and are withheld or flagged accordingly), and the pre-registered generated mutation score (85.6 %) sits below its original 90 % target with ten open test-gap survivors recorded in the audit ledger.

## 5. Conclusions

`neurostim-safety` brings established tissue-damage, electrochemical, instrument, and standalone thermal bioheat limits for electrical neural stimulation into a single open-source Python package where constants remain tied to their primary or flagged secondary sources and measurement conditions. It computes one floored limiting current with uncertainty bounds, flags extrapolations beyond verified regimes as provisional, and refuses to emit a numeric limit when no positive current is safe. Its bounds remain those of the underlying published literature, with open limitations documented alongside the code; it is intended as a research and engineering design aid rather than a clinical or regulatory certification tool.

## Declaration of competing interest

The author declares that he has no known competing financial interests or personal relationships that could have appeared to influence the work reported in this paper.

## Declaration of generative AI and AI-assisted technologies in the manuscript preparation process

During the preparation of this work the author used Claude (Anthropic; Claude Opus 5 and Claude Opus 5.5) and Gemini (Google Antigravity) to audit the software against source papers, write code fixes, automated tests, and continuous-integration checks, run independent code and manuscript review passes, and draft initial manuscript prose. All figures were generated programmatically by deterministic Python and Matplotlib scripts (`make_figures.py` and `neurostim.viz`) with no generative-AI image synthesis. The author reviewed, edited, and verified all code, numerical outputs, citations, and manuscript text, made all modelling and source-selection decisions recorded in the repository, and takes full responsibility for the content of the publication.

## References

[1] R.V. Shannon, A model of safe levels for electrical stimulation, IEEE Trans. Biomed. Eng. 39 (1992) 424–426. https://doi.org/10.1109/10.126616

[2] D.B. McCreery, W.F. Agnew, T.G.H. Yuen, L. Bullara, Charge density and charge per phase as cofactors in neural injury induced by electrical stimulation, IEEE Trans. Biomed. Eng. 37 (1990) 996–1001. https://doi.org/10.1109/10.102812

[3] S.F. Cogan, Neural stimulation and recording electrodes, Annu. Rev. Biomed. Eng. 10 (2008) 275–309. https://doi.org/10.1146/annurev.bioeng.10.061807.160518

[4] T.L. Rose, L.S. Robblee, Electrical stimulation with Pt electrodes. VIII. Electrochemically safe charge injection limits with 0.2 ms pulses, IEEE Trans. Biomed. Eng. 37 (1990) 1118–1120. https://doi.org/10.1109/10.61038

[5] S.F. Cogan, K.A. Ludwig, C.G. Welle, P. Takmakov, Tissue damage thresholds during therapeutic electrical stimulation, J. Neural Eng. 13 (2016) 021001. https://doi.org/10.1088/1741-2560/13/2/021001

[6] A. Butterwick, A. Vankov, P. Huie, Y. Freyvert, D. Palanker, Tissue damage by pulsed electrical stimulation, IEEE Trans. Biomed. Eng. 54 (2007) 2261–2267. https://doi.org/10.1109/TBME.2007.908310

[7] R.T. Leung, M.N. Shivdasani, D.A.X. Nayagam, R.K. Shepherd, In vivo and in vitro comparison of the charge injection capacity of platinum macroelectrodes, IEEE Trans. Biomed. Eng. 62 (2015) 849–857. https://doi.org/10.1109/TBME.2014.2366514

[8] K. Kumar, neurostim-safety, version 0.16.1 (2027). https://github.com/kshtjkumar/neurostim-safety/releases/tag/v0.16.1

[9] A. Horn, A.A. Kühn, Lead-DBS: a toolbox for deep brain stimulation electrode localizations and visualizations, NeuroImage 107 (2015) 127–135. https://doi.org/10.1016/j.neuroimage.2014.12.002

[10] C. Neudorfer, K. Butenko, S. Oxenford, N. Rajamani, J. Achtzehn, L. Goede, et al., Lead-DBS v3.0: mapping deep brain stimulation effects to local anatomy and global networks, NeuroImage 268 (2023) 119862. https://doi.org/10.1016/j.neuroimage.2023.119862

[11] K. Butenko, C. Bahls, M. Schröder, R. Köhling, U. van Rienen, OSS-DBS: open-source simulation platform for deep brain stimulation with a comprehensive automated modeling, PLOS Comput. Biol. 16 (2020) e1008023. https://doi.org/10.1371/journal.pcbi.1008023

[12] M. Baniasadi, D. Proverbio, J. Gonçalves, F. Hertel, A. Husch, FastField: an open-source toolbox for efficient approximation of deep brain stimulation electric fields, NeuroImage 223 (2020) 117330. https://doi.org/10.1016/j.neuroimage.2020.117330

[13] E. Neufeld, A.M. Cassará, H. Montanaro, N. Kuster, W. Kainz, Functionalized anatomical models for EM-neuron interaction modeling, Phys. Med. Biol. 61 (2016) 4390–4401. https://doi.org/10.1088/0031-9155/61/12/4390

[14] R. Vatsyayan, S.A. Dayeh, A universal model of electrochemical safety limits in vivo for electrophysiological stimulation, Front. Neurosci. 16 (2022) 972252. https://doi.org/10.3389/fnins.2022.972252

[15] A. Cisnal, J.-C. Fraile, J. Pérez-Turiel, V. Muñoz-Martinez, C. Müller, F.R. Ihmig, A measurement setup and automated calculation method to determine the charge injection capacity of implantable microelectrodes, Sensors 18 (2018) 4152. https://doi.org/10.3390/s18124152

[16] J. Newman, Resistance for flow of current to a disk, J. Electrochem. Soc. 113 (1966) 501–502. https://doi.org/10.1149/1.2424003

[17] A.M. Kuncel, W.M. Grill, Selection of stimulus parameters for deep brain stimulation, Clin. Neurophysiol. 115 (2004) 2431–2441. https://doi.org/10.1016/j.clinph.2004.05.031

[18] D.R. Merrill, M. Bikson, J.G.R. Jefferys, Electrical stimulation of excitable tissue: design of efficacious and safe protocols, J. Neurosci. Methods 141 (2005) 171–198. https://doi.org/10.1016/j.jneumeth.2004.10.020

[19] M.M. Elwassif, Q. Kong, M. Vazquez, M. Bikson, Bio-heat transfer model of deep brain stimulation induced temperature changes, in: Proc. 28th Annu. Int. Conf. IEEE EMBS, 2006, pp. 3580–3583. https://doi.org/10.1109/IEMBS.2006.259425

[20] J.D. Weiland, D.J. Anderson, M.S. Humayun, In vitro electrical properties for iridium oxide versus titanium nitride stimulating electrodes, IEEE Trans. Biomed. Eng. 49 (2002) 1574–1579. https://doi.org/10.1109/TBME.2002.805487

[21] L.W. Riedy, J.S. Walter, Effects of low charge injection densities on corrosion responses of pulsed 316LVM stainless steel electrodes, IEEE Trans. Biomed. Eng. 43 (1996) 660–663. https://doi.org/10.1109/10.495287

[22] P.A. Hasgall, F. Di Gennaro, C. Baumgartner, E. Neufeld, B. Lloyd, M.C. Gosselin, et al., IT'IS Database for thermal and electromagnetic parameters of biological tissues, Version 4.2, IT'IS Foundation (2025). https://doi.org/10.13099/VIP21000-04-2
