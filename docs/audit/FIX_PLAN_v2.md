# FIX_PLAN v2 — sequenced repair of neurostim-safety before submission

Supersedes `docs/audit/FIX_PLAN.md` (v1), which failed two adversarial reviews:
`critique_physics.md` (5 BLOCKER, 7 MAJOR, 6 MINOR) and `critique_blast.md` (8 BLOCKER,
13 MAJOR, 7 MINOR, plus a 94-row coverage mapping). Ledger entries 79–83 are v1's own
defects.

Original baseline: `7a0515b` (docs-only commits above `bfca95d`), **522 passed in 22.78 s**,
ruff and mypy clean, source byte-untouched at the time this plan was written.

**Phase 0 is landed** (`3c66e24..7e40799`, plus `5405023` recording four new defects), and
**Phase 0b** hardened the oracles (`fe6544b..689c9f2`, 9 commits, **650 passed 1 skipped**,
package byte-untouched — `git diff 8c57f9a HEAD -- neurostim/` is empty). After Phase 0:
**627 tests pass**, ruff and mypy clean, behaviour unchanged —
`limiting_current_uA` is still exactly `141.37166941154072` on the worked example.
`tests/oracles/` exists and is verified: `fail_ceiling_uA` returns exactly 20.0 on the
worked example, `disc_surface_potential_V` gives `V(a) == I·R` bit-equal and
`V(100a)/exact == 0.499992`, `FD_BAND_REFERENCE` gives 335.1 Ω at clinical DBS aspect
(unconverged; 327.6 Ω after C3.7, ledger 127).
Executing Phase 0 surfaced four further defects, now ledger entries **84–87**; §1d records
how each is folded in. Phase 0b closed five oracle MAJORs plus two the builder found
reviewing its own work: over 1824 configurations, silently-wrong `0.0` answers went from 90
to 0, and a non-monotone bracket now raises `NonMonotonePredicate` naming the check and both
amplitudes. §1e records the four consequences for Phase 1.

Evidence: `CODE_MISTAKES_LOG.md` (**82 package defects** + 5 plan defects) and
`docs/audit/*.md` (six audits, two critiques).

Target: JOSS/SoftwareX. Mandate unchanged: no calculation errors, no silent failures, no
unsourced numbers, no doc drift. Fixes may change reported numbers.

**This plan sequences the 82 package defects into 8 phases and 61 commits**, of which 6 are
landed. v1 claimed 41 and enumerated 50; v2's count is stated and enumerated below (§5.9).

Every number in this document was produced by running
`./.venv/bin/python`. Verification scripts are
in `$SCRATCH/v2_inv.py`, `v2_kg.py`, `v2_checks.py`, `v2_surfaces.py`, `v2_s2.py`,
`v2_therm.py`, `v2_mono.py`, `v2_pinmatrix.py`, `v2a_check.py`; the FD Laplace solve was
re-run from the physics reviewer's `p2_fd.py` and reproduced to the digit.

---

## 1. What changed from v1, and why

### 1a. Kept unchanged — endorsed by the physics review, do not relitigate

D1's rank change · D4's **space assignment** (half_space for flush planar + hemisphere,
full_space for immersed) · D2's 4-ulp bound (unbroken over ~43 000 cases in three paths,
worst observed 2) · D3's core claim (an independent binary search returns exactly 20.0 µA
on the worked example) · D5's *diagnosis* · D6's bijective parameterisation · all five
§5 refusals including Shannon-on-non-disc. The seven-phase structure, the tests-first rule,
and most of v1's sequencing survive; v2 adds a Phase 0 commit and reorders three edges.

### 1b. The 13 blockers — disposition

| # | v1 | v2 decision | §  |
|---|---|---|---|
| P1 | `V(r=a) == I·R_access` as the pin for D4 | **Replaced by two pins that jointly admit exactly one fix**: the exact half-space disc oracle `V(r) = (2/π)·I·R·arcsin(a/r)` evaluated at `r = 100a` (cross-module, external closed form), and the surface identity at the **physical** radius for sphere and hemisphere (exact today; a per-geometry guard against double-correction). Verified: the four (factor × R) combinations give 0.499992 / 0.785385 / 1.570770 / **0.999983** — only (2π, Newman) passes. | §2 D4, §5.3 |
| P2 | `ln(2L/r)/(2πσL)` override for band and microwire | **Rejected. Equal-area sphere `1/(4πσa)` for both**, flagged inexact, accuracy stated. Re-ran the FD solve: 335.1 Ω at clinical DBS aspect vs sphere 329.5 (−1.7 %), eq-disc 517.5 (+54.5 %), v1's form 470.7 (+40.5 %). **Corrected at C3.7 (ledger 127):** that solve was unconverged; converged, 327.6 Ω, so sphere +0.6 %, eq-disc +58 %, v1's form +43.7 %. v1's form is also **negative** below aspect ≈0.25 (−399.5 Ω at 0.2), returns 496.3681 Ω for aspect 0.5 *and* 1.0, and steps 38.6 % at its own switch. | §2 D4, §5.3 |
| P3 | `TestKuncelGrill2004` as R2's second pin | **Withdrawn as a pin; the test is rewritten to what it can honestly assert.** Today's 2 % is a coincidence of two errors. At Kuncel & Grill's own stated σ = 0.2 S/m the equal-area sphere gives 578.8 Ω against an FD-true 586.4 Ω (1.3 %; 573.3 Ω, +1.0 %, after C3.7's converged table, ledger 127) and against their *assumed* 500 Ω (+15.8 %); their own numbers back-solve to 508.8 Ω. The replacement pins are P1's two. | §5.3, §7 R2 |
| P4 | T4 `mono < bi`; charge-injection and water-window → NOT_EVALUATED | **Monophasic FAILs with a computable drift time.** Charge injection stays NOT_EVALUATED (no source transfers a biphasic CIC); the water window is *evaluated* by DC drift, which yields a **lower** limit. Verified: v1's design produces 110 inversions over 1134 cases; v2's produces **6**, all Ta2O5, the one material with no window on record — closed by a monotonicity cap (`mono ≤ bi` by construction) plus `limits_incomplete`. | §2 D5, §5.2 |
| P5 | Re-reference the pulse-duty excursion to 0.04 | **Deleted.** Verified `duty_fold ≡ pw_fold × f_fold` (100 µs/200 Hz: duty_fold 1.000 against a product of 16.00; 600 µs/75 Hz: 2.250 both). Reachability of `EnvelopeResult.inside` is restored by the deletion, not by the re-reference: verified `inside` becomes True for the fit protocol with the duty excursion removed. The **train** duty excursion replaces it and is wired into the thermal path. | §2 D5, §5.2 |
| B1 | `limiting_current_interval_uA` fixed by no commit | **New commit C1.8** widens the interval through the same per-check machinery, scheduled *before* T16. Verified 18/18 failures today. | §5.1 |
| B2 | `viz.current_limit_sweep` keeps the three-check minimum | **C5.1 rebuilds `binding` from `assess().limiting_current_uA`.** Verified the artist annotates `binding limit 141 µA` beside a headline that becomes 20.00. | §5.5 |
| B3 | T2 asserts whole-assessment cleanliness at C1.3 | **Split.** T2a (charge + Shannon round-trip, the float half) lands at C1.3; T2b (`not at_limit.failed`) lands at C1.6. The v1 dependency row is inverted and corrected. | §5.1, §4 |
| B4 | T1, T2's second line, T19 are tautologies | **New Phase 0 commit C0.6** adds `tests/oracles/` — an independently written binary-search FAIL ceiling, the arcsin disc oracle, a pulse-by-pulse drift integrator, and the FD band reference. Every later assertion is against an oracle, never against the code path under test. | §5.0, §5.1, §5.6 |
| B5 | Finiteness-only margin test admits −21.1 µA | **`margin` is defined as the FAIL ceiling ratio**, asserted equal to the oracle's binary search to `rel=1e-9`; T1 becomes `== approx(20.0)` **and** `> 0`. Verified the naive `headroom/excursion` reading gives −21.095 / 13.266 / −50.548 µA where truth is 58.905 / 93.266 / 29.452. | §2 D3, §5.1 |
| B6 | Exit criteria 2, 3, 5, 6 broken | **All four restated; 12 criteria, each individually achievable.** T18 scheduled into C3.5; mutation restated as 42/42 named + ≥90 % of a ≥150-mutant generated set; coverage gated on branch **points** by a committed script, not `--cov-fail-under`; criterion 6 restated so no material's `verified` flag may move. | §10 |
| B7 | §3 omits ten moving surfaces; thermal moves twice | **§6 rebuilt with 31 rows**, including all ten, and the thermal rise is booked **once**, in C6.3, at the post-C3.1 value. Verified: today 5.3961 mK → **8.0612 mK**; v1's 24.060 mK was the unperfused analytic value at the *old* access resistance, wrong on both counts. | §6 |
| B8 | "41 commits", 50 enumerated | **61 commits, enumerated and counted** (59 as first written, +1 for C1.5 at the Phase-0 amendment, +1 for C1.2 at the Phase-0b amendment). | §5.9 |

### 1c. MAJOR and MINOR findings adopted

Physics M1(a) `Check.kind` separates tissue / electrode-chronic / electrode-acute /
instrument limits · M1(b) `margin` is margin-to-FAIL, stated · M1(c) handled by `kind`, not
by a train-duration gate (no source supports a cut-off) · M2 `floor_to_pass` gets a checked
contract (declared monotone-decreasing, asserted at the returned point; exhaustion raises;
`resting_potential_V` validated against the window at construction) · M3 renamed
`charge_recovery_ratio`, and the imbalance FAIL cliff is replaced by the same DC-drift
criterion the monophasic fix uses · M4 counter-electrode default becomes CAUTION and the
mutual term is modelled · M5 `environment` is an instance field, set explicitly on the five
disc-substituted presets · M6 folded into P4 · M7 `train_duty_cycle` wired into
`average_current_uA`, `rms_current_uA` and `n_pulses` · m1 the D1→D3 edge is soft · m2 the
D2→D3 reason restated · m3 C1.7's value change booked in §6 · m4 the C3.1 consumers are
`io/fem.py` and `viz/plots.py`, and `compare_with_point_source` gets the electrode threaded
through · m5, m6 editorial.

Execution M2 C1.9 raises at construction and catches per row · M4 `cic_max_current_uA`
floored explicitly · M5 GUI, figure annotation and `Interval.describe` routed through
`format_limit` · M6 ledger rows 8 and 46 repaired in C0.5; C4.2 split out of C4.3 · M7 the
five listed-only entries get commits (28/29 → C3.4, 30 → C4.1 with its own assertion,
38 → C6.2, 41 → C6.5) · M8 §6 row added · M9 C1.1 lands the renderer edits in the same
commit · M11 C1.3/C1.4 trigger artifact regeneration · M12 C3.2's signature change named ·
M13 C0.4's script emits the README transcript and runs on every numeric commit · m2 the
baseline is named · m3, m4, m5, m6, m7 corrected.

**Rejected:** nothing from either review was rejected outright. Three thresholds were
changed rather than adopted verbatim — see §10.

### 1d. Amended after Phase 0 execution (ledger 84–87)

Executing Phase 0 found four things this plan had wrong or had not seen. All four are
folded in below; nothing else in the plan changed.

| # | finding | v2 amendment | §  |
|---|---|---|---|
| **84** | D3's two definitions disagree. D3(i) said "the highest amplitude at which no check FAILs"; D3(ii) takes the minimum over the seven `LIMIT_BEARING` checks. They differ whenever a **non**-limit-bearing check FAILs at every amplitude — which Charge balance does for a monophasic protocol, being a property of the waveform rather than the amplitude. Verified: monophasic `CylindricalBandElectrode(1270,1500,"PtIr")` at 90 µs/130 Hz reports `failed = ['Charge balance']`, `limiting_current_uA = 15285.509415880857` and `describe()` prints `Limiting current: 1.529e+04 uA`, against an oracle ceiling of **0.0**. So C1.6's pin was unsatisfiable as written. | **`LIMIT_BEARING` stays seven** — imbalance is a categorical waveform property, not a ceiling. D3(i) is restated precisely, and the real defect is fixed rather than defined away: `SafetyAssessment` gains **`unsafe_at_any_amplitude`** and every render surface prints that no amplitude is safe, naming the check, instead of a number. **New commit C1.5**, placed before C1.6. | §2 D3, §5.1 |
| **85** | `io/report.py:217` printed `datetime.now(timezone.utc)` into the PDF's own visible byline, so every report was non-reproducible on its face independently of file metadata. | **Fixed in Phase 0, C0.3.** Recorded in §9. | §9 |
| **86** | The README quick-start transcript was hand-written and showed 5 checks where `assess()` emits 9, plus a k/charge-density pair no default configuration produces. Same class as 74 and 76, and absent from both the ledger and audit_literature S-24. | **Fixed in Phase 0, C0.4** — generated between markers from one script and gated in CI. Recorded in §9. | §9 |
| **87** | `viz/style.py` writes TIFF uncompressed: 47 MB for one four-panel 600 dpi figure. `pil_kwargs={"compression": "tiff_lzw"}` cuts it roughly tenfold at no quality cost. Ledger 61/M12 records the size but not the setting. | Deferred out of Phase 0 because it changes the bytes of a package output. **Assigned to C5.9**, which already owns the TIFF. | §5.5, §9 |

Two further amendments follow from executing C0.6:

- **The per-check ceiling oracle does not exist and is folded into C1.4, not C0.6.** C1.4's
  assertion named `oracles.fail_ceiling_for(check)`; C0.6 shipped `fail_ceiling_uA` (whole
  assessment) and deliberately did not add a per-check form, because the set it applies to
  is `LIMIT_BEARING`, which C1.4 itself defines. Signature, semantics and non-tautology
  argument are now in C1.4's row.
- **The ceiling oracles must be guarded against construction-time validation**, in the
  commit that introduces it. Both oracles rebuild a `SafetyCalculator` up to ~60 times per
  bisection across a `1e-12` to `1e6` µA bracket. Nothing in C1.9 validates `current_uA`
  today, so no breakage is expected — but if validation ever reaches amplitude, the upper
  bracket raises and the oracle crashes instead of returning a ceiling. The guard lands in
  **C1.9**, so it is not discovered by it.

### 1e. Amended after Phase 0b (oracle hardening)

Phase 0b made the oracles safe to assert against. Four consequences for Phase 1, and two
standing decisions.

| # | finding | v2 amendment |
|---|---|---|
| **i** | **Load-bearing.** C1.6's T1 asserts `a.limiting_current_uA == approx(fail_ceiling_uA(calc))`. After ledger 84 the package quantity is the minimum over `LIMIT_BEARING`, so the call must be `fail_ceiling_uA(calc, names=LIMIT_BEARING)` — the `names` parameter Phase 0b added. The worked-example ring hides the error (both forms give 20.0); the monophasic companion test in the same row is where they diverge, verified **0.0** against **15285.50941588086**. | C1.6's row restated. |
| **ii** | The `resting_potential_V` window check was scheduled in C1.9, six commits after the floor helper whose monotonicity precondition it is. | Split out into **new commit C1.2**, placed immediately before the floor commit. C1.9 keeps the non-finite class and the batch row errors. |
| **iii** | C1.4's `check_fail_ceiling_uA` was specified as a second bisection. It is now one line: `fail_ceiling_uA(calculator, names={check_name})`. A second bisection would give the per-check form its own probe ladder and its own `NonMonotonePredicate` handling, defeating the single-invariant-in-one-place property Phase 0b bought. Verified: all five pinned constants reproduce through the wrapper bit-exactly. | C1.4's row restated as a thin wrapper plus `brackets_the_check_ceiling`. |
| **iv** | C1.5 asserted `fail_ceiling_uA(calc) == 0.0`. The **witness** is strictly stronger: `amplitude_independent_failures(calc) == ("Charge balance",)` establishes the same thing across all 73 ladder probes rather than two sampled points, and it **names** the check — which is what `unsafe_at_any_amplitude` has to render. | C1.5's row uses the witness for both halves. |

**Decision — an out-of-window resting potential is rejected, not bisected around.** Evidence:
of 1824 swept configurations every non-monotone case is an out-of-window resting potential
and the check that un-fails is always Water window; across 630 in-window configurations
there were **0**. So rejection makes D2's monotonicity precondition *true*, not merely
asserted. C1.2 also re-points
`test_a_non_monotone_predicate_is_reported_not_bisected` and
`test_a_band_narrower_than_one_probe_step_is_reported` at a **stub calculator** returning a
scripted FAIL/PASS/FAIL sequence, because both are built on the `0.9` / `0.95` V fixtures
this commit makes unconstructible. That is not bookkeeping: C2.3 moves the DC-drift verdict
onto Water window, which can legitimately reintroduce amplitude dependence there, so the
guard must not become dead code in the interval.

**Decision — the ledger records the hash as made, and history is not rewritten.** The merge
policy is **no squash-merge and no rebase onto the default branch**, already written into
`CODE_MISTAKES_LOG.md`'s header and repeated in CONTRIBUTING at C7.5. No per-merge hash
rewriting is needed; §9 says so.

---

## 2. Seven conventions settled up front

**D1 — `NOT_EVALUATED` sits *below* `PASS`. Unchanged from v1.**
`Status.rank` becomes `NOT_EVALUATED: 0, PASS: 1, CAUTION: 2, FAIL: 3`. `SafetyAssessment`
gains a `not_evaluated` tuple and `describe()` prints
`Overall: PASS (2 checks not evaluated: ...)`. **v2 change:** that disclosure lands in
`report_to_json`, the PDF header and the GUI headline **in the same commit**, not in
Phase 5 — otherwise ~30 commits ship a bare `PASS` that is strictly less informative than
today's `NOT_EVALUATED` (execution M9). Closes 11, unblocks 67(c).

**D2 — a reported limit always floors; the forward inequality stays exact. Unchanged in
principle; the contract is completed.**
`neurostim/safety/_limits.py` gains `floor_to_pass(value, passes)` and
`format_limit(value, sig=4)`. **v2 additions (physics M2):**

1. Every predicate handed to `floor_to_pass` must be **declared monotone-decreasing in
   current**, asserted at the returned point (`passes(v)` and not
   `passes(nextafter(v, +inf))`).
2. **The settle budget is directional, and both halves raise a named error rather than
   returning an unsettled value.** *Downward*, `STEP_BUDGET = 4` floats of the seed,
   carrying the check, the value and the step count: the walk down corrects a one-ulp
   disagreement between a back-solve and its forward comparison, and a fifth step means
   they are not inverses (ledger 9). **Amended at C2.7 (ledger 98):** the walk down may
   *also* go as far as `PLATEAU_ALLOWANCE × plateau` below the seed when the caller
   declares a plateau, then bisects onto the boundary. A run the predicate cannot resolve
   can straddle the boundary from above as well as below: Shannon's seed lands five floats
   over it once `log10(Q/A)` enters the `[4, 8)` binade. With `plateau = 0` the walk down,
   and its message, are exactly the four-float budget above. **What it gives up (ledger 115):** inside
   `PLATEAU_ALLOWANCE × plateau` the widened walk no longer *detects* a non-monotone
   predicate. It bisects onto whichever transition it finds, and never returns a failing
   point. Monotonicity is therefore a precondition the check's own arithmetic must
   guarantee, not something `floor_to_pass` checks. That is why ledger 104's flickering
   drift clause was fixed at its source (C2.8) rather than by a wider plateau. *Upward*, a **distance**
   `max(CLIMB_TOLERANCE × value, PLATEAU_ALLOWANCE × plateau)` bracketed exponentially
   in ulps and then bisected, carrying the check, the value, the point reached and the
   budget: the walk up crosses a plateau of the check's own making, whose length says
   nothing about the back-solve, so a step count is the wrong unit there (C1.10). v1's
   single 4-step budget described only the first half.
3. **`plateau` is declared by the caller, in the value's own units, and defaults to 0.0**
   — the smallest change in the limit the predicate can resolve. A relative bound alone
   is not sufficient and no constant makes it sufficient: where a predicate adds the
   amplitude's effect to a *constant* (the water window adds an excursion to
   `resting_potential_V` and compares the sum against a window edge), one ulp of that sum
   is a run of amplitudes the check cannot tell apart, its width in current is fixed by
   the constant rather than by the limit, and so its width *relative to the limit* grows
   as `1/limit` without bound. Measured at `CLIMB_TOLERANCE = 1e-9` with no plateau
   declared: **4487 of 70 831 edge-clustered configurations raised `LimitDidNotSettle` on
   inputs C1.2 accepts**, every one of them Water window —
   `resting_potential_V = -0.59999999` on a 100 µm Pt disc, 1e-8 V inside the window,
   among them (ledger 88). `_water_window_ceiling_uA` converts `ulp` of the largest
   potential in its own arithmetic back through `C·A/PW` and declares that.
4. `resting_potential_V` is validated against the material's window **at construction**, in
   **C1.2 — the commit immediately before the floor helper**, not six commits later.
   Without it the water-window predicate is two-sided and non-monotone (False–True–False),
   and "largest float ≤ value that passes" is not the safe answer. Phase 0b measured the
   scope: over 1824 swept configurations every non-monotone case is an out-of-window
   resting potential and the check that un-fails is always Water window; across 630
   in-window configurations there were none. Rejecting the input is therefore sufficient to
   make the monotonicity precondition true rather than merely asserted.
5. `charge.cic_max_current_uA` — a *second*, separate back-solve behind
   `SafetyCalculator.max_current_cic_uA`, hence behind every CSV row and the figure — is
   floored explicitly and asserted equal to `a.charge.max_current_uA` (execution M4).
6. Render sites: `io/report.py`, `assessment.py`, `charge.py` **plus** `gui/app.py:332`
   (`:.4g`), `viz/plots.py:211` (`:.3g`, verified output `binding limit 141 µA`) and
   `uncertainty.Interval.describe` (execution M5).

Closes 9, 49, 88.

**D3 — the limiting current is the minimum over every check that produces a limit.**
Core claim unchanged and independently confirmed: the worked example reports
141.37166941154072 µA while `Microelectrode charge/phase` and `Chronic degradation` both
FAIL; the binary search returns exactly 20.0 µA (ratio 7.0686). Only 4 of 9 checks expose a
finite margin today, so every limit-bearing check must first be given one.

**v2 decisions the reviews forced:**

- **`margin` is the ratio of the FAIL ceiling to the applied current**, not the CAUTION
  ceiling and not `headroom/excursion`. Verified the difference matters: for
  `DiscElectrode(100,"Pt")` at 200 µs the chronic FAIL ceiling is 19.635 µA and the CAUTION
  ceiling 7.854 µA; on the worked-example ring, 70.686 vs 28.274. And the naive
  headroom reading of the water-window margin is **negative** at `resting_potential_V = 0`
  (−21.095 µA against a true 58.905 µA), which a finiteness test and a one-sided `<= 20.0`
  both admit (execution B4).
- **`LIMIT_BEARING` is defined**: Shannon (when evaluated), Charge injection, Current
  density, Microelectrode charge/phase, Compliance, Chronic degradation, Water window —
  seven. Validated envelope and Charge balance impose no current ceiling and stay `inf`.
  **Amended at C3.11 (ledger 133, user decision): eight.** *Counter charge injection* joins,
  emitted only when a `counter_electrode` is supplied. Since C3.5 the counter's area and
  material are inputs, and its charge density moves with amplitude. A counter check left
  outside `LIMIT_BEARING` would be an amplitude-dependent verdict there, breaking the
  invariant that licenses `unsafe_at_any_amplitude`, so it must bear a ceiling.
- **`Check` gains `kind`** (`tissue` / `electrode-chronic` / `electrode-acute` /
  `instrument`) **and `provisional: bool`**. The scalar headline stays a single minimum over
  all seven — programming above the compliance limit means the protocol is not delivered as
  specified, which invalidates every other margin — but `limiting_current_by_kind` is
  reported alongside, and the docstring stops saying "the number to programme against"
  (physics M1a, M1c, m6). `provisional` travels with the margin so a caveated limit is
  visible when it binds (physics m6).
- **`limits_incomplete: bool`** is True whenever a limit-bearing check is NOT_EVALUATED for
  the protocol as given, and is rendered by `describe()`, `report_to_json`, the PDF and the
  GUI. A limit over a knowingly-incomplete candidate set is ledger 1 in a new place
  (physics B4.2).
- **"Limiting current" means the highest amplitude at which no LIMIT-BEARING check FAILs**
  (ledger 84). The qualifier is load-bearing and v2 originally omitted it: the unqualified
  form disagrees with the minimum over `LIMIT_BEARING` whenever a **non**-limit-bearing
  check FAILs, and a non-limit-bearing check's verdict is amplitude-independent by
  construction — that is what "bears no limit" means. Verified over three configurations at
  `1e-12` and `1e6` µA: **no** non-limit-bearing check changes status between the two
  brackets, while five to six limit-bearing ones do.
  `CAUTION_MARGIN = 2.0` is a downgrade factor, not a limit.
- **The limiting current is therefore not the same as "safe", and the package must say so
  rather than rely on the reader.** `SafetyAssessment` gains

  ```python
  unsafe_at_any_amplitude: tuple[Check, ...]
      = tuple(c for c in checks if c.status is Status.FAIL and c.name not in LIMIT_BEARING)
  ```

  Emptiness is the boolean; the tuple exists so every surface can **name** the check. When
  it is non-empty, `describe()`, the PDF, `report_to_json`, the GUI headline and the figure
  annotation must print that **no amplitude is safe and which check makes it so**, in place
  of a number — not beside one. Verified today: the monophasic band prints
  `Limiting current: 1.529e+04 uA (Shannon tissue-damage criterion)` while
  `failed == ['Charge balance']` and the oracle ceiling is 0.0.

  **This is a separate field from `limits_incomplete`, not a reuse of it**, because the two
  carry opposite instructions to the reader. `limits_incomplete` says *the number may be too
  high — a candidate was missing*; `unsafe_at_any_amplitude` says *there is no number*. A
  single flag would force one rendering for both, and the correct rendering differs. A
  monophasic protocol sets both, and `unsafe_at_any_amplitude` takes precedence.

  `limiting_current_uA` keeps its value (the minimum over `LIMIT_BEARING`) — it is still
  what `limiting_current_by_kind` decomposes and what C1.6's round-trip pins — but it is no
  longer *presented* bare when the tuple is non-empty.

Closes 1, 66, 84; needs D2 first (see §4 for the corrected reason).

**D4 — one space convention per geometry, declared on the electrode.**
`Electrode` gains `environment: Literal["half_space", "full_space"]`. **v2 change (physics
M5): an instance field with a class-appropriate default, not a class property**, because
five shipped presets model immersed, non-planar electrodes as equal-area discs
(`mccreery_microelectrode`, `mccreery2010_chronic`, `beebe_iridium_wire`, `weiland_tin`, and
`rose_robblee_typeA` which genuinely is planar). They are tagged explicitly in the same
commit that flips their `access_resistance_is_exact` to False (ledger 21).

Flush planar (Disc, Ring, Rectangular) and Hemispherical → `half_space`; immersed
volumetric (CylindricalBand, Microwire, Sphere) → `full_space`. Both
`models/field._geometry_factor` (2π vs 4π) and `geometry/base.access_resistance_ohm` read
that one property.

**v2 change (physics B2): no cylinder override.** Band and microwire use the equal-area
sphere `1/(4πσa_sphere)`, `access_resistance_is_exact = False`, with the measured accuracy
in the docstring. Re-run FD Laplace solve (converged to 0.1 %, σ = 0.35 S/m, d = 1270 µm):

