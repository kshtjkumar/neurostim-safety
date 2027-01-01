# SoftwareX submission materials (`v0.16.1`)

Submission-ready materials for the SoftwareX Original Software Publication describing
`neurostim-safety` (`v0.16.1`). **Not yet submitted to Editorial Manager.**

| File | Contents |
|---|---|
| `manuscript_draft.docx` | Submission-ready Word manuscript on Elsevier's official v6 template (`softwarex-osp-template.docx`), with Figs. 1–2 embedded and `C1`–`C8` metadata populated. |
| `manuscript_draft.pdf` | Readable PDF build of the finalized manuscript. |
| `manuscript_draft.md` | Canonical Markdown source synced to `v0.16.1` (all 19 references verified against Crossref, author affiliation, email, and ORCID included). |
| `build_manuscript.py` | Rebuilds `manuscript_draft.docx` and `manuscript_draft.pdf` from `manuscript_draft.md` (uses `python-docx`, `reportlab`, and `softwarex-osp-template.docx`). |
| `cover_letter_draft.md` | Finalized cover letter ready to paste into Editorial Manager. |
| `SUBMISSION_CHECKLIST.md` | Completed pre-submission checks and remaining upload steps. |
| `figures/make_figures.py` | Regenerates Fig. 1 (architecture) and Fig. 2 (`v0.16.1` DBS 3389 in-vivo summary). Run: `cd softwarex/figures && python make_figures.py`. |
| `figures/*.svg, *.pdf, *.tiff, *.png` | Regenerated `v0.16.1` figures (183 mm; LZW RGB TIFF at 600 dpi). |

Official Elsevier template:
https://legacyfileshare.elsevier.com/promis_misc/softwarex-osp-template.docx
