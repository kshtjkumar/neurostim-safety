# SoftwareX submission — neurostim-safety (v0.16.1)

Submission site: https://www.editorialmanager.com/softx
Article type: **Original Software Publication** (Elsevier template v6, March 2026).

## Files in this folder

| File | What it is |
|---|---|
| `manuscript_draft.md` | Finalized v0.16.1 manuscript source (zero placeholders, all 19 references Crossref-verified). |
| `manuscript_draft.docx` | Submission-ready Word file built on Elsevier's official `softwarex-osp-template.docx` with Figs. 1–2 embedded. |
| `manuscript_draft.pdf` | Readable PDF build of the exact same manuscript. |
| `build_manuscript.py` | Rebuilds `.docx` and `.pdf` from `manuscript_draft.md` + `figures/*.png`. |
| `figures/figure1_architecture.{svg,pdf,tiff,png}` | Fig. 1, architecture schematic (183 mm, 600 dpi LZW TIFF). |
| `figures/figure2_dbs3389_summary.{svg,pdf,tiff,png}` | Fig. 2, v0.16.1 summary output for the DBS 3389 in-vivo example. |
| `figures/make_figures.py` | Regenerates both figures from the installed package. |
| `cover_letter_draft.md` | Submission-ready cover letter with full author affiliation, email, and ORCID. |

## Completed pre-submission checklist

- [x] Finalized prose across Abstract and Sections 1–5 (< 4,000-word limit), removed all `[AUTHOR: ...]` markers and HTML draft comments.
- [x] Filled author affiliation (MFCEM / BSBE, IIT Kanpur 208016), corresponding email (`kshtjkumariitk@gmail.com`), and verified ORCID (`0009-0005-4185-7822`) across manuscript, cover letter, `CITATION.cff`, and `paper.md`.
- [x] Synced all code metadata (`C1`–`C8`), Example 1 & 2 numbers, verification metrics (`1,818` tests, `86.55 %` branch-point coverage, `88/88` transcriptions, `235` ledger entries), and Fig. 2 to `v0.16.1`.
- [x] Replaced Sim4Life web note `[17]` with peer-reviewed Neufeld et al. (2016) and verified all references `[13]–[19]` against Crossref.
- [x] Completed Competing Interests and Generative AI Disclosure statements.
- [x] Rebuilt `manuscript_draft.docx` (official Elsevier template) and `manuscript_draft.pdf` with zero yellow highlights.

## Remaining actions at submission time

- [ ] Push `main` and publish GitHub release tag **`v0.16.1`** (`https://github.com/kshtjkumar/neurostim-safety/releases/tag/v0.16.1`).
- [ ] *(Optional, recommended)* Archive `v0.16.1` on Zenodo via GitHub integration and append the Zenodo DOI to Ref. `[12]` and `CITATION.cff`.
- [ ] Confirm open-access APC / institutional waiver on Editorial Manager, then upload `manuscript_draft.docx`, `figures/figure1_architecture.tiff`, `figures/figure2_dbs3389_summary.tiff`, and `cover_letter_draft.md`.
- [ ] Note: MIT license file is `LICENSE` at repo root (add a `LICENSE.txt` alias only if editorial check requests `.txt`).

## After acceptance

- Keep the repository public and maintained (SoftwareX forks the accepted release).
- Do not submit `paper.md` to JOSS simultaneously (duplicate software publication).
