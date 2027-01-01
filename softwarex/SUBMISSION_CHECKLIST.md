# SoftwareX & Preprint Archive Submission — neurostim-safety (v0.16.1)

Primary journal target: **Elsevier SoftwareX** (Original Software Publication, template v6, March 2026) — https://www.editorialmanager.com/softx
Free preprint target: **arXiv** (`physics.med-ph` primary, `q-bio.NC` cross-list, CC BY 4.0) — https://arxiv.org/submit
Free peer-reviewed fallback (if *SoftwareX* APC is unwaived): **JOSS** (`$0` APC, eligible ~2027-03-22 after 6 months of public git history). Do not submit to *SoftwareX* and JOSS simultaneously.

## Files in this folder

| File | What it is |
|---|---|
| `manuscript_draft.md` | Finalized v0.16.1 manuscript source (~100-word abstract, < 4,000 words in Sections 1–5, all 22 references sequentially numbered and Crossref-verified). |
| `manuscript_draft.docx` | Submission-ready Word file built on Elsevier's official `softwarex-osp-template.docx` (vendor metadata & Purview labels scrubbed, `Caption` style applied, Figs. 1–2 embedded). |
| `manuscript_draft.pdf` | Standalone PDF with 100 % embedded TrueType Unicode fonts (DejaVu Sans / Mono), deterministic metadata, and page numbers — passes arXiv PDF preflight directly. |
| `build_manuscript.py` | Rebuilds `.docx` and `.pdf` from `manuscript_draft.md` + `figures/*.png`. |
| `figures/figure1_architecture.{svg,pdf,tiff,png}` | Fig. 1, architecture schematic (600 dpi flattened RGB LZW TIFF via `save_publication`). |
| `figures/figure2_dbs3389_summary.{svg,pdf,tiff,png}` | Fig. 2, v0.16.1 summary output for the DBS 3389 in-vivo example (600 dpi flattened RGB LZW TIFF). |
| `figures/make_figures.py` | Regenerates both figures deterministically from the installed package. |
| `cover_letter_draft.md` | Submission-ready cover letter with full affiliation, email, and ORCID. |

## Completed pre-submission checks

- [x] Finalized prose across Abstract (~100 words) and Sections 1–5 + Section 4.1 Scope & open limitations; zero `[AUTHOR]` placeholders or HTML draft comments.
- [x] Filled author affiliation (MFCEM / BSBE, IIT Kanpur 208016), email (`kshtjkumariitk@gmail.com`), and verified ORCID (`0009-0005-4185-7822`) across manuscript, cover letter, `CITATION.cff`, and `paper.md`.
- [x] Verified all 30 live numerical outputs, `C1`–`C8` metadata, sequential `[1]–[22]` references (Crossref-checked), and 4/9 vs 5/9 in-vivo derating documentation.
- [x] Added mandatory `Licence.txt` at repository root (exact MIT license text matching `LICENSE`, satisfying Elsevier template paragraph 7).
- [x] Regenerated both figures as flattened 3-channel RGB 600-dpi LZW TIFFs with clean PDF/SVG metadata (`save_publication`).
- [x] Scrubbed Elsevier template author/company/Purview XML & unused external rels from `manuscript_draft.docx`; embedded 100 % TrueType fonts + page numbers + invariant metadata in `manuscript_draft.pdf`.
- [x] Updated Generative AI Disclosure (explicitly noting programmatic Matplotlib figures, zero generative-AI image synthesis) in both `manuscript_draft.md` and `paper.md`.

## Remaining actions at submission time

- [ ] Push `main` and publish GitHub release tag **`v0.16.1`** (`https://github.com/kshtjkumar/neurostim-safety/releases/tag/v0.16.1`).
- [ ] **Archive `v0.16.1` on Zenodo** via GitHub integration and append the Zenodo DOI to Ref. `[8]` (`manuscript_draft.md`) and `CITATION.cff` (required by Elsevier template paragraph 101 for persistent software citation).
- [ ] **arXiv preprint (`$0`, recommended first)**: register with an `@iitk.ac.in` address (avoids Gmail endorsement friction), choose primary `physics.med-ph` + cross-list `q-bio.NC` + CC BY 4.0 license, and upload `manuscript_draft.pdf`.
- [ ] **SoftwareX (if APC is covered/waived)**: confirm IIT Kanpur–Elsevier agreement or waiver (gold OA APC ~USD 1.9k; India is not Research4Life-eligible), then upload `manuscript_draft.docx`, `figures/figure1_architecture.tiff`, `figures/figure2_dbs3389_summary.tiff`, and `cover_letter_draft.md` (include the arXiv ID in the cover letter if preprinted first).
- [ ] **Skip bioRxiv** (screens out pure software/tool descriptions lacking new biological dataset reanalysis).
