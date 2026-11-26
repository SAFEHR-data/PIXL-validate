# Run the local Docker Compose demo

The repository's Compose configuration is for local demonstration only. It
starts the app and a test FTPS server; the FTPS server has public default
credentials and a self-signed certificate.

```mermaid
flowchart LR
    accTitle: Local Docker Compose demo
    accDescr: A local browser connects to the Streamlit app on port 8501. An FTPS client sends files to the local FTPS service on port 20021, with passive ports 21100 through 21110. The FTPS service writes uploads to a named volume that the app mounts read-only at /data/ftps. The app persists review and account databases in a separate named volume.

    browser["Browser<br/>http://localhost:8501"] -->|Port 8501| app["App container<br/>Streamlit and included test samples"]
    client["FTPS client"] -->|"Implicit FTPS<br/>host port 20021; passive ports 21100-21110"| ftps["FTPS service<br/>container port 990"]
    ftps -->|Write uploads| uploads[("ftps-uploads volume")]
    uploads -->|"Read-only at /data/ftps<br/>DICOM_MOUNTS"| app
    app -->|"Review and account databases"| data[("pixl-reviews volume")]
```

Install Docker Engine or Docker Desktop with the Compose plugin. Before
starting, create a local `.env` file in the repository root and set a unique
`FTP_USER_PASSWORD`. `.env` is ignored by Git; do not commit secrets. You may
also set `FTP_USER_NAME`, `FTP_PORT`, `FTP_PASV_ADDRESS`, or
`SIGNUP_INVITE_CODE`. If you omit overrides, Compose uses its documented demo
defaults, which must not be used beyond a local test.

Start the services and create the first administrator:

```sh
docker compose up --build -d
docker compose exec app python -m pixl_validate.create_user --admin
```

The second command prompts for account details and requires an interactive
terminal. Open <http://localhost:8501>, sign in through **Admin login**, and use
**Manage users** to create reviewer accounts. The image includes the pydicom
test samples, so **Included examples** is available without a separate sample
download.

## Optional FTPS uploads

The local FTPS server uses implicit FTPS (TLS from connection start, not SFTP).
Connect to `localhost` on port `20021` by default, using the credentials from
`.env` (or the demo defaults if not overridden), passive mode, and passive
ports `21100-21110`. Without overrides, the demo credentials are
`pixl_user` / `longpassword`; these are public values from the Compose file and
must only be used for a local test. Its self-signed certificate is regenerated
when the container starts, so configure the FTPS client to accept that
certificate for localhost. Uploaded files are available under **Mounted
folders** after the app reloads; the app mounts the upload volume read-only.
DICOM files inside uploaded `.zip` files are reviewed in place, without
extraction, and each zip is treated as one study.

## Data and shutdown

Compose keeps FTPS uploads in the `ftps-uploads` volume and review/account
databases in `pixl-reviews`. Stop the services without deleting data:

```sh
docker compose down
```

To delete the named volumes and their data:

```sh
docker compose down -v
```

For deployments beyond a local demo, do not expose this Compose setup. It has
no production security or operational guidance; replace the demo credentials
and certificate and design appropriate network, data access, identity, backup,
and retention controls before considering any deployment.
