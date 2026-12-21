# Contribute

## Set up the development environment

The project requires Python 3.14 or later, [uv](https://docs.astral.sh/uv/),
and GNU Make. From the repository root:

```sh
make sync
```

This installs the locked development and test dependencies. The `outputs/`
directory is ignored by Git; use the generated example studies rather than
patient or production data when developing or testing. See
[Set up a local review](setup.md) to run the app.

## Run checks

```sh
make test
make typecheck
make pre-commit
```

`make test` starts the development Postgres in Docker (`make db`) first; the
Django tests in `tests/web/` need it. Run a focused test with, for example,
`make test ARGS="tests/web/test_review.py -q"`. Tests that need no database run
anywhere with `uvx --with tox-uv tox run -e lib`; CI runs those on Windows and
the full suite against Postgres on Linux. Pre-commit hooks run against all
files and may format files in place; review any changes and rerun the checks.

## Change the database

Models live in `src/pixl_validate/models/`. After changing one, create a
migration and commit it with the change:

```sh
DEBUG=true SECRET_KEY=dev DATABASE_URL=postgres://pixl:pixl@localhost:5433/pixl_validate \
    uv run python manage.py makemigrations pixl_validate
```

Reviews are append-only: the model and its queryset refuse updates and deletes.
The staff purge in `pixl_validate.summary` is the only path that deletes them.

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
