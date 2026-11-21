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

DICOM preprocessing, Matplotlib previews, and a basic Streamlit review page
are implemented. Reviewers enter their name, select a local DICOM file, inspect
its first and last frames and metadata, and accept or reject it with optional
notes. SQLite stores each decision and a copy of the reviewed file.
Reviewers sign in with a local account. Single sign-on (OpenID Connect) is
retained for future use but disabled by default. Container deployment is
available through Docker Compose.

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
5. The initial file-based app records decisions durably in SQLite. Each
   submission appends a review rather than overwriting earlier decisions.
6. Consider PostgreSQL or downloadable results as the workflow develops.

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
- Streamlit for the review interface
- SQLite for local review records

## Planned Architecture

Keep DICOM processing and review decision logic independent of Streamlit.
The UI should call plain Python functions and work with framework-independent
data types. Rendering, persistence, ingestion, and authentication should have
separate responsibilities.

Decision recording uses a small, framework-independent SQLite function so
PostgreSQL storage or file export can be introduced without rewriting the
review page.
Authentication protects the review application and its data using local
accounts. OpenID Connect single sign-on is retained but not currently in use;
SAML is not supported, and the production identity provider is undecided.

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

From the repository root, install the development dependencies, populate the
included sample files, and start the dashboard:

In Bash (Linux/macOS):

```sh
make sync
make download-samples
make app
```

In PowerShell (Windows):

```powershell
make sync
make download-samples
make app
```

