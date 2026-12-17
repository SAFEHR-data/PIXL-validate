# Deploy with Docker Compose

The repository's Compose configuration supports local demonstration and GAE
deployment. It runs the review app and an FTPS server for uploading DICOM data.
The FTPS server has public default credentials and a self-signed certificate;
do not use those defaults for a production deployment.

```mermaid
flowchart LR
    accTitle: Docker Compose deployment
    accDescr: Reviewers' browsers connect to the Streamlit app on VALIDATE_PORT. An FTPS client sends files to the FTPS service on FTP_PORT, with passive ports 21100 through 21110. The FTPS service writes uploads to a named volume that the app mounts read-only at /data/ftps. The app persists review and account databases in a separate named volume.

    browser["Browser"] -->|"VALIDATE_PORT"| app["App container<br/>Streamlit and included test samples"]
    client["FTPS client"] -->|"Implicit FTPS<br/>FTP_PORT; passive ports 21100-21110"| ftps["FTPS service<br/>container port 990"]
    ftps -->|Write uploads| uploads[("ftps-uploads volume")]
    uploads -->|"Read-only at /data/ftps<br/>DICOM_MOUNTS"| app
    app -->|"Review and account databases"| data[("pixl-reviews volume")]
```

## Configure

Install Docker Engine with the Compose plugin. In the repository root, copy the
sample environment file and fill in every value:

```sh
cp .env.sample .env
```

## Start and create an administrator

```sh
docker compose up --build -d
docker compose exec app python -m pixl_validate.create_user --admin
```

The second command prompts for account details and requires an interactive
terminal. Open `http://<host>:<VALIDATE_PORT>`, sign in through **Admin
login**, and use **Manage users** to create reviewer accounts (or share
`SIGNUP_INVITE_CODE`). The image includes the pydicom test samples, so
**Included examples** is available for checking the deployment.

To deploy a new version, pull the changes and run
`docker compose up --build -d` again; data in the named volumes is kept.

## Preview the Django app

The Django app that will replace the Streamlit app runs alongside it on
`WEB_PORT`. It has its own Postgres database (`db`), applies migrations at
start-up (`migrate`), and scans DICOM sources in a background `worker`. It
reads the same FTPS uploads, read-only. Set `SECRET_KEY`, `POSTGRES_PASSWORD`,
`WEB_PORT` and `ALLOWED_HOSTS` in `.env` first: Compose refuses to start
without them.

Create an administrator, then find and scan the DICOM sources:

```sh
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py discover_sources
docker compose exec web python manage.py scan_source /data/ftps/<extract-folder>
```

`discover_sources` lists every mounted folder of DICOM files or zips, and the
included examples, without reading any DICOM data. `scan_source` takes a
folder path that `discover_sources` printed and scans it in the foreground. Add
`--enqueue` to hand the scan to the worker instead. Open
`http://<host>:<WEB_PORT>/admin/` to browse the scanned studies, series and any
scan issues. Review pages are not available in the Django app yet.

Leave `SECURE_COOKIES` false while the app is served over plain HTTP, or
sign-in fails. Set it and `BEHIND_TLS_PROXY` to true once a TLS proxy serves
the app over HTTPS.

## Upload DICOM data over FTPS

The FTPS server uses implicit FTPS (TLS from connection start, not SFTP).
Connect to the host on `FTP_PORT` (default `20021`) with the credentials from
`.env` (or the demo defaults if not overridden), in passive mode, using passive
ports `21100-21110`. Without overrides, the demo credentials are
`pixl_user` / `longpassword`; these public values are only for a local test.

The server generates a new self-signed certificate (for `localhost`, valid
30 days) each time the container starts, so clients must be configured to
accept it. Verify the certificate fingerprint out of band if you need to
confirm you are connected to the right server:

```sh
docker compose exec ftps openssl x509 -noout -fingerprint -sha256 \
    -in /etc/ssl/ftps/server.crt
```

Upload each extract as its own folder. After the app reloads, the uploads appear
under **Mounted folders**: each folder of zips is listed separately, and each
zip is treated as one study. DICOM files inside uploaded `.zip` files are read
in place without extraction; the app mounts the upload volume read-only.

## Data, backup, and shutdown

Compose keeps FTPS uploads in the `ftps-uploads` volume and review/account
databases in `pixl-reviews`. Back up `pixl-reviews` after full validation is completed;
it holds every review decision and a copy of each reviewed file. The **Summary** page also
offers a database download.

Stop the services without deleting data:

```sh
docker compose down
```

To delete the named volumes and all uploaded data, reviews, and accounts:

```sh
docker compose down -v
```
