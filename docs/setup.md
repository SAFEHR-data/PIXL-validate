# Set up a local review

## Requirements

- Python 3.14 or later
- [uv](https://docs.astral.sh/uv/)
- GNU Make

From the repository root, install the locked development and test dependencies,
download the pydicom test samples, and start the app:

```sh
make sync
make download-samples
make app
```

The sample download may need internet access the first time. The downloader
writes 10 studies for 3 patients beneath `outputs/examples/patient-studies-250/`.
Each study has 6 series and 25 single-frame DICOM files, for 60 series and 250
files in total. Filenames match `InstanceNumber`. These are synthetic composite
studies: ultrasound and nuclear-medicine sample images are repeated within and
across series, with demonstration identifiers. They are not real patient studies
or 250 distinct slices. The generated directory is ignored by Git.
Use these test samples for a demo; do not use patient, production, or otherwise
identifiable DICOM files. The app saves a copy of each reviewed file.

On first launch, `make app` prompts in the terminal to create an administrator
if none exists. Open <http://localhost:8501>, choose **Admin login**, and use
**Manage users** to create a reviewer account. Sign in with that account through
**Login**. Local username-and-password accounts are enabled by default; signup
is disabled unless an administrator configures an invite code.

## Choose a DICOM source

On **Setup**, choose one of these sources:

- **Included examples** offers the generated `outputs/examples/patient-studies-250/`
  study root.
- **Upload a folder** accepts `.dcm` files and subfolders from your computer.
  Uploads are stored under `outputs/uploads/` by default; set `UPLOAD_DIR` to
  change that location. Streamlit limits each file to 200 MB by default.
- **Mounted folders** lists server-side folders configured with
  `DICOM_MOUNTS`. Separate multiple paths with the platform path separator
  (for example, `:` on Linux and macOS). For local development:

  ```sh
  DICOM_MOUNTS=/srv/test-dicoms make app
  ```

  Each folder under a mount that contains `.zip` files with `.dcm` files (for
  example, one extract uploaded over FTPS) is also listed. Its review queue
  includes the zips in that folder and its subfolders, named by the zip path
  and member (for example `site/study-1.zip/series/1.dcm`). Each zip is treated as one study, so a
  rejected series rejects its whole zip. Files are read from the zip in memory
  as you review them, so nothing is extracted and mounts can stay read-only. Zips that cannot be read
  (for example, still uploading, encrypted, or using Deflate64 compression) are
  reported in a warning. `MAX_DICOM_BYTES` (default 2 GiB) limits the
  uncompressed size of a single zipped DICOM file.

Select a folder, then choose **Entire folder** or **One study** under
**Review scope**. For one study, select its path and UID, including for studies
inside ZIP archives. Enter a use case and choose **Start reviewing**. The saved
use case is reused for that folder; choose **Edit use case** to change it.
Use case names are case-sensitive.

The installed app includes decoders for JPEG, JPEG-LS, JPEG 2000, and HTJ2K
pixel data. RLE Lossless is decoded by pydicom. JPEG XL and video transfer
syntaxes are not currently supported; other transfer syntaxes may also require
additional decoder support.

## Local data and accounts

By default, review decisions and copies of reviewed DICOM files are stored in
`outputs/reviews.sqlite3`. Local accounts are stored separately in
`outputs/users.sqlite3`, and administrator accounts in
`outputs/admins.sqlite3`. Set `REVIEW_DB` to move the review database; the
account database defaults to the same directory and can be overridden with
`AUTH_DB`. Set `ADMIN_DB` to move the administrator database, keeping it
separate from `AUTH_DB`.

Treat these databases as sensitive because review records include DICOM bytes
and paths. Restrict access and retention appropriately, and use only approved
test data for the prototype.
