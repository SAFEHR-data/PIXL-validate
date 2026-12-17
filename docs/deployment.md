# Deploy with Docker Compose

The repository's Compose configuration supports local demonstration and GAE
deployment. It runs the review app and an FTPS server for uploading DICOM data.
The FTPS server has public default credentials and a self-signed certificate;
do not use those defaults for a production deployment.

```mermaid
flowchart LR
    accTitle: Docker Compose deployment
    accDescr: Reviewers' browsers connect to the Streamlit app on VALIDATE_PORT. An FTPS client sends files to the FTPS service on FTP_PORT, with passive ports 21100 through 21110. The FTPS service writes uploads to a named volume that the app mounts read-only at /data/ftps. The app saves review and account databases in a separate named volume and reads them back, and exports reviews to a host folder set by EXPORT_HOST_DIR.

    browser["Browser"] -->|"VALIDATE_PORT"| app["App container<br/>Streamlit and included test samples"]
    client["FTPS client"] -->|"Implicit FTPS<br/>FTP_PORT; passive ports 21100-21110"| ftps["FTPS service<br/>container port 990"]
    ftps -->|Write uploads| uploads[("ftps-uploads volume")]
    uploads -->|"Read-only at /data/ftps<br/>DICOM_MOUNTS"| app
    app <-->|"Review and account databases"| data[("pixl-reviews volume")]
    app -->|"Exported reviews<br/>/data/export"| export["Host folder<br/>EXPORT_HOST_DIR"]
```

## Configure

Install Docker Engine with the Compose plugin, or Docker Desktop on Windows and
macOS. In the repository root, copy the sample environment file and fill in every
value:

```sh
cp .env.sample .env
```

Set `EXPORT_HOST_DIR` to the full path of a host folder for exported reviews, and
create the folder before the first start. On Linux, the app's user (1000) must be
able to write to it:

```sh
sudo mkdir -p /srv/pixl-exports
sudo chown 1000 /srv/pixl-exports
sudo chmod 700 /srv/pixl-exports
```

On macOS or in PowerShell:

```sh
mkdir ~/pixl-exports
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
`docker compose up --build -d` again; data in the named volumes is kept. Check
`.env.sample` for new settings first.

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
docker compose exec ftps openssl x509 -noout -fingerprint -sha256 -in /etc/ssl/ftps/server.crt
```

Upload each extract as its own folder. After the app reloads, the uploads appear
under **Mounted folders**: each folder of zips is listed separately, and each
zip is treated as one study. DICOM files inside uploaded `.zip` files are read
in place without extraction; the app mounts the upload volume read-only.

## Exported reviews

Each saved review is also exported, without the DICOM file, to a Parquet file in
`EXPORT_HOST_DIR`. Exports can still contain patient details, so restrict access to
the folder.

## Data, backup, and shutdown

Compose keeps FTPS uploads in the `ftps-uploads` volume and review/account
databases in `pixl-reviews`. Back up `pixl-reviews` after full validation is completed;
it holds every review decision and a copy of each reviewed file. The **Summary** page also
offers a database download. Back up
`EXPORT_HOST_DIR` too; it does not replace a database backup.

Stop the services without deleting data:

```sh
docker compose down
```

To delete the named volumes and all uploaded data, reviews, and accounts, but not
the exports:

```sh
docker compose down -v
```
