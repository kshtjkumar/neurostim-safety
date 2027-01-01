# SoftwareX & Preprint Archive Submission Materials (`v0.16.1`)

Submission-ready materials for `neurostim-safety` (`v0.16.1`), prepared for **Elsevier
SoftwareX** (Original Software Publication) and **arXiv** (`physics.med-ph` / `q-bio.NC`
free preprint). **Not yet submitted.**

| File | Contents |
|---|---|
| `manuscript_draft.docx` | Submission-ready Word manuscript on Elsevier's official v6 template (`softwarex-osp-template.docx`), scrubbed of vendor metadata/Purview labels, with `Caption` style, `C1`–`C8` metadata, and Figs. 1–2 embedded. |
| `manuscript_draft.pdf` | Standalone PDF with 100 % embedded TrueType Unicode fonts (`DejaVuSans` / `DejaVuSansMono`), deterministic metadata, and page numbers (arXiv PDF preflight ready). |
| `manuscript_draft.md` | Canonical Markdown source synced to `v0.16.1` (~100-word abstract, sequential Crossref-verified references `[1]–[19]`, Section 4.1 limitations, affiliation, email, and ORCID `0009-0005-4185-7822`). |
| `build_manuscript.py` | Rebuilds `manuscript_draft.docx` and `manuscript_draft.pdf` from `manuscript_draft.md` (`python-docx`, `reportlab`, `pillow`, and Matplotlib's bundled DejaVu TTFs). |
| `cover_letter_draft.md` | Finalized cover letter aligned with `v0.16.1` metrics and AI disclosure. |
| `SUBMISSION_CHECKLIST.md` | Completed pre-submission verification and remaining push/Zenodo/upload steps. |
| `figures/make_figures.py` | Regenerates Fig. 1 (architecture) and Fig. 2 (`v0.16.1` DBS 3389 in-vivo summary) deterministically via `neurostim.viz.style.save_publication`. |
| `figures/*.svg, *.pdf, *.tiff, *.png` | Regenerated `v0.16.1` figures (flattened 3-channel RGB LZW TIFF at 600 dpi; deterministic SVG/PDF). |

Official Elsevier template:
https://legacyfileshare.elsevier.com/promis_misc/softwarex-osp-template.docx
