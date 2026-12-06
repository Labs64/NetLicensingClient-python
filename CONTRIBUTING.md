# Contributing

## Add features or fix bugs

* Fork the repo
* Check out a feature or bug branch
* Add your changes
* Update the documentation when behaviour changes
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

The public `demo:demo` account is shared and throttles writes, so run the live suite sparingly.

## Lint and type checks

```bash
ruff check .
ruff format --check .
mypy
```

`pre-commit` runs the same ruff and mypy hooks.

## Release

One trigger: **push a version tag**. The tag is the version; nothing is edited in the repository.

```bash
git tag 1.2.0          # or 1.2.0-rc.1 for a pre-release
git push origin 1.2.0
```

The "Python Client - Publish" workflow then runs ruff, mypy and the tests, builds the wheel and sdist (the version
comes from the tag through `hatch-vcs`), publishes to PyPI via OIDC Trusted Publishing and creates the GitHub
Release with generated notes. Do not upload by hand and do not create the GitHub Release yourself.

Before tagging, run `scripts/test-all.sh`. To rehearse without publishing, start "Python Client - Publish" manually
(Actions tab): it runs every check and the build but never uploads.

PyPI Trusted Publisher (one-time): owner `Labs64`, repository `NetLicensingClient-python`, workflow
`netlicensing-publish-pypi.yml`, environment `pypi`.

## Dependencies

Dependabot opens weekly grouped pull requests for pip and GitHub Actions updates. Run the full
test matrix on a Python-version bump.
