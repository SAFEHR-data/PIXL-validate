# Set up a local review

## Requirements

- Python 3.14 or later
- [uv](https://docs.astral.sh/uv/)
- GNU Make
- Docker, for the development Postgres database

## Start the app

From the repository root, install the locked dependencies, generate the example
studies, create an administrator and start the development server:

```sh
make sync
make download-samples
make superuser
make web
```

`make db` (run automatically by the other targets) starts Postgres 18 in Docker
on `localhost:5433`, using the `compose.dev.yaml` file. `make superuser` and
`make web` apply database migrations first. Open <http://localhost:8000> and
sign in with the administrator account.

Scans run in a background worker. Start it in a second terminal:

```sh
make worker
```

The development targets set `DEBUG=true`, a development-only `SECRET_KEY` and
the local `DATABASE_URL`. Never use these settings for real data.

## Example studies

`make download-samples` may need internet access the first time. It writes 10
studies for 3 patients beneath `outputs/examples/patient-studies-250/`. Each
study has 6 series and 25 single-frame DICOM files, for 60 series and 250 files
in total. Filenames match `InstanceNumber`. These are synthetic composite
studies: ultrasound and nuclear-medicine sample images are repeated within and
across series, with demonstration identifiers. They appear as **Included
examples** on the **Sources** page. The generated directory is ignored by Git.

## Mount other DICOM folders

Set `DICOM_MOUNTS` to one or more server-side folders, separated by the
platform path separator (`:` on Linux and macOS):

```sh
DICOM_MOUNTS=/srv/test-dicoms make web
```

Set the same value for `make worker`, which does the scanning. A mount that
contains loose `.dcm` files becomes one source; each folder beneath it that
contains `.zip` files (for example, one extract uploaded over FTPS) becomes a
source of its own. DICOM files inside zips are read in place, so mounts can stay
read-only. `MAX_DICOM_BYTES` (default 2 GiB) limits the uncompressed size of a
single zipped DICOM file.

The app includes decoders for JPEG, JPEG-LS, JPEG 2000 and HTJ2K pixel data. RLE
Lossless is decoded by pydicom. JPEG XL and video transfer syntaxes are not
supported.

## Accounts

Reviewer accounts are created by an administrator in **Manage users** (the
Django admin at `/admin/`). Usernames are 3 to 64 letters, digits, `.`, `_` or
`-` and ignore case. Passwords need at least 12 characters, a letter and a digit
or symbol, must not be a common password and must not contain the username.
Five failed sign-ins lock an account for 15 minutes.

## Configuration

Settings come from environment variables:

| Variable               | Default               | Purpose                                                                |
| ---------------------- | --------------------- | ---------------------------------------------------------------------- |
| `SECRET_KEY`           | required              | Django secret key                                                      |
| `DATABASE_URL`         | required              | Postgres connection, for example `postgres://user:pass@host:5432/name` |
| `DEBUG`                | `false`               | Development mode; never enable with real data                          |
| `ALLOWED_HOSTS`        | none                  | Comma-separated host names the app is served on                        |
| `CSRF_TRUSTED_ORIGINS` | none                  | Extra origins for form posts, when a further proxy changes them        |
| `SECURE_COOKIES`       | `true` unless `DEBUG` | Send session cookies over HTTPS only                                   |
| `BEHIND_TLS_PROXY`     | `false`               | Trust `X-Forwarded-Proto` from a TLS-terminating proxy                 |
| `DICOM_MOUNTS`         | none                  | Folders to discover DICOM sources in                                   |
| `INCLUDE_EXAMPLES`     | `true`                | Offer the included examples as a source                                |
| `EXAMPLES_DIR`         | `outputs/examples`    | Where the included examples are                                        |
| `MEDIA_ROOT`           | `outputs/media`       | Stored review copies and the preview cache                             |
| `STATIC_ROOT`          | `outputs/static`      | Collected static files                                                 |
| `MAX_DICOM_BYTES`      | 2 GiB                 | Largest zipped DICOM file read                                         |

Treat the database and `MEDIA_ROOT` as sensitive: they hold paths, decisions
and copies of reviewed DICOM files.
