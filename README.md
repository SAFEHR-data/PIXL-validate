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

PIXL Validate is a prototype Streamlit app for reviewing DICOM files for
personal identifiable data (PID). It records decisions in a local SQLite
database and is developed with the
[Centre for Advanced Research Computing](https://ucl.ac.uk/arc), University
College London.

## Try the prototype

Use the included pydicom test samples for a demo. Do not upload patient,
production, or otherwise identifiable DICOM data: the app stores a copy of
each reviewed file, and this prototype is not a validated de-identification
tool or a production service.

You need Python 3.14 or later, [uv](https://docs.astral.sh/uv/), and GNU Make.
From the repository root:

```sh
make sync
make download-samples
make app
```

The first sample download may need internet access. On first launch, `make app`
asks in the terminal to create an administrator if one does not exist. Open
<http://localhost:8501>, sign in through **Admin login**, and use **Manage
users** to create a reviewer account. Then sign in as that reviewer, choose an
example folder on **Setup**, enter a use case, and start reviewing.

## Prototype behavior and limitations

The current review flow selects individual `.dcm` files and previews the
first and last frame in each file with its DICOM metadata. A DICOM file is
treated as a series and its containing folder as a study. Invalid decisions
are recorded per series, and review continues with the other series in the
folder. After all current series in the folder have been reviewed for a use
case, the study is shown as rejected if any series' latest decision is invalid.
Decisions and copies of reviewed files are stored in SQLite.

This is an early prototype, not a clinical or production system, and a
**Valid** decision is not a guarantee that a file is de-identified. Previews do
not apply DICOM windowing or lookup tables. Binary metadata is hidden and
nested sequences are summarized by item count.

## Documentation by task

- [Set up a local review](docs/setup.md)
- [Review files and view results](docs/reviewing.md)
- [Run the local Docker Compose demo](docs/deployment.md)
- [Contribute and run checks](docs/contributing.md)
- [API reference](docs/api.md)
