# PIXL Validate

[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit&logoColor=white)](https://github.com/pre-commit/pre-commit)
[![Tests status][tests-badge]][tests-link]
[![Linting status][linting-badge]][linting-link]
[![Documentation status][documentation-badge]][documentation-link]
[![License][license-badge]](./LICENSE.md)

<!-- prettier-ignore-start -->
[tests-badge]:              https://github.com/SAFEHR-data/pixl-validate/actions/workflows/tests.yml/badge.svg
[tests-link]:               https://github.com/SAFEHR-data/pixl-validate/actions/workflows/tests.yml
[linting-badge]:            https://github.com/SAFEHR-data/pixl-validate/actions/workflows/linting.yml/badge.svg
[linting-link]:             https://github.com/SAFEHR-data/pixl-validate/actions/workflows/linting.yml
[documentation-badge]:      https://github.com/SAFEHR-data/pixl-validate/actions/workflows/docs.yml/badge.svg
[documentation-link]:       https://github.com/SAFEHR-data/pixl-validate/actions/workflows/docs.yml
[license-badge]:            https://img.shields.io/badge/License-MIT-yellow.svg
<!-- prettier-ignore-end -->

PIXL Validate supports human review of de-identified DICOM data. Reviewers
inspect a random selection from a supplied set, examining DICOM metadata and
the first and last image of each series in a study. The project aims to retain
an audit trail of these validation decisions.

This project is developed in collaboration with the
[Centre for Advanced Research Computing](https://ucl.ac.uk/arc), University
College London.

## About

### Current Status

DICOM preprocessing and Matplotlib previews are implemented. These provide
endpoint images for a series and metadata for each source dataset. The
Streamlit review application, durable decision recording, authentication, and
container deployment are planned.

Metadata currently hides binary payloads and summarizes nested sequences by
item count rather than expanding their contents. Image previews show decoded
pixels, with grayscale inversion for MONOCHROME1, but do not apply DICOM
windowing or lookup tables.

### Planned Review Workflow

1. Select studies for review from an available dataset. The sampling unit,
   sample size, and random selection mechanism remain to be decided.
2. Organize the review by study and series, displaying the DICOM tags for each
   dataset.
3. Show only the first and last image of each series, as required by the project.
   A single-frame series has one preview image.
4. Let the reviewer mark each series as **De-identified** or
   **Not de-identified** using a pair of buttons.
5. Initially retain decisions in Streamlit session state. This supports the
   active review session but does not provide a durable audit trail.
6. Add durable recording through PostgreSQL or downloadable files. The storage
   choice and record format remain open.

Desirable information for eventual review records includes the study UID,
manufacturers, series descriptions, and series numbers.

### Project Team

- [@arindamsaha1507](https://github.com/arindamsaha1507)
- [@stellaprins](https://github.com/stellaprins)
- [@jongillham](https://github.com/jongillham)
- [@stefpiatek](https://github.com/stefpiatek)

### Research Software Engineering Contact

Centre for Advanced Research Computing, University College London
([arc.collaborations@ucl.ac.uk](mailto:arc.collaborations@ucl.ac.uk))

## Built With

- Python 3.14 or later
- pydicom for DICOM datasets and pixel decoding
- NumPy for pixel arrays
- Matplotlib for image previews
- Streamlit for the planned review interface

## Planned Architecture

Keep DICOM processing and review decision logic independent of Streamlit.
The UI should call plain Python functions and work with framework-independent
data types. Rendering, persistence, ingestion, and authentication should have
separate responsibilities.

Decision recording should sit behind a small interface so PostgreSQL storage
or file export can be introduced without rewriting the review page.
Authentication will protect the review application and its data, with future
support for SAML. The identity provider and integration approach are undecided.

Package the application in a Docker image with a non-root runtime. Supply
configuration and secrets at runtime rather than embedding them in the image.
Optional FTPS ingestion could allow data to arrive directly from PIXL; its
deployment and integration need further scoping.

If the wider project later requires Django, reuse the DICOM processing and
review logic while replacing the framework-specific UI and authentication
integration. Django is a future option, not a current dependency or migration
commitment.

## Getting Started

### Prerequisites

`pixl-validate` requires Python 3.14 or later.

### Installation

We recommend installing in a project-specific virtual environment created using
an environment management tool such as
[uv](https://docs.astral.sh/uv/). To install the latest
development version of `pixl-validate` using `uv pip` in the currently active
environment run

```sh
uv pip install git+https://github.com/SAFEHR-data/pixl-validate.git
```

Alternatively create a local clone of the repository with

```sh
git clone https://github.com/SAFEHR-data/pixl-validate.git
```

and then install in editable mode by running

```sh
uv pip install -e .
```

### Running Locally

There is no application entry point yet. The preprocessing and rendering
functions can be used from Python; Streamlit launch and container instructions
will be added when the review application is implemented.

### Running Tests

Tests can be run across all compatible Python versions in isolated environments
using [`tox`](https://tox.wiki/en/latest/) by running

```sh
tox
```

To run tests manually in a Python environment with `pytest` installed run

```sh
pytest tests
```

again from the root of the repository.

### Building Documentation

The MkDocs HTML documentation can be built locally by running

```sh
tox -e docs
```

from the root of the repository. The built documentation will be written to
`site`.

Alternatively to build and preview the documentation locally, in a Python
environment with the `docs` dependency group installed, run

```sh
mkdocs serve
```

## Roadmap

- [ ] Assess existing tools and confirm the review and sampling workflow.
- [x] Implement DICOM metadata extraction and series endpoint previews.
- [ ] Build the Streamlit review page using the existing preprocessing.
- [ ] Containerise the app with a non-root runtime and external configuration.
- [ ] Add durable decision recording and an audit trail; choose PostgreSQL or
      file export and define the record format.
- [ ] Add authentication, including SAML support; choose an identity provider
      and integration approach.
- [ ] Explore optional FTPS ingestion directly from PIXL.
- [ ] Preserve reusable core logic for a possible future Django migration.
