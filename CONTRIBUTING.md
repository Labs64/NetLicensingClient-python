# Contributing

## Add features or fix bugs

* Fork the repo
* Check out a feature or bug branch
* Add your changes
* Update the documentation and `CHANGELOG.md` when behaviour changes
* Submit a pull request to upstream repo
* Add a description of your changes
* Ensure tests, lint and type checks pass
* Ensure the branch is mergeable

## Setup

Python 3.12 or newer is required.

```bash
pip install -e ".[dev]"
```

## Test

Testing uses [pytest](https://pytest.org) with coverage from `pytest-cov`.

```bash
pytest
```

Coverage is reported in the terminal after each run and must stay above 95%. To view a detailed
HTML report, open `htmlcov/index.html` after `pytest --cov-report=html`.

To run the optional live integration tests against the NetLicensing demo account:

```bash
NETLICENSING_LIVE_DEMO=1 pytest tests/live -q
```

The public `demo:demo` account is shared and throttles writes; see [docs/testing.md](docs/testing.md)
before running the live suite.

## Lint and type checks

```bash
ruff check .
ruff format --check .
mypy
```

`pre-commit` runs the same ruff and mypy hooks.

## Release

Releases are published from GitHub Actions; do not upload by hand.

1. Update `version` in `pyproject.toml` and `src/netlicensing/_version.py` (a test asserts they
   match), and add a `CHANGELOG.md` entry.
2. Run `scripts/test-all.sh`, `ruff check .`, `ruff format --check .`, `mypy`,
   `python -m build` and `twine check dist/*`.
3. Open and merge the release PR, then publish a GitHub Release whose tag is `v<version>`
   (`v1.0.0`). The publish workflow verifies that the tag matches `pyproject.toml`, runs the tests,
   builds the distribution and publishes to PyPI through OIDC Trusted Publishing.
4. A manual "Python Client - Publish" run sends the current revision to TestPyPI. Configure the
   `testpypi` environment and a TestPyPI Trusted Publisher for the repository before using it.

The PyPI environment must be named `pypi` and have a Trusted Publisher configured for
`Labs64/NetLicensingClient-python` with workflow `netlicensing-publish-pypi.yml`.

## Dependencies

Dependabot opens weekly grouped pull requests for pip and GitHub Actions updates. Run the full
test matrix on a Python-version bump.
