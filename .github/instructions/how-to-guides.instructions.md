---
applyTo: "{sample.py,goodwe_connector/**/*.py,tests/**/*.py}"
---

# How-To Guidance

When providing operational guidance or implementing a usage example:

- Copy `.example.env` to the untracked `.env` file at the repository root and
  replace its placeholder values before running the connector.
- Show runnable commands and valid Python usage.
- Use `pytest -q tests` for the test suite.
- Distinguish supported SEMS+ operations from older operations that have not
  been migrated.
