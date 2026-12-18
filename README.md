# PIXL Validate

[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit&logoColor=white)](https://github.com/pre-commit/pre-commit)
[![Tests status][tests-badge]][tests-link]
[![Linting status][linting-badge]][linting-link]
[![Documentation status][documentation-badge]][documentation-link]
[![License][license-badge]](https://github.com/SAFEHR-data/PIXL-validate/blob/main/LICENSE.md)

<!-- prettier-ignore-start -->
[tests-badge]:              https://github.com/SAFEHR-data/pixl-validate/actions/workflows/tests.yml/badge.svg
[tests-link]:               https://github.com/SAFEHR-data/pixl-validate/actions/workflows/tests.yml
[linting-badge]:            https://github.com/SAFEHR-data/pixl-validate/actions/workflows/linting.yml/badge.svg
[linting-link]:             https://github.com/SAFEHR-data/pixl-validate/actions/workflows/linting.yml
[documentation-badge]:      https://github.com/SAFEHR-data/pixl-validate/actions/workflows/docs.yml/badge.svg
[documentation-link]:       https://github.com/SAFEHR-data/pixl-validate/actions/workflows/docs.yml
[license-badge]:            https://img.shields.io/badge/License-MIT-yellow.svg
<!-- prettier-ignore-end -->

PIXL Validate is a web app for checking DICOM studies for personal
identifiable data (PID) before they are released. Reviewers look at the first
and last image and the metadata of each series and record whether it contains
PID. Decisions are kept in an append-only log in Postgres, with a copy of each
reviewed file, and an audit summary can be exported as CSV or Parquet. It is
built with Django and developed with the
[Centre for Advanced Research Computing](https://ucl.ac.uk/arc), University
College London.

## Try it locally

Use the generated example studies for a demo. Do not use patient, production,
or otherwise identifiable DICOM data on a development machine: the app stores a
copy of each reviewed file, and a **Valid** decision is not a guarantee that a
file is de-identified.

You need Python 3.14 or later, [uv](https://docs.astral.sh/uv/), GNU Make and
Docker (for the development database). From the repository root:

```sh
make sync
make download-samples
make superuser
make web
```

In a second terminal, start the worker that scans DICOM sources:

```sh
make worker
```

Open <http://localhost:8000>, sign in with the administrator you created, and
on **Sources** scan **Included examples**, give it a use case and choose
**Review**.

## How review works

- **Sources** lists every mounted folder of DICOM files or zips, plus the
  included examples. A scan reads every DICOM header (never the pixel data) and
  stores each study, series and the first and last instance of each series.
- **Review** shows one series at a time, in study and series order: its first
  and last images and the first instance's metadata. Record **Valid: no PID
  found** or **Invalid: PID found**. A study is rejected once all its series are
  decided and any is Invalid.
- A decision counts only while the series' files are unchanged. If a rescan
  finds them changed, the series returns to the queue.
- **Summary** shows where each series stands, lets reviewers correct a decision
  with **Review again**, and exports the full decision log.

Previews do not apply DICOM windowing or lookup tables. Binary metadata is
hidden and nested sequences are summarised by item count.

## Documentation by task

- [Set up a local review](docs/setup.md)
- [Review series and view the summary](docs/reviewing.md)
- [Deploy with Docker Compose](docs/deployment.md)
- [Contribute and run checks](docs/contributing.md)
- [API reference](docs/api.md)
