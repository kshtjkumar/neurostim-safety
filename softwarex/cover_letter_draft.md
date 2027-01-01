Dear Editors,

Please consider the enclosed Original Software Publication, "neurostim-safety: electrode and tissue safety limits for neural stimulation, each traced to its source", for publication in SoftwareX.

`neurostim-safety` (v0.16.1, MIT License) is an open-source Python package that evaluates nine core tissue-damage, electrochemical, and instrument limits for electrical neural stimulation (adding a tenth check when a counter electrode is modelled), alongside standalone bioheat and strength-duration models. It reports a single floored limiting current with uncertainty intervals across published parameter ranges, flags limits resting on pulse-width, policy, geometry, or extrapolated in-vivo caveats as provisional, and prints an explicit refusal when no positive current is safe. Literature constants carry their primary or flagged secondary citations and experimental conditions into text, PDF, RFC 8259 JSON, SHA-256 audit, batch CSV, Matplotlib figure, and PyQt6 desktop GUI outputs.

Unlike existing open-source stimulation toolboxes that solve electric fields or volumes of tissue activated without enforcing electrochemical and tissue-damage limits, `neurostim-safety` gives experimentalists, device engineers, and reviewers one reproducible, source-traced safety calculation. Public continuous integration passes 1,818 automated tests across Python 3.10–3.14 (28 additional local source-PDF tests of 1,846 skip in public CI because copyrighted papers are not redistributed; local verification confirms numeric-string presence for 88 source claims), enforcing 86.55 % branch-point coverage, static type checking (`mypy` across 91 of 92 modules), independent 1-ULP binary-search ceiling oracles, mutation testing, and an open 235-entry defect ledger (`CODE_MISTAKES_LOG.md`).

This manuscript is original, has not been published elsewhere, and is not under consideration by another journal. The author declares no competing financial or personal interests, and generative AI use in software verification and manuscript preparation (with zero generative-AI image synthesis) is disclosed in full in the manuscript.

Sincerely,

Kshitij Kumar
Mehta Family Centre for Engineering in Medicine
Department of Biological Sciences and Bioengineering
Indian Institute of Technology Kanpur, Kanpur 208016, Uttar Pradesh, India
E-mail: kshtjkumariitk@gmail.com
ORCID: https://orcid.org/0009-0005-4185-7822