`make sync` requires Python 3.14 or later and [uv](https://docs.astral.sh/uv/).
If no administrator exists, `make app` prompts you to create one in the terminal
before starting the app. Create the account when prompted, then open
`http://localhost:8501`. Use **Admin login** and **Manage users** to add reviewers.
See [Authentication](#authentication) for account configuration. The signed-in
username is recorded as the validator.
Choose a source on the **Setup** page:

- **Upload a folder** opens your system's folder-selection dialog. Select a local
  folder to upload its `.dcm` files, including subfolders.
- **Included examples** lets you select a sample folder populated by
  `make download-samples`, such as `example-mri` or `example-mixed`.
- **Mounted folders** lists server folders configured by the `DICOM_MOUNTS`
  environment variable. Separate paths with `:` in Linux containers. Each
  selected mount includes `.dcm` files in its subfolders.

For Docker, bind-mount source data into the container and list those container
paths in `DICOM_MOUNTS`. For example:

```sh
docker run \
  --mount type=bind,src=/secure/site-a,dst=/data/site-a,readonly \
  --mount type=bind,src=/secure/site-b,dst=/data/site-b,readonly \
  -e DICOM_MOUNTS=/data/site-a:/data/site-b \
  -e REVIEW_DB=/var/lib/pixl/reviews.sqlite3 \
  --mount type=volume,src=pixl-reviews,dst=/var/lib/pixl \
  pixl-validate
```

Mount the source data read-only and persist the review database separately.

### Authentication

The **Login** page uses local accounts. The signed-in username is stored as the
validator on each decision.

**Local accounts** (on by default) use a username and password. Passwords are
hashed with scrypt, must be at least 12 characters with letters and a digit or
symbol, and an account is locked for 15 minutes after 5 failed attempts. Signup
needs the shared invite code in `SIGNUP_INVITE_CODE`; without it, signup is
disabled and an administrator must create accounts. Accounts live in
`users.sqlite3` next to `REVIEW_DB` (override with `AUTH_DB`), separate from
review data, so deleting the review database keeps accounts. Change a password
from the **Account** page and sign out from the sidebar.

`make app` checks the administrator database and, if it is empty, asks for the
first administrator's username, email and password in an interactive terminal
before launching Streamlit. The username defaults to `admin`. Subsequent starts
do not prompt. To create an administrator manually, run:

```sh
uv run --locked python -m pixl_validate.create_user --admin
```

The automatic check applies to `make app`; Docker Compose and direct Streamlit
launches still require manual administrator provisioning.

Administrators are stored separately in `outputs/admins.sqlite3` by default.
Set `ADMIN_DB` to override that location; it must differ from `AUTH_DB`. Set
`AUTH_DB` or `REVIEW_DB` to the same values used to start the app if you use a
different location. The
password is not echoed; do not put it in shell arguments, history, or logs.
Share credentials securely and have users change their passwords. Only trusted
administrators should have access to the account database and this command.
There is no shared default password: the administrator chooses one at setup.
Sign in via **Admin login** and use **Manage users** to create or delete
reviewer accounts. Deleted users lose access on their next app interaction.

To enable optional self-service signup, set an invite code when starting the app:

In Bash:

```sh
SIGNUP_INVITE_CODE=choose-a-secret make app
```

In PowerShell:

```powershell
$env:SIGNUP_INVITE_CODE = "choose-a-secret"
make app
```

**Single sign-on** is not currently intended for deployment. Its existing
Streamlit OpenID Connect integration is retained for future evaluation and is
disabled by default, even if provider secrets exist. Setting `ENABLE_SSO=true`
explicitly enables it for testing when an `[auth]` section exists in
`.streamlit/secrets.toml` (never commit this file). Restart the app after changing
the setting. Existing SSO sessions cannot access the app while it is disabled.

The integration supports providers such as Microsoft Entra ID, Keycloak and
Okta:

```toml
[auth]
redirect_uri = "https://pixl-validate.example.org/oauth2callback"
cookie_secret = "a-long-random-string"
client_id = "..."
client_secret = "..."
server_metadata_url = "https://login.microsoftonline.com/<tenant-id>/v2.0/.well-known/openid-configuration"
```

Restrict who may review with `OIDC_ALLOWED_DOMAINS` (for example `nhs.net`) or
`OIDC_ALLOWED_EMAILS`, both comma-separated; if neither is set, anyone your
identity provider authenticates is allowed. Use a strict allow-list for
production. The automated tests mock the identity provider; use the following
procedure to validate a real provider. HTTPS is required outside localhost.

#### Testing with Microsoft Entra ID

Use a non-production Entra tenant and a test account. The person configuring
the test needs permission to register an application in that tenant and to
create a client secret. Run the app at an HTTPS URL you control; for local
development, use an HTTPS-enabled test deployment rather than exposing a
development server directly.

1. In the Entra admin center, register a test application for the appropriate
   tenant and add a **Web** redirect URI exactly matching the app's public URL
   plus `/oauth2callback` (for example,
   `https://pixl-validate-test.example.org/oauth2callback`).
2. Create a client secret for the test application. Configure
   `.streamlit/secrets.toml` on the test host with the tenant-specific
   OpenID Connect discovery URL, application ID, client secret, exact redirect
   URI, and a strong random `cookie_secret`, following the example above. Keep
   this file out of source control; prefer the host's secret manager, and do
   not put credentials in command history, logs, screenshots, or issue reports.
3. Configure `ENABLE_SSO=true` and `LOCAL_AUTH=false`, and set
   `OIDC_ALLOWED_EMAILS` to the exact
   address of the test user. Confirm the identity provider supplies an `email`
   claim, since the app uses that claim as the reviewer identity.
4. Open the public app URL and choose **Sign in with single sign-on**. Complete
   the Entra sign-in and verify the app opens as the allow-listed email. Visit
   the **Account** page to confirm that the password is provider-managed.
5. Sign out and confirm the provider logout returns the app to its login page.
   Then sign in with a separate test account not on the allow-list and confirm
   access is denied. Do not use clinical or production data for this check.
6. Record the test date, app version/commit, non-sensitive outcome, and any
   issues in the relevant change or deployment record. Never include tokens,
   secrets, or unnecessary tenant/user identifiers.
7. Revoke the test client secret and remove temporary test registrations and
   accounts when validation is complete.

If sign-in fails, first check that the registered and configured redirect URIs
match exactly, the discovery URL is for the intended tenant, the test
application secret is current, the deployment is reachable over HTTPS, and the
returned identity includes an `email` claim.

### Running with Docker Compose and FTPS

Install Docker Engine or Docker Desktop with the Docker Compose plugin, then run
these commands from the repository root:

`compose.yaml` starts the app together with a local FTPS server
([vsftpd](https://security.appspot.com/vsftpd.html)). Like PIXL's test server it
uses implicit FTPS (TLS from the first byte; not SFTP). Uploaded files go to
the named volume `ftps-uploads`, which the app mounts read-only at `/data/ftps`
through `DICOM_MOUNTS`.

Start the services in the background:

```sh
docker compose up --build -d
docker compose exec app python -m pixl_validate.create_user --admin
```

The second command requires an interactive terminal and creates an administrator
in the app's persistent volume, at `/var/lib/pixl/admins.sqlite3` by default.
Sign in via **Admin login** to manage reviewers in the app. To enable optional self-service signup instead,
set `SIGNUP_INVITE_CODE` in a git-ignored `.env` file before starting Compose.

The image includes the five pydicom samples, so **Included examples** works
immediately (the build downloads any that pydicom does not bundle). Open
`http://localhost:8501` and log in with the account you created. To send files to the
app, upload with any FTPS client using implicit TLS: host `localhost`, port
`20021`, user `pixl_user`, password `longpassword`, passive mode, passive ports
`21100-21110`. Accept the self-signed certificate (regenerated on each
container start). The uploaded `.dcm` files, including subfolders, appear under
**Mounted folders** on the **Setup** page after you reload the page.

Set `FTP_USER_NAME`, `FTP_USER_PASSWORD`, `FTP_PORT` or `FTP_PASV_ADDRESS` in a
`.env` file to override the defaults. Stop with `docker compose down`; this keeps
uploads, reviews, and accounts. Add `-v` to `docker compose down` to delete all
volumes.

This setup is for local development only: the default credentials are public
and the certificate is self-signed. For a real deployment, supply your own
credentials, certificate (`/etc/ssl/ftps/server.crt` and `server.key`) and
network controls.

The selected folder's saved use case appears automatically; select **Edit use
case** to change it. If none is defined, enter one. Enter the validator's name
and click **Start reviewing** to save the folder's use case and open the queue.

Uploaded files are stored under `outputs/uploads/` (override with `UPLOAD_DIR`).
Relative paths are preserved. Re-uploading identical file paths and contents
resumes the same batch, including its saved use case and review progress. Adding,
removing, renaming, or changing files creates a new batch. Uploads are kept
separate from the example selector. Files are limited to 200 MB each by default;
Streamlit's `server.maxUploadSize` setting controls this limit.
On the separate **Review** page, select a file and inspect its images on the left
and DICOM metadata on the right. The left half always has two panels: **First
image** and **Last image**. A missing image shows an **Image not found** icon;
single-frame files have one placeholder and metadata-only files have two.
Click **Valid: no PID found** or **Invalid: PID found** to record a decision.
Notes are optional. Use the sidebar to return to the **Setup** page when changing
reviewers, use cases, or folders. The review queue excludes files already accepted
or rejected by any reviewer for the same use case. Each saved decision advances to
the next file; an empty queue shows a completion message. Use case names are
case-sensitive.
A study is a folder and each `.dcm` file in it is a series. Rejecting a series
does not remove the other series from the queue. Once every current series in
a study has been reviewed for the use case, the study is shown as rejected if
any series has a rejected latest decision. Previous decisions remain in the
history. A latest rejection still counts if that series file has since been
removed, provided the folder has at least one current series; records without
a source path remain in the history but cannot determine study status.

Open **Summary** in the sidebar to see total reviews, accepted and rejected
counts, acceptance rate, a breakdown by use case, and the recorded decisions
with reviewer names, notes, file paths, and timestamps. Filter by use case,
folder, reviewer, or decision; all counts and tables follow those filters.
Counts represent saved decisions, including repeat reviews, rather than unique
files or remaining work. Use **Refresh** to pick up new decisions. The summary
does not require entering reviewer details and does not load stored DICOM bytes.

The example selector lists folders containing `.dcm` files under `outputs/` by
default, excluding uploaded batches. To provide a different server-side sample
directory and choose the SQLite database location:

```sh
DICOM_DIR=/path/to/dicoms REVIEW_DB=outputs/reviews.sqlite3 make app
```

The equivalent direct launch command is:

```sh
uv run --locked streamlit run app.py
```

`REVIEW_DB` defaults to `outputs/reviews.sqlite3`. Folder settings are saved in
the `review_folders` table when starting a review session. For older databases,
an unambiguous use case from past reviews in the selected folder is suggested;
if multiple use cases exist, enter the one to use. Editing a folder's use case
does not alter historical decisions and switches to that use case's queue.
The `reviews` table is created on the first decision. Each record contains the filename
relative to the selected folder, its absolute source path, the use case,
original DICOM file bytes, validator name, acceptance flag (`1` or `0`), notes,
and a UTC timestamp. Queue membership uses the absolute file path and use case,
so moving a file makes it a new queue entry; replacing its contents at the same
path does not. Existing databases are upgraded automatically when saving.
Older records without a use case and source path remain stored but do not
exclude files from the new queues. Ordinary page reruns do not save decisions.
The UI confirms a review only after the database write
succeeds.

This initial page reviews individual files, including multi-frame files;
grouping multiple files into studies and series remains future work. The name
field identifies a review but is not authentication. Rendering and metadata
limitations are described under Current Status above.

### Using the Makefile

The repository's `Makefile` provides shortcuts for development tasks. Install GNU
Make and uv, then run the commands from the repository root. Python 3.14 or
later is required by the project.

Start a development session with:

```sh
make help
make sync
make test
make typecheck
```

`make sync` creates or updates `.venv` using `uv.lock`, including development
and test dependencies. Other targets run through
`uv run --locked --group test`, so they also synchronize the environment as
needed; running `make sync` first is optional. No manual virtual environment
activation is needed. These commands require an up-to-date lockfile and do not
update it automatically.

Running `make` without a target displays help. Available targets are:

| Command                 | Purpose                                      |
| ----------------------- | -------------------------------------------- |
| `make` or `make help`   | List available targets                       |
| `make sync`             | Install development and test dependencies    |
| `make app`              | Start the Streamlit review dashboard         |
| `make download-samples` | Fetch five DICOM samples for the dashboard   |
| `make test`             | Run the test suite                           |
| `make typecheck`        | Run ty                                       |
| `make pre-commit`       | Run every pre-commit hook against all files  |
| `make examples`         | Run all three examples in sequence           |
| `make example-metadata` | Print the default sample metadata dictionary |
| `make example-sample`   | Export sample images and metadata            |
| `make example-series`   | Export a series preview                      |

Pass options to the underlying command through `ARGS`. Quote the value when
passing multiple arguments. For example, run one test module or select tests
by name:

```sh
make test ARGS="-q"
make test ARGS="tests/test_dicom_rendering.py -v"
make test ARGS="-k grayscale"
```

Run all pre-commit hooks, or select one using its configured ID with `HOOK`:

```sh
make pre-commit
make pre-commit HOOK=ty
make pre-commit HOOK=ruff-check
```

Hooks run against all tracked files, and some format files in place. Review
their changes and rerun the command if a hook reports that it modified files.
This target runs the checks immediately; it does not install Git commit hooks.
Initial hook setup may download tools and their dependencies.

Run every example with `make examples`, or customize an individual example:

```sh
make examples
make example-metadata ARGS="outputs/emri_small/emri_small.dcm"
make example-sample ARGS="--sample CT_small.dcm"
make example-series ARGS="--output outputs/custom-series"
make example-series ARGS="outputs/emri_small/emri_small.dcm --input-order"
make example-sample ARGS="--help"
```

Use `ARGS` on individual example targets: `make examples` runs all three in
sequence, and Make would forward the same options to every script. The default
sample and series exports go to `outputs/emri_small/` and `outputs/series/`.
Metadata dictionaries are printed by the metadata and sample examples.
Generated files can be overwritten, and `outputs/` is ignored by Git. The
default MR sample is downloaded and cached on first use; see the examples below
for details.

If uv is not on your `PATH`, select its executable with
`make test UV=/path/to/uv`. A failed command causes Make to exit with an error;
the targets do not suppress test or hook failures.

### Example Scripts

To populate the dashboard with several files:

```sh
make download-samples
# Or run the script directly:
uv run --locked python -m examples.download_samples
```

The script obtains these pydicom samples and verifies that their endpoint
images decode before copying them into two folders with multiple files:
`outputs/example-mri/` contains the three MR samples and
`outputs/example-mixed/` contains the CT and colour samples. These are example
review batches, not single DICOM series.

- `CT_small.dcm`: a CT image.
- `MR_small.dcm`: a single-frame MR image.
- `emri_small.dcm`: ten MR frames in one file.
- `MR-SIEMENS-DICOM-WithOverlays.dcm`: an MR dataset with overlay metadata.
- `SC_rgb.dcm`: a colour secondary-capture image.

Bundled files and cached downloads are reused; missing samples are downloaded
to pydicom's cache. Re-running overwrites the matching DICOM files and retains
unrelated files. This command copies DICOM files only; the dashboard renders
previews when a file is selected. Refresh the app after downloading to update
the dropdown. Overlays remain metadata and are not drawn on the previews.

Choose a subset or a different destination with:

```sh
make download-samples ARGS="--samples CT_small.dcm MR_small.dcm --output outputs/demo"
```

After installing the project in editable mode, run these commands from the
repository root with that Python environment active. Each script supports
`--help`. No Streamlit app is needed. The default MR sample is downloaded by
pydicom on first use and cached under `~/.pydicom/data/`; subsequent runs reuse
the cached file. Initial use therefore requires network access.

Render pydicom's multi-frame MR sample and print its metadata
dictionary as JSON:

```sh
python -m examples.pydicom_samples
```

The default `emri_small.dcm` contains ten 64×64 MR frames in one DICOM dataset,
showing anatomical detail rather than radiation-dose grids. This creates
`emri_small.dcm`, `first.png`, `last.png`, and `metadata.json` in
`outputs/emri_small/`.
The previews show the first and last stored frames. Generated files under
`outputs/` are ignored by Git.
Use `--output PATH` to choose another destination. Paths are relative to the
current working directory. The metadata dictionary printed to standard output
is keyed by DICOM tag, retaining each element's name, keyword, VR, and formatted
value.
Output directories are created if needed and can be reused. Re-running an
example overwrites its generated PNGs, metadata JSON, and copied sample file.
Endpoint PNGs no longer needed by the new preview are removed; unrelated files
are retained. This also applies to directories selected with `--output`.

Use `--sample CT_small.dcm` or `--sample MR_small.dcm` for a single-frame example:

```sh
python -m examples.pydicom_samples --sample CT_small.dcm
```

The CT and MR samples default to `outputs/CT_small/` and `outputs/MR_small/`.
Each sample is processed separately; unrelated samples are
not combined into a series. The sample files are used unchanged. The bundled
CT and single-frame MR alternatives can be used without downloading data.

Print the default MR sample's metadata dictionary without rendering any images:

```sh
python -m examples.inspect_metadata
```

Alternatively supply a DICOM file path:

```sh
python -m examples.inspect_metadata outputs/emri_small/emri_small.dcm
```

This uses `metadata_rows()` without decoding pixels, then keys the rows by tag.
Binary values are hidden and sequences are summarized, matching the current
metadata display behavior.

Export a series preview using the same multi-frame MR sample:

```sh
python -m examples.preview_series
```

With no file paths, this uses stored frame order automatically and downloads
the sample if it is not cached. Alternatively, supply local files belonging to
one series:

```sh
python -m examples.preview_series outputs/emri_small/emri_small.dcm --input-order
```

The local-file example defaults to `outputs/series/`; `--output PATH` overrides
it. Supply multiple file paths to preview your own series. This example calls
`build_series_preview()` and `render_series_preview()`, then saves the figures
and metadata from `DicomSeriesDisplay`. Images are ordered by `InstanceNumber`.
Add `--input-order` to explicitly use argument order instead, for example when
instance numbers are absent or duplicated. Mixed series are rejected.
The command above explicitly uses stored frame order within the sample
dataset.

The export contains up to two PNGs: a single-frame series produces only
`first.png`, and a metadata-only series produces no PNGs. `metadata.json` is a
list in input-file order, with each dataset represented by a dictionary keyed
by DICOM tag. It is a metadata export, not a recorded validation decision.
Compressed images may require additional pydicom decoding plugins.

### Running Tests

Tests can be run across all compatible Python versions in isolated environments
using [`tox`](https://tox.wiki/en/latest/) from the project environment:

```sh
uv run --locked --group test tox
```

This uses the project's tox installation even if another virtual environment
is active. The default environment tests Python 3.14 and writes coverage for
the implemented `dicom` package to `coverage.xml`.

To run tests manually in a Python environment with `pytest` installed run

```sh
pytest tests
```

again from the root of the repository.

#### Running Tests on Windows

On Windows, turn on **Developer Mode** before running the tests. One test
creates a symbolic link, which Windows blocks without it (`WinError 1314`).

To turn it on, run `start ms-settings:developers` and switch on
**Developer Mode**. Or open **Settings > System > For developers**
(**System > Advanced** on newer versions of Windows).

### Type Checking

Run ty against the source code, tests, and examples using the project's locked
dependencies, including the test dependency group:

```sh
uv run --locked --group test ty check
```

The [official ty hook](https://github.com/astral-sh/ty-pre-commit) also runs
through pre-commit locally and in the existing linting CI workflow:

```sh
uv run --locked --group test pre-commit run ty --all-files
```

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
- [x] Build a basic Streamlit file review page using the existing preprocessing.
- [ ] Extend the page to group files by study and series.
- [x] Containerise the app with a non-root runtime and external configuration.
- [x] Store review decisions and original files in a local SQLite database.
- [x] Provide SQLite database and CSV review metadata downloads.
- [ ] Evaluate PostgreSQL and file export for the wider review workflow.
- [x] Add local accounts; retain OpenID Connect single sign-on disabled by default.
- [ ] Add SAML support if OpenID Connect is not sufficient; choose the
      production identity provider.
- [x] Provide a local Docker Compose FTPS server sharing uploads with the app.
- [ ] Explore optional FTPS ingestion directly from PIXL.
- [ ] Preserve reusable core logic for a possible future Django migration.
