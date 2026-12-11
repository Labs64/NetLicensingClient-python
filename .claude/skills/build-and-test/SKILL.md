---
name: build-and-test
description: Use when building or testing the NetLicensing Python client (NetLicensingClient-python) - toolchain, commands, and what needs permission.
---

# Build and test: NetLicensing Python client

## Toolchain

Python 3.12 or newer. Install into a virtual environment:

    pip install -e ".[dev]"          # includes the xmldsig extra

## Commands

Run from the repository root, as CI does (`.github/workflows/netlicensing-python-ci.yml`):

    ruff check . && ruff format --check .
    mypy
    pytest                           # offline suite; fails below 95% coverage
    python -m build && twine check dist/*

- The tests need no network: they use `httpx.MockTransport`. Warnings are errors.
- Signed documents are signed in the tests with a key made for the run (`tests/xmldsig_helpers.py`); there is no
  private key in the repository.
- `scripts/audit_spec.py` compares the client with the committed spec (`tests/fixtures/netlicensing.yaml`).

## Ask first

- The demo (`python demo/app.py lifecycle` or `signed-validate`) and the live suite
  (`NETLICENSING_LIVE_DEMO=1 pytest tests/live`) create and delete data on the shared public demo account; CI
  runs the demo too. Say so before running them; see the data-checks skill.
- The release workflow (`netlicensing-publish-pypi.yml` with "dry run" off) publishes to PyPI.