> **Corrected at C3.7 (ledger 127).** The table below was *not* converged: its radial cells
> were a fixed fraction of the shaft radius, so the band edge was under-resolved. The
> regenerated solve (first cell tied to the band height, box- and Richardson-extrapolated,
> checked against Newman's disc to 0.009 % and against an independent FV solve to 0.3 %)
> gives FV = 653.4, 520.4, 473.7, 353.8, **327.6**, 252.3, 96.7 Ω for the rows below. So the
> sphere is +22.5, **+10.2, +6.9**, +1.2, **+0.6**, +0.3 and +17.1 %: high at every aspect,
> not "within 2 %". The conclusion stands (sphere, not `ln(2L/r)`), but not for accuracy
> everywhere: at aspect 0.5 the log form is +4.8 % against the sphere's +6.9 %. It is
> rejected for being negative below 0.25, non-monotone, discontinuous, 21.5 % *low* at
> 0.39, and 36–48 % high from aspect 1 up. The original table is kept for the record:

| aspect h/d | FD true | eq-sphere | eq-disc (today) | v1's `ln(2L/r)` |
|---|---|---|---|---|
| 0.200 | 739.9 | 800.6 (+8.2 %) | 1257.6 | **−399.5** |
| 0.390 | 559.8 | 573.3 (+2.4 %) | 900.6 | 408.3 |
| 0.500 | 502.2 | 506.4 (+0.8 %) | 795.4 | 496.4 |
| 1.000 | 363.7 | 358.1 (−1.5 %) | 562.4 | 496.4 |
| 1.181 | 335.1 | 329.5 (−1.7 %) | 517.5 | 470.7 (+40.5 %) |
| 2.000 | 255.0 | 253.2 (−0.7 %) | 397.7 | 372.3 |
| 10.00 | 96.3 | 113.2 (+17.5 %) | 177.9 | 132.1 |

v1's form is negative below aspect ≈0.25, returns **496.3681 Ω for both aspect 0.5 and
1.0**, peaks at aspect 0.679, and jumps 38.6 % at its own `L/r = 2` switch. Ledger 20
supersedes ledger 16 and v2 follows it. Ledger 16 stays open as a documented limitation.

**v2 change (physics B1): the pin is not `V(r=a) == I·R_access`.** That identity is false
for disc/ring/rectangle by a **legitimate** π/2 (the point source is the disc's asymptote,
not its surface field; verified `V_exact(a) = 285.714286 mV = I·R` exactly while the 2π
point source gives 181.891 mV, ratio 2/π). Enforcing 1.0000 would force
`1/(4σa) → 1/(2πσa)`, a 57 % error manufactured by a test. The two pins that replace it are
in §5.3 C3.1, with the verified matrix showing they admit exactly one fix.

Closes 17, 20, 21; 16 documented.

**D5 — the pulse-duty excursion is deleted; the train duty cycle is a new, wired field.**
v1's diagnosis is right and is kept: McCreery 2010's duty is a train on/off schedule, so
comparing a pulse duty against it is a category error, and `EnvelopeResult.inside` is
unreachable today (verified: the *fit protocol itself*, 400 µs at 50 Hz, reports
duty fold 25.0 and `inside = False`).

v1's repair is wrong (physics B5). `duty = 2·PW·f·1e-6` for a symmetric biphasic pulse, so
`duty_fold ≡ pw_fold · f_fold` **exactly**. Verified: 100 µs at 200 Hz (4× outside on both
real axes) gives duty_fold 1.000; 600 µs at 75 Hz (inside on both) gives 2.250 and would
fabricate a Shannon CAUTION. v2:

- **Delete the pulse-duty excursion.** Verified this alone restores reachability:
  `inside` becomes True for `StimProtocol(50, 400, 50, 7*3600)` at area 0.1 cm². The
  module docstring states why — at fixed waveform symmetry it is the product of two
  excursions already reported with their own sourced directions, and no source in this
  bibliography gives it an independent basis.
- **Add `StimProtocol.train_duty_cycle: float = 1.0`** (continuous), feed it to
  `mccreery2010.duty_cycle_note`, and add a *train* duty excursion against McCreery 2010's
  continuous protocol — the comparison that source actually supports. At the default the
  fold is 1.0, so `inside` stays reachable.
- **Wire it into the models that claim to consume it** (physics M7): `average_current_uA`
  × train_duty, `rms_current_uA` × √train_duty, `n_pulses` × train_duty. `StimProtocol`'s
  own docstring already says duty cycle "governs average power dissipation, which is what
  the thermal model integrates"; a field only the citation string reads is a new silent
  failure one commit after C2.1's note warns against exactly that. Default 1.0 leaves every
  existing number byte-identical.

Also eliminates execution M3's percent-vs-fraction unit trap, since no numeric duty
reference remains.

Closes 6 and both its symptoms; 67(a).

**D6 — charge imbalance is expressible, and the FAIL is sourced.**
The parameterisation is bijective, not redundant, and survives. **v2 change (physics M3):
the field is `charge_recovery_ratio: float = 1.0`**, not `return_phase_amplitude_ratio`.
Under v1's own formula the return charge is `I·W·r_a`, so `r_a` is the fraction of charge
recovered; "amplitude ratio" reads as amplitude-to-amplitude and is only that when
`return_phase_ratio == 1`. A user setting `return_phase_ratio=0.25,
return_phase_amplitude_ratio=0.9` intending "return at 90 % amplitude" would get `3.6·I`.
The new name is what every downstream consumer actually reads.

**v2 change: the revived FAIL branch gets a sourced criterion — and it lives on the Water
window check, not on Charge balance.** A binary FAIL at `abs(net) > tol` turns a float
tolerance into a safety threshold: at 80 µA/200 µs/130 Hz a 0.1 % imbalance is 2.1 nA of net
DC, below anything this bibliography treats as damaging. The sourced criterion is C2.3's
DC-drift model — but **where** it is reported matters, and ledger 84 settles it:

- **Charge balance** states the imbalance categorically and carries **no** ceiling: FAIL for
  monophasic, CAUTION for a non-zero biphasic imbalance, with the net DC current and DC
  current density reported. It is not in `LIMIT_BEARING`, and its verdict must stay
  amplitude-independent, because that invariant is what makes
  `unsafe_at_any_amplitude` correct (D3).
- **Water window** absorbs the drift consequence and *is* limit-bearing, so the amplitude
  dependence lives where a ceiling can express it.

v2 originally put the drift verdict on Charge balance. That would have made a
non-limit-bearing check's status depend on amplitude and broken D3's new invariant one phase
after it was introduced. One mechanism, two consumers, but only one of them carries a limit.

`is_charge_balanced` switches to a tolerance relative to `charge_per_phase_uC` (closes 15).
Closes 3, unblocks 4.

**D7 — the counter electrode is an explicit input, and the default is visible.**
`SafetyCalculator` gains `counter_electrode: Electrode | None = None` and, when supplied,
`counter_separation_um: float` (required). **v2 change (physics M4):** `None` keeps today's
arithmetic — v1 is right to refuse silent doubling — but the compliance check returns
**CAUTION**, not PASS, with "monopolar single-interface budget assumed; supply
`counter_electrode` for a two-terminal estimate". Under-estimating `required_V` is the
anti-conservative direction and `compliance.py`'s own docstring says the stimulator drops
out of regulation silently; everywhere else this package downgrades for exactly this
(unverified CIC → CAUTION, non-disc Shannon → CAUTION).

**And the two-terminal ohmic term is not `2 × R`.** First-order superposition for two
compact electrodes of equivalent radius `a` at separation `d` gives
`R = (1/(2πσ))·(1/a − 1/d)`. For two adjacent Medtronic-3389 contacts that is 431.7 Ω
against 659.0 Ω for the naive series sum — the mutual term removes 34.5 %. Polarisation
terms *do* double (interfaces do not couple through the medium). The test is
`1.0 < ratio <= 2.0 + tol` with an exact `→ 2.0` assertion at large separation, never
"exactly double".

Closes 5.

---

## 3. Coverage verdict — the two measurements are both right, of different units

The contradiction is resolved, not adjudicated. Measured this session from the two existing
harnesses in the scratchpad (nothing installed; `coverage` and `pytest-cov` are absent from
`.venv` and stay absent):

| measurement | unit | result |
|---|---|---|
| test audit, `sys.monitoring` harness, PEP-649 phantoms excluded | **bytecode conditional-jump sites with both sides exercised** | **338 / 724 = 46.69 %** |
| execution review, `coverage.py` 7.16.1 default report | **source-level branch *arcs* taken** | **548 / 766 = 71.54 %** |
| `coverage.py`'s own data, re-aggregated to branch **points** | **source-level branch points with both exits exercised** | **185 / 383 = 48.30 %** |

Method: I read `coverage.py`'s per-file `executed_branches` / `missing_branches` arc lists,
grouped them by source line, and counted a point covered only when it had no missing arc —
the same rule the audit harness applies to jump sites. The result, **48.30 %**, is within
1.6 points of the audit's 46.69 %.

**Verdict: neither number is wrong and neither refutes the other.** The audit measured
decision points fully exercised; `coverage.py`'s headline measures arcs taken, which counts
a branch half-covered as half-credit. The denominators differ (724 vs 383) because the audit
counts bytecode jumps — `and`/`or` short-circuits, comprehension and loop exits — while
`coverage.py` counts AST branch statements; that difference cancels in the ratio.

The execution review's per-module refutations do not survive the same recasting:

| module | audit (jump points) | coverage.py points | coverage.py arcs |
|---|---|---|---|
| `safety/current_density.py` | 1 / 11 | **1 / 6** | 7 / 12 (58.3 %) |
| `safety/assessment.py` | 47 / 67 | **26 / 30** | 56 / 60 (93.3 %) |
| `units.py` | 0 / 2 | **0 / 1** | 0 / 2 |
| `models/vta.py` | 2 / 20 | **0 / 12** | 12 / 24 |
| `sensitivity.py` | 8 / 12 | **0 / 2** | 1 / 4 |

`current_density.py` has exactly **one** fully-exercised decision under both point metrics;
"58.3 %" is the arc figure and does not contradict the audit's finding. `assessment.py`'s
"93.3 %" is likewise arcs.

**What gates.** Branch **points**, computed by a committed `scripts/branch_floor.py` that
reads `coverage json` and re-aggregates arcs to points exactly as above. Not
`--cov-fail-under`, which the execution review correctly showed gates the blended
line+branch total (88.15 % on day one against a 46.7 floor — 41 points of slack, and it can
never ratchet). Baseline **48.30 %**; exit floor **80 %**, with a **60 % per-module floor**
for every module with ≥ 4 branch points. An 80 % point floor implies ≥ 87 % arcs, so the
execution review's proposed 85 % arc floor is subsumed rather than rejected.

Where the 198 uncovered points live (top 12, coverage.py points):
`models/thermal.py` 10/28 · `io/fem.py` 2/17 · `materials.py` 15/29 · `viz/plots.py` 6/20 ·
`models/vta.py` 0/12 · `models/field.py` 3/14 · `safety/compliance.py` 5/13 ·
`models/strength_duration.py` 1/9 · `safety/charge.py` 11/18 · `safety/water_window.py`
6/13 · `geometry/arrays.py` 3/9 · `safety/current_density.py` 1/6. Every one of these is
touched by a commit in §5.

---

## 4. Fix order and dependency graph

```
Phase 0  harness + oracles ───────────────────────────────────┐
             │                                                │
Phase 1  verdict core   D1 → margins → D2 → D3 → interval     │  (numbers move)
             │                                                │
Phase 2  data model     D6 → return-phase assessment          │  (numbers move)
             │          drift model → monophasic              │
             │          D5 → envelope repair                  │
             │                                                │
Phase 3  space/geometry D4 → current distribution → D7        │  (numbers move)
             │                                                │
Phase 4  provenance     materials → propagation → io → lit    │  (numbers move)
             │                                                │
Phase 5  io / viz / gui (consumes everything above)           │
             │                                                │
Phase 6  models (C6.3 depends on C3.1; rest parallelisable)   │
             │                                                │
Phase 7  release / docs / CI ─────────────────────────────────┘
```

| edge | reason | changed from v1? |
|---|---|---|
| C0.6 → every later test | The oracles must exist before the first assertion that needs one, or the tests get written against the code path they test. | **new** |
| C0.3 → C0.4 | Determinism must be pinned before content is pinned. Verified: 5 of 8 artifacts differ between two identical runs (SVG `<dc:date>`, PDF `/CreationDate`, matplotlib's random `svg.hashsalt` — identical file lengths, only element ids differ). | **new** |
| margins → D3 | Chronic degradation and water window carry no `margin` today, so the minimum cannot see them. Verified: `assessment.json` records `null` for 5 of 9. | unchanged |
| **T2b → D3, not D2 → D3** | v1 has this backwards. Verified T2's stated parametrisation: 52/54 fail as *whole assessments* today, of which only 12 are the float bug (all ≤ 2 ulp) — the other 40 are structural and are cleared by C1.6, not by flooring. What C1.3 genuinely owes C1.6 is the **helper**: `floor_to_pass` cannot be applied to the four new limits until D3 defines their forward predicates, so the helper lands at C1.3 and its *application* to the new limits lands inside C1.6 (physics m2). | **corrected** |
| D1 → D3 is **soft** | v1 calls it hard, claiming the rank change supplies the ran/did-not-run predicate. It does not — `c.status is not Status.NOT_EVALUATED` is available today at any rank order. C1.6 is not blocked if C1.1 proves contentious (physics m1). | **corrected** |
| **C1.2 → C1.3** | D2 point 1 asserts that every predicate handed to `floor_to_pass` is monotone-decreasing. The water-window predicate is not, for out-of-window resting potentials — and only for those (1824 configurations swept, 0 non-monotone among 630 in-window). The rejection must land before the helper that assumes it. | **new (amendment)** |
| **C1.4 → C1.5 → C1.6** | `unsafe_at_any_amplitude` is defined by `LIMIT_BEARING` membership, which C1.4 introduces; and C1.6's pin `limiting_current_uA == fail_ceiling_uA(calc)` is unsatisfiable until C1.5 has made the exclusion explicit (ledger 84, verified 15285.5 vs an oracle 0.0). | **new (amendment)** |
| C2.3 → C2.4 and C2.1 | One DC-drift model serves both the monophasic water window and the unbalanced-biphasic criterion — but the drift **verdict** is reported on Water window (limit-bearing), never on Charge balance, so C1.5's invariant survives Phase 2. | **new** |
| **C1.5 → C2.3, C5.1** | C2.3 must keep the drift verdict off Charge balance, so C1.5's invariant — a non-limit-bearing check's verdict is amplitude-independent — survives Phase 2; and C5.1's figure must honour the flag rather than annotate a binding limit. **Corrected at C2.1:** this edge also claimed C2.1 inherits C1.5's rendering contract, because an unbalanced biphasic protocol would fail amplitude-independently. D6's v2 change makes that unreachable — a partial recovery is a CAUTION here and a ceiling on Water window — so C2.1 is no longer a dependant of C1.5. | **new (amendment)** |
| D6 → 4 | Return-phase current density and compliance cannot be evaluated until imbalance and independent amplitude exist. | unchanged |
| D5 ⇔ D6 | Both are `StimProtocol` fields; both ripple into `io/tabular.py`, `io/report.py`, `report_to_json` and the GUI form. Pay the ripple once. | unchanged |
| D4 → D7 | The two-interface budget sums two access resistances; both must already be computed under one convention. | unchanged |
| **C3.1 → C6.3** | `dT ∝ R_access²`. Verified: C3.1 moves the DBS band 517.5 → 329.5 Ω, which moves C6.3's headline by (329.5/517.5)² = 0.4054. Phase 6 is *not* fully parallel; C6.3 is a dependent. | **corrected** |
| **C3.1 → C5.10, C3.1 → C7.3** | `io/fem.compare_with_point_source` calls `potential_V` with no `electrode=`, so after D4 it silently stays full-space while every planar assessment becomes half-space — inside the utility C7.3's FEM-validation claim rests on (physics m4). | **new** |
| 19 → 60, 59 | One root cause, three surfaces. Fix the propagation, then the two renderers. | unchanged |
| Phase 4 → C7.4 | README's PEDOT row (74) and the two inert-flag claims (76) can only be written truthfully after the materials and propagation fixes land. **But the transcript regenerates on every numeric commit**, not once at C7.4 (execution M13). | **corrected** |

---

## 5. Commits, tests-first

Each commit lands the failing test(s) **first** in the same commit, then the fix, then the
doc/artifact updates. `pytest -q` must be red on the test alone and green after.
"Why not tautological" names what the expected value is derived from — it is never the code
path under test.

**Fixture rule, earned from a surviving mutant in Phase 0b.** Any round-trip or forwarding
test must use values that differ from every default the code could silently fall back to.
A forwarding defect in `rebuild_at` survived a signature guard, a frozen-set test and a
human review, and died only to mutation testing — because the fixture sat on the argument's
own default, so dropping the argument changed nothing observable. Where a parameter has a
default, the fixture must not use it.

### 5.0 Phase 0 — harness and oracles (6 commits, no behaviour change) — **LANDED** `3c66e24..7e40799`

| # | subject | closes | test that must fail first | why it cannot pass tautologically |
|---|---|---|---|---|
| C0.1 | `build: gate branch-POINT coverage with a committed script; add Python 3.14 to CI` | 68 (partial), T23, T24 | `scripts/branch_floor.py --min 48.0` exits non-zero when fed a synthetic report below the floor; CI job absent today | The floor is computed from `coverage json` arcs re-aggregated to points by a script under review; the metric and the denominator are both in the repo, not in a flag. Baseline 48.30 %. |
| C0.2 | `test: add tests/test_units.py and drop the grep subprocess` | 65, 69 (§8.1), T10, T20 | T10 — four unit-conversion mutants survive today; `units.py` has no importing test and 0 of 1 branch points covered | Expected values are SI identities written longhand (`1 µA × 1 µs = 1e-12 C = 1e-6 µC`; `1 mm² = 0.01 cm²`), not round-trips through the converters. |
| C0.3 | `build: make every generated artifact byte-reproducible` | 85, prerequisite for C0.4 | new: run `examples/worked_example.py` twice into clean directories and diff — 5 of 8 differ today (verified) | The assertion is a diff of two runs of unchanged code; nothing in it is computed by the code under test. Fix: `SOURCE_DATE_EPOCH`, `metadata={"Date": None, "Creator": None}` on every `savefig`, fixed `rcParams["svg.hashsalt"]`, `reportlab.rl_config.invariant = 1`. **Execution found a fifth cause the plan had not seen (ledger 85): `io/report.py:217` printed `datetime.now(timezone.utc)` into the PDF's own visible byline.** |
| C0.4 | `build: generate example_output and the README transcript from one script` | 86, 61/M12 (partial), enables 74, 76, 78/S-24 | new: `scripts/regenerate_example_output.py` output must equal what is committed, and must include the README quick-start block | Byte comparison against committed files. Load-bearing: the 47 MB uncompressed RGBA TIFF leaves the repo here, and every later numeric commit reruns one script instead of hand-editing eight surfaces. **Execution confirmed ledger 86: the hand-written transcript showed 5 checks against 9 emitted.** |
| C0.5 | `build: repair and gate the mistakes ledger` | 69 (gate), execution M6 | new: `scripts/ledger_check.py` — rows 8 and 46 parse to 13 and 11 fields against the table's 9, because of unescaped `\|` in `min(\|cathodic\|,\|anodic\|)` | A parser over the markdown source; expected field count is the header's. Also asserts every entry number appears in §9 with a commit id present in `git log`. |
| C0.6 | `test: add tests/oracles/ — independent expected-value generators` | prerequisite for B4's repairs | new: each oracle pinned to a hand-computed constant — the suite fails to import today | **This is the structural answer to "tests that pass for the wrong reason".** Four oracles: (a) `fail_ceiling(calc)` — binary search for the highest amplitude at which no check FAILs, written from `assess().failed` only, verified to return exactly **20.0** on the worked example; (b) `disc_surface_potential(I, R, a, r) = (2/π)·I·R·arcsin(a/r)` — the exact half-space disc solution, verified `V(a) = 285.714286 mV = I·R` exactly; (c) `drift_time_s` — pulse-by-pulse accumulation loop, verified to reproduce the closed form to within one pulse at **0.2558 s**; (d) `FD_BAND_REFERENCE` — the converged FD Laplace table above, generator committed at `scripts/fd_band_reference.py`. **As landed the names are `fail_ceiling_uA`, `disc_surface_potential_V`, `drift_time_s` / `drift_time_s_closed_form`, `FD_BAND_REFERENCE`, plus `rebuild_at`, `no_check_fails` and `brackets_the_ceiling`. The per-check ceiling this plan called `fail_ceiling_for` is deliberately NOT here — it is keyed to `LIMIT_BEARING`, which C1.4 defines, so it lands in C1.4.** |

### 5.1 Phase 1 — the verdict core (11 commits)

| # | subject | closes | test that must fail first | why it cannot pass tautologically |
|---|---|---|---|---|
| C1.1 | `fix(safety): rank NOT_EVALUATED below PASS and surface unevaluated checks everywhere` | 11, 67(c), 61/M1 (headline half) | **T17** — `SafetyCalculator(DiscElectrode(2000.,"SIROF"), StimProtocol(20,400,50,3600)).assess().status is Status.PASS`; returns NOT_EVALUATED today for every macroelectrode | The expected status is named literally; the rank order is asserted as four explicit inequalities. Scope includes `report_to_json`, the PDF header and the GUI headline in this commit (execution M9). |
| C1.2 | `fix(safety): reject a resting potential outside the material's own water window` | 14 (part), 84 (oracle consequence) | new: `SafetyCalculator(DiscElectrode(100.,"Pt"), ..., resting_potential_V=0.9)` must raise `ValueError` naming the window — 0.9 V is already past Pt's +0.8 V anodic limit at rest. Same commit: `tests/test_oracles.py::test_a_non_monotone_predicate_is_reported_not_bisected` and `::test_a_band_narrower_than_one_probe_step_is_reported` are re-pointed at a **stub calculator** returning a scripted FAIL/PASS/FAIL sequence | **Split out of C1.9 and moved six commits earlier** because D2 point 1 requires every predicate handed to `floor_to_pass` to be monotone-decreasing and asserts it at the returned point — and the water-window predicate is non-monotone for exactly the inputs C1.9 would have rejected six commits later. Fixing the input class before the helper that assumes it is the ordering that makes the assertion meaningful rather than aspirational. Evidence: over 1824 swept configurations **every** non-monotone case is an out-of-window resting potential and the check that un-fails is always Water window; across 630 in-window configurations there were **0**. **The stub re-point is not bookkeeping.** Both guard tests are built on `resting_potential_V = 0.9` / `0.95`, which this commit makes unconstructible, so they would silently stop exercising `NonMonotonePredicate`. A stub keeps the guard live — and it must stay live, because C2.3 moves the DC-drift verdict onto Water window, which can legitimately reintroduce amplitude dependence there. Non-tautology: the stub's FAIL/PASS/FAIL script is written in the test, so the expected `NonMonotonePredicate` is a property of the script, not of any package verdict. |
| C1.3 | `fix(safety): floor every reported limit, at every render site` | 9, 49 | **T2a** — `at_limit.charge.passes and at_limit.shannon.passes` over 9 materials × 3 policies × 2 polarities; 12/54 fail today with `100.00000000000001 > 100.0` | The oracle is IEEE, not the code: `passes(limit)` true and `passes(nextafter(limit, +inf))` false. Plus a property test over random `(area, pulse_width, k)`. Scope adds `cic_max_current_uA`, the GUI, the figure annotation and `Interval.describe` (execution M4, M5). |
| C1.4 | `fix(safety): give every limit-bearing check a margin, a kind and a provisional flag` | 1 (prerequisite), 30 (partial) | new: for each of the seven `LIMIT_BEARING` checks, `c.margin * p.current_uA == approx(oracles.check_fail_ceiling_uA(calc, c.name), rel=1e-9)` | **The per-check oracle lands here, not in C0.6** (amendment 2): it is keyed to `LIMIT_BEARING`, which this commit defines, so it cannot be specified earlier. **It is a one-line wrapper, not a second bisection** — Phase 0b gave `fail_ceiling_uA` a `names` parameter, so `check_fail_ceiling_uA(calculator, check_name, **kw) = fail_ceiling_uA(calculator, names={check_name}, **kw)`, plus `brackets_the_check_ceiling` wrapping `brackets_the_ceiling` the same way. A re-implementation would give the per-check form its own probe ladder and its own `NonMonotonePredicate` handling, defeating the single-invariant-in-one-place property that Phase 0b bought. Semantics carry over unchanged: `0.0` if the check FAILs at the lower bracket, `inf` if it never FAILs — so a NOT_EVALUATED check yields `inf`, matching `margin = inf`. Verified: all five pinned constants reproduce through the wrapper bit-exactly. **Non-tautology:** it reads exactly one bit per probe — one named check's `status is Status.FAIL` — and never reads `margin`, `max_current_uA`, `limiting_current_uA`, `kind` or `LIMIT_BEARING`. Landing in the same commit as `margin` does not make it circular: the value comes from bisection over the package's verdict, the same relationship `fail_ceiling_uA` already has to `limiting_current_uA`. `tests/test_oracles.py` pins it to hand constants on `DiscElectrode(100,"Pt")` at 80 µA/200 µs — Chronic degradation **19.634954084936204** (= 50/203.7 × 80), Water window **58.90486225480862**, Microelectrode charge/phase **20.0**, Charge injection **39.26990816987241**, Current density **86.42793360039114** (all verified). A finiteness assertion is explicitly **not** sufficient: the naive water-window margin is −21.095 µA and finite. |
| C1.5 | `fix(safety): refuse to report a limiting current for a protocol unsafe at any amplitude` | 84 | new: monophasic `CylindricalBandElectrode(1270,1500,"PtIr")` at 90 µs/130 Hz — **no** render surface may present a bare limiting current, and each must name `Charge balance`. Verified today: `describe()` prints `Limiting current: 1.529e+04 uA (Shannon tissue-damage criterion)` with `failed == ['Charge balance']` and an oracle ceiling of `0.0`. Second assertion, pinning the definition: for every check **not** in `LIMIT_BEARING`, its status at 1e-12 µA equals its status at 1e6 µA | The expected value is an **absence** — a rendered string that contains no amplitude — checked against the oracle's **witness**, `amplitude_independent_failures(calc) == ("Charge balance",)`, not against a bare `fail_ceiling_uA(calc) == 0.0`. The witness is the stronger statement in both directions: it establishes amplitude-independence across all 73 ladder probes rather than two sampled points, and it **names the check** — which is precisely what `unsafe_at_any_amplitude` has to render, so the test asserts the thing the feature promises. Use it for the second assertion too, in place of the two-bracket comparison. Verified: `amplitude_independent_failures` returns `('Charge balance',)` for the monophasic band and `()` for the worked-example ring. Scope: `describe()`, `report_to_json`, the PDF header, the GUI headline — the figure annotation follows at C5.1, which is where `viz` stops computing its own minimum. |
| C1.6 | `fix(safety): the limiting current is the minimum over every limit-bearing check` | 1, 66 | **T1** (rewritten) — `assert not a.unsafe_at_any_amplitude` as an explicit, visible precondition, then `a.limiting_current_uA == approx(oracles.fail_ceiling_uA(calc, names=LIMIT_BEARING), rel=1e-9)`, `> 0`, and `== approx(20.0)` on the worked example; plus **T2b** (`not at_limit.failed`), moved here from C1.3; plus a companion test that a monophasic protocol presents **no** bare limiting current on any surface | The oracle is the binary search; the 20.0 is independently pinned to `cogan2016.MICROELECTRODE_DAMAGE_THRESHOLD_NC_PER_PHASE / 200 µs`. **`names=LIMIT_BEARING` is load-bearing and was missing** (amendment 1e): after ledger 84 the package quantity is the minimum over the seven, so the unrestricted oracle is a different number. The worked-example ring hides the error — both forms return 20.0 — and the monophasic companion test in this same row is where they diverge: verified **0.0** unrestricted against **15285.50941588086** restricted, matching the package's 15285.509415880857. **The precondition is asserted rather than assumed** (amendment 1d): without it T1 is unsatisfiable for any protocol with an amplitude-independent failure — verified 15285.509415880857 against an oracle 0.0 — and silently narrowing the parametrisation would hide exactly the case C1.5 exists to fix. v1's `min(c.margin * I ...)` form is the implementation restated and is dropped. |
| C1.7 | `fix(safety): limiting_mechanism must name a check that ran` | 1 (§9b.1) | **T3** — `DiscElectrode(40.,"PEDOT")` at 200 µs reports **99.6724 µA "(Shannon tissue-damage criterion)"** while that check is NOT_EVALUATED (verified) | The expected mechanism is derived from the check statuses, which C1.7 does not compute; the failing case is pinned to Cogan 2016's macro/micro boundary. This is a **value** change, not just a label — §6 has a row (physics m3). |
| C1.8 | `fix(safety): widen the limiting-current interval to the same candidate set as the point estimate` | 1 (interval surface) | **T16**, pulled forward from v1's C1.8 — `a.limiting_current_interval_uA.contains(a.limiting_current_uA)`; **18 of 18** cases fail after C1.6 (verified: ring interval 141.37–212.06 against a point estimate of 20.0) | Containment is a property of two independently computed objects; the interval is built from published ranges (Shannon 1.5–2.0, the full material range) and per-check margins, not from the point estimate. |
| C1.9 | `fix(safety): reject non-finite settings at construction, and record row errors` | 13, 14 (remainder), 52 | new: `SafetyCalculator(..., compliance_V=float("nan"))` must raise `ValueError`; a batch row that raises must appear with `status="ERROR"` and the message. **The `resting_potential_V` window check moved to C1.2**; what stays here is the non-finite class | The raise is asserted by type and message, and the row contract is asserted on the frame. **Resolves execution M2:** v1's C1.6 required a raise while C5.5 required a recorded row four phases later — both land here. **Also lands the oracle guard** (amendment 3): both ceiling oracles rebuild a `SafetyCalculator` up to ~60 times per bisection over a `1e-12`–`1e6` µA bracket, so `tests/oracles/fail_ceiling.no_check_fails` must catch `ValueError` and return `False` — an amplitude the package refuses to construct is not an amplitude at which nothing fails. Nothing here validates `current_uA` today, so no oracle breaks; the guard lands with the validation so that a later extension to amplitude is caught by a test rather than by a crashed bisection. Pinned by a case whose settings reject a high amplitude: the oracle must return the largest constructible amplitude, not raise. |
| C1.10 | `test: pin a FAIL and both boundary sides for every safety check` | 63, 64, 67(a,b) | **T8** (six reachable FAIL states, listed in `audit_tests.md` §10) + **T9** (`<=` vs `<` at the line) | Each threshold is pinned to its stored source sentence (Shannon k = 1.5; Pt CIC 50–150 µC/cm²; Pt window −0.6/+0.8 V; Pt dissolution 20–50 µC/cm²), and the boundary is approached from both sides by `nextafter`. Kills S3, C2, P3, A5, A3, A4. |
| C1.11 | `test: pin monotonicity, interval containment and dimensional consistency` | 69 | **T15**, **T11**; T16 already landed at C1.8 | T11's expected values are dimensional identities (`Q/A × A == Q`; `(4/3)πr³` written out) — kills M4 and M5, which the existing ratio-only test cannot see. T15 asserts an ordering, not a value. |

### 5.2 Phase 2 — data model (5 commits)

| # | subject | closes | test that must fail first | why it cannot pass tautologically |
|---|---|---|---|---|
| C2.1 | `feat(protocol): make charge recovery an independent input` | 3, 15 | **T12** — `charge_recovery_ratio=0.9` gives `net_charge_per_pulse_uC ≈ 0.1 × charge_per_phase_uC`; today `net_charge ≡ 0` for every ratio | The expected 10 % residual is arithmetic on the inputs, not a call into the protocol's charge properties. Must include the consumer wiring — `io/tabular.py` (`asdict(calc.p)` and the batch aliases), `io/report.py`, `gui/app.py` — in this commit. **Corrected against D6 at execution (C2.1):** this row originally said an unbalanced biphasic protocol inherits C1.5's contract because its Charge balance FAILs. Under D6's v2 change it does not — Charge balance is CAUTION for a partial recovery and FAILs only for a waveform that recovers *nothing* (monophasic, or `charge_recovery_ratio == 0`). "No amplitude is safe" would be a false claim for a partially recovered pulse: the mechanism is DC drift, whose time to the window edge rises without bound as amplitude falls, so the ceiling belongs on Water window (C2.3), which bears one. T12 therefore asserts the CAUTION, the reported net DC and its density, and that `limiting_current_uA` stays a number. |
| C2.2 | `fix(safety): evaluate the return phase in current density and compliance` | 4 | **T13** — `return_phase_ratio=0.25` must give a worse current-density margin than symmetric; identical today (0.3183 A/cm² both) | The expected 4× is computed from `return_phase_current_uA`, a quantity the package already exposes and never reads. Plus a golden assertion that every **symmetric** protocol is byte-identical across this commit. |
| C2.3 | `feat(safety): model DC drift out of the water window` | prerequisite for 2 and 3's criterion, 84 (invariant) | new: for `StimProtocol(3000,90,130,1, waveform="monophasic")` on a 0.05985 cm² Pt band, the reported drift time is **0.2558 s** (verified: 0.6 V × 250 µF/cm² × 0.05985 cm² / 35.1 µA) | The oracle is C0.6's landed `drift_time_s` — a pulse-by-pulse accumulation loop, independent of `drift_time_s_closed_form`; they must agree to within one pulse. **The drift verdict is reported on the Water window check, never on Charge balance** (D6, ledger 84): Charge balance is not limit-bearing and its status must stay amplitude-independent, so a second assertion re-runs C1.5's bracket test (status at 1e-12 µA equals status at 1e6 µA for every non-limit-bearing check) on an unbalanced biphasic protocol. |
| C2.4 | `fix(safety): stop applying biphasic-measured limits to monophasic protocols` | 2 | **T4** (rewritten, four assertions) — see below | See below. |
| C2.5 | `fix(safety): delete the pulse-duty excursion; add and wire the train duty cycle` | 6, 67(a) | **T14** (rewritten) — `envelope.evaluate(StimProtocol(50,400,50,7*3600), 0.1).inside` is True (verified unreachable today, duty fold 25.0), **and** the excursion list contains no pulse-duty entry, **and** `StimProtocol(50,600,75,3600)` produces no concerning excursion | The deletion is pinned by the absence assertion — a re-referenced excursion would pass the first clause and fail the second. The 600 µs/75 Hz clause pins the fabrication case v1 would have created (verified duty_fold 2.25 with both real axes inside). Wiring is pinned by `rms_current_uA(train_duty=0.5) == approx(rms_current_uA(1.0)/√2)`. |

**C2.4 in full.** v1's C2.4 is unsatisfiable *and* a regression: removing candidates from a
minimum can only raise it, and v1's design produces **110 cases out of 1134** where the
monophasic limit is strictly higher than the biphasic one (reproduced this session; e.g.
`DiscElectrode(150,"SS316LVM")` at 200 µs, 17.67 → 20.00 µA). v2:

1. **Charge injection → NOT_EVALUATED** with "every stored CIC was measured biphasic
   (Merrill 2005); no source here validates it for monophasic delivery". Unchanged from v1
   and endorsed by the physics review.
2. **Water window → evaluated by DC drift** (C2.3), not NOT_EVALUATED. Ledger 2's finding
   is that the answer is affirmatively wrong in the unsafe direction, and the correct
   conservative answer is computable from quantities the package already holds. FAIL when
   `t_exit < train_duration_s`; CAUTION with the time reported otherwise; never PASS. Its
   current ceiling enters the candidate set — **0.0 for a continuous train**, which is the
   honest answer under a capacitive-interface model and is consistent with the charge-balance
   FAIL that a monophasic protocol carries regardless.
3. **A monotonicity cap**: `limiting_current_uA` for a monophasic protocol is additionally
   capped at what the same electrode and protocol would report biphasic. A strictly worse
   waveform can never earn a higher limit.
4. **`limits_incomplete = True`**, rendered everywhere.

Verified: v2's design reduces the 110 inversions to **6**, all on Ta2O5 — the one shipped
material with no water window on record, so no drift ceiling exists for it. The cap closes
those 6 by construction.

**T4's four assertions, none tautological:**
(a) on the 110 cases v1 would have inverted, `mono.limiting_current_uA < bi.limiting_current_uA`
**strictly**, with the expected value from C0.6's drift oracle — the cap alone would only give
`≤`, so this clause fails if the drift model is not wired in;
(b) `mono.status is Status.FAIL`;
(c) `"Charge injection limit" in mono.not_evaluated` and `mono.limits_incomplete is True`
for Ta2O5;
(d) the ledger-2 case reports a drift time of 0.2558 s ± 1 %, against the integrator.

### 5.3 Phase 3 — space convention, distribution, counter electrode (6 commits)

| # | subject | closes | test that must fail first | why it cannot pass tautologically |
|---|---|---|---|---|
| C3.1 | `fix(geometry): settle one half-space/full-space convention per geometry` | 16 (documented), 17, 20, 21 | **T5** (rewritten, two pins) — see below | See below. |
| C3.2 | `fix(safety): report the current distribution of the actual geometry` | 18 | new: a sphere and a flush hemisphere must report a **uniform** primary distribution, not the disc's `0.5/√(1−(r/a)²)` | The expected distribution is the analytic primary distribution for each geometry, written in the test. **Names the API change v1 hid** (execution M12): `current_density.evaluate` has no electrode parameter and needs one threaded from `assessment.py`. No margin or limit moves — the Butterwick comparison uses the average, not the peak. |
| C3.3 | `fix(geometry): correct the direction of the equal-area substitution error` | 10 | new: pin against the exact elliptic-disc solution `R = K(e)/(2πσa)` — thin annulus w/b = 0.01: 50 634 Ω equal-area disc vs 11 682 Ω exact ring — asserting the substitution **over**estimates | The oracle is a closed-form elliptic integral written in the test, validated to 0.34 % against the exact disc in the geometry audit. A docstring direction is not testable; the inequality is. |
| C3.4 | `fix(geometry): reject NaN pitch, coincident sites and contradictory tip parameters` | 28, 29 | new: `linear_array(disc,3,nan)` must raise; two sites at identical coordinates must raise; `MicrowireElectrode(50,0,"flat",999999.)` must raise | Separated from C3.3 (execution M7): C3.3's subject and oracle are the substitution *direction* and cannot fail for a NaN pitch. |
| C3.5 | `feat(safety): model the counter electrode and the lead resistance in the voltage budget` | 5, 69 (T18) | new: `counter_electrode=None` byte-identical to today but the check is **CAUTION**; with a counter electrode, `1.0 < ratio <= 2.0 + tol`, and `→ 2.0` at large separation; **T18** — `lead_resistance_ohm=2000` must add `I·R` to `required_V` and lower `max_current_uA` | The two-terminal expected value is `(1/(2πσ))·(1/a − 1/d)` written in the test (431.7 Ω for two 3389 contacts at 2 mm, against 659.0 Ω naive). T18's expected value is Ohm's law on the inputs. **T18 was scheduled in no v1 commit, leaving mutant P1 alive** (execution B6); `lead_resistance_ohm` is non-zero nowhere in the 522-test suite today. |
| C3.6 | `docs(safety): state Shannon's diameter-not-area finding where it applies` | 12 | new: a non-disc geometry must not return an unqualified PASS from the Shannon check, **and** its `Check.provisional` must be True so a caveated limit is visible when it binds | The status expectation is a literal; the `provisional` clause closes physics m6 — v1 changed the confidence but left an uncaveated Shannon limit free to bind the headline for a band or ring. The limit's *value* does not change (§6 says so). |

**C3.1's two pins (replacing the false T5).** Verified matrix — ratio of the model to the
oracle, disc radius 500 µm, σ = 0.35, r = 100a:

| geometry factor | `access_resistance_ohm` | Pin A ratio |
|---|---|---|
| 4π (today) | Newman `1/(4σa)` | 0.499992 |
| 4π | `1/(2πσa)` (the regression v1's T5 would force) | 0.785385 |
| **2π** | **Newman `1/(4σa)`** | **0.999983** ✓ |
| 2π | `1/(2πσa)` | 1.570770 |

**Pin A — asymptotic identity against the exact half-space disc solution.** For Disc, Ring
and Rectangular, `potential_V(I, 100a, σ, electrode=el)` must equal
`(2/π)·I·R_access·arcsin(a/100a)` to `rel=1e-4` (and to `rel=1e-2` at `r = 10a`). This is
cross-module, and the oracle is an analytic formula that appears nowhere in the package.
Only one of the four combinations passes, so it cannot be made green by manufacturing the
57 % error v1's T5 would have forced.

**Pin B — surface identity at the *physical* radius, sphere and hemisphere.** Verified
exact today (`1.000000000000` both). Under a uniform factor it breaks in opposite
directions: at 4π the hemisphere reads 2.000000, at 2π the sphere reads 0.500000. So Pin B
forces the assignment to be **per geometry** — precisely the double-correction failure mode
R2 named and v1 then committed. v1 evaluated this at `equivalent_radius_um`, the equal-area
*disc* radius, which is why it read 2.000 and 1.414.

**Pin C — band and microwire against the FD Laplace table** (C0.6 oracle):
`|R_eq-sphere / R_FD − 1| < 0.05` for aspect 0.39–2.0 and `< 0.20` to aspect 10.

Scope also includes: `environment` as an instance field with the five presets tagged
(physics M5); `access_resistance_is_exact = False` on those presets (ledger 21); and
threading the electrode through `io/fem.compare_with_point_source`, which today calls
`potential_V` with no `electrode=` and would otherwise become a new 2× inconsistency inside
the utility C7.3's validation claim rests on (physics m4).

**`TestKuncelGrill2004` is rewritten in this commit, not cited as a guard** (physics B3).
It never calls `potential_V` and cannot detect the double-correction. Verified: today's 2 %
agreement is a coincidence of two errors — at Kuncel & Grill's own stated σ = 0.2 S/m the
equal-area sphere gives 578.8 Ω against an FD-true 586.4 Ω (1.3 %; 573.3 Ω, +1.0 %, after C3.7's converged table, ledger 127) and against their
*conservatively assumed* 500 Ω (+15.8 %); their published 0.0993 A/cm² back-solves to
508.8 Ω, an assumed clinical impedance, not a FEM spreading resistance. The test asserts
that, and its docstring stops attributing 0.0993 A/cm² to their finite element model.

### 5.4 Phase 4 — provenance (9 commits)

| # | subject | closes | test that must fail first | why it cannot pass tautologically |
|---|---|---|---|---|
| C4.1 | `fix(materials): stop a user CIC inheriting another source's citations` | 24, 25, 30 | new: `with_measured_cic(Pt, 100).chronic_threshold` must never be presented as the user material's own -- **amended at C4.1b (user decision (c), ledger 25):** not "the absence of `rose_robblee1990`", because removing the inherited threshold would remove the platinum dissolution limit, the less conservative direction; the threshold stays in force, labelled `inherited_from` the base and rendered "published for <base> (<ref>), not measured on this electrode", with keywords to replace (cited `user_measurement`) or drop (recorded in `limits_incomplete`); `MeasuredRange(low=1, high=nan)` must raise; **`ChronicThreshold` gains `verified` and it must roll into `Material.verified`, the JSON and the PDF provenance rows** | ~~The expected reference key is the *absence* of `rose_robblee1990` on a user material.~~ Amended at C4.1b: every render that names an inherited reference carries the inherited label, asserted line by line over describe(), the checks and the PDF rows. Entry 30's data-model change is named explicitly (execution M7). |
| C4.2 | `fix(safety): use the correct half-window and a single polarity convention` | 7, 8 | new: AIROF at its own CIC (1000 µC/cm²) must land **on** the window edge, not return +0.4286 V headroom; `anodic_first` and `anodic_first_for_capacitance` must not be independently settable | **Split out of v1's C4.2** (execution M6): v1 folded 7 and 8 into the provenance commit on a *location* argument, and neither of its named tests touches the half-window denominator or the polarity disagreement. Entry 8 is anti-conservative — the narrower half-window sits in the denominator of `C = limit/available_V`, so it enlarges C and understates the excursion. |
| C4.3 | `fix(safety): propagate PROVISIONAL to every quantity derived from an unverified limit` | 19, 60, **128** | **T7** — asserted on **every** check in the assessment, not a named three; today the water window returns a clean PASS with the excursion reduced 4× | The oracle is the provenance graph: every check whose value depends on `effective_capacitance_uF_cm2` must carry the flag. Asserted by dependency, not by enumeration. **Scope extended by ledger 128 (Phase 3 review H2):** a provisional binding check must mark the limiting current itself -- on `describe()`, the PDF header, the GUI headline and the figure annotation -- not only the JSON `checks[]` row. That covers the monotonicity cap's binder too. |
| C4.4 | `fix(io): carry provenance and the audit record into the JSON and the PDF` | 54, 59 | new: two reports differing only in `resting_potential_V` (0.0 vs 0.35) must not render identical settings sections; `report_to_json` must carry `verified`, the reference key and the package version | The oracle is a byte diff of two reports plus a schema assertion. Verified: `assessment.json`'s `settings` block holds only `shannon_k`, `cic_policy`, `tissue_conductivity_S_per_m`, `compliance_V` — 4 of 11. `neurostim/audit.py` already builds the full record and `build_report` never calls it. Must also carry `counter_electrode` from C3.5. |
| C4.5 | `fix(literature): use Leung's pulse-width-matched Pt in-vivo derating` | 71 | new: pin 3.2×–8.7× against Leung et al.'s own sentence; today 2–14× from a mismatched-pulse-width division | The expected bounds are quoted from the source text, on the existing `test_literature.py` pattern. |
| C4.6 | `fix(literature): attribute the 316LVM 20 uC/cm2 figure to its real source` | 72, 73 | new: pin the quoted sentence; the figure is a tissue-damage number from a cited chapter, not Riedy & Walter's corrosion result, and it drives `recommended_policy` | Quoted source text. |
| C4.7 | `fix(literature): repair seven condition and derivation defects` | 77 (S-6, S-7, S-8, S-10, S-11, S-12, S-13) | one assertion per item, each quoting its source sentence | Quoted source text. **Note:** entry 77's header says "Eight" but lists seven — S-9 belongs to entry 76 (execution m4). Reconciled here. |
| C4.8 | `fix(references): resolve elwassif2006 to the paper the values were read from` | 45, 75, 78/S-19, 78/S-20 | new: the DOI, volume and pages in `references.py` must match the conference proceedings `data/elwassif2006.py` transcribes | The expected metadata is read from the PDF in `papers_stim_calc_ref/`. Also records ledger 45's discrepancy (`10 × √(185 × 210e-6) = 1.971 V`, not the paper's 1.56 V, which implies 131.5 µs) in the data module rather than "correcting" the source. |
| C4.9 | `fix(literature): eleven lower-severity corrections` | 78 (S-14…S-18, S-21…S-23, S-25) | per item; S-14's zero-width `separating_k_range()` (both bounds 1.69897) is the one that changes a computed value | Each pinned to its source sentence; S-14 pinned to the k values the package actually uses. |

### 5.5 Phase 5 — io, viz, gui (11 commits)

| # | subject | closes | test that must fail first | why it cannot pass tautologically |
|---|---|---|---|---|
| C5.1 | `fix(viz): forward the calculator's settings AND its candidate set to every panel` | 48 | new, **two** assertions: at `k=1.2, σ=0.10` panel (b)'s annotated binding limit must equal the assessment's (6880 vs 4869.59 µA today); **and** `annotation_value == assessment.limiting_current_uA` for a microelectrode case | **Execution B3:** v1 fixed only the settings forwarding. `viz/plots.py:184-205` computes `binding = min(shannon, cic, compliance)` from the 0.1.0-compat properties, independently of `limiting_current_uA`. Verified the artist annotates `binding limit 141 µA` against a headline that becomes 20.00. The oracle is the assessment object, which the figure does not currently consult. **Third assertion (C1.5 edge):** when `unsafe_at_any_amplitude` is non-empty the figure must draw no binding-limit line and annotate the naming text instead — this is the surface C1.5 could not reach, because `viz` computes its own minimum until this commit. |
| C5.2 | `fix(viz): draw the separatrix that decided the verdict` | 55 | new: scrape the artists — a line at `calc.k` must exist | Artist scraping; the expected value is the calculator setting. |
| C5.3 | `fix(viz): carry pass/fail in marker shape as well as colour` | 56 | new: pass and fail artists must differ in a non-colour property | Artist scraping. |
| C5.4 | `fix(viz): stop save_publication truncating names at a decimal point` | 58 | new: `save_publication(fig,"shannon_k1.5")` and `"shannon_k1.8"` must not collide | Filesystem state. |
| C5.5 | `fix(io): distinguish an empty batch from a clean batch` | 51, 61/M4, 61/M14 | new: a header-only CSV must raise or return a frame **with** `status`/`error` columns; an errored row must not be all-NaN; `df.min()` must not silently report the one good row; a read error must name the file | Frame schema assertions. The row-error contract itself landed at C1.9. |
| C5.6 | `fix(io): print an applied value and its limit at distinguishable precision` | 50 | new: no rendered sentence may read `X exceeds the X limit` | A regex over rendered output; the expected relation is inequality of the two rendered strings. |
| C5.7 | `fix(io): resolve every citation the report text names` | 53 | new: every author-year in the rendered body must appear in the bibliography; `brummer_turner1977` dangles today | Set difference between two independently produced sets. |
| C5.8 | `fix(gui): surface every exception and update text and canvas atomically` | 57, 62/L3 | new: a raising plot call must leave the process alive and put the traceback in the results pane; today exit code 134 (SIGABRT) | Process exit code and pane contents. |
| C5.9 | `fix(io): emit RFC 8259 JSON and a compressed TIFF` | 61/M12, 61/M13, **87** | new: `json.loads` under a strict parser on output forced to contain a NaN; TIFF ≤ journal cap, no alpha channel, **and `pil_kwargs={"compression": "tiff_lzw"}` asserted on the written file's tags** | A third-party-grade parser and file metadata, not the emitter. Ledger 87 (deferred out of Phase 0 because it changes the bytes of a package output): the TIFF is written uncompressed at 47 MB and LZW cuts it roughly tenfold at no quality cost. |
| C5.10 | `fix(io): repair the FEM import path` | 61/M5, M6, M7, M8, M9 | new, five assertions: `compare_with_point_source` must reject a 10⁶ potential error **and take the electrode** (C3.1 edge); `_match_column` must raise on ambiguous aliases; duplicate positions must raise; a single NaN must not collapse `describe()` to "nan to nan V"; `save_field`/`load_field` must round-trip `current_uA` and `note` | M5 and M9 lose data and are separated from the bundle. Round-trip asserted against the input values. |
| C5.11 | `fix(io,viz): nine further io/viz defects` | 61/M1, M2, M3, M10, M11; 62/L1, L2, L4, L5 | one assertion each | M1's headline half already landed at C1.1; what remains here is the per-row caveat rendering. |

### 5.6 Phase 6 — physical models (6 commits; C6.3 depends on C3.1)

| # | subject | closes | test that must fail first | why it cannot pass tautologically |
|---|---|---|---|---|
| C6.1 | `fix(models): reject unphysical strength-duration fits and report their uncertainty` | 33, 37 | **T6** — `fit_weiss` on a negative-chronaxie design must raise; today returns `chronaxie_us=-60`, `tau=nan`, `rss=5.4e-22`. Plus: `curve_fit`'s covariance must reach the caller as an SE/CI | The design is generated from a known `t_c = −60 µs`, so the expected rejection is a property of the input. The CI is checked against a 4000-replicate synthetic recovery (sd 27 µs, 95 % CI [153, 258] at true 200 µs). |
| C6.2 | `fix(models): reject a rank-deficient strength-duration design` | 38 | new: `fit_weiss([100,100,100],[40,41,39])` must raise rather than return `rheobase 20, chronaxie 100` behind a bare numpy RankWarning | **Split out of C6.1** (execution M7): the negative-chronaxie test takes a different path and cannot fail for a rank-deficient design. |
| C6.3 | `fix(models): derive the thermal source radius from the electrode's own access resistance` | 32, 34 | new: `a_eff_um = 1e6/(4πσ·R_access)` — the electro-thermal analogy — and the printed rise must match Elwassif's reproduction, **not** any internal value | **T19 as v1 wrote it is a tautology** (execution M1): "matches `peak_temperature_rise_K` for the SAME geometry" holds for the equal-area disc radius, the equal-area sphere radius and the geometry-exact radius alike. The pin is Elwassif's own 0.8200 K, which the analytic solution reproduces to 1.2 % (0.8298 K) — the only external anchor the model has, and preserved by construction since `a_eff` reduces to `a` for a sphere. Verified: `a_eff` for the equal-area sphere equals the equal-area sphere radius exactly (690.11 µm), against today's 1380.22 µm — exactly 2×. |
| C6.4 | `fix(models): make the transient step independent of the other requested times` | 35, 36, 42 | new: `t=1e-3` alone and `t=1e-3` inside `logspace(-3,3.5,60)` must agree to < 1 %; −15.0 % today. Make `max_cells` a parameter and warn loudly when it clamps | The oracle is the same time evaluated two ways; neither is the expected value of the other, and the agreement threshold is independent of both. |
| C6.5 | `fix(models): surface the current-distance spread and stop clamping a fitted offset` | 39, 40, 41 | new: `evaluate(100).describe()` must carry the 300–27 000 µA/mm² k range (854× in volume); `sensitivity.analyse()` must cover thermal and VTA parameters or stop claiming "every limit"; a negative fitted offset must not be silently clamped to 0.0 | The k range is quoted from the docstring's own cited source. **Entry 41 moved here from v1's C6.1** — it lives in `models/vta.py` (execution M7). |
| C6.6 | `fix(units,uncertainty): guard non-finite inputs and round intervals outward` | 23, 26, 27, 31, 43, 44 | **T10** extensions; `Interval(0.1,0.1)*3` must contain 0.3; `Interval(-1,1).square()` must be `[0,1]` | Containment of an exact decimal by a float interval is an IEEE property. Implement outward rounding as a one-ulp `math.nextafter` pad in `_binary` and add `square()`/`__pow__`; do **not** attempt general dependency tracking (§8). |

### 5.7 Phase 7 — release, documentation, CI (7 commits)

| # | subject | closes | test that must fail first |
|---|---|---|---|
| C7.1 | `chore: add the MIT LICENSE the metadata has always declared` | packaging (CRITICAL) | file presence; needs the real copyright holder and year from the user |
| C7.2 | `chore: single-source the version from package metadata` | 47 | new: `neurostim.__version__`, `pyproject.toml`, `CITATION.cff` and the installed distribution must agree; today 0.15.0 vs 0.13.0 |
| C7.3 | `docs: correct the FEM validation claim and its stated cause` | 46 | new: assert the reproduction figure appears and the "lead and electrode self-heating" cause does not |
| C7.4 | `docs: refresh the README from the generated transcript` | 74, 76, 78/S-24 | new: the README quick-start block must equal C0.4's generated block byte for byte |
| C7.5 | `docs: add paper.md, paper.bib, CONTRIBUTING and CODE_OF_CONDUCT` | packaging (JOSS) | paper builds. **CONTRIBUTING must carry the merge policy the ledger gate depends on: no squash-merge and no rebase onto the default branch**, because the ledger's Commit column records the hash as made |
| C7.6 | `ci: gate on provenance, transcription, coverage, mutation, determinism and the ledger` | 68, T21, T22, T25, T26 | each gate must go red on a seeded violation before it is wired in |
| C7.7 | `docs: CHANGELOG for 0.16.0 with a recall notice for earlier reports` | doc drift | presence of the recall notice naming the defect, the 7.07× figure and the affected version range |

C7.3 is precise because ledger 46 settles what is true: the analytic solution reproduces
Elwassif's 0.8200 K to **1.2 %** (0.8298 K) on that paper's own parameters. Therefore
(a) CITATION.cff's "validated against a published finite element model" is an overclaim *as
written* and becomes "reproduces the published steady-state temperature rise of Elwassif et
al. (2006) to 1.2 % when given that paper's own parameters"; (b) README's "that gap is not
reconciled" is **stale**, not false, and is replaced by the reconciliation — the gap is the
protocol power difference (72.66 µW vs 5.639 mW, 78×) and nothing else; (c) the stated
**cause is wrong** in both README and `examples/worked_example.py`, which blame Elwassif's
"lead and electrode self-heating"; their shaft is thermally insulated and their source is
`σ|∇V|²` in tissue only.

C7.4 is now a byte comparison rather than a hand edit, because C0.4 generates the block.
Verified stale today at README `:40`, `:135`, `:136`, `:140`: `Limiting current: 70.69 uA`
(which is not a current at all — it is the Pt chronic FAIL ceiling for that geometry),
`across published ranges: 70.69-212.1 uA`, a transcript showing 5 checks where `assess()`
emits 9, a threshold of 1.70 where the default is 1.50, and a 50 µC/cm² Pt limit where the
code uses 100.

### 5.8 Phases at a glance

| phase | commits | ids |
|---|---|---|
| 0 harness and oracles | 6 | C0.1–C0.6 |
| 1 verdict core | 11 | C1.1–C1.11 |
| 2 data model | 5 | C2.1–C2.5 |
| 3 space, distribution, counter electrode | 6 | C3.1–C3.6 |
| 4 provenance | 9 | C4.1–C4.9 |
| 5 io, viz, gui | 11 | C5.1–C5.11 |
| 6 physical models | 6 | C6.1–C6.6 |
| 7 release, docs, CI | 7 | C7.1–C7.7 |

### 5.9 Commit count

**61**, of which **6 are landed** (Phase 0; Phase 0b added 9 follow-up commits that land no
new plan item).
6 + 11 + 5 + 6 + 9 + 11 + 6 + 7 = 61, enumerated above.

v1 said 41 and enumerated 50. v2 as first written was 59 — it added C0.3, C0.5, C0.6, C1.8
(the interval widening), C2.3, C3.4, C4.2, C5.10, C6.2 (nine new) and merged none. The
amendment after Phase 0 added **C1.5** (ledger 84); the amendment after Phase 0b adds
**C1.2** (the resting-potential window rejection, split out of C1.9 and moved six commits
earlier). Phase 1 renumbered twice: what this plan first called C1.4–C1.9 is now C1.6–C1.11.
No commit was merged or removed.

---

## 6. Blast radius — every number that moves

Thirty-six rows. The ten surfaces v1 omitted are marked **[+]**; the two v1 booked wrongly
are marked **[!]**; the three added after Phase 0 are marked **[84]**.

| fix | quantity | before → after | also update in the same commit |
|---|---|---|---|
| C1.2 | `SafetyCalculator(..., resting_potential_V=...)` outside the material's window | silently accepted → `ValueError`. Previously-constructible calculators stop constructing, and `max_charge_density_in_window_uC_cm2('Pt', resting_potential_V=5.0)` stops returning 1400 µC/cm² "allowed" | `water_window.py` docstrings, README settings table, GUI field validation; two oracle guard tests re-pointed at a stub |
| C1.3 | any back-solved limit at its own boundary | `100.00000000000001` → `100.0`; 12/54 combinations stop failing their own check | — |
| C1.10 **[88]** | `limiting_current_uA` for a resting potential within ~1e-7 V of a window edge | `LimitDidNotSettle` raised out of `assess()` → a number again (`DiscElectrode(100,"Pt")`, 200 µs, `resting_potential_V = -0.59999999`, `C = 103 µF/cm²`: raise → 4.0448e-07 µA). Measured 4487 of 70 831 edge-clustered configurations raising before, 0 of 40 000 after. No committed number moves — these configurations produced no output at all | `_limits.py` and `_water_window_ceiling_uA` docstrings, D2 point 3 |
| C1.3 | rendered limits, text and PDF | `141.4 µA` → `141.3 µA`; `472.8` → `472.7` | README transcript, PDF/JSON goldens |
| C1.3 **[+]** | GUI headline string (`gui/app.py:332`, `:.4g`) | `141.4 uA` → `141.3 uA`, then `20.00` after C1.6 | GUI snapshot test |
| C1.3 **[+]** | figure annotation (`viz/plots.py:211`, `:.3g`) | verified `binding limit 141 µA` → `141.3`, then `20.00` after C5.1 | `figure_summary.{svg,pdf}` |
| C1.3 **[+]** | `Interval.describe()` low bound | `141.4-212.1 uA` → `141.3-212.0 uA` | README `:136`, `:140` |
| C1.3 **[89]** | `sensitivity.describe()` baseline and every row (`sensitivity.py:60-61`, `:167`, `:.4g`) | `DiscElectrode(60,"Pt")` at 100 µs: `14.14 uA` → `14.13 uA`; 100 of 243 swept configurations printed a limit strictly larger than the limit | `Sensitivity.describe` docstring |
| C1.3 **[89]** | `examples/worked_example.py` §2, §4 and §5 amplitudes (`:.4g`, `:8.1f`, `:.1f`) | `Shannon allows: 472.8` → `472.7`; `Electrode allows: 141.4` → `141.3`; `max current with measured limit: 87.7` → `87.65`; `Binding limit: 20` → `20.00`; the `max uA` and `CIC limit` columns go through `format_limit` | `example_output/` is regenerated by this example, and is untracked; the README transcript comes from `describe()` and does not move |
| C1.3 **[96]** | `cic_limit_uC_cm2`, rendered on four surfaces (`safety/charge.py:152`, `safety/assessment.py` both Charge-injection branches, `io/report.py`) | `:.4g` → `format_limit`. Pt/PtIr at `medium="in_vivo"`, `policy="conservative"`: limit `7.142857142857143`, was printing `7.143`, now `7.142`. Round-number limits gain the sig-digit form: the worked example's `100 uC/cm^2` → `100.0 uC/cm^2` | README transcript (**regenerated**), PDF golden, check-summary goldens |
| C1.3 **[96]** | the published charge-injection **range** (`safety/charge.py` `published range` line) | hand-rolled `{lo:.4g}-{hi:.4g}` → `Interval.describe('uC/cm^2', floor=True)`, matching the µA interval beside it: `7.143-10.71` → `7.142-10.71` | `charge.describe()` golden |
| C1.3 **[96]** | `threshold_A_per_cm2` (`safety/assessment.py` both Current-density branches, `data/butterwick2007.py`) | `:.4g` → `format_limit`. A power law in pulse width and electrode size, so round only by accident: **32 of 56 swept (diameter, pulse width) pairs overstated**. On the worked example itself `0.3057` → `0.3056` for a threshold of `0.3056762856382303` | README transcript (**regenerated**), `assessment.json`, PDF |
| C1.5 **[89]** | `sensitivity.analyse()` / `.describe()` for a protocol with an amplitude-independent failure | nine bare amplitudes headed `baseline: 1.529e+04 uA (Shannon criterion)` → `analyse` raises `sensitivity.UnsafeAtAnyAmplitude` and `describe` prints `none -- no amplitude is safe: Charge balance FAILs at every amplitude` in place of the ranking | `sensitivity` module docstring; the sixth render surface after `describe()`, JSON, PDF, GUI and the figure |
| C1.3 **[+]** | `report()["max_current_cic_uA"]`, `["max_current_shannon_uA"]`, `["max_charge_shannon_uC"]` | raw floats move by ≤ 2 ulp | all three are columns in `example_output/current_sweep.csv` — **regenerate** (v1 said "no user-visible digit changes"; under C0.4's byte regime a one-ulp change *is* a byte change) |
| C1.4 **[+]** | `assessment.json` `checks[].margin` | `null` → float for Water window and Chronic degradation (verified 5 of 9 are `null` today) | `example_output/assessment.json` schema, JSON consumer docs |
| C1.4 | `Check` schema | gains `kind`, `provisional` | JSON, PDF check table, GUI table |
| C1.5 **[84]** | headline for any protocol with an amplitude-independent failure | a bare number → an explicit "no amplitude is safe (Charge balance FAILs)". Verified: the monophasic band prints `Limiting current: 1.529e+04 uA (Shannon tissue-damage criterion)` today against an oracle ceiling of 0.0 | `describe()` golden, `report_to_json` schema, PDF header, GUI headline; the figure follows at C5.1 |
| C1.5 **[84]** | `SafetyAssessment` schema | gains `unsafe_at_any_amplitude` | `assessment.json` schema, JSON consumer docs |
| C1.5 **[92]** | `SafetyAssessment.limiting_current_uA` **type** | `float` → `float \| None`, `None` exactly when `unsafe_at_any_amplitude`; the raw minimum over `LIMIT_BEARING` keeps its definition under the new name `limit_bearing_ceiling_uA`. **API change** — a consumer that does not handle the `None` stops typechecking (`mypy neurostim` is a CI gate). No *value* moves: `report()["limiting_current_uA"]` was already `None` for these protocols | `describe()`, `io/report.py`, `gui/app.py`, `viz/plots.py`, `sensitivity.py`, `examples/worked_example.py`; the interval / by-kind / oracle round-trip tests re-pointed at `limit_bearing_ceiling_uA` |
| C1.6 | worked-example limiting current | **141.37 → 20.00 µA (7.0686×)**; mechanism `Pt charge-injection limit` → `Microelectrode charge/phase`. Independently confirmed by binary search: first FAIL at 20.000000000000004 | `assessment.json`, `current_sweep.csv` (`limiting_current_uA` and `limiting_mechanism` on every row), `figure_summary.*`, README transcript, CHANGELOG, `limiting_current_uA` docstring |
| C1.6 | `limits_incomplete`, `limiting_current_by_kind` | new fields | `describe()`, JSON, PDF, GUI |
| C1.7 **[+]** | `limiting_mechanism` **value** where the named check did not run | verified `DiscElectrode(40,"PEDOT")` at 200 µs: **99.6724 µA "(Shannon tissue-damage criterion)"** while Shannon is NOT_EVALUATED → the real binding mechanism | `current_sweep.csv` `limiting_mechanism` column |
| C1.6 **[95]** | `limiting_mechanism` **vocabulary**, on every row including rows where no number moved | the strings are now `Check.name` lookups, not phrases composed in `assessment.py`: `'SS316LVM charge-injection limit'` → `'Charge injection limit'` (the material name is gone), `'Shannon tissue-damage criterion'` → `'Shannon criterion'`, `'stimulator compliance voltage'` → `'Compliance voltage'`. **Breaking for a documented column**: a downstream filter on `"charge-injection"` now matches nothing, with no number to notice | `current_sweep.csv` and every batch CSV, JSON consumer docs, CHANGELOG |
| C1.5 **[95]** | `report()["limiting_mechanism"]` for an unsafe protocol | a check name → a **sentence**: `'no amplitude is safe: Charge balance FAILs at every amplitude'`. The `limiting_current_uA → None` half was booked; the companion column turning into prose in the same CSV was not | `current_sweep.csv`, batch CSVs, JSON consumer docs |
| C1.4 **[95]** | `checks[].ceiling_uA` in `assessment.json` | new field (`io/tabular.py:225`). The C1.4 row above books the `Check` schema gaining `kind` and `provisional` and stops there | `assessment.json` schema, JSON consumer docs |
| C1.1 **[95]** | `report()["status"]` for every macroelectrode | `'NOT_EVALUATED'` → `'PASS'`/`'CAUTION'`/`'FAIL'` as the checks warrant (verified `DiscElectrode(2000,"SIROF")` → `'CAUTION'`). The C1.1 row above books the `Status.rank` docstring, the README table and the JSON/PDF/GUI headline — not this dict key, which is the `status` column of `current_sweep.csv` and of every batch CSV, and the column `assess_batch` writes `"ERROR"` into after C1.9 | `current_sweep.csv`, batch CSVs, README status table |
| C1.6 **[95]** | `limiting_current_uA` **beyond the worked example** | the C1.6 row above names only the worked example while the preamble promises every number that moves. Verified at HEAD: `DiscElectrode(60,"TiN")` 282.74 → **20.0**; `DiscElectrode(40,"PEDOT")` 99.67 → **20.0**; `DiscElectrode(800,"Ta2O5")` 1993.45 → **1382.8469376062583** with the mechanism moving Shannon → Current density; `DiscElectrode(100,"Pt")` 39.27 → **19.634954084936204** | `current_sweep.csv`, batch CSVs, any downstream numbers |
| C1.8 **[+]** | `limiting_current_interval_uA` and its `describe()` line | verified `[141.37166941154072, 212.05750411731108]` → an interval that contains 20.00; `contains()` False in 18/18 cases today | README `:136` and `:140`, `describe()` golden |
| C1.1 | overall status of every macroelectrode | `NOT_EVALUATED` → `PASS`/`CAUTION`/`FAIL` as the checks warrant | `Status.rank` docstring, README status table, **JSON/PDF/GUI headline in the same commit** |
| C2.1 **[+]** | `asdict(calc.p)` in `assessment.json` | gains `charge_recovery_ratio` and `train_duty_cycle` (verified the protocol block has 8 keys today) | `assessment.json`, batch CSV aliases, GUI form |
| ~~C2.1 **[84]**~~ | ~~headline for an unbalanced **biphasic** protocol~~ | **DOES NOT FIRE.** Booked on the pre-D6 design in which Charge balance FAILed for any imbalance. Under D6 a partially recovered biphasic pulse is a CAUTION there and keeps a numeric `limiting_current_uA`; the suppression fires only for a waveform that recovers nothing, which is monophasic and was already covered by the C1.5 rows. Verified at C2.1: `charge_recovery_ratio=0.999` on `DiscElectrode(500,"Pt")` leaves `unsafe_at_any_amplitude` empty. | — |
| C2.2 | `required_V`, `J_avg` for `return_phase_ratio ≠ 1` | 0.524 V → ~2.6 V; 0.0167 → 0.0836 A/cm² peak at r = 0.2 | compliance + current-density docstrings |
| C2.2 **[+]** | `limiting_current_uA` / `limiting_mechanism` for **asymmetric** protocols | the current-density margin is in the candidate set after C1.6, so the headline moves for every `return_phase_ratio ≠ 1` | plus an assertion that symmetric protocols are byte-identical across this commit |
| C2.2 **[106]** | concrete movers of the row above, executed | `CylindricalBandElectrode(1270,1500,"PtIr")`, 1000 µA/90 µs/130 Hz, r = 0.2, `capacitance_uF_cm2 = 250` (ledger 4's fixture; relabelled from `compliance_V = 250` at ledger 121, and the value is the same under either setting or neither): `limiting_current_uA` **15285.50941588086 → 9565.660239570918 µA**, mechanism Shannon criterion → **Current density**; `DiscElectrode(500,"SIROF")`, 500 µA/50 µs/130 Hz, r = 0.25: **998.0887516949169 → 461.0459210402362 µA** (Current density) | `current_sweep.csv` unaffected (symmetric protocols) |
| C2.4 | monophasic charge-injection limit | a number → NOT_EVALUATED, `limits_incomplete = True` | README "What it computes" table, `charge.py` module docstring |
| C2.3 **[91]** | monophasic water-window **ceiling** (`_water_window_ceiling_uA`) | `99745.56675147594` µA (pulse-peak inverse) → **`767.2735903959689` µA** as reported (`Q_window / (PW·f·T)` = `767.2735903959687` is the seed, which `floor_to_pass` settles two ulps up; corrected at C2.10, ledger 106(e), and now asserted to the bit), a factor of `f·T = 130`. **`_water_window_seed_uA` must gain the drift term in the same commit as the clause**: the peak-only seed is 8.7e17 ulps above the new boundary against a 4-float budget, so `floor_to_pass` raises on every monophasic protocol otherwise. Pinned by `TestTheWaterWindowSeedInvertsItsOwnPredicate` | `_water_window_seed_uA` docstring (carries the expression), `assessment.json`, `current_sweep.csv` |
| C2.4 | monophasic water-window verdict | PASS with 0.58 V headroom → **FAIL, drift time 0.256 s** (verified 0.2558 s) | water_window docstring, PDF |
| C2.4 | monophasic ~~`limiting_current_uA`~~ **`limit_bearing_ceiling_uA`** | **Corrected at C2.10 (ledger 106(b)):** every monophasic protocol FAILs Charge balance, so `limiting_current_uA` is `None` for all of them and prints the refusal. The cap and the drift ceiling move only `limit_bearing_ceiling_uA`: capped at the biphasic value, **0.0 for a continuous train**. Executed: `DiscElectrode(100,"Pt")`, 80 µA/200 µs/130 Hz/1 s monophasic → `limit_bearing_ceiling_uA` **19.634954084936204 → 0.4531143250369894 µA** (the biphasic twin's 19.634954084936204, Chronic degradation, is the cap and does not bind), `limiting_current_uA` `None` | JSON, PDF, GUI |
| C2.4 **[106]** | `SafetyAssessment` and `report_to_json` schema | gains `biphasic_ceiling_uA` and `biphasic_mechanism` (attributes) and a `monotonicity_capped` JSON key | `assessment.json` schema, JSON consumer docs |
| C2.3a **[99, 106]** | headline for a protocol whose limit-bearing ceiling is 0.0 while nothing is amplitude-independently FAILing (resting potential on the window edge; any continuous train with unrecovered charge) | `Limiting current: 0 uA (Water window)` → the refusal `no amplitude is safe: Water window permits no current at all`; `limiting_current_uA` `0.0` → `None` (`limit_bearing_ceiling_uA` keeps 0.0). Executed: `DiscElectrode(100,"Pt")`, 80 µA/200 µs/130 Hz/1 s, `resting_potential_V = -0.6`. Ledger 99 measured 12 240 of 299 520 swept water-window configurations with a zero ceiling | `describe()`, PDF header, GUI headline, figure annotation, `sensitivity` |
| C2.3a **[99, 106]** | `report()["limiting_mechanism"]` for those rows | a check name (`'Water window'`) → a **sentence** (`'no amplitude is safe: Water window permits no current at all'`); the CSV column carries prose for these rows, as C1.5 already made it for amplitude-independent failures | `current_sweep.csv`, batch CSVs, JSON consumer docs |
| C2.3a **[99, 106]** | `report_to_json` schema | gains `permits_no_current` (list of check names) beside `unsafe_at_any_amplitude` | `assessment.json` schema, JSON consumer docs |
| C2.5 | envelope excursion list | the pulse-duty entry is removed; a train-duty entry appears | `EnvelopeResult.describe()` golden. `report()["duty_cycle"]` is **unchanged** (0.052) — v1 would have moved it; v2 does not |
| C2.7 **[100]** | `charge.evaluate` policy warning (`safety/charge.py`, both numbers), on `ChargeResult.describe()`, the PDF and every surface that prints it | `:g` → `format_limit`. The only warning reachable from the shipped database is SS316LVM's, whose numbers are round, so the visible change is the four-significant-digit form: `applies 30 uC/cm^2 … end at 20 uC/cm^2` → `applies 30.00 … 20.00` (nominal), `applies 40` → `applies 40.00` (optimistic). Latent overstatement removed: a derated or midpoint limit printed high, e.g. Pt in vivo nominal `100/14 = 7.142857142857143` as `7.14286` → `7.142`, optimistic `10.714285714285714` as `10.7143` → `10.71` | PDF golden (`tests/test_gui.py` policy-warning assertion updated to `20.00`); not in the README transcript or `example_output/` (default policy is conservative) |
| C2.7 **[98]** | Shannon limits (`shannon_max_charge_uC`, `shannon_max_current_uA`, hence `assess()`) for a non-round `k` on a small electrode | `LimitDidNotSettle` raised out of `assess()` → a number (`DiscElectrode(5.586476331363039,"Pt")`, 10 µA/200 µs, `k = 1.642880206146527`; also the package's own `K_MODERATE = 1.7` at 2.845538350306074e-07 cm²). Edge-clustered sweep: 2535 of 165 300 raising before, 0 after. **Water window moved too (ledger 106(d))**: the water window also declares a plateau, so option A widened its walk down and turned many of ledger 104's partial-recovery raises into numbers. The review measured 2 439 → 576 raises over its 16 200-configuration grid; the same grid shape re-run here at `cf3b843` and `e07114d` gives 2 607 → 606. Each is the boundary of a predicate that is monotone at the returned point, and C2.8 then removed the remaining raises at their source. **No returned value moves**: over 60 810 further scratch configurations (random `k` 1.0–2.5 and area 1e-12–10 cm², plus `assess()` over 9 materials × 5 diameters × 3 pulse widths × 3 resting potentials × 2 polarities), every configuration that returned a number before returns the identical float; the 811 that raised now return | `_limits.py` and `shannon.py` docstrings, D2 point 2 |
| C2.8 **[103, 104]** | unrecovered charge for any biphasic protocol with `charge_recovery_ratio != 1` (`net_charge_per_pulse_uC`, `net_dc_current_uA`, the water-window drift ceiling and every `limit_bearing_ceiling_uA` it binds) | a difference of two products → `charge_uC(I, W) * (1 - r_a)`, the same value in exact arithmetic. Last-digit moves only: over 9 504 swept configurations (9 materials × 4 diameters × 2 PW × r_a {0, .5, .9, .99, .999, 1, 1.2} × r {1, .3, 3} × T {1, 3600, inf} × I {10, 500} × waveform), 1 836 `limit_bearing_ceiling_uA` values move by at most 1.12e-13 relative (e.g. AIROF 40 µm, 50 µs, r_a 0.9, 1 s: 19.332877868244893 → 19.332877868244886), 4 474 `net_dc_current_uA` values by at most 1.32e-13, and **0 statuses change**. Monophasic and `r_a ∈ {0, 1}` are byte-identical. Raises out of `assess()` → numbers: 124 `LimitDidNotSettle` of those 9 504 before, 0 after. The reviewer's balanced-asymmetric population (`r ≠ 1`, `r_a = 1`) goes from `ZeroDivisionError`, a spurious Water window FAIL and a 393.37 µA headline above FAILing amplitudes to drift-free, with a headline that matches the independent bisection | `current_sweep.csv` is unaffected (all its rows have `r_a = 1`); `protocol.py` and `_water_window_seed_uA` docstrings |
| C2.9 **[105]** | water-window drift clause, and therefore its ceiling, for every biphasic protocol that under-recovers (`0 < r_a < 1`) | budget `Q_window` → `Q_window − r_a·Q` (the recovered part of each pulse rides on the offset). Drift times and ceilings only **fall**, the conservative direction. Review case (`DiscElectrode(500,"Pt")`, C = 250, 200 µs, 50 Hz, 1 s, r_a 0.99, 1227.184630308513 µA): Water window CAUTION "reaches the edge in 2.4 s" → **FAIL "0.42 s"**; ceiling **1472.6215563702156 → 988.3366150135672 µA**. Over 9 504 swept configurations (as for C2.8): 4 608 change, all with r_a ∈ {0.5, 0.9, 0.99, 0.999}; 2 090 `limit_bearing_ceiling_uA` / `limiting_current_uA` values fall by a factor of 0.8734–0.999998, none rise; 9 Water window verdicts CAUTION → FAIL (no overall status moves: each was already FAIL); **monophasic, balanced and over-recovering (r_a 1.2) protocols are byte-identical**, so ledger 2's 0.2558 s and 767.2735903959689 µA do not move. Example: Pt 500 µm, 50 µs, r_a 0.5, 1 s: 90.62286500739789 → 89.93108741192157 µA. `test_the_ceiling_converges_to_the_monophasic_one_as_recovery_vanishes` asserted 2× at r_a = 0.5; the model now gives `2·fT/(fT+1)` = 260/131 at fT = 130, and the assertion says so | `water_window.py` `DcDrift` docstring, `_water_window_seed_uA` docstring; not in `example_output/` (every example protocol is balanced) |
| C3.0 **[108]** | `WaterWindowResult.describe()` header and headroom label, for a protocol that drifts (on `describe()` and in the PDF check detail) | header `-> PASS` → `-> EXCEEDS (peak within window; drift reaches the edge within the train)` when drift exits, or `-> PASS (peak within window; drift reaches the edge after the train)` when it does not; `headroom` → `peak headroom`. Executed on ledger 2's case (band, 3000 µA/90 µs/130 Hz monophasic, C = 250). **Protocols that do not drift are byte-identical**, so the README transcript does not move | PDF detail golden, if any |
| C3.1 | planar `potential_V` | **2.00× larger** (22.7364 → 45.4728 mV at the audit's reference point) | `field.py` docstrings, README "Field — exact for a sphere" |
| C3.1 **[+]** | `io/fem.compare_with_point_source` | the same 2× **when the electrode is passed**: it gains an `electrode=` keyword threaded to `potential_V`. `None` keeps the full-space point source, documented, so an existing call does not move silently in either direction | `io/fem.py`, and C7.3's validation claim depends on it |
| C3.1 **[+]** | `viz/plots.py:309-334` field panel | the same 2× | `figure_summary.*` |
| C3.1 | DBS band access resistance | **517.5 → 329.5 Ω (−36.3 %)** (equal-area sphere, not v1's 470.7); aspect 0.39: 900.6 → 573.3 Ω | compliance numbers in `example_output`, `access_resistance_ohm` column in `current_sweep.csv` |
| C3.1 | `access_resistance_is_exact` on ~~five~~ **four** presets | `True` → `False`. **Corrected at C3.1:** `rose_robblee_typeA` is a real flush disc ("a smooth disk, 1.1 mm diam, cut from Pt foil and mounted in a silicone rubber support", rose1990) and stays exact, as physics M5 itself says. Tags, each from its paper: `mccreery_microelectrode` is penetrating ("inserted approximately 1.5 mm deep into the parietal cortex", mccreery1990), so full-space; `mccreery2010_chronic` is full-space and inexact, but its paper is not in the library, so the tag is unverified (ledger 124); `beebe_iridium_wire` is a stub through a silicone septum (beebe1988), so half-space and inexact; `weiland_tin` is half-space and inexact because its paper is not in the library. The two full-space presets' resistances move with the substitute: **15 698.587 → 9 994.031 Ω** and **28 288.543 → 18 009.046 Ω** (both ×2/π). `describe()` names the stand-in | `describe()` output, PDF electrode section |
| C3.1 **[+]** | every `CylindricalBandElectrode` and `MicrowireElectrode` access resistance, and therefore its required compliance voltage and compliance ceiling | half-space equal-area disc → full-space equal-area sphere, exactly ×2/π = 0.6366 for every instance (`dbs_kuncel` 519.566 → 330.766 Ω). Worked example §6, `CylindricalBandElectrode(1270,1500)` at 3000 µA/60 µs/130 Hz with 10 V compliance: `limiting_mechanism` **Compliance voltage → Shannon criterion**. The band's symmetric `required_V` at 1000 µA/90 µs, C = 250: **0.5235321306516268 → 0.3354767487193873 V**; with r = 0.2 **2.593599433515108 → 1.6533225238539098 V** | `example_output/` (untracked), the C2.2 test goldens (re-measured, stated in the test) |
| C3.1 **[+]** | worked-example thermal rise (`examples/worked_example.py` §7) | **5.396 → 3.435 mK** (dissipated 72.66 → 46.26 µW), because the power is `I_rms² · R_access` and `R_access` fell. The C6.3 row below said this number moves once, at C6.3. It moves twice, and the C6.3 row's *before* is now 3.435 mK | `examples/worked_example.py` output (untracked) |
| C3.1 **[+]** | PDF access-resistance label (`io/report.py`) | `equal-area disc approximation` → the electrode's own substitute: `equal-area sphere approximation` for a band or microwire, `equal-area disc for <stand-in> approximation` for a tagged preset | PDF |
| C3.1 **[+]** | `Electrode` API | gains `environment` (instance field, class default) and `equivalent_sphere_radius_um`, and `DiscElectrode` gains `stands_in_for`. Positional construction is unchanged (the new fields follow `material`) | README, CHANGELOG |
| C3.2 **[18]** | Current density check **detail** for every non-disc geometry (`describe()`, the PDF check detail) | the disc's `centre 0.50x average` / `outer 25 % ... diverges at the rim` → `uniform primary distribution: J = I/A everywhere ...` for sphere and hemisphere, and `current crowds at this geometry's edges ...; the disc's centre and area-fraction figures do not apply` for ring, rectangle, band, microwire and any stand-in disc. **No margin, ceiling or status moves**, pinned bit for bit: the Butterwick comparison uses the average. The README transcript does not move, because it prints summaries | PDF detail golden, if any |
| C3.2 **[18]** | `current_density` API | `evaluate(..., electrode=)`; `CurrentDensityResult.distribution`; `centre_ratio` and `fraction_above_average` become `float \| None`; `ratio_at_area_fraction` raises unless the distribution is the disc's. `electrode=None` reproduces the old disc answer | — |
| C3.3 **[10]** | ring and rectangle access-resistance **docstrings** and the README limitation | direction corrected: the equal-area disc *over*estimates, as an upper bound. **No number moves** | — |
| C3.4 **[28, 29]** | arrays with a non-finite pitch, coincident or non-finite site positions; a microwire with `cone_height_um` on a flat or hemispherical tip | silently constructed → `ValueError`. `linear_array(disc, 3, nan).min_pitch_um()` was `nan`; two coincident sites gave `0.0`; `MicrowireElectrode(50, 0, "flat", 999999.)` had the flat wire's area. No constructible input's number moves | CHANGELOG |
| C3.5 | bipolar required compliance | ~~1.571 V → 431.7/659.0 × 3.142 = 2.06 V~~ **Corrected at C3.5, re-measured after C3.1 moved the band's resistance:** 3389 contact, 3000 µA/90 µs/130 Hz, derived C: monopolar **1.0064302461581618 V** (unchanged by C3.5); with `counter_electrode` = the same contact at 2 mm, **1.3488137938726137 V** (×1.340). Ohmic **431.5586831502678 Ω** against 658.92 naive. Active polarisation 0.018 V; the counter's is **0.036 V**, because the counter carries the anodic phase and PtIr's anodic C_eff is 125 against 250 µF/cm² (ledger 8, C4.2). Far apart, identical interfaces give exactly 2× (pinned on TiN, whose two polarities agree). Unchanged when no counter is supplied | README compliance formula row |
| C3.5 | monopolar compliance **status** | `PASS` → `CAUTION` with the stated assumption: `"...(8 % used); monopolar single-interface budget assumed -- supply counter_electrode for a two-terminal estimate"`. `FAIL` and `NOT_EVALUATED` are unchanged. **The README quick-start transcript is regenerated in this commit** (its Compliance line changes). No number moves | JSON, PDF, GUI, README transcript |
| C3.5 | `SafetyCalculator` and `compliance.evaluate` API | gain `counter_electrode` and `counter_separation_um`, validated at construction; `ComplianceResult` gains the counter's resistance, the mutual term, its area, capacitance and polarisation, and `counter_modelled`. Reaches the compliance detail, the PDF row (breakdown now adds the counter polarisation, or states the monopolar assumption) and `sensitivity`. Not yet the batch CSV, the GUI, or the `report_to_json`/`audit` settings record (ledger 126: C4.4, C5.5, C5.8) | C4.4 |
| C3.6 **[12]** | Shannon check **status** and `provisional` for every non-disc geometry (ring, rectangle, band, microwire, sphere, hemisphere, stand-in disc) | an unqualified `PASS` → `CAUTION` ("fit on discs, not this geometry"), with Shannon's diameter sentence in the detail; `provisional` `False` → `True` whatever the status. **The limit's value does not move** (asserted). Over 168 swept configurations (7 geometries × 4 sizes × 3 amplitudes × 2 widths) 42 Shannon checks change, 39 of them PASS → CAUTION and the other 3 already CAUTION (only `provisional` moves), and **no overall verdict and no limit moves**, because the monopolar compliance CAUTION (C3.5) already held each at CAUTION. A real disc is unchanged | JSON `checks[].provisional`, PDF |
| C3.7 **[127]** | the FD band reference (`tests/oracles/fd_band`) and every documented sphere accuracy | table regenerated converged: clinical **335.1 → 327.6 Ω**, aspect 0.2 739.9 → 653.4, 0.39 559.8 → 520.4, 0.5 502.2 → 473.7, 1.0 363.7 → 353.8, 2.0 255.0 → 252.3, 4.0 172.1 → 171.8, 10 96.3 → 96.7. Documented sphere accuracy "within 2 % (−1.7 % clinical)" → **high at every aspect: +0.6 % clinical, +0.3 to +1.2 % aspect 1–2, +7 to +10 % at 0.39–0.5, +17 to +23 % at the extremes**. **No package number moves**: the package computes the sphere; only the oracle and the prose change | base.py, volumetric.py, compliance.py docstrings, README, CHANGELOG, ledger 16/20 notes, D4 and §8 notes |
| ~~C3.9 **[131]**~~ **REVERSED at C3.12 (ledger 135)** | `required_V`, `compliance.max_current_uA` and every compliance-bound limit, for any material whose C_eff differs by polarity (Pt, PtIr, AIROF, PEDOT, SIROF, TIROF) | the return phase polarises the active electrode at the opposite polarity's C_eff and the counter at the leading one's (was: leading polarity for both, both phases). **Both directions.** Over 144 swept configurations (all 9 materials × 2 polarities × r {1, 0.25} × counter/none × 2 disc sizes, 50 µA/200 µs, 5 V) 72 `required_V` move, every one on the six materials whose C_eff differs by polarity (TiN, SS316LVM and Ta2O5 are unchanged): 48 up and 24 down, by a factor of 0.8686 to 1.4162; 24 `limit_bearing_ceiling_uA` move; **no status moves**. Worked example (330/270 Pt ring, 80 µA/200 µs/130 Hz, 10 V): `required_compliance_V` **0.8286922987786409 → 1.0550459956204477 V**, compliance ceiling **965.3764143567779 → 758.2607804027908 µA** (oracle-pinned), `limiting_current_by_kind['instrument']` likewise. Goldens: Pt disc 100 µm 1.957730451487647 → 2.7726037601181512 V; SIROF disc 500 µm 1.4300993160251108 → 1.4306086118430048 V | **README transcript regenerated** (by-kind line and Compliance line), `current_sweep.csv`/JSON (untracked) |
| C3.10 **[130, 132]** | counter-electrode inputs closer than the two half-extents; the drift-CAUTION water-window detail header | a 3389 band pair at 1390–1500 µm centre spacing: a resistance (e.g. 334.1 Ω at 1400 µm) → `ValueError` (the guard is now max(equal-area substitute radius, half the largest dimension)); `-> PASS (peak within window; drift reaches the edge after the train)` → `-> CAUTION (...)`. No number of a valid input moves | CHANGELOG |
| C3.8 **[129]** | access resistance of `MicrowireElectrode(d, 0, "flat")` (no exposed shaft), and its required compliance and compliance ceiling | full-space equal-area sphere `1/(2πσa)` → Newman half-space disc `1/(4σa)`, exactly ×π/2 = 1.5708. `MicrowireElectrode(50, 0, "flat")`: **18189.136353359467 → 28571.428571428572 Ω**; at 10 µA/100 µs/130 Hz, 5 V: `required_V` **0.5893280178488467 → 0.6931509400295378 V**, compliance `max_current_uA` **84.84239419416879 → 72.13436080440043 µA**. Every other microwire, and hemispherical or conical tips with no shaft, unchanged. The README transcript does not move | README Known limitations, CHANGELOG; the solver and table are committed (`scripts/fd_microwire_reference.py`, `tests/oracles/fd_microwire.py`) |
| C3.11 **[133]** | assessments **with** a `counter_electrode`: a new limit-bearing check, *Counter charge injection*, and every limit it now binds | a 10th check appears (NOT_EVALUATED for monophasic), in `checks[]`, describe, JSON, PDF and GUI tables. It can bind the headline: over 160 swept configurations (5 materials × 2 active sizes × 4 counter sizes × 2 polarities × 2 amplitudes, 200 µs, 10 V, 50 mm spacing) **36 `limit_bearing_ceiling_uA` values fall, none rise, the mechanism becomes *Counter charge injection* in all 36, and 17 verdicts go CAUTION → FAIL**. Example: `DiscElectrode(200,"Pt")` with a `DiscElectrode(50,"Pt")` counter, cathodic-first, **78.53981633974482 µA (Chronic degradation) → 4.908738521234051 µA (Counter charge injection)**, i.e. Pt's anodic-first 50 µC/cm² over the counter's area. C3.5's booked 3389 bipolar headline is unchanged (15285.50941588086 µA, Shannon). `LIMIT_BEARING` goes from 7 to 8 (D3 amended). **Assessments without a counter are byte-identical**: the check is not emitted, and the README transcript does not move | D3, README table and limitations, compliance docstring, CHANGELOG, the oracle's `LIMIT_BEARING` and `COUNTER_ONLY_CHECKS` |
| C3.12 **[135]** | the return-phase term of `required_V` (active and counter), and every compliance ceiling and limit it bound; **reverses C3.9's row** | return phase `I_ret·R + ΔV(full return charge, opposite-polarity C)` (C3.9), before that `I_ret·R + ΔV(full return charge, leading C)` (C2.2) → **`I_ret·R + ΔV(overshoot (r_a−1)·Q, opposite-polarity C)`**, exactly `I_ret·R` when r_a ≤ 1. **Worked example restored exactly**: `required_compliance_V` 1.0550459956204477 → **0.8286922987786409 V**, compliance ceiling 758.2607804027908 → **965.3764143567779 µA** (oracle-pinned); README transcript regenerated and **byte-identical to the pre-C3.9 transcript**. Goldens restored: Pt disc 100 µm 2.7726037601181512 → 1.957730451487647 V, SIROF disc 1.4306086118430048 → 1.4300993160251108 V. Band r = 0.2 (C2.2's own case, C = 250): **1.6533225238539098 → 1.647307218918153 V**. Over 432 swept configurations (9 materials × 2 polarities × r {1, 0.25} × r_a {0.8, 1, 1.3} × counter/none × 2 sizes): **against C3.9, 314 fall, 0 rise, ×0.548–0.9996; against pre-C3.9, 288 fall, 0 rise, ×0.560–0.9997**, all where the return phase bound (r < 1, or r_a = 1.3), 90 limits move, no status moves; **every symmetric balanced (r = 1, r_a = 1) configuration has every number, status and limit identical to pre-C3.9**, but not its text (corrected at C3.22, ledger 145): the compliance detail's diagnostic `return phase` line now prints `I_ret·R`, e.g. Pt 500 µm disc, 80 µA/200 µs/130 Hz: `return phase  0.261 V (80 uA x 200 us)` → `return phase  0.229 V (80 uA x 200 us)`. Measured at 9d1d503 against a9f2432 over 144 balanced no-counter configurations (9 materials × disc 100/500 µm, ring, 3389 band × polarity × compliance none/10 V): 0 numbers, statuses or limits differ; 134 describe() outputs differ in that line; 8 of them also differ in C3.15's interval line, and nothing else differs. The review measured 1 800 of 4 608 against a9f2432, only in that line | compliance docstring, CHANGELOG (the C3.9 entry replaced), README transcript |
| C3.16 **[139]** | the counter-separation guard's reach (`compliance._reach_um`) | the enclosing sphere replaces half the largest dimension for rectangles (half the diagonal), bands and exposed microwires (`sqrt(r^2 + (L/2)^2)`, L = exposed length plus the tip cap). Presets: dbs_3389 and dbs_3387 750.0 → 982.7130812195388 µm, dbs_kuncel 750.0 → 979.4896630388705 µm; the other 7 presets unchanged. A 3389 pair at 1500–1965.4261624390776 µm now raises `ValueError` (at 1800 µm it returned total 406.29599377060197 Ω, mutual 252.6268937966593 Ω); the 2 and 3 mm clinical spacings are still accepted. No number of an accepted input moves | CHANGELOG |
| C3.17 **[140]** | `required_V`, `max_current_uA` and the Compliance voltage ceiling of every **unbalanced** protocol (Charge balance's own test); the train's DC offset `(N − 1)·\|1 − r_a\|·Q`, `N = ceil(n_pulses)` with `train_duty_cycle`, on the leading phase (under-recovery, monophasic) or the return overshoot (over-recovery), capped at the active electrode's water-window headroom from `resting_potential_V`, uncapped on the counter and for Ta2O5 | Sweep of 3240 configurations (5 materials × disc 100/500 µm and 3389 band × monophasic/1.0/0.95/0.8/1.3 recovery × ratio 1/0.25 × polarity × counter × train 0.05 s/1 s/continuous × duty 1/0.2, 100 µA/200 µs/130 Hz, 10 V): balanced **720/720 byte-identical**; unbalanced 2049 of 2520 `required_V` rise (×1.000061–×116.99, 504 to inf), none fall; Compliance status 388 PASS → FAIL, 86 CAUTION → FAIL; `limiting_current_uA` moves in 372 (228 down, 144 number → None, the latter all continuous with a counter or Ta2O5). Examples, Pt 500 µm disc, r_a = 0.95: 1 s train 0.3264579511458109 → 0.5892545931791486 V, max 3063.1816333165516 → 2879.390735317558 µA; continuous 0.3264579511458109 → 0.9264579511458109 V; continuous with a 900 µm Pt counter 0.5057912365478305 → inf V, max 1977.1002890941431 → 0.0 µA; Ta2O5 500 µm continuous 0.7950101036083507 → inf V, limit 540.1745850024447 µA → None (Compliance voltage). r_a = 1.3, 1 s: 0.39587477068748655 → 1.1958747706874866 V. Worked example and README transcript unchanged | README compliance row and limitations; CHANGELOG |
| C3.18 **[141]** | the Water window drift clause's window budget, and through it the Water window verdict, ceiling and limiting current, for **over-recovering** waveforms with a **derived** capacitance (a measured `capacitance_uF_cm2` is unchanged): `C_eff` of the drift's own polarity instead of the leading one | Sweep of 16 848 configurations (9 materials × disc 100/500 µm and 3389 band × monophasic/1.0/0.95/0.8/1.05/1.3/1.5 recovery × ratio 1/0.25 × polarity × 20/300 µA × 0.05 s/1 s/continuous × rest 0/−0.2 V × derived/measured C; 200 µs, 130 Hz): 2592 change, every one over-recovery with a derived C; TiN, SS316LVM and Ta2O5 unchanged. `time_to_exit_s` scales by the branch ratio (×0.5, ×2, ×0.75, ×1.333, ×0.635, ×1.575, ×0.667, ×1.5). Water-window ceiling 732 down, 708 up, ×0.5–×2.0; status CAUTION → FAIL 34, FAIL → CAUTION 56; `limiting_current_uA` 254 down, 298 up. Examples, Pt 500 µm disc, 300 µA/200 µs/130 Hz/1 s, r_a 1.3: cathodic-first ceiling 50.34603611522104 → 25.17301805761052 µA, t_exit 0.16782012038407015 → 0.08391006019203508 s; anodic-first 18.87976354320789 → 37.75952708641578 µA. Pt 100 µm, 20 µA, 0.05 s, r_a 1.5, cathodic-first: CAUTION → FAIL (t_exit 0.060415243338265257 → 0.030207621669132628 s); r_a 1.3 anodic-first: FAIL → CAUTION (0.03775952708641577 → 0.07551905417283154 s). The capped compliance offset now implies a Water window FAIL in every case (0 exceptions, was 34) | README DC-drift limitation; CHANGELOG |
| C3.15 **[136]** | the ends of `ChargeResult.max_current_interval_uA` and the Counter charge injection interval (now `SafetyAssessment.counter_charge_interval_uA`), each floored through the point's own predicate | Sweep of 3600 random configurations (3000 active, 600 with a counter; 9 materials, 3 policies, saline/in vivo, both polarities, recovery 1.0/1.2/1.5): 3602 interval ends move, by at most 3 ulps; 252 aggregate `limiting_current_interval_uA` move; no ceiling, `limit_bearing_ceiling_uA` or `limiting_current_uA` moves. A per-check ceiling outside its own interval: 1029 → 0. Text mover, booked at C3.22 (ledger 145): where the published range is a single value (SS316LVM), the interval was 1–2 ulps wide and printed as a range, `across published ranges: 7.853-7.853 uA (Shannon k 1.5-2.0, full material range, chronic threshold band)`. It is now exact: `across published ranges: 7.853 uA (unchanged: Charge injection limit has no published range; ...)`. The same for the 500 µm disc, 196.3-196.3 → 196.3 uA. Pinned: `DiscElectrode(50, "Pt")` at 50 µs, conservative, saline, point 39.26990816987241 against a closed-form low end of 39.26990816987242, now 39.26990816987241 | CHANGELOG |
| C3.19 **[142]** | the water-window plateau (`_water_window_search`), which now includes `\|edge − rest\|` for both edges | Only inputs that raised `LimitDidNotSettle` change: the reviewer's `DiscElectrode(570.7046435217787, "TiN")`, 10 µA/200 µs/20 Hz anodic-first at −0.2 V, and 6 of 40 000 far-side configurations (all TiN) now return a ceiling on their own predicate's boundary. Previously returned floats: 0 of 5 000 uniform-rest, 0 of 39 994 far-side and 0 of 16 848 C3.18-sweep ceilings, statuses and limits change | CHANGELOG |
| C3.20 **[143]** | every render of an unbounded compliance requirement, and the JSON/CSV schema | Render sweep of 1 152 configurations (4 materials × 4 recoveries × 3 trains × 3 compliance settings × counter × 2 rests × disc/band) against 7537e8f: every finite case's describe(), PDF row and summaries are byte-identical; the JSON of every finite, non-continuous case is identical apart from the new `null_reasons` ({}) and `results.required_compliance_note` ("") keys. Continuous trains change text only: "(inf s)" → "during continuous stimulation" (216 lines), "after inf unbalanced pulses" → "over a continuous unbalanced train", "inf V" → "unbounded" or the refusal sentence, the headroom line dropped when unbounded (120), "drop out of regulation above 0 uA" → "no amplitude of this protocol is within the compliance voltage" (148, all at 0 uA). JSON: `protocol.train_duration_s` `Infinity` → `null` for every continuous train (pre-existing), `results.required_compliance_V` `Infinity` → `null`; `report()['required_compliance_V']` inf → None. No number, status or limit moves | README report()/JSON paragraph; CHANGELOG |
| C3.21 **[144]** | documentation only: the compliance docstring and README's "upper bound" for the train offset | Documented, not modelled: a correction would add a second kink to the compliance back-solve, in a regime that never bears a limit. Stated bound: `min(N·e/(C_opp·A), H_opp)` with `e = max(0, Q − Q_edge)`. Measured against the clamped whole-train oracle: 42 of 1 500 over-recovery configurations below it, 0 outside the bound, all Water window FAIL. The largest relative deficit found was first quoted as 6.7 %, the maximum of that sweep; corrected at C4.0b (ledger 148) to the largest found by a wider search, **18.4 %** (Pt 100 µm, cathodic-first, r_a 1.05, return ratio 0.5, N = 1, 100 µA/200 µs: 3.1018591635788133 V against the stepped 3.8000000000000003 V). The review found 17 % (Pt, r_a 1.1, N = 4); a family search there gives 11.0 % at 100 µm/70.8 µA/return ratio 0.5. A percentage is a search maximum, not a supremum; the guarantee is the volt bound, ≤ H_opp. No number moves | README limitations; compliance module docstring |
| C4.0a **[146, 147]** | `protocol_from_dict` (null duration), new `protocol_from_report`; the `assess_batch` / `current_sweep` frames' `limiting_current_uA` and `required_compliance_V` columns (float64 with NaN → object with None) | A continuous report's protocol round-trips (`TypeError` → equal `StimProtocol`). A bare `null` duration with no reason: `TypeError` → named `ValueError`. Frames: over 300 random batch rows, 12 `required_compliance_V` NaN → None and 197 `limiting_current_uA` rows now None in every batch composition. `to_csv` output byte-identical. No number moves | README report()/JSON paragraph; CHANGELOG |
| C4.0b **[148]** | documentation only: the compliance docstring's quoted maximum deficit under the K3 exception | "up to 6.7 %" → the largest found, 18.4 % (configuration cited; the review's 17 % also cited), stated as a search maximum beside the volt bound. Pinned by a test. No number moves | compliance module docstring |
| C4.1 **[24, 30]** | `MeasuredRange` / `ChronicThreshold` construction (non-finite or non-positive bounds now raise); `with_measured_cic`'s high end; `ChronicThreshold.verified`, rolled into `Material.verified`; the JSON (`provenance` object, new) and the PDF provenance section (new "Chronic degradation threshold" row) | `with_measured_cic(Pt, 100, high=nan).cic_uC_cm2("optimistic")` nan → ValueError; `high=inf` inf → ValueError; `MeasuredRange(-5, 1)` → ValueError. All 9 shipped materials construct and stay `verified=True`, so no number, status or limit moves. PDF text mover: a new provenance row, e.g. Pt "Chronic degradation threshold: 20-50 uC/cm^2 (platinum dissolution, rose_robblee1990) -- ...", and TiN "no chronic threshold on record for this material" | README JSON paragraph; CHANGELOG |
| C4.1b **[25, 150]** | `with_measured_cic` results: the water window and chronic threshold gain `inherited_from` (kept, labelled), the note is reworded, new `water_window=` / `chronic_threshold=` keywords (replace or drop), `Material.dropped`; the Chronic degradation summary and the incomplete-limits note; the JSON provenance (`inherited_from`, `dropped`); the water-window seed (ledger 150) | Numbers: the default inherits the same values, so a user material's verdicts and limits are unchanged; replacing or dropping changes them as the user asks. Text movers on user materials only, e.g. Chronic degradation `(platinum dissolution, rose_robblee1990)` → `(platinum dissolution), published for Platinum (rose_robblee1990), not measured on this electrode`, the water window likewise with cogan2008, and the note → "User-measured charge-injection limit on Platinum. Its water window and chronic threshold are Platinum's published values, marked inherited, ...". Ledger 150: a Material with its own window (`replace(Pt, water_window=WaterWindow(-0.5, 0.7, ...))`) raised `LimitDidNotSettle` and now assesses; shipped materials' seeds are unchanged, with 0 of 16 848 Water window sweep rows differing | README (Using your own characterisation); CHANGELOG |
| C4.2 **[7, 8, 117, 119]** | `water_window.evaluate` (the capacitance follows `anodic_first`; disagreement raises; drift inputs all-or-none with a required `recovered_charge_uC`; the balance gate) and `effective_capacitance_uF_cm2(anodic_first=None)` (min over polarities); `_charge_ceiling_interval` raises | Direct callers only. `ww.evaluate("AIROF", 1000.0)` headroom +0.4286 V PASS → 0.0 V (on the edge). `effective_capacitance_uF_cm2(m, None)`: Pt and PtIr 250 → 125, AIROF 5833.3 → 1666.7, SIROF 8333.3 → 6250, PEDOT 6000 → 4000, TiN 1111.1 unchanged, TIROF 1666.7 → 1250 µF/cm² (the smaller polarity's). assess(): 0 of 16 848 Water window sweep rows and 0 of 3 240 compliance rows differ. The counter 2× for Pt/PtIr cathodic-first (0.5× anodic-first) is re-pinned, unchanged | CHANGELOG |
| C4.2b **[109]** | the water-window drift clause (`DcDrift.exits_during_train` over `on_time_s = T·d`), its ceiling seed and predicate, the detail and summary text ("(on-time)", "of on-time", the schedule when d < 1), and `water_window.evaluate`'s new `train_duty_cycle` | Duty-cycled sweep of 27 648 configurations (8 materials × 3 electrodes × 6 recoveries × polarity × 20/300/3000 µA × 0.05/1/10 s/continuous × duty 1/0.5/0.2/0.1 × 2 rests, 90 µs/130 Hz) against 76ffd06-era HEAD: **10 557 move, every one d < 1 and unbalanced, every one a relaxation.** Water window ceilings up ×1.04–×10.0 (= 1/d at most); Water window FAIL → CAUTION 1 139; `limiting_current_uA` up 4 233; overall FAIL → CAUTION 548. d = 1: 0 move. Ledger 109's case, band 3000 µA/90 µs/130 Hz monophasic 1 s at 20 %: 7.02 µC delivered against 8.977 µC, **FAIL "reaches the edge in 0.2558 s" → CAUTION** (0.2557578634653229 s of on-time, past 0.2 s). Ledger 2's case (d = 1) unchanged, FAIL at 0.2558 s, so every quotation of 0.2558 s (README, CHANGELOG, assessment docstrings, plan, tests) stays correct: they are all at full duty. Text mover on every drifting detail: "reaches the window edge in X s," → "... in X s (on-time),"; the summaries add "of on-time" | README DC-drift limitation; CHANGELOG; protocol and compliance docstrings |
| C4.3 **[19, 60, 118, 128]** | `Check.provisional` for Water window (+ capacitance from an unverified CIC, + drift binding), Compliance voltage (+ capacitance from an unverified CIC), Chronic degradation (the threshold's flag); `WaterWindowResult.interface_model` (measured / derived / PROVISIONAL); `ComplianceResult.capacitance_provisional`; the new `SafetyAssessment.limit_is_provisional`, `biphasic_provisional` and `provisional_limit_note()`, rendered on describe, the PDF header (`_headline_html`), the GUI headline and the figure annotation; the PDF computed rows (`_computed_rows`) and the water-window provenance row | Sweep of 3 072 shipped configurations (8 materials × 4 electrodes × 4 recoveries × polarity × 3 currents × 2 trains × k 1.2/1.85) against fd3129b-era HEAD: **0 ceilings, statuses or limits move.** Water window `provisional` False → True in 2 016 (every one a binding drift; 1 680 summaries gain "; the limit is a no-leak bound (the capacitor model has no leakage)"). Headlines marked PROVISIONAL: 0 → 894 of 1 536 with a limit (e.g. dbs_3389 3000 µA/60 µs/130 Hz 10 V: `Limiting current: 2.292e+04 uA (Shannon criterion)` gains `PROVISIONAL: the binding check (Shannon criterion) rests on a constant or model flagged as unconfirmed; see its detail`). Figure annotation gains ", provisional" (the k = 1.2 figure test's binding limit 4869 µA). With a `with_measured_cic` material, Water window and Compliance voltage turn provisional and the PDF rows say so. Interface line with a measured C: "capacitance derived from the material's own CIC and window" → "capacitance supplied by the caller". The README transcript is unchanged | CHANGELOG |
| C4.4 **[54, 59, 126, 149]** | report_to_json (`package_version`; `settings` 4 → 11 keys incl. counter; provenance entries gain `peer_reviewed`, `note`); the PDF (new Settings and Reproducibility sections); `audit.AuditRecord.to_json`/`load` (strict, null + `null_reasons`); audit settings gain the counter when present; `references.user_measurement.source_type` journal → user | No number moves. JSON schema additive. PDF: two new sections, e.g. "Resting potential 0.35 V", "Digest <sha256>". Audit digests: 48 of 48 no-counter records identical to 6bbad83-era HEAD (via worktree), 48 of 48 with a counter differ (the counter is now recorded). `cite('user_measurement').peer_reviewed` True → False (no render read it before; the JSON now does) | README JSON paragraph; CHANGELOG |
| C4.5 **[71]** | `cogan2016.IN_VIVO_DERATING` Pt and PtIr, 2.0–14.0 → **3.2–8.7** (Leung et al., IEEE TBME 62(3):849–857, p. 852: "suprachoroidal Qinj in vivo was between 8.7 times less (200μs pulsewidth) and 3.2 times less (3200-μs pulsewidth) than that measured in vitro. These factors were determined by dividing the in vitro Qinj by the mean in vivo Qinj at the respective pulsewidths."; corroborated p. 854, "reduced to 11.5% to 30.8%"); new `LEUNG_MATCHED_PULSE_WIDTH_QUOTE` | Sweep of 864 (4 materials × saline/in vivo × 3 electrodes × 3 policies × polarity × 3 currents × 2 pulse widths) against cc6c667-era HEAD: **216 move, all Pt/PtIr in vivo**: Charge injection ceilings ×1.6091954022988502 (= 14/8.7), `limiting_current_uA` up in all 216, Charge injection FAIL → CAUTION 14 and CAUTION → PASS 2, overall FAIL → CAUTION 14. Saline and other materials: 0 move. Example: Pt 100 µm cathodic-first in vivo, conservative, 100/14 = 7.142857142857143 → 100/8.7 = 11.49425287356322 µC/cm² | CHANGELOG |
| C4.6 **[72, 73, 151]** | the SS316LVM record: CIC `recommendation_note` and `note` (attribution), CIC `pulse_width_us` 100 → None, `waveform`/`medium` → "", `measured_area_cm2` 0.016 → None (the corrosion test's conditions, now in the note); the water-window note's 1.2 V attribution; `data/riedy_walter1996.py` docstring and four stored quotations (pp. 660, 662, 662, 663) | Numbers: CIC values unchanged, so no ceiling or limit moves. Sweep of 576 SS316LVM configurations against d1bebb6-era HEAD: Charge injection PASS → CAUTION 80 and `provisional` False → True 144, both from the new "carries no stated pulse width" condition warning; overall status 0 move. Audit digests of SS316LVM records change (`cic_pulse_width_us` 100.0 → None), as the audit design intends for a corrected constant. Describe text: the CIC conditions line loses "100 us, capacitor-coupled monophasic, 60 pps, ... on 0.016 cm^2, geometric area" | CHANGELOG |
| C4.7a **[77: S-7, S-11, S-12]** | `cogan2016.IN_VIVO_DERATING['AIROF'].evidence` and `references.hu2006.note` (Hu p. 888, stored as `HU_IN_VIVO_QUOTE`); `ta2o5_capacitor.DESIGNS` etched-Ta and etched-Ti `pulse_width_us` 200.0 → None with Table III/Table I notes (Rose 1985 pp. 191, 187); `mccreery2010` gains `PULSE_WIDTH_US`, `INTERPULSE_BIAS_V`, `ELECTRODE_AREA_UM2`, `POLARITY`, `CONDITIONS_QUOTE`, `INSERTION_LOSS_QUOTE`, and `duty_cycle_note` states the conditions and the insertion share | Text only: no number, status or limit moves (the AIROF factor stays 10; the Ta2O5 designs' pulse width is data no computation reads). The Validated envelope rationale for any duty cycle now carries "(cathodic 200 us pulses at 50 Hz, +0.6 V interpulse bias, 2000 um^2 activated iridium)" and at 50 % duty "the insertion injury accounted for most of the loss within 150 um at 50 % duty". S-6, S-8, S-10 and S-13 wait on user decisions (C4.7b) | CHANGELOG |
| C4.8 **[45, 75, 78/S-19, 124]** | `references.elwassif2006` (venue, pages 306-315 → 3580-3583, DOI and PMID removed, source_type conference, title as printed); `references.leung2014.year` 2014 → 2015; `data/elwassif2006` gains `RMS_QUOTE`, `RMS_OF_STATED_SETTING_V` (1.971 V), `IMPLIED_PULSE_WIDTH_US` (131.5 µs); the `mccreery2010_chronic` and `weiland_tin` preset notes | No number moves (`V_RMS` stays 1.56, the value the paper's temperatures use; preset geometry unchanged, the 50.5 µm disc's 2003 µm² matching the paper's 2,000 ± 150 µm²). Text movers: the PDF bibliography's Elwassif and Leung entries; the mccreery2010_chronic note. 78/S-20 (`itis2025`'s year) is not done: the cited spreadsheet is not in the library, reported | CHANGELOG |
| C4.7b **[77: S-6, S-8, S-10]** | `butterwick2007.threshold_A_per_cm2` default (min of the published −0.48 line anchored at 6 ms and the two-anchor line; new `PUBLISHED_EXPONENT_RETINA_SUSTAINED`); `cogan2016.IN_VIVO_DERATING['SIROF'].evidence`; `audit.AuditRecord` gains `payload_version` (1 default, 2 written) and `constants_v2` | Current-density threshold: pulse widths ≤ 6 ms unchanged to the bit; above, ×0.9893755444377782 at 8 ms, ×0.9812123731039051 at 10 ms, ×0.9562823171994247 at 20 ms (more conservative). SIROF derating 2–4 unchanged (text only). Audit: every new record's digest changes (payload version 2); a version 1 record, including one loaded from JSON without the new fields, verifies and reproduces as before. S-13 stopped and reported: the CAM anchor contradicts the retina line, and the modelled small-electrode line would relax thresholds 1.3–3.7× | CHANGELOG |
| C4.7c **[77: S-13, option (b′)]** | `butterwick2007` gains `SMALL_ELECTRODE_THRESHOLD_CURRENT_UA` (139 retina / 55 CAM µA), `SMALL_ELECTRODE_PULSE_WIDTH_US` (600 / 60), `SMALL_ELECTRODE_DURATION_EXPONENT_RETINA` (−0.29), `SMALL_ELECTRODE_QUOTE` (p. 2264) and `measured_small_electrode_A_per_cm2()`; module docstring; `ThresholdComparison.describe` regime line below 200 µm | No number moves: `threshold_A_per_cm2` is unchanged (0.169 A/cm² at 600 µs, 200 µm, against 0.44 measured). Text only: the Current density detail below 200 µm | CHANGELOG |
| C4.7d **[154]** | `butterwick2007.threshold_A_per_cm2`: below 200 µm the single-pulse relief is not applied (saturated threshold whatever `n_pulses`); `ThresholdComparison.describe` line | **Movers:** threshold for d < 200 µm and n < 50 falls by 7^(1−ln n/ln 50) on retina and 14^(1−ln n/ln 50) on CAM, up to 7×/14× at n = 1. Current density ceiling on `mccreery_microelectrode`, `mccreery2010_chronic` and `weiland_tin` (10 µA, 100 µs probe): n = 1 822.375 → 117.482 µA, n = 2 582.548 → 117.482, n = 10 261.608 → 117.482, n = 49 118.669 → 117.482. No preset's limiting current moves (Microelectrode charge/phase binds at 40 µA). ≥ 200 µm and `diameter_um=None` unchanged | CHANGELOG |
| C4.7e **[153]** | `assessment._current_density_check` docstring and the Current density caveat comment in `SafetyCalculator.assess` | No verdict changes: text only (PASS possible above `CAUTION_MARGIN`, always provisional) | CHANGELOG (correction note; the released entry is left as history) |
| C4.9a **[78: S-14, S-15, S-16, S-17, S-18]** | `mccreery1990.separating_k_range()` (1.6989700043360187, 1.6989700043360187) → (1.6989700043360187, 2.1072099696478683); `elwassif2006.THERMAL_CONDUCTIVITY_RANGE_W_PER_MK` (0.5, 0.6) → (0.45, 0.6) (Table I, p. 3582); `PEAK_RISE_K` docstring; `ta2o5_capacitor` module docstring (target densities: 10,000 µC/cm² / 50 A/cm² for 0.5e-6 cm², p. 182; 5,000 / 25 for 1e-4 mm²) and the etched-Ti note ("as much as 4", p. 186; Table III 2.4× storage, 1.4× leakage) | No assessment number moves: neither changed constant is read by the package's checks. The one computed value that moves is `separating_k_range()`'s upper end, 1.699 → 2.107 | CHANGELOG |
| C4.9b **[78: S-22, S-23 (attribution), S-25]** | `materials` AIROF CIC note (4.1e-4 cm² named as the midpoint of Hu's 3.7-4.5e-4, p. 494); `ta2o5_capacitor` Schaldach note (back-solved from the stated densities); `elwassif2006.LEAD_3389_CONTACT_DIAMETER_UM` docstring (not in the paper; manufacturer's figure); `references` new entries `wang_weiland2012`, `mccreery2008`, `robblee_rose1990_chapter`, `lan_daroux_mortimer` (each "Not in the library; cited via ...") and the `chapter` source type | No computed value moves; text and provenance only. S-23's radius question (1.3803 mm) is not changed here | CHANGELOG |
| C4.9c **[78: S-23 (radius), decision (a)]** | `elwassif2006.SOURCE_RADIUS_M` = 1.3803e-3 (new name for `implied_power_W`'s literal default) and the `implied_power_W` docstring: not stated in the paper; one contact's equal-area disc radius (1.38022 mm), equal to four contacts' equal-area sphere; the two-energised-contact sphere 0.976 mm would give 5.30 mW / 459 Ω | No number moves: the default is unchanged. The audit's "two contacts give ~230 ohm" does not reproduce; the two-contact sphere gives 459 Ω | CHANGELOG |
| C4b.1 **[155]** | `audit`: `PAYLOAD_VERSION` 2 → 3 (adds `answer` and `model_constants`, one SHA-256 per module in `MODEL_CONSTANT_MODULES`); `reproduces` compares stored `results` at every version, reads recorded → now, walks to the leaf, and does not fail on a version difference alone; `__version__` 0.15.0 → 0.16.0, `pyproject.toml` and `CITATION.cff` 0.13.0 → 0.16.0 | No assessment number moves. Every new record's digest differs from a version 2 record of the same inputs. The c89fdf4 record of a 500 µm Pt disc in vivo: `reproduces` (True, []) → (False, [..., "results.limiting_current_uA: 70.12483601762932 -> 112.84456370652995", ...]). Reports print `package_version` 0.16.0 | CHANGELOG (0.16.0 heading and semver reasoning) |
| C4b.2 **[156], user decision (D)** | `cogan2016.IN_VIVO_DERATING['Pt'|'PtIr'].factor_high` 8.7 → `PT_IN_VIVO_DERATING` = 35/3.84 = 9.114583333333334 (abstract p. 849; p. 852); `Derating.shortest_measured_pulse_width_us` (100 for Pt/PtIr); `ChargeResult.derating_provisional`/`derating_measured_from_us`; caveats for Charge injection and Counter charge injection; `LEUNG_*` quotes and constants, `LEUNG_FIG4_DIGITISED_UC_CM2`, `PT_IN_VIVO_DERATING_DOC` | **Movers:** every in-vivo Pt/PtIr CIC limit ×8.7/9.1146 = 0.9545: conservative 11.49425287356322 → 10.971428571428572 µC/cm², cathodic nominal 14.367816091954024 → 13.714285714285714, optimistic 17.24137931034483 → 16.457142857142856. Reviewer's 500 µm Pt, 50 µA/200 µs/130 Hz: 112.84456370652995 → 107.71174812307864 µA. Presets in vivo at 50 µA/130 Hz (pw 60/100/200/400): dbs_3389 and dbs_3387 3439.5023017750327 → 3283.0540827914365 at 200 µs, dbs_kuncel 3412.419606485466 → 3257.2032632418977, mccreery_surface_smallest 574.7338653463536 → 548.5916849568852, rose_robblee_typeA 546.1676883396049 → 521.3248609157006 (all ×0.9545 at every pw); mccreery_surface_largest unchanged (Shannon binds). No status changes. Pt/PtIr in vivo below 100 µs: Charge injection check provisional (already so through the 200 µs condition warning for the shipped records) | CHANGELOG (the C4.5 section amended in place, unreleased) |
| C5.0 **[160, 161]** | `audit.PAYLOAD_VERSION` 3 → 4; `answer_of(calc, payload_version)` adds `limiting_current_interval_uA` ([low, high], None for inf) and `limiting_current_by_kind` at v4; `reproduces` docstring states what v1/v2 records cannot see | No assessment number moves. New records' digests differ from v3 records of the same inputs; v3 records keep their shape and reproduce. With `shannon.max_current_interval_uA` halved, a v4 dbs_3389 record now fails naming `answer.limiting_current_interval_uA` | CHANGELOG |
| C5.2 **[55]** | `viz.shannon_safe_operating_area`: the calculator's `k` drawn solid and labelled "(this assessment)", added when not a reference value; the reference line at 1.5 turns dashed when another k decided | No number moves. Figure output changes: every Shannon panel drawn with a calculator gains the label (default k = 1.5: the existing solid line is relabelled), and at a non-reference k a fourth separatrix appears | CHANGELOG |
| C5.3 **[56]** | `viz.shannon_safe_operating_area`: operating point 'o' (pass) / 'X' (fail), McCreery partial-damage marker 'o' → '^'; `viz.material_comparison`: failing bars hatched '////' | No number moves; figure output changes on every Shannon panel (McCreery partial markers) and on every failing point and bar | CHANGELOG |
| C5.4 **[58]** | `viz.style.save_publication` replaces only an image extension (`IMAGE_EXTENSIONS`); other text after a dot is kept in the name | No number moves. A path with a non-image suffix now writes `<name>.<suffix>.<fmt>` instead of truncating (e.g. `shannon_k1.5` → `shannon_k1.5.svg`, was `shannon_k1.svg`) | CHANGELOG |
| C5.5a **[51, 61/M4, 61/M14]** | `io.tabular.assess_batch`: full column schema always (label, every `report()` key, error), failed rows None in every result column, `BatchRowsFailedWarning`, `frame.attrs["rows_failed"]`; `read_batch_csv`: header-only and unparseable files raise `ValueError` naming the file | No number moves. Batch frames with a failed row: every column object dtype (floats or None) where result columns were float64 with NaN; a warning is emitted. Header-only CSV: 0 x 0 frame → ValueError | CHANGELOG, README (the batch paragraph) |
| C5.5b **[114, 157, 120, 126 CSV]** | `SafetyCalculator.max_current_cic_uA` = `charge.evaluate(..., medium).max_current_uA`; `report()`: `max_current_cic_uA` and `cic_limit_uC_cm2` None when Charge injection is NOT_EVALUATED, `net_dc_current_uA` 0.0 when `is_charge_balanced`; `NULLABLE_COLUMNS` gains both CIC columns; JSON `null_reasons` for them; `assess_batch` accepts `counter_*` electrode columns and `counter_separation_um` | **Movers:** every in-vivo `max_current_cic_uA` (report, CSV, property) saline → derated, e.g. 500 µm Pt, 50 µA/200 µs: 981.7477042468105 → 107.71174812307864 µA (= the check ceiling); every monophasic row's `max_current_cic_uA` and `cic_limit_uC_cm2` → None (e.g. 981.7477042468105 and 100.0 → None); `net_dc_current_uA` for |1 − r_a| ≤ 1e-12, e.g. 6.500577853785216e-13 → 0.0. Saline, evaluated rows unchanged. No verdict or limiting current moves | CHANGELOG, README (the batch paragraph) |
| C5.6 **[50]** | `safety._limits.format_exceeding`; FAIL summaries of Shannon, Charge injection, Microelectrode charge/phase, Chronic degradation and Compliance voltage; `_required_text(result, exceeds)`; the compliance FAIL's available voltage via `format_limit(sig=3)`; PDF `_computed_rows` charge density and Shannon k | No number moves; text only. FAIL summaries near a boundary gain digits (e.g. "100 uC/cm^2 exceeds the 100.0" → "100.0001 uC/cm^2 exceeds the 100.0"). Every compliance FAIL: available voltage at 3 significant figures, floored ("10.00 V available" → "10.0 V available") | CHANGELOG |
| C5.7 **[53]** | `io.report._reference_keys(calc, assessment, body)` scans the rendered flowables (`_flowable_text`) as well as the assessment text; unique first-author surname cites alone; near-year match skips a surname after "&"/"and" | No number moves. Bibliography of every Pt/PtIr-note report gains `brummer_turner1977`; checked over Pt, ring, SIROF in vivo, dbs_3389, TiN and SS316LVM reports: no entry removed, no other entry added | CHANGELOG |
| C5.8 **[57, 62/L3, 126 GUI]** | `gui.app.SafetyWindow.recompute` computes and draws before touching any widget, `_show_failure` for input and view errors (traceback for the latter); k spin box decimals 2 → 3; pulse-width minimum 0.1 → 0.001 µs; "Counter electrode" group (disc diameter, material, separation) wired to `counter_electrode`/`counter_separation_um` | No number moves. The window no longer aborts on a plot exception (exit 134 → traceback in the pane); typed k keeps three decimals (1.749 was 1.75) | CHANGELOG, README (the desktop paragraph) |
| C5.9 **[61/M12, 87; 61/M13 pinned]** | `viz.style.save_publication` TIFF via `_save_tiff`: lossless PNG render, flattened to RGB, `compression="tiff_lzw"`, 600 dpi tag; strict-parser and forced-NaN tests on `report_to_json` (strict JSON landed with ledger 143) | No number moves. The four-panel summary TIFF: 47 001 446 bytes RGBA raw → 926 530 bytes RGB LZW, same pixels; byte-reproducible across runs | CHANGELOG |
| C5.10 **[61/M5-M9]** | `io.fem`: `compare_with_point_source(check_scale=True)` raises when the far-half median ratio is outside 1/10-10 (`SCALE_TOLERANCE`); `_match_column` raises on more than one matching alias; `FEMField` raises on duplicate positions; `describe`/`bounds_um` nan-aware with counts; `save_field` stores `note`, `load_field` reads back `current_uA` and `note` and refuses a conflicting `current_uA` | No number moves. Behaviour: a scale-mistaken comparison raises instead of returning a table; ambiguous columns and duplicate positions raise at load; a round-tripped field keeps its current and note | CHANGELOG |
| C5.11a **[61/M1, M2, M3, 125, 102]** | `io.report._computed_rows` Shannon rows gain "not applied: …" when the check is NOT_EVALUATED; `_cic_provenance` + `MeasuredRange.describe(in_uC_cm2=True)`; `ChargeResult.describe(verdict=)`, the CAUTION branch passes its status; `charge.evaluate(electrode=)` and `ChargeResult.distribution` (uniform note on sphere/hemisphere); in-vivo `endorsed` divided by the derating | No number moves; text only. PDF Computed rows on microelectrodes; the CIC provenance row on every report ("0.05-0.15 mC/cm2 […]" → "cathodic-first 100-150 uC/cm2 applied, of 50-150 uC/cm2 […]"); CAUTION charge details ("-> PASS" → "-> CAUTION"); sphere/hemisphere notes; the in-vivo policy warning's endorsed figure (unreachable in the shipped database) | CHANGELOG |
| C5.11b **[61/M11, 62/L1, L2, L4, 116]** | `viz.style.RC_PARAMS`: tick labels 6.5 → 7.2 pt, mathtext fontset custom (Arial rm/sf/it/bf); `viz.plots`: unit labels "µC cm$^{-2}$" → "µC/cm²", "V m$^{-1}$" → "V/m", "$V \\propto 1/r$"/"$E \\propto 1/r^{2}$" → "V falls as 1/r"/"E falls as 1/r²"; every requested k drawn (greys cycle); zero ceilings left out of `current_limit_sweep`'s lines. L2 (log axes carry decade labels) and L4 (explicit compliance_V=0.0 forwarded, fixed with ledger 48) pinned | No number moves. Every figure: tick labels larger, units re-typeset, one typeface; the summary SVG's smallest declared size 4.2 → 5.04 px | CHANGELOG |
| C5.11c **[61/M10, 62/L5]** | `examples/worked_example.py`: the §2 gap paragraph and the §4 material paragraph computed from the assessments (textwrap), stale 47 MB TIFF comment; `io.fem.compare_with_point_source` raises when `current_uA` differs from `field.current_uA` | No number moves. Example stdout: the two narrative paragraphs change text (they now agree with the checks printed above them) | CHANGELOG |
| C5.11d **[162]** | `viz.shannon_safe_operating_area`: the operating-point label goes below-left when the point is in the upper half of the (log) y axis, with a white backing box | No number moves. Shannon panels with a high operating point: label moved off the legend; every operating-point label gains the backing box | CHANGELOG |
| C5b.1 **[163]** | `safety._limits.format_setting`, `format_against`; Shannon FAIL and PASS summaries, `ShannonResult.describe`, `k_warning`, PDF Shannon k row, Shannon panel legend labels | No number moves; text only. A non-two-decimal k prints as given ("1.75" → "1.749"); near-boundary metrics gain places on the verdict's side; two-decimal k away from the boundary unchanged (e.g. "k = 0.45 at threshold 1.50") | CHANGELOG |
| C5b.2 **[164]** | `gui.app`: the counter group's size fields mirror the active shape's (`_counter_widgets`, rebuilt with the shape, at the shape's defaults) and build the same class; `counter_diameter` removed | No number moves. Band, microwire and sphere with the counter ticked: "Invalid input" → an assessment; the ring, disc, rectangle and hemisphere counters become the same shape instead of a 2000 um disc | CHANGELOG (the C5.8 entry amended, unreleased), README (the desktop paragraph) |
| C5b.3 **[165]** | `io.fem.compare_with_point_source`: scale-check median over distances in [d_max/30, d_max/3], falling back to all points below `MIN_BAND_POINTS` (5) | No number moves. The reviewer's grounded 41³ grid: raised (median 0.0931) → passes (band median 0.735); mV and mm-as-µm still raise | CHANGELOG (the C5.10 entry amended, unreleased) |
| C5b.4 **[166]** | `viz.plots`: Shannon and sweep legends below their axes (3 columns); binding note below its line; material panel's applied value as a legend entry (lower right); "V falls as 1/r" below-left of its line; "(this k, not applied)" and a "Shannon not applied (microelectrode)" note when the check is NOT_EVALUATED; `safety_summary` height 115 → 125 mm | No number moves. Every summary figure is 183 × 125 mm (was 183 × 115); panels (a) and (b) have their legends below the axes | CHANGELOG |
| C5b.5 **[167]** | `io.tabular.write_csv` warns (`BatchRowsFailedWarning`) when the frame holds `status == "ERROR"` rows, counted from the column; docstring and README name status/error as the persistent record and why no header comment or sidecar | No number moves; CSV bytes unchanged. A warning at write time for tables with failed rows | CHANGELOG (the C5.5a entry amended), README (the batch paragraph) |
| C6.0a **[168]** | Compliance PASS/CAUTION summary: available via `format_limit(sig=3)`, required via `format_against`; `ComplianceResult.describe`: available via new `_limits.format_floor_places(…, 3)`, required on the verdict's side | No number moves; text only. Every compliance PASS/CAUTION summary: "10.00 V" → "10.0 V"; values that rounded up now floor (14.5171 → "14.5", was "14.52"); the detail's available line floors at 3 places (14.5171 → "14.517") | CHANGELOG (the C5.6 entry amended, unreleased) |
| C6.0b **[169]** | `viz.plots._clear_offset`: the operating-point label picks the first of four offsets clear of McCreery points and the caption corner; the not-applied note merged into the caption text | No number moves. Shannon panels whose up-right label would cover a data point or the caption move it (DBS: up-right → up-left) | CHANGELOG |
| C6.1 **[33, 37]** | `models.strength_duration.fit_weiss` raises on intercept ≤ 0; `StrengthDurationFit` gains `rheobase_se_uA`, `chronaxie_se_us`, `chronaxie_ci95_us` (OLS covariance + delta method for Weiss, `curve_fit` pcov for Lapicque, t(0.975, n−2)); `describe` prints them or "not estimable" | No fitted value moves. A negative-chronaxie fit raises instead of returning (e.g. −60 µs, τ nan). Every fit's `describe` gains the SE/CI lines (worked example §8 stdout) | CHANGELOG |
| C6.2 **[38]** | `fit_weiss` (and so `fit_lapicque`, which seeds from it) raises when fewer than 2 distinct pulse widths are given | No number moves. `fit_weiss([100,100,100],[40,41,39])`: rheobase 20 / chronaxie 100 behind a RankWarning → ValueError | CHANGELOG |
| C6.3 **[32, 34], user decision (B), reverses S-23 (a)** | `models.thermal.source_radius_um(electrode, σ)` = 1e6/(4πσR_access); worked example §7 uses it; `data.elwassif2006`: `SOURCE_RADIUS_M` 1.3803e-3 → √(d·h/4) = 6.901086870921131e-4 m, `CONTACT_SEPARATION_M` 2.0 mm, `PEAK_ROW_SIGMA_S_PER_M`/`PEAK_ROW_KAPPA_W_PER_MK`, `two_sphere_resistance_ohm`, `implied_power_W(v_rms_V, σ, a, d)` (was `(rise_K, κ, a)`), `two_sphere_peak_rise_K`; README thermal bullet and example narration (part of C7.3) | **Movers:** worked-example DBS rise 3.4352605714504856 → 8.061230078973669 mK (the booking below); `implied_power_W()` 0.007495624457678245 → 0.0056390940444885585 W; implied bipolar impedance 324.7 → 431.5586831502678 Ω; `SOURCE_RADIUS_M` 1.3803 → 0.69010869 mm; the Elwassif pin 0.82005 K (round trip) → 0.8298148442791379 K (independent, 1.2 % from 0.8200); perfusion agreement 7.05/7.78/7.82 % → 2.71/5.34/7.74 %. No assessment verdict moves (no check uses the thermal model) | CHANGELOG (new section; the C4.9c S-23 bullet amended), README (the thermal bullet) |
| C6.4 **[35, 36, 42]** | `models.thermal.pennes_transient_sphere`: backward-Euler step `STEP_FRACTION·(t + t0)` (0.01, t0 = a²/(100α)) independent of the requested times; `ThermalResolutionWarning` when the grid clamps to `max_cells`; docstring on the saturation | **Movers:** transient samples at early times. 1 mW, 500 µm, brain: t = 1e-3 s inside logspace(-3, 3.5, 60) 0.004699857070741115 → 0.005196891577165586 K (= the value alone); the `thermal_profile` default grid's first point (0.1 s) 0.05567297170334727 → 0.06403976883993724 K (+15.0 %), later points converge. Steady-state values unchanged | CHANGELOG |
| C6.5 **[39, 40, 41]** | `models.vta.VTAResult.radius_range_um`/`volume_range_mm3` at the ends of `K_RANGE_BY_ELEMENT_uA_PER_MM2`, printed by `describe`; `fit_current_distance` raises on a negative fitted offset; `sensitivity` docstring narrowed with a "What is not varied here" section | No number moves. `evaluate(100).describe()` gains "radius 60.9-577.4 um, volume 0.000944-0.806 mm^3 (854x)"; a negative-intercept fit raises instead of returning offset 0.0 (worked example §9 stdout gains the range line) | CHANGELOG |
| C6.6 **[23, 26, 27, 31, 43, 44]** | `uncertainty`: `_outward` one-ulp pad on results floats rounded (checked with `Fraction`), `square()`/`__pow__`, `from_mean_sd` finite sd and k ≥ 0; `units`: finite checks in every converter, `charge_uC` pulse width ≥ 0 (a zero-width phase carries no charge), temperatures ≥ absolute zero; `field.distance_for_potential_um` σ > 0; `thermal.ohmic_power_W` R > 0 | No package number moves (the package constructs intervals directly; no arithmetic on them). User-facing: interval results that floats rounded are one ulp wider; the listed invalid inputs raise | CHANGELOG |
| C7.0a **[170]** | `StrengthDurationFit` and `fit_lapicque` docstrings scope the 94 % to Weiss and state Lapicque's under-coverage (0.82/0.85/0.90) and refusal rate; Lapicque `describe()` gains a caveat line; README model bullet | No number moves; text only. Every Lapicque `describe()` gains one line | CHANGELOG (the C6.1 entry amended), README |
| C7.0b **[171]** | `models.thermal.resolved_tau(cells_per_radius)` = max(0.01·(20/cpr)², 0.003); `pennes_transient_sphere` warns (`ThermalResolutionWarning`) for requested times below it; docstring | No number moves. Transient calls sampling τ < resolved_tau now warn (e.g. 1 ms at 500 µm in brain, τ ≈ 6e-4); the thermal figure's default grid does not | CHANGELOG (the C6.4 entry amended) |
| C7.0c **[172]** | `Interval.sqrt` and `Interval.from_mean_sd` round outward (exact `Fraction` bounds, new `_round_outward`); module docstring lists the covered operations | No package number moves (no in-package consumer). User-facing: those results are one ulp wider where floats rounded them | CHANGELOG (the C6.6 entry amended) |
| C7.2 **[47]** | `neurostim.__version__` = `importlib.metadata.version("neurostim-safety")` (`0+unknown` if not installed); test that it equals the metadata and is not a literal (pyproject and CITATION agreement pinned since C4b.1); stale untracked `neurostim_safety.egg-info` (0.13.0) removed from the working tree, editable install refreshed locally | No number moves. `__version__` still reads 0.16.0; an uninstalled checkout reads `0+unknown` | CHANGELOG |
| C7.3 **[46, 173]** | `CITATION.cff` abstract: "validated envelope" → "the envelope of its fitting data", "Pennes bioheat modelling validated against a published finite element model" → the 0.83 K vs 0.82 K reproduction; README thermal bullet and worked-example narration were corrected at C6.3 (d787c06); a test over all three documents | No number moves; text only | CHANGELOG (the C6.3 entry amended) |
| C7.4 **[74, 76, 78/S-24]** | README: PEDOT row 2.3–3.6 (Cui & Zhou 2007); the NOT PEER REVIEWED bullet replaced; the PROVISIONAL sentence restated; "four of the five" → all five; checks table sources (charge-injection primaries; water window Cogan 2008 and Riedy & Walter, no Merrill); primary-source list → `bibliography()`; 0.35 S/m default named; VTA k factor of ninety; the quick-start transcript was already generated and byte-checked (C0.4) | No number moves; README text only | CHANGELOG |
| C7.6a **[68/T22]** | DOIs added from verified Crossref records: elwassif2006 10.1109/IEMBS.2006.259425 (pp. 3580-3583; the PDF prints none), wang_weiland2012 10.1109/EMBC.2012.6347150, mccreery2008 10.1016/j.heares.2007.11.014; `provenance_audit.KNOWN_GAPS` (TIROF pw, SS316LVM pw, Ta2O5 water window) and `--strict` fails on a new gap or a closed gap still listed; CI runs `--strict` | No number moves. References with a DOI 37 → 40; gaps printed 6 → 3; `--strict` exit 1 → 0 | CHANGELOG, README |
| C7.6b **[68/D2]** | `verify_transcriptions.py --require-papers`: an absent paper, directory or `pdftotext` fails; the release gate is `--strict --require-papers` locally; CI step stays informational and says so | No number moves. Local library: 86/86 found, exit 0; empty library: `--strict` 0 (unchanged), `--require-papers` 1 | CHANGELOG, script docstring, CI comment |
| C7.6c **[68/T21, 68/T25]** | test job installs poppler (apt `poppler-utils`, macOS `brew install poppler`); dev extra pins pytest 9.1.1, pytest-cov 7.1.0, coverage 7.16.1, ruff 0.16.1, mypy 2.3.0; coverage job drops its separate `coverage` install; branch-point floor 48.0 → 71.0 | Coverage floor 48.0 → 71.0 % (measured 71.49 %, 474/663; a floor of 71.5 exits 1). G3 (80 % / 60 % per module) not met: 10 modules of ≥ 4 points below 60 % | CHANGELOG, CI comments |
| C7.6d **[68/T26]** | CI `mypy neurostim tests`; 188 test type errors fixed across 10 test files and 2 oracles, plus 2 that 500a2fb added to test_build_gates (Optional narrowed by assert, `**kwargs` dicts annotated, 11 unused ignores removed, `inspect.signature(cls)` in the fail_ceiling oracle, same 14 parameters); `explicit_package_bases = true`; duplicate `_ci_job` from 500a2fb removed | No number moves; no assertion loosened. mypy over tests 188 errors → 0; a seeded unnarrowed Optional exits 1 | CHANGELOG, README, CI comment |
| C7.6e **[68/G2, 174]** | `scripts/mutation.py` (26 named anchored mutants + 160 generated, seed 20260927, workspace copy with isolation check), `.github/workflows/mutation.yml` (dispatch + weekly), results `docs/audit/mutation_results.json`; tests killing A3, A4, M1 and 35 generated survivors (`test_boundaries.py`, TestTheCautionGatesHaveTwoSides, TestTheCurrentDensityIsTheCurrentOverTheShell, TestFieldAndFitBoundaries); G2 restated to 26 | No package number moves. Named 23/26 → 26/26; generated 115/160 (71.9 %) → 150/160 (93.75 %); 10 survivors annotated; ledger 174 opened | CHANGELOG, CONTRIBUTING (next commit), §10 G2 |
| C7.5a **[packaging]** | CONTRIBUTING.md: setup (pinned dev extra), the six gates as CI runs them, test-first and non-vacuity rules, constant/DOI provenance rules, the ledger and its merge policy (no squash-merge, no rebase onto the default branch, no force-push), the mutation gate, and the release checklist (`--strict --require-papers`, mutation run, version bump); README pointer; test. paper.md, paper.bib, LICENSE and CODE_OF_CONDUCT held for the user's details | No number moves | README |
| C7.6f **[68/G3]** | `tests/test_model_contracts.py` (43 tests, closed forms / published values / guard contracts) for the ten modules below 60 %; CI floor `--min 84.0 --module-min 60 --module-min-points 4` | No package number moves. Branch points 489/663 = 73.76 % → 562/663 = 84.77 %; all ten modules 100 %; lowest module of ≥ 4 points now 60 % (planar, sensitivity). Seeded: `--min 85` and `--module-min 61` each exit 1 | CHANGELOG, CI comment, §10 G3 |
| C7b.1 **[175]** | coverage job installs poppler-utils and the test job's Qt libraries; `importorskip("PyQt6.QtWidgets", exc_type=ImportError)` in test_gui and at the four in-test GUI imports (test_verdict_core ×2, test_provenance ×2, test_data_model ×1 — five sites); tests (stub PyQt6 raising libEGL ImportError; package lists equal) | No package number moves. Reproduced before: clean checkout without pdftotext, 1532 passed/56 skipped, references.py 16.67 %, floor exit 1; stub Qt: collection error. After: with poppler 84.77 % exit 0; stub Qt: 1510 passed, 7 skipped, 0 errors (test_gui skips at module level) | CHANGELOG |
| C7b.2 **[176]** | TestALapicqueFitCanNeedMoreThanTwentyEvaluations (a 6-width noisy design curve_fit cannot fit in 20 evaluations, checked against an independent `least_squares`); the maxfev `* -> /` entry removed from JUDGED_EQUIVALENT; CHANGELOG withdraws the argument | No package number moves. The mutant now dies in 2 s (the default fit raises RuntimeError). Generated score re-measured at C7b.6 | CHANGELOG |
| C7b.3 **[177]** | recall notice gains the non-conservative classes: monophasic (1.529e+04 uA printed; now no amplitude safe, drift FAIL 0.256 s), asymmetric return (15285.51 → 9565.66 µA; 0.52 → 1.65 V), unbalanced/continuous (0 uA → refusal; under-recovery CAUTION 2.4 s → FAIL 0.42 s, 1472.62 → 988.34 µA), band/microwire ×2/π (519.57 → 330.77 Ω) and flat tip ×π/2 (18189 → 28571 Ω; 84.84 → 72.13 µA), planar field ×2.00, small-electrode Butterwick (822.38 → 117.48 µA), over-recovery drift (×0.5–×2; 34 CAUTION → FAIL), early transient (+15 %), status vocabulary; §6 cross-checked (C1.5, C2.2[106], C2.3a, C2.4, C2.9, C3.1, C3.5, C3.6, C3.8, C3.12, C3.18, C4.7d, C6.4, C1.1); HEAD values re-executed for 9565.66, 1.6473 V, 0.2558 s, 330.77 Ω, 28571.43 Ω, 988.34 µA, ×2.00, 117.48 µA | No number moves; text only | CHANGELOG |
| C7b.4 **[178]** | `fit_lapicque`: `_unidentifiable_note` (relative-sensitivity Jacobian, singular-value ratio < √ε = `IDENTIFIABILITY_RCOND`) → SE and CI None, `StrengthDurationFit.uncertainty_note`, printed by `describe()`; README bullet | **Movers:** Lapicque SE/CI on designs with every width ≫ chronaxie: 0.0 / zero-width → None. Constant 20 µA at 0.1–0.3 s: SE 0.0, CI (7.0e-11, 7.0e-11) → None, None. Widths 2–8 ms, 5 % noise, 300 seeded replicates: 153 accepted, CI reported 153 → 82, zero-SE 71 → 0, conditional coverage 0.46 → 0.87. Fitted values unchanged; informative designs identical: 200/200 seeded 50–800 µs replicates at 5 % give the same SE, CI and chronaxie as the previous code | CHANGELOG (C6.1 entry amended), README |
| C7b.5 **[179]** | `vta.fit_current_distance`: an intercept in [−√ε·max(I), 0) is set to 0.0 (`OFFSET_RESOLUTION`); below that it is still refused | **Movers:** exact I = k r² designs that raised now fit with offset 0.0: 72 of 200 seeded (the review measured 64 of its 200). A −1 µA offset on thresholds up to 207 µA (0.5 %) still raises. Fits with a non-negative intercept are unchanged | CHANGELOG (the C6.5 entry amended) |
| C7b.7 **[review p7 (7), user request]** | `scripts/build_api_docs.py` (pdoc 16.0.0, numpy docformat, every module covered once, warnings as errors), `docs/api/` gitignored, CI job `api-docs` (Qt libs, temp dir), dev extra pins pdoc, README and CONTRIBUTING | No number moves. 53 pages for 52 modules, 12 s; a module that warns on import fails the build (seeded) | README, CONTRIBUTING, CHANGELOG |
| C7b.6 **[181]** | harness records the tree at run start (4cacbf2); pass 1 at clean 4cacbf2: 26/26, 135/160 (84.4 %); 14 real survivors killed (TestSecondGeneratedPass) and 11 annotated at 1a47bd4; final run at clean 1a47bd4 (`measured`: "commit 1a47bd4 exactly", no uncommitted paths) copied to docs/audit/mutation_results.json | No package number moves. Generated score of record 150/160 (e31dd81 + uncommitted) → 149/160 = 93.13 % at 1a47bd4 (new sample, 845 sites) | CHANGELOG |
| C7b.6b **[181]** | fresh-seed pass: seed 20260928 pre-registered in 90c5cf1, run once at clean 90c5cf1, JSON committed as docs/audit/mutation_results_seed20260928.json; CHANGELOG and §10 G2 quote it as the headline | No package number moves. Generated score of record 93.1 % (tuned seed) → 80.6 % (fresh seed); 31 survivors | CHANGELOG, §10 |
| C7b.6c **[181, 182]** | official seed 20260929 (pre-registered in 02bfdc7) run once at clean 02bfdc7; its JSON is docs/audit/mutation_results.json (results of record); the 20260927 run renamed mutation_results_seed20260927_tuned.json; `SEED` = 20260929, `GENERATED_FLOOR` 0.90 → 0.86 (measured floor, rise only); ledger 182 logs the gap | No package number moves. Generated score of record 93.1 % (tuned) → 86.9 % (official); CI mutation floor 90 % → 86 % | CHANGELOG, CONTRIBUTING, §10 G2, mutation.yml comment |
| C7.1 **[packaging]** | `LICENSE`: SPDX MIT text verbatim, `Copyright (c) 2026 Kshitij Kumar` (user's details); pyproject `authors`; README Licence line; test | No number moves | README, CHANGELOG |
| C7b.8 **[180]** | CITATION.cff: author Kshitij Kumar (given/family names), affiliation IIT Kanpur, India; repository-code removed; ORCID/DOI/date-released intentionally absent, stated in a comment; validated against the CFF 1.2.0 JSON schema (jsonschema, local); test | No number moves | CHANGELOG |
| C7.5b **[packaging]** | CODE_OF_CONDUCT.md: Contributor Covenant 2.1 (contributor-covenant.org markdown, sha256 977d7813…) verbatim, `[INSERT CONTACT METHOD]` → "the project maintainer, Kshitij Kumar" (user's choice; no address yet); CONTRIBUTING Conduct section; test | No number moves | CHANGELOG, CONTRIBUTING |
| C7.5c **[packaging, 184]** | paper.md (JOSS: Summary, Statement of need, Verification, Limitations; 755 words; author Kshitij Kumar, IIT Kanpur; no ORCID/repository/DOI) and paper.bib (14 entries, exactly the cited set, each DOI resolved and checked against Crossref/DataCite); ledger 184 opened; test | No number moves. Not built with the JOSS toolchain (no Docker/pandoc here) | CHANGELOG |
| C7.5d **[184]** | user decision: keep Hasgall et al. 2025, V4.2; `references.itis2025` note and the paper.bib `itis_v42` entry state that the DOI's DataCite record lists IT'IS Foundation, 2024; paper.bib now cites the package's attribution; paper Limitations line and CHANGELOG updated | No number moves; text only | CHANGELOG, paper |
| C8.1a **[185]** | `ComplianceResult.verdict` (FAIL / CAUTION above `CAUTION_UTILISATION` 0.8 or monopolar / PASS / NOT EVALUATED); `describe()` prints it; 'INSUFFICIENT' → 'FAIL' | No number moves. Compliance detail's verdict word on every monopolar PASS-range protocol: '-> PASS' → '-> CAUTION'; FAIL details '-> INSUFFICIENT' → '-> FAIL' | CHANGELOG |
| C8.1c **[187]** | 'per phase' on StimProtocol docstring (first line + parameter), `describe()` protocol line, PDF row label, GUI label + tooltip, `assess_batch` docstring, README quick start comment + sentence; test | No number moves. Text: every `StimProtocol.describe()` first line gains 'per phase'; PDF row 'Pulse width' → 'Pulse width per phase'; GUI label | CHANGELOG, README |
| C8.2 **[174]** | `envelope.AREA_RANGE_REFERENCE` = mccreery1990, `AREA_RANGE_QUOTE` (p. 997, the four surface-disc areas), the area warning cites it; two transcription claims; test against the PDF page | No number moves. The envelope area warning gains '(McCreery et al. 1990, p. 997)'; transcription claims 86 → 88, all found | CHANGELOG |
| C8.1b **[186], user decision (C)** | `Electrode.largest_dimension_um` (enclosing-sphere diameter: disc/sphere/hemisphere d, ring outer d, rectangle diagonal, band hypot(d,h), microwire hypot(d, L+cap)) + `largest_dimension_kind`; `current_density.butterwick_size_um` = the larger of it and the equal-area diameter; `ThresholdComparison.diameter_kind`, `large_electrode_A_per_cm2`, `size_line()` in the detail; `compliance._enclosing_radius_um` now reads the same property (identical values, verified on all presets and 9 shapes) | **Movers** at 10 µA/200 µs/130 Hz/1 s/10 V: ring 330/270 threshold 0.3056 → 0.2751 A/cm² (ceiling 86.4279 → 77.7851 µA); rect 30×40 µm 7.202 → 4.401 (86.4279 → 52.8209 µA); rect 100×300 µm 0.2880 → 0.2751 (86.4279 → 82.5326 µA); README worked example Current density CAUTION → FAIL (0.2829 vs 0.2751). No preset, no limiting current in the sweep moves; rings 314/216 and 330/215, microwire 50/120 flat, sphere, hemisphere, disc 150, band unchanged | CHANGELOG, README transcript |
| C8.3 **[183], user decision (A)** | `fit_lapicque` withholds the CI (and the SEs) when `w_min > CI upper`, with an `uncertainty_note`; coverage table in the `StrengthDurationFit` docstring; the se/c > 0.3 caveat (C) held pending the lead (the measured under-coverage is in small-SE fits) | **Movers:** Lapicque CIs/SEs → None on designs whose interval lies below every width: seeded 600/cell, long 2–8 ms withheld 99/95/80/51 % at 2/5/10/20 % noise (reported coverage 0.79–0.84 → 0.986–1.000), 400–3200 µs 100/97/60/27 %, 50–800/20–3200 0 %, 50–200 ≤ 0.4 %. The seeded 5 %-noise long-design test: 82 → 7 intervals reported, coverage 0.866 → 1.0. Fitted values unchanged | CHANGELOG, README, docstring |
| C8.3b **[183], user decision (L)** | Lapicque CI → log-scale Wald `c·exp(±t·se/c)` (`_log_interval`; unbounded upper → inf); rule A on the linear interval; `coverage_caveat` + `NARROW_SPAN` 8; `scripts/lapicque_coverage.py` + committed `docs/audit/lapicque_coverage.txt`; docstring table | **Movers:** every reported Lapicque CI changes (asymmetric, positive; e.g. 50–800 noisy design SE 7.23 µs unchanged, bounds now c·e^{±t·se/c}); fits on span < 8× gain a caveat line in `describe()`; unflagged coverage ≥ 0.935 (was 0.890 at 50–800/20 %) [at c = 200 µs only; corrected C8b.3: 0.69–1.00 over chronaxies 50–500 µs, seed 191]; Weiss intervals byte-identical (test) | CHANGELOG, README, docstrings |
| C8.4 **[182, 188]** | seed 20260930 (pre-registered 31a8db4) run once at clean 31a8db4 → docs/audit/mutation_results.json; the 20260929 record renamed mutation_results_seed20260929.json; `SEED` 20260930, `GENERATED_FLOOR` 0.86 → 0.89; 17 survivors judged in JUDGEMENTS (4 equivalent, 3 NOT proven, 10 real → ledger 188) | No package number moves. Generated score of record 86.9 % → 89.4 %; CI mutation floor 86 % → 89 % | CHANGELOG, CONTRIBUTING, §10 G2, mutation.yml |
| C8b.1 **[189]** | `current_density.butterwick_size_candidates` (equal-area diameter and largest dimension) and `_lowest_comparison`: each threshold computed in full (relief gate included), the lower taken, for both phases; `butterwick_size_um` removed | **Movers vs cda2133** (the release before 186), 1296 cases (ring/rect outer 150–500 µm × 9 materials × 10/100/1000 µs × 1/5/20/130 pulses, 50 Hz): limiting current raised **0** (was 163/1728 in the review's grid at 3c32ea6), lowered 199; CD ceiling raised **0**, lowered 513; largest: Pt ring 210/189 µm, 10 µs, 130 pulses 325.719 → 68.2299 µA. Versus 3c32ea6: the review's ring 330/270, 80 µA, 100 µs, 1 pulse, CD ceiling 740.14 → 117.48 µA (the pre-186 value). The C8.1b saturated digits are unchanged | CHANGELOG (the 186 entry corrected) |
| C8b.2 **[190, 194]** | `scripts/mutation.py` deselects `HARNESS_TESTS` (its own test class) in every workspace run; the 4 mutants killed only by `test_every_judgement_still_names_a_site` re-run at 31a8db4 with it deselected (1677 passed each) and re-classified survived; `mutation_results.json` keeps the run, adds `corrections`, and its `judged` fields are regenerated from `JUDGEMENTS` at the 31a8db4 sources | **Movers:** seed 20260930 generated score 143/160 = 89.4 % → **139/160 = 86.9 %**; survivors 17 → 21 (assessment:1134, assessment:1262, compliance:502, current_density:347); `GENERATED_FLOOR` 0.89 → **0.86** (the measured value, not a lowering of one); judged survivors 0/17 → 21/21 (6 equivalent, 5 not proven, 10 real). Seed 20260930 now used; the next measurement needs a new pre-registered seed. No package number moves | CHANGELOG, CONTRIBUTING, paper.md, mutation.yml, harness docstring, §10 G2 |
| C8b.4 **[195]** | `audit.PAYLOAD_VERSION` 4 → 5: `compute_digest` hashes the payload with every int (not bool) made a float (`_numbers_as_floats`) from version 5; versions 1–4 unchanged | **Movers:** every new record is version 5, so its digest differs from the version 4 digest of the same calculation (stored records unaffected: the c89fdf4 fixture still verifies). Ring 330/215 SS316LVM, 40 µA, 100 µs, 130 Hz, 2 s, 7 V: int and float inputs 2 digests → 1. No package number moves | CHANGELOG |
| C8b.4 **[196]** | `report._kv_table(mono=)`: the Digest value set in the Courier 7.4 pt `mono` style | **Movers:** PDF Digest row font Helvetica 8.5 → Courier 7.4 pt; a digest of 64 zeros printed 62 + 2 wrapped, now 64 on one line. No number moves | CHANGELOG (B1 entry heading corrected) |
| C8b.3 **[191, 192, 193]** | `fit_lapicque` weighted by threshold (`sigma=i`); `VACUOUS_RATIO` 1000: an interval wider than it, or unbounded, is withheld with an `uncertainty_note` (user decision a; SEs withheld too, as rule A); the narrow-design caveat quotes no floor; span rule kept (user decision b); `scripts/lapicque_coverage.py` over chronaxies 50/100/200/500 µs, vacuous intervals counted apart, seed 191 (committed) and 192 (`lapicque_coverage_seed192.txt`); docstring table, NARROW_SPAN docstring | **Movers:** every Lapicque fit: 50–800 µs / 5 % / c = 200 µs, 600 seeded replicates, chronaxie median 6.1 % (max 27.9 %), rheobase median 4.1 % (max 22.8 %); test data 50–800 µs (82.5/49.0/34.6/25.7/22.3 µA) chronaxie 102.46 → 109.86 µs, rheobase 23.88 → 23.09 µA, CI 81.8–128.3 → 86.4–139.8 µs. Coverage 20–3200 µs / c = 50 / 20 % 0.832 → 0.928. Caveat text '0.79-1.00' → 'can be far below nominal'; vacuous intervals (up to 64 % of accepted fits in a 50–200 µs cell, 15 % on 50–800 µs) → withheld, SEs None. Span rule kept (user decision b): unflagged designs cover 0.69–1.00 (lowest 400–3200 µs at c = 50 µs / 20 %), quoted in place of ≥ 0.935. Weiss unchanged | CHANGELOG (183 entry annotated), paper.md, docstrings |
| C8b.2b **[190, 194]** | `docs/audit/mutation_results.json` replaced by the full re-run of seed 20260930: 31a8db4's package and tests, de4052e's harness (HARNESS_TESTS deselected), the same 160 mutants, in a local clone; `corrections` field; judgements added for shannon.py:273 (2.0 → 4.0, not proven: the same plateau) and uncertainty.py:81 (- → +, equivalent: sd and k checked finite) | **Movers:** score of record 139/160 = 86.9 % (C8b.2's 4-mutant reconstruction) → **137/160 = 85.6 %**; survivors 21 → 23 (+ shannon.py:273, uncertainty.py:81, both harness-only kills in the first run); `GENERATED_FLOOR` 0.86 → **0.85** (measured); judged 23/23: 7 equivalent, 6 not proven, 10 real. No package number moves | CHANGELOG, CONTRIBUTING, paper.md, mutation.yml, harness docstring, §10 G2, ledgers 182/190 |
| C7.7 **[doc drift]** | CHANGELOG 0.16.0 opens with a recall notice: the three-of-nine-checks defect, 141.4 → 20.00 µA (7.07×) on the worked example, affected versions (confirmed at 0.15.0; every earlier release that printed a limiting current treated as affected, no history here), how to tell a 0.16.0 PDF (Reproducibility section), and the headline numbers that move (limiting current, Leung ÷14 → ÷9.11, on-time drift, compliance offset/return path/CAUTION, thermal 3.435 → 8.061 mK); test | No number moves; text only | CHANGELOG |
| C4b.3 **[158]** | `SafetyCalculator.report()` gains `limit_is_provisional` (None without a limit) and `limits_incomplete`; `tabular.NULLABLE_COLUMNS` gains `limit_is_provisional` | No number moves. Every `report()` dict, batch and sweep frame, CSV and JSON `results` gains the two keys. v3 audit records made before this commit compare only shared result keys, so they still reproduce | CHANGELOG, README (the frame paragraph) |
| C4b.4 **[159]** | `butterwick2007` module docstring and `SMALL_ELECTRODE_DURATION_EXPONENT_RETINA` docstring: the small pipette is 0.115 mm in the text and 0.12 mm in the Fig. 6 caption (p. 2264) | No number moves | CHANGELOG |
| C4.3 | water-window headroom under an unverified CIC | clean PASS → CAUTION/PROVISIONAL; `C_eff = 103 µF/cm²` gains its provenance | PDF provenance section, JSON, README `:15` and `:205-206` |
| C4.5 | Pt in-vivo derating range | 2–14× → 3.2–8.7× | `data/cogan2016.py` docstring, any derated limit |
| C6.3 **[!]** | worked-example thermal rise | **5.3961 → 8.0612 mK (×1.494)**, booked **once**, here, at the post-C3.1 access resistance. **Corrected at C3.1:** C3.1 moves it too (5.396 → 3.435 mK, row above), so the *before* at this commit is 3.435 mK. v1's 24.060 mK is the *unperfused* analytic value at the *old* 517.5 Ω and is wrong twice. Cross-check: the FD-true 335.1 Ω gives 8.3639 mK, 3.6 % away | `examples/worked_example.py` narration, `data/elwassif2006.py` (7.5 mW → 5.639 mW, 325 → 431.6 Ω in four docstrings — these are Elwassif's own quantities and are independent of C3.1), README thermal claim |
| C5.9 **[84]** | `example_output/figure_summary.tiff` | 47 001 446 bytes uncompressed → roughly a tenth, LZW, no alpha (ledger 87) | the TIFF left the repo at C0.4, so this changes only what `save_publication` writes for users |
| C4.9 | `separating_k_range()` | zero-width `[1.69897, 1.69897]` → a band that contains the k values the package uses | `shannon.py` docstring |

**Artifacts regenerated by C0.4's script, once per numeric commit:**
`example_output/assessment.json`, `current_sweep.csv`, `figure_summary.{svg,pdf}`,
`figure_strength_duration.{svg,pdf}`, `safety_report.pdf`, **and the README quick-start
block**. The 47 MB TIFF leaves the repo at C0.4. Numeric commits are C1.1, C1.3, C1.4,
C1.5, C1.6, C1.7, C1.8, C2.1, C2.2, C2.4, C2.5, C3.1, C3.5, C4.3, C4.5, C4.9, C5.1, C5.9,
C6.3.

**Loose exports outside the repo.** Five PDFs in `~/Downloads/` carry the pre-fix headline:
`neurostim_report_1.pdf`, `_2.pdf`, `_4.pdf`, `_A.pdf`, `_B.pdf`. They cannot be
repaired by a commit. Two actions: (a) C7.7's CHANGELOG carries an explicit recall notice
naming the defect, the 7.07× figure and the affected version range; (b) C4.4 stamps the
package version and the `audit.py` SHA-256 digest onto every future PDF, which is the
structural fix. The five existing files should be deleted or regenerated by the user; this
plan does not touch files outside the repo.

---

## 7. Risk register

**R1 — C1.3 + C1.6, the limit floor and the widened minimum. Highest risk.**
It changes the most prominent number in every output by 7.07×, and the floor operates at
the last ulp where an off-by-one reintroduces the exact defect being fixed, in the opposite
direction.
*Proof:* C0.6's independently written binary search — **not** `min(c.margin × I)`, which is
the implementation restated (execution M1). T2a over 9 × 3 × 2 with both boundary
directions; `floor_to_pass(v)` passes and `nextafter(v, +inf)` does not; a property test
over random `(area, pulse_width, k)`; and the cross-surface gate (§10 G9) so the figure,
the GUI, the CSV and the PDF cannot drift apart.

**R2 — C3.1, the half-space/full-space convention. Second highest.**
The same 2× appears in `_geometry_factor`, in `access_resistance_ohm`, and implicitly in the
thermal source term, and the legitimate disc-vs-sphere factor is π/2. The failure mode is
double-correcting.
*Proof:* Pin A (the exact disc oracle) verified to admit exactly one of four (factor × R)
combinations; Pin B (sphere and hemisphere surface identity at the physical radius) verified
to break in opposite directions under a uniform factor; Pin C (the FD band table). v1's
named second pin, `TestKuncelGrill2004`, is withdrawn — it never calls `potential_V` and
goes red under D4 either way.

**R3 — C2.1, the return-phase data model. Third highest.**
Widest blast radius of any single commit: `protocol.py`, `safety/current_density.py`,
`safety/compliance.py`, `safety/assessment.py`, `io/tabular.py`, `io/report.py`,
`gui/app.py` — **7 modules** and **79** `StimProtocol(` call sites in `tests/` (measured;
v1 said ~150). The failure mode is a silent default change.
*Proof:* a golden capture of `calc.report()` for a spread of existing protocols before the
commit, asserted byte-identical after; T12 and T13; `rms_current_uA` and
`average_current_uA` re-derived by hand for one asymmetric case.

**R4 — C2.4 interacting with C1.1 and D3.** v1's version of this was a live regression
(110 inversions). v2's is a monotonicity cap plus a drift model, so the failure mode is now
*under*-reach: a drift model that is wired into the report but not into the candidate set.
*Proof:* T4(a) asserts **strict** inequality on the 110 previously-inverting cases, which
the cap alone cannot satisfy.

**R5 — C4.3, provenance propagation.** Risk is under-reach: the flag must follow the derived
quantity through `effective_capacitance_uF_cm2` → `polarisation_V` → water window →
compliance → PDF → JSON, and stopping one hop short is precisely defect 60.
*Proof:* T7 asserted on *every* check, plus an assertion that the JSON and the PDF carry the
same provenance set.

**R6 — C6.3, the thermal radius.** Three candidate radii differ by 2× and π, and C3.1 moves
the access resistance underneath it.
*Proof:* the electro-thermal analogy makes the radius a derived quantity rather than a
choice (`a_eff = 1/(4πσR)`), the Elwassif 0.8200 K anchor is preserved by construction for a
sphere, and the FD cross-check agrees to 3.6 %.

**R7 — C0.4's byte-comparison regime, new in v2.** Every numeric commit must regenerate
eight artifacts plus the README block, and a missed regeneration reddens CI on an unrelated
commit. Mitigated by C0.3 landing determinism first (verified 5 of 8 artifacts are
non-deterministic today) and by the regeneration being one script invocation.

---

## 8. What not to fix — document as a limitation instead

All five of v1's refusals are retained; the physics review endorsed each and found nothing
in this section above MINOR. One is amended and one is added.

**Ledger 12 — Shannon on non-disc geometries. Do not add a perimeter correction.**
Shannon p.425 gives a mechanism ("the limit of safe stimulation is linearly related to
electrode **diameter**… probably due to the charge 'building up' at the edges"), not a
functional form, and this bibliography contains none for a ring, band, rectangle or
microwire. C3.6 attaches a geometry caveat and returns CAUTION. **v2 amendment (physics
m6):** it also sets `Check.provisional`, so a caveated Shannon limit is visible when it
binds the headline. The limit's value does not change.

**Ledger 16 — no closed form for a band on an insulating shaft. New in v2.** Against the
converged FV solve (C3.7, ledger 127) the equal-area sphere is high at every aspect: +0.3 to
+1.2 % from aspect 1 to 2 (clinical +0.6 %), +7 to +10 % at 0.39–0.5, and +17 to +23 % at
aspects 10 and 0.2. (It was written here as "within 2 % over 0.39–2.0" from an unconverged
table.) No compact exact solution exists. v1's `ln(2L/r)` form is rejected for its
negativity, non-monotonicity and anti-conservative error at 0.39, not for accuracy at every
aspect. Document the accuracy, keep the entry open.

**Ledger 22 — no array-level safety API. Do not build one.**
No source here quantifies current sharing between simultaneously-driven sites. Fix: state
the caution in `ArrayElectrode.describe()` and in the docstrings of `total_area_cm2` and
`mean_area_cm2` ("this is a geometric sum; dividing total charge by it is not a safety
calculation"), and correct the module docstring to say the caution is *stated*, not
*modelled*.

**Ledger 45 — Elwassif's own arithmetic is unreproducible.** Do not "correct" the source.
Record the discrepancy in `data/elwassif2006.py` (C4.8).

**Ledger 23 — the interval dependency problem.** Implement `square()`/`__pow__` correctly
and stop. General dependency tracking is an affine-arithmetic rewrite; the hazard is latent
(the Shannon `k = log10(Q²/A)` interval path cannot be run at all today). Document that
`x*x` is not `x.square()`.

**Ledger 36 — thermal domain truncation saturating at 0.075 %.** Do not raise `max_cells` by
default. Make it a parameter, warn loudly when it clamps, and replace the docstring's
"increase `domain_extent_factor` if you need better" — which is false — with the measured
saturation figures (400a 0.249 %, 1000a 0.101 %, 2000a 0.075 %, 5000a 0.075 %, 20000a
0.075 %, ideal 0.005 %).

**Not fixed and now explicitly declared: the chronic check binds acute protocols.**
The physics review is right that a platinum-dissolution threshold setting the binding
amplitude for a one-second train is odd. But no source here gives a train-duration cut-off,
so gating it would be an unsourced number. `Check.kind = "electrode-chronic"` plus
`limiting_current_by_kind` makes it visible instead; the user decides.

---

## 9. Ledger coverage — all 82 entries, sub-findings broken out

Reuses the execution review's appendix mapping, remapped to v2 commit ids. Verdict key:
**OK** = commit named and its test can fail before / pass after · **DOC** = deliberate
non-fix, disclosed in §8 · **N/A** = no action needed. Every v1 verdict of TEST-WEAK,
BLOCKED, PARTIAL or LISTED-ONLY has been repaired; the repair is named in the note.

| # | sev | v1 verdict | v2 commit(s) | note |
|---|---|---|---|---|
| 1 | CRIT | TEST-WEAK | C1.4, C1.5, C1.6, C1.7, C1.8 | tautology replaced by the C0.6 binary search; interval, `report()` floats and the figure now have commits |
| 2 | HIGH | BLOCKED | C2.3, C2.4 | T4 rewritten as four assertions; drift model supplies a *lower* limit |
| 3 | HIGH | OK | C2.1, C2.3 | field renamed; FAIL criterion sourced |
| 4 | HIGH | OK | C2.2 | §6 now books the limiting-current move |
| 5 | HIGH | OK | C3.5 | **FIXED** `978c1da`; default CAUTION; mutual term modelled |
| 6 | HIGH | TEST-WEAK | C2.5 | excursion deleted, so the percent/fraction trap is gone |
| 7 | MED | LISTED-ONLY | C4.2 | **FIXED** `76ffd06`; split out, with a polarity test. **Owns the counter-2× re-check (moved here from row 8 by ledger 134):** C3.5's counter uses the opposite boolean polarity's C_eff (Pt/PtIr 250 against 125 µF/cm², from CIC 150/100 × half-window 0.6/0.8 V). If C4.2 changes these branches, re-check D7's 2× for Pt/PtIr and update `TestTheCounterElectrodeEntersTheVoltageBudget` |
| 8 | MED | LISTED-ONLY | C4.2 | **FIXED** `76ffd06`; split out, with the half-window test; ledger row repaired at C0.5. C3.5's counter-electrode 2× relation for Pt/PtIr (pinned on TiN only) comes from the polarity-specific CIC (1.5×) *and* half-window (1.33×). Ledger 8's own fix, the `anodic_first=None` `min()` branch, does not reach the counter path. **Re-check it only if C4.2 also changes `effective_capacitance_uF_cm2`'s boolean branches (ledger 7)**, and update `TestTheCounterElectrodeEntersTheVoltageBudget` if so (corrected by ledger 134) |
| 9 | HIGH | OK | C1.3 | T2 split into T2a (here) and T2b (C1.6) |
| 10 | MED | OK | C3.3 | **FIXED** `c327cee`; elliptic-disc pin |
| 11 | MED | OK | C1.1 | T17 verified reachable |
| 12 | MED | DOC | C3.6 | **FIXED** `114604a`; value unchanged; `provisional` flag added |
| 13 | LOW | OK | C1.9 | |
| 14 | LOW | OK | C1.2, C1.9 | split: the window check lands at C1.2 (D2's monotonicity precondition), the non-finite class at C1.9 |
| 15 | LOW | OK | C2.1 | |
| 16 | LOW | BLOCKED | — (DOC, §8) | cylinder override rejected; documented limitation |
| 17 | HIGH | BLOCKED | C3.1 | **FIXED** `a010103`; Pin A + Pin B replace the false invariant |
| 18 | HIGH | OK | C3.2 | **FIXED** `0c3e79a`; signature change named |
| 19 | HIGH | OK | C4.3 | **FIXED** `8520d84` |
| 20 | MED | BLOCKED | C3.1 | **FIXED** `a010103`; equal-area sphere |
| 21 | MED | OK | C3.1 | **FIXED** `a010103` |
| 22 | MED | DOC | post-publication | **FIXED** `6fa6484`; §8 docstring overclaim removed and total_area_cm2 warning added |
| 23 | MED | DOC | C6.6 | **FIXED** `c2de844`; square and pow |
| 24 | MED | OK | C4.1 | **FIXED** `53a0713` |
| 25 | MED | OK | C4.1 (C4.1b) | **FIXED** `55afec4`; option (c), inherited constants labelled |
| 26 | LOW | OK | C6.6 | **FIXED** `c2de844`; outward rounding |
| 27 | LOW | OK | C6.6 | **FIXED** `c2de844`; converters guarded |
| 28 | LOW | LISTED-ONLY | C3.4 | **FIXED** `d5136df`; own commit |
| 29 | LOW | LISTED-ONLY | C3.4 | **FIXED** `d5136df`; own commit |
| 30 | LOW | LISTED-ONLY | C4.1 | **FIXED** `53a0713`; `verified` field + provenance rollup named |
| 31 | LOW | OK | C6.6 | **FIXED** `c2de844`; sd and k guarded |
| 32 | HIGH | TEST-WEAK | C6.3 | **FIXED** `d787c06`; electro-thermal radius; pinned to Elwassif, not itself |
| 33 | HIGH | OK | C6.1 | **FIXED** `7be04fb`; negative chronaxie refused |
| 34 | MED | OK | C6.3 | **FIXED** `d787c06`; two-sphere power and impedance; S-23 (a) reversed |
| 35 | MED | OK | C6.4 | **FIXED** `52c254f`; time grid set by the physics |
| 36 | MED | DOC | C6.4 | **FIXED** `52c254f`; clamp warns; saturation documented |
| 37 | MED | OK | C6.1 | **FIXED** `7be04fb`; SE and CI reach the caller |
| 38 | MED | LISTED-ONLY | C6.2 | **FIXED** `be646bc`; rank-deficient design refused |
| 39 | MED | OK | C6.5 | **FIXED** `2ccf0dd`; k spread reaches the result |
| 40 | MED | OK | C6.5 | **FIXED** `2ccf0dd`; claim narrowed |
| 41 | MED | LISTED-ONLY | C6.5 | **FIXED** `2ccf0dd`; negative offset refused |
| 42 | LOW | OK | C6.4 | **FIXED** `52c254f`; clamp is loud |
| 43 | LOW | OK | C6.6 | **FIXED** `c2de844`; sigma checked |
| 44 | LOW | OK | C6.6 | **FIXED** `c2de844`; R > 0 in both |
| 45 | LOW | DOC | C4.8 | **FIXED** `a91b5d8`; discrepancy recorded |
| 46 | HIGH | OK | C7.3 | **FIXED** `1619d5f`; reproduction, not validation; cause corrected |
| 47 | HIGH | OK | C7.2 | **FIXED** `6287453`; version single-sourced |
| 48 | CRIT | PARTIAL | C5.1 | **FIXED** `fa01e26` (C5.1 pulled forward into Phase 1; the refusal edge checked again at Phase 5, nothing remained); candidate set rebuilt from the assessment |
| 49 | CRIT | PARTIAL | C1.3 | GUI, figure and `Interval.describe` added to scope |
| 50 | HIGH | OK | C5.6 | **FIXED** `707f7c7`; applied reads above its bound |
| 51 | HIGH | OK | C5.5 | **FIXED** `0aedc2d`; header-only raises naming the file; empty keeps the schema |
| 52 | HIGH | OK | C1.9 | |
| 53 | HIGH | OK | C5.7 | **FIXED** `325cf20`; every surname in the body resolves |
| 54 | HIGH | OK | C4.4 | **FIXED** `889b525`; also carries `counter_electrode` |
| 55 | HIGH | OK | C5.2 | **FIXED** `6d5ce49`; the calculator's k drawn and named |
| 56 | HIGH | OK | C5.3 | **FIXED** `2fa4120`; shape and hatch carry pass/fail |
| 57 | HIGH | OK | C5.8 | **FIXED** `2450623`; no abort; atomic view; traceback in the pane |
| 58 | HIGH | OK | C5.4 | **FIXED** `820e21a`; only an image extension is replaced |
| 59 | HIGH | OK | C4.4 | **FIXED** `889b525` |
| 60 | HIGH | OK | C4.3 | **FIXED** `8520d84` |
| 61/M1 | MED | OK | C1.1 + C5.11 | **FIXED** `833aae4`; C5.11a |
| 61/M2 | MED | OK | C5.11 | **FIXED** `833aae4`; C5.11a |
| 61/M3 | MED | OK | C5.11 | **FIXED** `833aae4`; C5.11a |
| 61/M4 | MED | OK | C5.5 | **FIXED** `0aedc2d`; failed rows None, BatchRowsFailedWarning, attrs rows_failed |
| 61/M5 | MED | OK | C5.10 | **FIXED** `0822cbe`; C5.10 |
| 61/M6 | MED | OK | C5.10 | **FIXED** `0822cbe`; C5.10 |
| 61/M7 | MED | OK | C5.10 | **FIXED** `0822cbe`; C5.10 |
| 61/M8 | MED | OK | C5.10 | **FIXED** `0822cbe`; C5.10 |
| 61/M9 | MED | OK | C5.10 | **FIXED** `0822cbe`; C5.10 |
| 61/M10 | MED | OK | C5.11 | **FIXED** `c3bc434`; narration read off the assessments |
| 61/M11 | MED | OK | C5.11 | **FIXED** `88c523f`; no text below 5 pt; one typeface |
| 61/M12 | MED | OK | C0.4, C5.9 | **FIXED** `7f9798d`; LZW RGB TIFF, 0.93 MB |
| 61/M13 | MED | OK | C5.9 | **FIXED** `362752e`; strict JSON (allow_nan=False) landed with ledger 143; pinned by strict-parser and forced-NaN tests at 7f9798d |
| 61/M14 | MED | OK | C5.5 | **FIXED** `0aedc2d`; read errors name the file |
| 62/L1 | LOW | OK | C5.11 | **FIXED** `88c523f`; every requested k drawn |
| 62/L2 | LOW | OK | C5.11 | **FIXED** `88c523f`; style note, no change: decade tick labels pinned |
| 62/L3 | LOW | OK | C5.8 | **FIXED** `2450623`; k three decimals; pulse width to 0.001 us |
| 62/L4 | LOW | OK | C5.11 | **FIXED** `fa01e26`; fixed with ledger 48 (is not None); pinned at 88c523f |
| 62/L5 | LOW | OK | C5.11 | **FIXED** `c3bc434`; a different current is refused |
| 63 | HIGH | PARTIAL | C0.1, C0.2, C1.10 | coverage sub-claims reconciled in §3; mutation gate in §10 |
| 64 | HIGH | OK | C1.10 | |
| 65 | HIGH | OK | C0.2 | |
| 66 | HIGH | TEST-WEAK | C1.6 | binary-search oracle |
| 67(a) | HIGH | OK | C1.10, C2.5 | assigned once in §9, as in v1's §2 |
| 67(b) | HIGH | OK | C2.1 | **re-assigned from C1.10** (Phase 1 review F9). The unbalanced-biphasic Charge-balance FAIL branch cannot be reached until imbalance is expressible, which is C2.1; C1.10 could not close it and correctly did not. The row was unsatisfiable as written and must not be used as a Phase-2 exit criterion against C1.10 |
| 67(c) | HIGH | OK | C1.1 | |
| 68 | MED | PARTIAL | C0.1, C7.6 | **FIXED** `6c6cfd0`; all sub-items 68/T22, D2, T21, T25, T26, G2, G3 closed |
| 68/T22 | MED | PARTIAL | C7.6 | **FIXED** `6200de2`; strict against KNOWN_GAPS; 3 DOIs verified |
| 68/D2 | MED | PARTIAL | C7.6 | **FIXED** `e773024`; --require-papers; local release gate |
| 68/T21 | MED | PARTIAL | C7.6 | **FIXED** `500a2fb`; poppler in the test job |
| 68/T25 | MED | PARTIAL | C7.6 | **FIXED** `500a2fb`; tools pinned; floor 71.0 |
| 68/T26 | MED | PARTIAL | C7.6 | **FIXED** `506c589`; mypy neurostim tests; 188 fixed |
| 68/G2 | MED | PARTIAL | C7.6 | **FIXED** `6dbdd5d`; 26/26 named, 150/160 generated |
| 68/G3 | MED | PARTIAL | C7.6 | **FIXED** `6c6cfd0`; 84.77 %, every module >= 60 % |
| 69 | MED | PARTIAL | C0.2, C0.5, C1.11, C3.5 | **FIXED** `978c1da` (T18 landed at C3.5); ledger gate at C0.5 |
| 70 | — | N/A | — | vindication |
| 71 | HIGH | OK | C4.5 | **FIXED** `c375476` |
| 72 | HIGH | OK | C4.6 | **FIXED** `a879ef9`; |
| 73 | HIGH | OK | C4.6 | **FIXED** `a879ef9`; |
| 74 | HIGH | OK | C0.4, C7.4 | **FIXED** `86a79f9`; PEDOT row from the database |
| 75 | HIGH | OK | C4.8 | **FIXED** `a91b5d8`; |
| 76 | HIGH | OK | C7.4 | **FIXED** `86a79f9`; no flag claimed that does not fire |
| 77/S-6 | MED | OK | C4.7b | **FIXED** `7bf8cdf`; Butterwick exponent −0.48 vs the re-fit −0.4429 |
| 77/S-7 | MED | OK | C4.7a | **FIXED** `3a31f3a`; AIROF derating evidence string |
| 77/S-8 | MED | OK | C4.7b | **FIXED** `7bf8cdf`; SIROF 2–4 vs Kane's 2–3 |
| 77/S-10 | MED | OK | C4.7b | **FIXED** `7bf8cdf`; `audit.py` digest omits nine condition fields |
| 77/S-11 | MED | OK | C4.7a | **FIXED** `3a31f3a`; two Ta2O5 designs measured by different methods |
| 77/S-12 | MED | OK | C4.7a | **FIXED** `3a31f3a`; McCreery 2010's four defining conditions; damage radius |
| 77/S-13 | MED | OK | C4.7c | **FIXED** `ba711e5` (C4.7c, option (b′)): d⁻² kept, no number moves; measured 139/55 µA anchor and t^−0.29 recorded; model below every measured point checked (0.169 vs 0.44 A/cm² at 600 µs, 200 µm). The earlier "~1.55× anti-conservative" was wrong (slope-only comparison) |
| 78/S-14 | LOW | OK | C4.9 | **FIXED** `4bc5d24` (C4.9a); zero-width `separating_k_range()` — changes a computed value |
| 78/S-15 | LOW | OK | C4.9 | **FIXED** `4bc5d24` (C4.9a); |
| 78/S-16 | LOW | OK | C4.9 | **FIXED** `4bc5d24` (C4.9a); κ range excludes Elwassif's 0.45 |
| 78/S-17 | LOW | OK | C4.9 | **FIXED** `4bc5d24` (C4.9a); |
| 78/S-18 | LOW | OK | C4.9 | **FIXED** `4bc5d24` (C4.9a); |
| 78/S-19 | LOW | OK | C4.8 | **FIXED** `a91b5d8` (C4.8); leung2014 is 2015 |
| 78/S-20 | LOW | OK | C4.8 | **NOT DONE**: the IT'IS spreadsheet is not in the library, so the year cannot be checked against its source (reported at C4.8); itis2025 is v4.2, 2024 |
| 78/S-21 | LOW | OK | C4.9 | **FIXED** `889b525` (C4.4, found independently there); |
| 78/S-22 | LOW | OK | C4.9 | **FIXED** `702769a` (C4.9b); derived AIROF area and Schaldach figures named as derived |
| 78/S-23 | LOW | OK | C4.9 | **FIXED** `702769a` (C4.9b, contact diameter attributed to the manufacturer) and `17bd45f` (C4.9c, decision (a): 1.3803 mm kept as `SOURCE_RADIUS_M`, equal-area derivation documented, not stated in the paper); **decision (a) reversed** at `d787c06` (C6.3, user decision (B)): `SOURCE_RADIUS_M` is the equal-area sphere, 690.11 µm |
| 78/S-24 | LOW | OK | C7.4 | **FIXED** `86a79f9`; six stale README claims corrected; test |
| 78/S-25 | LOW | OK | C4.9 | **FIXED** `702769a` (C4.9b); four via-citation reference entries |
| 84 | HIGH | — (found in Phase 0) | C1.5 | **FIXED** `e704d8a` (row marked at Phase 5); D3(i) restated; `unsafe_at_any_amplitude` + the rendering contract. Interacts with C2.1, C2.3 and C5.1, each of which carries an assertion |
| 85 | MED | — (found in Phase 0) | C0.3 | **FIXED** — `datetime.now` removed from the PDF byline |
| 86 | HIGH | — (found in Phase 0) | C0.4 | **FIXED** — transcript generated between markers from one script, gated in CI |
| 87 | LOW | — (found in Phase 0) | C5.9 | **FIXED** `7f9798d`; LZW RGB TIFF |
| 88 | HIGH | — (found in the Phase 1 review) | C1.10 | **FIXED** — `_climb_to_boundary`'s relative bound is joined by a caller-declared absolute `plateau` (D2 point 3); `assess()` stopped raising on the 6.3 % of edge-clustered valid inputs that used to crash |
| 89 | CRIT | — (found in the Phase 1 review) | C1.3, C1.5 | **FIXED** — `sensitivity.py` and `examples/worked_example.py` were byte-untouched by Phase 1 and are render surfaces for both conventions; §6 had no row for either file |
| 90 | MED | — (found in the Phase 1 review) | C1.9 | **FIXED** — the `UNCONSTRUCTIBLE` guard was one-sided; a *lower* amplitude bound crashed the bisection where an upper bound was handled. No package number moves: the defect is in `tests/oracles/fail_ceiling.py` |
| 91 | HIGH | — (found in the Phase 1 review) | C2.3 | seed refactored into `_water_window_seed_uA` with the required drift term written out and a tripwire test in Phase 1b; **the term itself must land inside C2.3**, beside the clause it inverts |
| 92 | MAJOR | — (found in the Phase 1 review) | C1.5 | **FIXED** — the headline refuses in its own type; `limit_bearing_ceiling_uA` carries the raw quantity. Landed in Phase 1b, before C2.1 widens the disagreeing population |
| 93 | MED | — (found in the Phase 1 review) | C1.3, C1.10 | **FIXED** — `STEP_BUDGET` and `CLIMB_TOLERANCE` are straddled by behavioural pairs written as literals, so a test cannot move with the constant it pins |
| 94 | MED | — (found in the Phase 1 review) | C1.6, C1.8 | **FIXED** — the by-kind test asserts hand-written per-kind ceilings instead of rebuilding them from the ceilings under test; the interval-containment docstring states what a structural guarantee can and cannot catch |
| 95 | HIGH | — (found in the Phase 1 review) | C1.1, C1.4, C1.5, C1.6 | **FIXED (booking only)** — five movers added to §6; no code change, the moves already happened in Phase 1 |
| 96 | HIGH | — (found in Phase 1b) | C1.3 | **FIXED** — D2's floor is about maxima, not about microamps; seven sites routed through `format_limit` and the `:g` constants gated by a round-trip test |
| 97 | HIGH | — (found in Phase 1b review) | **C2.6** (`33d3f13`) | **FIXED** — `CEILING_INTERVALS` beside `CHECK_KINDS`, keys asserted equal to `LIMIT_BEARING`, lookup raises. `_ceiling_interval_uA` dispatches on check-name string literals and falls through to `Interval.exact`, silently narrowing a published band to a point (7.853–19.63 µA → 19.63 µA). Move the interval provider beside the kind in `CHECK_KINDS`, or onto `Check` where it is built, so a stale name raises the way `Check.kind` already does. Scheduled after Phase 2's data-model commits because it touches the same dispatch |
| 98 | HIGH | — (found in Phase 1b review) | **C2.7** | **FIXED** — option A, chosen by the user: the declared plateau bounds the walk down as well as the climb (D2 point 2 amended), and Shannon declares one at both call sites. The Phase 1b mechanism alone could not close it, because the raise is on the walk down, which the plateau did not reach. Originally: `shannon_k` is a sum of two logs, so its resolution is set by the larger addend; above 1e4 µC/cm² the seed overshoots `STEP_BUDGET` and `assess()` raises on accepted `k`. Declare Shannon's plateau with the Phase 1b mechanism. MUST land before Phase 2's exit gate — it is a crash on accepted input, orthogonal to Phase 2's files |
| 99 | HIGH | — (found in Phase 1b review) | **C2.3a** (`5276a40`) | `limiting_current_uA` returns 0.0 for a zero limit-bearing ceiling while documenting that it returns None whenever no amplitude is safe. Decided: None for a no-amplitude-is-safe FAIL **or** a ceiling ≤ 0.0, each with a reason naming the check. **Landed at C2.3a, not C2.1**: the row was written when C2.1 was the commit widening the refusal, and C2.3 has since opened a second door to the same defect — a continuous train with any unrecovered charge drives the drift ceiling to exactly 0.0 while Charge balance is only CAUTION, so `unsafe_at_any_amplitude` is empty and the surface printed `Limiting current: 0 uA (Water window)`. Carries the `NO_SAFE_AMPLITUDE` named set in the same commit, since both answer the question of what makes the headline refuse |
| 100 | MEDIUM | — (found in Phase 1b review) | **C2.7** | **FIXED** — the policy warning floors through `format_limit` and is walked for every material × policy × polarity × medium; the stored-constant gate walks the stored ends and polarity sub-ranges and reads `limit_K` from the thermal module. `nominal` is a midpoint rather than a stored constant and is gated at its one render site instead. The `:g` round-trip gate walks two of three `Policy` values and cannot reach a derated quotient, so ledger 96's "structurally safe" claim is untrue of `charge.py:257`. Extend the gate to every policy and polarity, cover derived values, and replace the tautological `renders_exactly(2.0)` literal. Lands with 98 before Phase 2's exit gate |
| 101 | MED | — (found executing C2.6) | **C2.6b** (`8f85f1e`) | **FIXED** — landed before 98 so every gate after it is plain `pytest -q`. Originally: CI's `pytest -q` fails 8 tests on `from tests import …` in `tests/test_data_model.py`; green only under `python -m pytest`. Must land before Phase 2's exit gate: the failing tests are the ones that close 2, 3 and 99 |
| 102 | LOW | — (found in Phase 1b review, recorded at C2.7) | **C5.11a** (absorbed at Phase 5 by the lead's instruction) | **FIXED** `833aae4`; in vivo the endorsed end is derated like the limit |
| 103 | CRIT | — (found in Phase 2 review, F1) | **C2.8** | **FIXED** `f4f08b8`; exact-linear unrecovered charge; drift gated on `is_charge_balanced`; the seed refuses a zero DC. MUST land before Phase 3 |
| 104 | CRIT | — (found in Phase 2 review, F2) | **C2.8** | **FIXED** `f4f08b8`; removed by the same exact-linear net, which makes the drift clause exactly monotone; sweep over r_a in {0.9,...,1-1e-6} |
| 105 | HIGH | — (found in Phase 2 review, F3) | **C2.9** | **FIXED** `1fc2cbc`; drift budget carries the excursion riding on the offset; the drift oracle is extended to partial recovery |
| 106 | HIGH | — (found in Phase 2 review, F4) | **C2.10** | **FIXED** `4dbca6e`; booking only: the missing section 6 rows, and the C2.4 row corrected |
| 107 | HIGH | — (found in Phase 2 review, F5) | **C2.11** | **FIXED** `3bd56f0`; README, CHANGELOG, module docstrings, GUI train_duty_cycle field, example_output regenerated |
| 108 | MED | — (found in Phase 2 review, F6) | **C3.0** (own commit immediately before C3.1; moved from C5.11 at ledger 123) | **FIXED** `5dc9eb1`; render text: describe() must print the combined peak-and-drift verdict |
| 109 | MED | — (found in Phase 2 review, F7) | **C4.2** (user decision after the Phase 3d review) | **FIXED** `2a6dadc` (C4.2b, on-time); the drift runs over the wall-clock train while n_pulses, the mean and RMS currents and, since C3.17, the compliance train offset scale with train_duty_cycle; conservative today. Settled at C4.2 |
| 110 | MED | — (found in Phase 2 review, F8) | C2.8, C2.9 | **FIXED** `1fc2cbc`; residual-net and partial-recovery populations at C2.8; partial-recovery oracle, `exits_during_train` boundary pair and over-recovery edge at C2.9 |
| 111 | LOW | — (found in Phase 2 review, F9) | **unscheduled** | test-only. Run the oracle over the whole sweep with the set written literally; first Phase 3 commit |
| 112 | LOW | — (found in Phase 2 review, F10) | C2.8 | **FIXED** `f4f08b8`; removed by the exact-linear net: the balance test becomes amplitude-independent |
| 113 | LOW | — (found in Phase 2 review, F11) | **P2b docs commit** (docstring narrowed; ledger 123) | **FIXED** `96ccae5`; documentation-only today (not rendered); fix with the next change to the interval, or narrow the docstring |
| 114 | LOW | — (found in Phase 2 review, F12) | C5.5 | **FIXED** `94e742e`; None when the check did not run; with 157 |
| 115 | LOW | — (found in Phase 2 review, F13) | C2.8 | **FIXED** `f4f08b8`; one sentence in D2 point 2 |
| 116 | LOW | — (found in Phase 2 review, F14) | C5.11 | **FIXED** `88c523f`; zero ceiling named, not drawn at y = 0 |
| 117 | LOW | — (found in Phase 2 review, F15; extended by Phase 2b review G1 = ledger 119) | C2.8, C4.2 | **FIXED** `76ffd06` (contract and charge interval; nan term earlier); the nan term closes at C2.8; water_window.evaluate's argument contract at C4.2, which already reworks its polarity arguments; the charge-interval fallback at C4.2 — nan term **FIXED** at `f4f08b8` |
| 118 | LOW | — (found in Phase 2 review, F16) | C4.3 | **FIXED** `8520d84`; provisional propagation: set provisional on Water window whenever drift binds, and say 'no-leak bound' |
| 119 | LOW | — (found in Phase 2b review, G1) | C4.2 (folded into 117) | **FIXED** `76ffd06`; the public `water_window.evaluate` keeps both old behaviours: no balance gate, and `recovered_charge_uC` defaults to 0.0. C4.2 makes the drift inputs one object, or makes the riding charge required with the DC, and applies the balance tolerance inside the function |
| 120 | LOW | — (found in Phase 2b review, G2) | C5.5 | **FIXED** `94e742e`; 0.0 for a balanced pulse |
| 121 | LOW | — (found in Phase 2b review, G3) | **P2b docs commit** | **FIXED** `96ccae5`; mislabelled fixture in the section 6 C2.2 [106] row; relabelled |
| 122 | LOW | — (found in Phase 2b review, G4) | **P2b docs commit** | **FIXED** `96ccae5`; the README water-window limitation described a pure double-layer capacitance; rewritten to the CIC-derived `C_eff` |
| 123 | LOW | — (found in Phase 2b review, G5) | **P2b docs commit** | **FIXED** `96ccae5`; scheduling: 108 moved to its own commit before C3.1; 113 closed by narrowing the docstring |
| 124 | LOW | — (found at C3.1) | C4.8 | **FIXED** `a91b5d8` (C4.8; McCreery 2010 is in the library, Weiland 2002 still absent); obtain Weiland 2002 and McCreery 2010 for papers_stim_calc_ref/ and verify the two presets' geometry and tags against them; C4.8 already verifies citations against the PDFs in the library |
| 125 | LOW | — (found at C3.2) | C5.11 | **FIXED** `833aae4`; uniform note on sphere and hemisphere |
| 126 | LOW | — (found at C3.5) | C4.4, C5.5, C5.8 | **JSON and audit FIXED** `889b525`; **CSV FIXED** `94e742e` (counter_ columns); **GUI FIXED** `2450623` (counter group); the JSON and audit settings record carry the counter at C4.4 (already in its scope); batch CSV columns at C5.5; a GUI input at C5.8 |
| 127 | HIGH | — (found in Phase 3 review, H1) | **C3.7** | **FIXED** `f2b6a0a`; regenerate the FD band table with radial resolution tied to band height, show convergence, cross-check against an independent solve, restate the sphere's accuracy everywhere. MUST land before Phase 4 closes (review condition) |
| 128 | HIGH | — (found in Phase 3 review, H2) | **C4.3** | **FIXED** `8520d84`; render a provisional marker beside the limiting current whenever the binding check (or the cap's binder) is provisional, on describe, PDF, GUI and figure. Written into C4.3's scope (section 5.4) |
| 129 | MED | — (found in Phase 3 review, H3) | **C3.8** | **FIXED** `f072907`; flat-tip microwire with no shaft: correct R, or refuse/flag (a modelling choice, proposed before implementing) |
| 130 | LOW | — (found in Phase 3 review, H4) | **C3.10** | **FIXED** `982b65b`; separation guard on the largest half-dimension for elongated geometries |
| 131 | MED | — (found in Phase 3 review, H5) | **C3.9** | **FIXED** `248a6f5`, then **RETRACTED by the reviewer (ledger 135)** and corrected at C3.12; each phase uses its own polarity's C_eff for the counter and for the active electrode's return-phase term |
| 132 | LOW | — (found in Phase 3 review, H6) | **C3.10** | **FIXED** `982b65b`; the drift-CAUTION water-window header reads '-> CAUTION (...)' |
| 133 | MED | — (found in Phase 3 review, H7) | **C3.11** | **FIXED** `b355890`; counter electrode not assessed: a design choice proposed to the user first; the out-of-scope statement lands in the README and compliance docstring regardless |
| 134 | LOW | — (found in Phase 3 review addendum, H8) | **P3b docs commit** | ledger 8's note reworded: the 2x comes from the polarity-specific CIC and half-window together, and the re-check moves to ledger 7's boolean branches |
| 135 | HIGH | — (found in Phase 3b review, J1) | **C3.12** | **FIXED** `6c5f34d`; the return phase polarises only by the overshoot beyond rest, (r_a - 1)*Q at the opposite polarity's C_eff; exactly I_ret*R otherwise; for the active electrode and the counter. Restores the symmetric-pulse numbers; pulse-by-pulse oracle. Review condition before release |
| 136 | LOW | — (found in Phase 3b review, J2) | **C3.15** | **FIXED** `ca356f8`; floor the interval ends through the same predicate as the point estimate; random-sweep containment test including counters |
| 137 | LOW | — (found in Phase 3b review, J3) | **C3.13** | **FIXED** `3595c05`; the caveats lookup raises on an unknown key, as CEILING_INTERVALS does |
| 138 | LOW | — (found in Phase 3b review, J4) | **C3.14** | **FIXED** `5372f77`; correct the 0.1755 citation to the reviewer's converged ~0.1731; state the generator's dependency on the band solver's node helper |
| 139 | LOW | — (found in Phase 3b review, J5) | **C3.16** | **FIXED** `bd8297b`; the separation guard uses a rectangle's half-diagonal; check other geometries for the same reach error |
| 140 | MED | — (found at C3.12) | **C3.17** | **FIXED** `b0ab74f`; the train's accumulated DC offset in the compliance budget, per the user's decisions: leading phase for under-recovery, return overshoot for over-recovery; active capped at the water-window headroom, counter and window-less materials uncapped; N = ceil(duty-scaled n_pulses) |
| 141 | MED | — (found at C3.17) | **C3.18** | **FIXED** `758ac66`; the drift clause budgets an over-recovery drift, which heads for the opposite edge, at the opposite polarity's C_eff instead of the leading one |
| 142 | HIGH | — (found in Phase 3c review, K1) | **C3.19** | **FIXED** `ebdf596`; include the distance the interface travels, \|edge − rest\|, in the max that sets the water-window plateau; far-side-rest sweep with zero raises and no previously returned float changed |
| 143 | HIGH | — (found in Phase 3c review, K2) | **C3.20** | **FIXED** `362752e`; render an infinite requirement as a refusal sentence naming why on every surface; report_to_json strictly valid (null plus a reason field), schema change documented |
| 144 | LOW | — (found in Phase 3c review, K3) | **C3.21** | **DOCUMENTED** `2d87352` (bound stated, not modelled); compute the over-recovery overshoot from the clamped state if cheap and model-sourced, otherwise document the exception and its bound |
| 145 | LOW | — (found in Phase 3c review, K4) | **C3.22** | **FIXED** `25cc8da`; correct the C3.12 row: numbers, statuses and limits identical; the detail's 'return phase' line moves, with before/after text |
| 146 | LOW | — (found in Phase 3d review, L1) | **C4.0a** (first Phase 4 commit) | **FIXED** `e255fc9`; protocol_from_dict and every JSON/CSV reader map a null train_duration_s back to math.inf; report_to_json → load → protocol round-trip test for continuous and finite trains |
| 147 | LOW | — (found in Phase 3d review, L2) | **C4.0a** | **FIXED** `e255fc9`; keep None for an unbounded row in the batch frame (object dtype), or document it; decided and justified in the commit |
| 148 | LOW | — (found in Phase 3d review, L3) | **C4.0b** | **FIXED** `72df609`; correct the documented maximum deficit to the verified figure, citing the configuration |
| 149 | LOW | — (found at C4.0a) | **C4.4** | **FIXED** `889b525`; the audit record's JSON strict, with the protocol's null duration explained as report_to_json does, and old records' digests still reproducible |
| 150 | HIGH | — (found at C4.1b) | **C4.1b** | **FIXED** `55afec4`; the water-window seed reads the result's own window, not the material looked up by key |
| 151 | LOW | — (found at C4.6) | **C4.6** | **FIXED** `a879ef9`; attribute the 316LVM 1.2 V reversible limit to Riedy & Walter's ref. [5], as their p. 662 does |
| 152 | LOW | — (found at the C4.6 follow-up) | **C4.6b** | name Riedy & Walter's refs [5] and [8] as via-citation attributions; primaries not in the library (gap stays open, like 124's Weiland 2002) |
| 153 | LOW | — (found at C4.7c) | **C4.7e** | **FIXED** `3f76340`; docstring and caveat comment corrected (PASS possible, always provisional); no verdict change, by decision |
| 154 | MED | — (found at C4.7c) | **C4.7d** | **FIXED** `1f542fd`; no single-pulse relief below 200 µm (anti-conservative for short trains on small electrodes) |
| 155 | HIGH | — (Phase 4 review M1) | **C4b.1** | **FIXED** `48dc70e`; payload v3 (answer + per-module model-constant hashes), results compared at every version, 0.16.0 |
| 156 | HIGH | — (Phase 4 review M2) | **C4b.2** | **FIXED** `ba1fd6f`; user decision (D): flat 35/3.84 = 9.11× at every width, provisional below 100 µs; per-width curve declined |
| 157 | HIGH | — (Phase 4 review M3) | C5.5 | **FIXED** `94e742e`; max_current_cic_uA honours medium |
| 158 | LOW | — (Phase 4 review M4) | **C4b.3** | **FIXED** `9df0401`; `report()`, CSV and JSON results carry `limit_is_provisional` and `limits_incomplete` |
| 159 | LOW | — (Phase 4 review M5) | **C4b.4** | **FIXED** `888305f`; both sizes named (text 0.115 mm, Fig. 6 caption 0.12 mm) |
| 160 | LOW | — (Phase 4b review N1) | **C5.0** | **FIXED** `c57b479`; payload v4 answer carries the interval and the per-kind limits |
| 161 | LOW | — (Phase 4b review N2) | **C5.0** | **FIXED** `c57b479`; `reproduces` docstring states the v1/v2 limit |
| 162 | LOW | — (found at C5.3) | **C5.11d** | **FIXED** `e2d0050`; label clears the legend |
| 163 | HIGH | — (Phase 5 review P1) | **C5b.1** | **FIXED** `fb1e5f3`; k as given; metric on the verdict's side |
| 164 | HIGH | — (Phase 5 review P2) | **C5b.2** | **FIXED** `68be5bd`; counter of the same geometry |
| 165 | LOW | — (Phase 5 review P3) | **C5b.3** | **FIXED** `9127df1`; distance band, not far half by count |
| 166 | LOW | — (Phase 5 review P4) | **C5b.4** | **FIXED** `8be8dfe`; text clear of lines, bars and labels |
| 167 | LOW | — (Phase 5 review P5) | **C5b.5** | **FIXED** `8d95ee1`; status/error persist; write_csv warns |
| 168 | LOW | — (Phase 5b review Q1) | **C6.0** | **FIXED** `5072c7a`; available voltage floors in every branch |
| 169 | LOW | — (Phase 5b review Q2) | **C6.0** | **FIXED** `76e1f7e`; label clear of data and caption |
| 170 | LOW | — (Phase 6 review R1) | **C7.0** | **FIXED** `a691d37`; Lapicque under-coverage documented |
| 171 | LOW | — (Phase 6 review R2) | **C7.0** | **FIXED** `447c20c`; warns below the resolved tau |
| 172 | LOW | — (Phase 6 review R3) | **C7.0** | **FIXED** `e33bbbc`; sqrt and from_mean_sd round outward |
| 173 | LOW | — (Phase 6 review R4) | C7.3 | **FIXED** `1619d5f`; CITATION wording corrected |
| 174 | LOW | — (C7.6 mutation survivor) | open | **FIXED** `f6434a4`; C8.2 |
| 175 | MED | — (Phase 7 review S1) | C7b.1 | **FIXED** `a389ad7`; C7b.1 |
| 176 | MED | — (Phase 7 review S2) | C7b.2 | **FIXED** `d6ac5d3`; C7b.2 |
| 177 | MED | — (Phase 7 review S3) | C7b.3 | **FIXED** `a88efd6`; C7b.3 |
| 178 | LOW | — (Phase 7 review S4) | C7b.4 | **FIXED** `415413c`; C7b.4 |
| 179 | LOW | — (Phase 7 review S5) | C7b.5 | **FIXED** `afe9ee3`; C7b.5 |
| 180 | LOW | — (Phase 7 review S6) | C7.1, C7.5 (author details) | **FIXED** `948ac44`; C7b.8 |
| 181 | LOW | — (Phase 7 review S7) | C7b.6 | **FIXED** `5b8885e`; C7b.6 |
| 182 | LOW | — (official-seed mutation gap) | open | generated 85.6 % vs 90 % target (seed 20260930, full re-run; was 86.9 % on seed 20260929); gate floor 0.85, rises only with a measured score; triage of 18 unjudged survivors deferred; re-review T2 (G2 unmet) and T3 (real gaps among them: uncertainty:81, charge:101, compliance:698, assessment:568) folded in; Phase 8: seed 20260930 pre-registered (see the commit adding this note), to be run once at that clean commit |
| 183 | LOW | — (Phase 7b re-review T1) | open (documented) | **FIXED** `0fbaa14`; C8.3 (3288d1a) + C8.3b |
| 184 | LOW | — (found at C7.5) | open (source choice) | **FIXED** `f810214`; decided by user |
| 185 | LOW | — (Phase 8, user run) | C8.1a | **FIXED** `5b8bfc0`; C8.1a |
| 186 | LOW | — (Phase 8, user run) | C8.1b (physics decision pending) | **FIXED** `3c32ea6`; C8.1b |
| 187 | LOW | — (Phase 8, user run) | C8.1c | **FIXED** `92197e5`; C8.1c |
| 188 | LOW | — (seed 20260930 survivors) | open | ten real test gaps among the official survivors; listed in the ledger and JUDGEMENTS |
| 189 | HIGH | — (Phase 8 review) | C8b.1 | **FIXED** `cd86395`; C8b.1 |
| 190 | HIGH | — (Phase 8 review) | C8b.2 | **FIXED** `de4052e`; C8b.2; full re-run of record `c71d4b8` (C8b.2b) |
| 191 | MED | — (Phase 8 review) | C8b.3 | **FIXED** `b77e594`; C8b.3; user decisions applied `9fbf8f2` |
| 192 | LOW | — (Phase 8 review) | C8b.3 | **FIXED** `b77e594`; C8b.3; user decisions applied `9fbf8f2` |
| 193 | LOW | — (Phase 8 review) | C8b.3 | **FIXED** `b77e594`; C8b.3; user decisions applied `9fbf8f2` |
| 194 | LOW | — (Phase 8 review) | C8b.2 | **FIXED** `de4052e`; C8b.2; full re-run of record `c71d4b8` (C8b.2b) |
| 195 | LOW | — (Phase 8 review) | C8b.4 | **FIXED** `2fb74b8`; C8b.4 |
| 196 | LOW | — (Phase 8 review) | C8b.4 | **FIXED** `bb1a114`; C8b.4 |
| 197 | LOW | — (Phase 8b review n1) | post-publication | **FIXED** `6fa6484`; stale unweighted 0.82/0.85/0.90 Lapicque prose replaced with reference to weighted log-interval validation table |
| 198 | LOW | — (Phase 8b review n2, pre-existing) | post-publication | **FIXED** `6fa6484`; NumPy scalar coercion to builtin float/bool at construction and in limit formatters/audit digests |
| 199 | LOW | — (Phase 8b review n3) | post-publication | **FIXED** `6fa6484`; both uncertainty.py:81 JUDGEMENTS strings updated to note k * sd float overflow |
| 200 | MEDIUM | — (first GitHub CI run) | post-publication | fit_weiss intercept refused within float resolution; fit_lapicque seeding kept for that case |
| 201 | LOW | — (first GitHub CI runs) | post-publication | CI environment: xvfb, numpy pin for mypy, rcParams cast, full-history checkout, Arial on Linux |
| 202 | LOW | — (SoftwareX preparation) | post-publication | Shannon detail verdict word matches the check status |
| 203 | LOW | — (SoftwareX preparation) | post-publication | a regime-alternative check skipped does not mark the limit incomplete |
| 204 | HIGH | — (0.16.1 release hardening) | post-publication | **FIXED** `7a11548`; headless Linux Arial/xvfb/offscreen setup added to weekly mutation workflow |
| 205 | HIGH | — (0.16.1 release hardening) | post-publication | **FIXED** `7a11548`; complete MANIFEST.in, PEP 639/561 metadata, pillow dependency, CI package job |
| 206 | LOW | — (0.16.1 release hardening) | post-publication | **FIXED** `19b70d2`; finalized paper.md AI statement, SECURITY.md, CODE_OF_CONDUCT contact, removed task.md |
| 207 | CRITICAL | — (0.16.1 pre-push audit D1) | post-publication | **FIXED** `c0236dd`; single-pulse over-recovery (`r_a > 1`) net return excursion in `water_window.evaluate` and `_water_window_ceiling_uA` |
| 208 | HIGH | — (0.16.1 pre-push audit D2, D3) | post-publication | **FIXED** `c0236dd`; compliance back-solver additive plateau and exact-cap handling near `offset_cap_V`; passing `available_V` formatting precision |
| 209 | CRITICAL | — (0.16.1 pre-push audit D4) | post-publication | **FIXED** `c0236dd`; two-phase polarity- and width-aware counter CIC evaluation at `r_a > 1` with scaled `counter_charge.max_current_uA` and detail |
| 210 | CRITICAL | — (0.16.1 pre-push audit D5) | post-publication | **FIXED** `c0236dd`; active-electrode phase-charge checks (`Charge injection limit`, `Shannon criterion`, `Chronic degradation`, `Microelectrode charge/phase`) scaled by `max(1, r_a)` with two-phase CIC |
| 211 | HIGH | — (0.16.1 pre-push audit D6) | post-publication | **FIXED** `c0236dd`; zero-recovery biphasic CIC `NOT_EVALUATED` and amplitude-independent `Charge balance` gated on `recovered_fraction == 0.0` |
| 212 | HIGH | — (0.16.1 pre-push audit D7) | post-publication | **FIXED** `c0236dd`; `_envelope_check` returns `CAUTION` when `not result.area_in_range`; README transcript regenerated |
| 213 | LOW | — (0.16.1 pre-push audit D8) | post-publication | **FIXED** `c0236dd`; conservative `<= 50 Hz` Shannon `PASS` consistency and `validate_k` `abs(k) <= 300` overflow guard |
| 214 | HIGH | — (0.16.1 pre-push audit D9) | post-publication | **FIXED** `c0236dd`; `math.ceil(n_pulses)` for Butterwick pulse count and input validation in `butterwick2007.py` |
| 215 | HIGH | — (0.16.1 pre-push audit D10) | post-publication | **FIXED** `c0236dd`; NumPy float coercion and bool rejection in material dataclasses; `Material`-typed `counter_electrode.material` support |
| 216 | LOW | — (0.16.1 pre-push audit D11) | post-publication | **FIXED** `c0236dd`; physical radius reach for `HemisphericalElectrode` in counter separation validation |
| 217 | HIGH | — (0.16.1 pre-push audit D12) | post-publication | **FIXED** `e7d38a0`; lazy `reportlab` imports inside `neurostim/io/report.py::_require_reportlab()` so tabular, FEM, and audit work without `[report]` |
| 218 | HIGH | — (0.16.1 pre-push audit D13) | post-publication | **FIXED** `e7d38a0`; strict boolean coercion, blank/NaN/string-number handling, and mixed-shape CSV support in `protocol.py` and `io/tabular.py` (ledger 52 preserved) |
| 219 | HIGH | — (0.16.1 pre-push audit D14) | post-publication | **FIXED** `e7d38a0`; XML-escaped dynamic text in ReportLab PDF paragraphs |
| 220 | HIGH | — (0.16.1 pre-push audit D15) | post-publication | **FIXED** `e7d38a0`; PDF `Charge recovery`, sub-tolerance `Net DC`, `(not applied)` CIC labels, and counter provenance in PDF and JSON |
| 221 | HIGH | — (0.16.1 pre-push audit D16-D19) | post-publication | **FIXED** `4d2a77b`; `material_comparison` & `safety_summary` Panel (c)/`suptitle`, `current_limit_sweep` shading/validation, large-electrode plots, GUI compliance spinbox minimum, and D19 style/caption/sweep/README polish |
| 222 | HIGH | — (0.16.1 pre-push audit D22) | post-publication | **FIXED** `e7d38a0`; COMSOL `%`-header CSV/TSV/whitespace `.txt` parsing, duplicate column rejection, numeric validation, and `QhullError -> ValueError` in `io/fem.py` |
| 223 | HIGH | — (0.16.1 pre-push audit D20, D21) | post-publication | **FIXED** `e7d38a0`; audit `PAYLOAD_VERSION = 6` (`constants_v6`), `reproduces` integrity & strict equality, `SOURCE_DATE_EPOCH`, `-0.0` normalization, `paper.md` 84.77 %, and `provenance_audit.py` checks |
| 224 | HIGH | — (0.16.1 pre-push audit D24, D26) | post-publication | **FIXED** `4d2a77b`; thermal validation and post-clamp `resolved_tau` warning; polarity-aware transient CIC limit, trace validation, and `t == pulse_start_us` onset exclusion |
| 225 | LOW | — (0.16.1 pre-push audit D23, D25, D27) | post-publication | **FIXED** `4d2a77b`; `Interval` underflow/NaN/bool guards, strength-duration `-expm1`/scaled covariance/seed clamps, and defensive overflow/bool/positive/uniqueness guards |
| 226 | HIGH | — (0.16.1 review hardening of D1-D27) | post-publication | **FIXED** `58f3431`; Sterbenz-exact compliance kink & near-kink plateau, `audit` list/tuple JSON equality & `load` type validation, `read_batch_csv` blank `compliance_V` (`keep_default_na=False`), FEM UTF-8 BOM/COMSOL unit headers/exact duplicates, double-breach water-window summary, asymmetric return width warning preservation, PDF active over-recovery provenance, Material key formatting, and thermal/strength-duration/shannon/Interval/TransientResult guards |
| 227 | CRIT | — (0.16.1 3-layer audit B1) | post-publication | **FIXED** `12c204a`; `transient.analyse` requires pre-pulse samples or explicit `resting_potential_V`, rejects opposite-sign onset vs peak excursions, and measures peak polarisation after the access window |
| 228 | CRIT | — (0.16.1 3-layer audit B2) | post-publication | **FIXED** `12c204a`; `MeasuredRange.cathodic_bias_V` (`0.6 V` on SIROF) subtracted in `effective_capacitance_uF_cm2` (`8333.3 -> 4166.7 uF/cm^2`) and recorded in `audit` `constants_v6` |
| 229 | CRIT | — (0.16.1 3-layer audit B3) | post-publication | **FIXED** `12c204a`; `medium='in_vivo'` propagated into `water_window` and `compliance` `effective_capacitance_uF_cm2` so in-vivo water-window ceilings and compliance polarisations derate consistently |
| 230 | MED | — (0.16.1 3-layer audit phys-M1..M5) | post-publication | **FIXED** `12c204a`; short- vs long-pulse `_unidentifiable_note`, positive log-scale `fit_weiss` CI, `SS316LVM` `relative_to_rest` water window, `with_measured_cic(medium=...)` no double-derating, and Cogan/Butterwick `200-300 um` disc-area alignment |
| 231 | HIGH | — (0.16.1 3-layer audit B4, edge-M1..M11) | post-publication | **FIXED** `463227c`; FEM `index_col=False` & >=4 finite rows, `Electrode.material` validation & `Material` JSON round-trip, PDF `format_setting`, `.npz`/caller `current_uA` guards, Pillow NumPy `dpi`, GUI figure-leak close, `Interval` overflow/midpoint/`0*inf`/negative guards, underscore/non-ASCII rejection, bool sweep guards, plot range guards, non-mapping `assess_batch` & `read_batch_csv` `index_col=False`, and `audit.load` `note`/`operator` checks |
| 232 | MED | — (0.16.1 3-layer audit verif-M1..M5, M7..M15) | post-publication | **FIXED** `b5ef9e1`; `verify_transcriptions` whitespace & digit boundaries, `ledger_check` multi-hash & `mypy scripts`, CI `ruff`/`mypy` on `scripts`, `branch_floor` empty-report exit 2, `paper.md`/`ci.yml` `85.65 %` (`85.0 %` floor), `mutation.yml` comments, tightened tests & `monkeypatch`, README `pillow`, `provenance_audit` non-strict warning, `mutation.py` exit-code discrimination & `HARNESS_TESTS` check, `drift.py` strict `>`, and standalone sdist wheel packaging gate |
| 233 | HIGH | — (0.16.1 3-layer audit review hardening) | post-publication | **FIXED** `1e62fc1`; cancellation-free `relative_to_rest` evaluation, bias-consistent SIROF anodic `C_eff` (`6250 -> 4166.7 uF/cm^2`), in-vivo `derating_provisional` on Water window & Compliance, noise-tolerant zero-`R_access` transient clamping & bool guard, partial-NaN `FEMField.interpolate_V` & extra non-empty CSV column rejection & `.npz` bool guard, hardened `is_in_vivo_measured` / `_regime_check` / `_material_from_dict` / `_unidentifiable_note` / `Interval.from_mean_sd(inf)` / `shannon_safe_operating_area` / `verify_transcriptions` / `ledger_check`, and `85.93 %` (`849/988`) coverage |
| 234 | LOW | — (0.16.1 Round-2 re-audit polish) | post-publication | **FIXED** `e2a2166, a359fc7`; 1-D `np.ndarray` `charge_range_uC` & real-dtype guards (`plots.py`, `fem.py`), zero figure leaks (`material_comparison`, `safety_summary`, `save_publication`, GUI `export_figure`), `formats`/`dpi >= 1` guards, regex-`sep` extra-column & unlimited `csv.field_size_limit` pre-checks + trailing-header-comma/blank-row CSV cleanup, strict bool/str/enum `Material` validation, cancellation-free `relative_to_rest` PDF signed excursion, and `86.18 %` (`898/1042`) coverage synced across `paper.md`, `ci.yml`, and tests |
| 235 | HIGH | — (0.16.1 Final 5-agent debate C1–C7) | post-publication | **FIXED** `202eec9`; rejected stripped-key duplicate columns & blank headers (`io/tabular.py`), summed return-binding PDF compliance breakdowns & qualified unbalanced `Charge density` phase (`io/report.py`), rendered zero-recovery `material_comparison` as `NOT_EVALUATED` grey/dotted & leading-phase effective CIC on `r_a > 1` (`viz/plots.py`), enforced FEM pre-cast real-dtype/scalar guards & finite-distance band (`io/fem.py`), fixed `no_safe_amplitude_note` (`worked_example.py`, `sensitivity.py`), propagated `< 100 us` return-phase `derating_provisional` across checks/`describe()`/PDF, and synced `86.55 %` (`927/1071`) coverage |

**Merge policy.** The Commit column of `CODE_MISTAKES_LOG.md` records each hash **as made**,
and the repository's policy — written into that file's header, and repeated in CONTRIBUTING
at C7.5 — is **no squash-merge and no rebase onto the default branch**. So no per-merge hash
rewriting is needed, and `scripts/ledger_check.py` can resolve every recorded id in `git log`
for the life of the project.

**Coverage:** 82 entries, 118 rows with 61 (14), 62 (5), 67 (3), 77 (7) and 78 (12) broken
out. Two entries take no code action: 22 (documented, §8) and 70 (vindication). Entry 16 is
a documented limitation with a stated accuracy, not an unfixed defect. Entries 85 and 86 are
already fixed (Phase 0); 84 and 87 are scheduled at C1.5 and C5.9.

---

## 10. Exit criteria

Twelve criteria. Each is individually achievable from the state this plan leaves, and each
names the artifact that proves it. v1's criteria 2, 3, 5 and 6 were unsatisfiable,
unimplementable, unachievable and fabrication-inviting respectively; all four are restated.

| # | criterion | why it is achievable | measured today |
|---|---|---|---|
| G1 | `pytest -q` green, and all 26 tests of `audit_tests.md` §10 present and passing — with T1, T2, T4, T5, T14, T16 and T19 in their **v2** forms, **T1 carrying its `not a.unsafe_at_any_amplitude` precondition explicitly** | v1's versions of T1, T2, T4, T5, T14, T16 and T19 were unsatisfiable or tautological; the v2 forms are specified in §5 with their oracles | 522 pass |
| G2 | **Mutation: all 26 recoverable named mutants killed (100 %), plus ≥ 90 % of a generated set of ≥ 150 mutants** (restated at C7.6 on the user's decision D3: the audit's 42 came from a scratch script that no longer exists, and its report names only 26 — the 13 survivors with their mutation and 13 kills by phrase; `scripts/mutation.py` anchors those 26 by code text, and samples 160 generated mutants with seed 20260927) over `neurostim/safety/`, `units.py`, `protocol.py`, `uncertainty.py`, `models/field.py`, `models/vta.py`, `models/strength_duration.py`. Script and results committed. | v1 asked for "≥ 95 % over safety + units" while 4 of its 13 named survivors live outside that scope, and measured "from 69 %" over a *different* 42-mutant population. A named set should be 100 % — "95 % of 42" leaves one survivor with no rule for which. The generated set is what a fixed list cannot give: it cannot be satisfied by writing one test per named mutant. 90 %, not 95 %, because equivalent mutants in a generated set should not block a release. | 42 mutants, 13 survivors, **69.0 %**. `units.py` contributes 1 mutant, already killed — which is why the scope is widened rather than narrowed — **at Phase 8 (2026-09-28), named 26/26 in every run. Generated: OFFICIAL, pre-registered seed 20260930 at clean 31a8db4: 137/160 = 85.6 %, below the 90 % target (ledgers 182, 188; gate floor 0.85). First reported as 143/160 = 89.4 % with the floor raised to 0.89; 6 of those kills were the harness's own tests (ledger 190). C8b.2 first re-ran only 4 of them (139/160 = 86.9 %, floor 0.86); the full re-run of the same sample and code with the harness tests deselected (C8b.2b) supersedes it. Seed 20260930 is now used (tests written against its survivors); a further measurement needs a new seed pre-registered in a commit message. Previously official: seed 20260929 at 02bfdc7, 139/160 = 86.9 % (since tuned against). Earlier, both since tuned against: seed 20260927 at 1a47bd4, 149/160 = 93.1 %; seed 20260928 at 90c5cf1, 129/160 = 80.6 %** |
| G3 | **Branch-POINT coverage ≥ 80 % overall, and ≥ 60 % for every module with ≥ 4 branch points**, measured by `scripts/branch_floor.py` from `coverage json`, ratcheted per phase in CI | §3. `--cov-fail-under` gates the blended line+branch total and cannot ratchet. An 80 % point floor implies ≥ 87 % arcs, so the execution review's 85 % arc floor is subsumed | **48.30 %** points (185/383); 71.54 % arcs (548/766) |
| G4 | `python scripts/provenance_audit.py --strict` exits 0 **in CI** | already written; only the `--strict` flag and the CI wiring are missing | never run with `--strict` |
| G5 | **Determinism: `regenerate_example_output.py` run twice is byte-identical, asserted before the committed-vs-regenerated comparison** | v1 asked only for the second comparison, which fails on unchanged code. C0.3 lands the four fixes (`SOURCE_DATE_EPOCH`, `savefig` metadata, `svg.hashsalt`, `rl_config.invariant`) first | 5 of 8 artifacts differ between two identical runs |
| G6 | **Every provenance flag the README describes is exercised by a test using `with_measured_cic`, the README says so explicitly, and a test asserts all nine shipped materials remain `verified=True`** | v1's "fires on at least one shipped material" is false by construction — all nine are verified, which *is* ledger 76 — and its only satisfaction is flipping a flag, i.e. fabricating provenance in a provenance package. The third clause makes that flip a test failure | all nine `verified=True`, `cic.verified=True` |
| G7 | `neurostim.__version__`, `pyproject.toml`, `CITATION.cff` and the installed distribution agree, asserted by a test | C7.2 single-sources it | 0.15.0 vs 0.13.0 |
| G8 | LICENSE present; `paper.md` builds; `CITATION.cff` free of placeholders | C7.1, C7.5 | LICENSE absent |
| G9 | **Cross-surface consistency**: the limiting current is identical in `describe()`, `report()`, `report_to_json`, the PDF text, the GUI headline and the figure annotation, for one microelectrode and one macroelectrode case — **and, for a third case with `unsafe_at_any_amplitude` non-empty, every one of those surfaces presents the same absence of a number and names the same check** (ledger 84) | adopted from the execution review. This is the single gate that makes B1/B3/M4/M5 unrepeatable | figure 141 µA vs a headline that becomes 20.00 |
| G10 | **Round-trip**: over the 9 × 3 × 2 grid **restricted to protocols with no amplitude-independent failure, with the restriction asserted rather than assumed**, `limiting_current_uA` equals C0.6's independent binary search to `rel=1e-9`, `nextafter(limit, +inf)` FAILs, and `limit > 0`; plus, on the excluded protocols, `fail_ceiling_uA == 0.0` and no surface presents a number | adopted. The `> 0` clause is what a one-sided `<= 20.0` admits (−21.095 µA) | 18/18 interval containments fail; 52/54 whole-assessment round-trips fail |
| G11 | **Ledger gate**: every row of `CODE_MISTAKES_LOG.md` parses to exactly 9 fields, and every entry number appears in §9 with a commit id present in `git log` | adopted. Rows 8 and 46 parse to 13 and 11 fields today | 2 corrupt rows |
| G12 | **No regression on earlier phases**: each phase re-runs the previous phases' new tests unchanged; a later phase that must edit an earlier phase's assertion says so in the commit message | adopted | — |

**What can still be false when all twelve are met.** Ledger 16 (no exact band form) and
ledger 22 (no array safety API) remain open as documented limitations; the chronic check can
still bind an acute protocol, visibly; the compliance two-interface model (ledger 5) is
first-order superposition, not a solved two-body problem, and this bibliography contains no
published compliance-voltage measurement to pin it against — which is the one gap the test
list cannot close from inside the repo. Each is stated in §8 or in the module docstring.

---

## 11. Process note

`<user CLAUDE.md>` rule 14 requires appending a summary to
`_conversation_history.md` after every response. The task brief for this revision restricted
writes to `docs/audit/FIX_PLAN_v2.md` only. That conflict is flagged rather than resolved
silently: `_conversation_history.md` has **not** been updated by the author of this plan.
The same restriction applies to `CODE_MISTAKES_LOG.md`, whose corrupt rows 8 and 46 are
therefore scheduled for repair in commit C0.5 rather than fixed here.
