# Contribute

## Set up the development environment

The project requires Python 3.14 or later, [uv](https://docs.astral.sh/uv/),
and GNU Make. From the repository root:

```sh
make sync
```

This installs the locked development and test dependencies. The `outputs/`
directory is ignored by Git; use pydicom's test samples rather than patient or
production data when developing or testing.

## Run checks

```sh
make test
make typecheck
make pre-commit
```

Run a focused test with, for example,
`make test ARGS="tests/test_summary.py -q"`. Pre-commit hooks run against all
files and may format files in place; review any changes and rerun the checks.

## Build the documentation

Build the MkDocs site in strict mode with the project's locked dependencies:

```sh
uv run --locked --group docs tox -e docs
```

The generated site is written to `site/`. The same `tox -e docs` build runs in
the documentation workflow on pull requests.

## Propose a change

Keep changes focused and include relevant tests or documentation updates. Open
a pull request against `main` and include the user-facing behavior and checks
performed in its description. See the repository's
[issue templates](https://github.com/SAFEHR-data/PIXL-validate/issues/new/choose)
to report a bug or request a feature.
