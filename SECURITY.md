# Security and Safety-Defect Policy

`neurostim-safety` is a research and design aid, not validated for clinical or regulatory
use. Even so, both software security issues and safety-calculation defects (for example,
non-conservative limits, unit errors, or broken provenance checks) are treated as
high-priority defects.

## Supported Versions

| Version | Status |
| --- | --- |
| `>= 0.16.1` | Supported |
| `0.16.0` | Superseded — upgrade to `0.16.1` or later |
| `< 0.16.0` | **Recalled** — do not rely on limiting currents from `0.15.0` or earlier; see the `0.16.0` recall notice in [`CHANGELOG.md`](CHANGELOG.md) |

## Reporting a Vulnerability or Safety-Calculation Defect

- **Private reporting (preferred for security vulnerabilities or unverified safety defects):**
  use GitHub Private Vulnerability Reporting at
  https://github.com/kshtjkumar/neurostim-safety/security/advisories/new.
- **Public reporting:** open an issue at
  https://github.com/kshtjkumar/neurostim-safety/issues.

Please include the package version (`neurostim.__version__`), a minimal script or input
parameters reproducing the issue, the observed output, and (for calculation defects) the
expected value with its primary source or derivation.
