# Deploy with Docker Compose

The repository's Compose configuration runs the review app, its database and
worker, an HTTPS proxy, and an FTPS server for uploading DICOM data. The FTPS
server has public default credentials; set real ones for any deployment that
holds real data.

```mermaid
flowchart LR
    accTitle: Docker Compose deployment
    accDescr: Browsers reach nginx over HTTPS on WEB_PORT. nginx proxies to the Django web container. The web container and the worker share Postgres. An FTPS client uploads to the FTPS service, which writes to a volume that web and worker read read-only. Review copies and previews live in the media volume.

    browser["Browser"] -->|"HTTPS · WEB_PORT"| nginx["nginx<br/>self-signed certificate"]
    nginx --> web["web<br/>gunicorn + Django"]
    web --> db[("db · Postgres 18")]
    worker["worker<br/>scans sources"] --> db
    client["FTPS client"] -->|"Implicit FTPS<br/>FTP_PORT; passive ports 21100-21110"| ftps["ftps"]
    ftps -->|Write uploads| uploads[("ftps-uploads volume")]
    uploads -->|"Read-only at /data/ftps"| web
    uploads -->|"Read-only at /data/ftps"| worker
    web -->|"Review copies, previews"| media[("pixl-media volume")]
```

| Service   | Role                                                                         |
| --------- | ---------------------------------------------------------------------------- |
| `nginx`   | Serves HTTPS on `WEB_PORT` and proxies to `web`; the only published web port |
| `web`     | gunicorn running the Django app; not published on the host                   |
| `worker`  | Runs scans queued from the **Sources** page                                  |
| `db`      | Postgres 18: accounts, scan results, decisions and the task queue            |
| `migrate` | Applies database migrations at start-up, then exits                          |
| `ftps`    | vsftpd for uploading extracts                                                |

## Configure

Install Docker Engine with the Compose plugin. In the repository root, copy the
sample environment file and fill in every value:

```sh
cp .env.sample .env
```

`SECRET_KEY`, `POSTGRES_PASSWORD`, `WEB_PORT` and `ALLOWED_HOSTS` are required;
Compose refuses to start without them. `ALLOWED_HOSTS` lists the host names or
IP addresses people use to reach the app, and they are also written into the
certificate.

## Start and create an administrator

```sh
docker compose up --build -d
docker compose exec web python manage.py createsuperuser
```

The second command prompts for account details and requires an interactive
terminal. Open `https://<host>:<WEB_PORT>`, sign in, and use **Manage users** to
create reviewer accounts. The image includes the example studies, so **Included
examples** is available for checking the deployment. Set `INCLUDE_EXAMPLES=false`
in `.env` to hide them once real data is in use; any decisions already made on
them stay in the Summary history. Plain `http://` to that port
is refused.

## Certificates

nginx and the FTPS server each generate a self-signed certificate the first
time they start. Each is valid for two years and kept in a volume (`pixl-tls`
and `ftps-tls`), so it stays the same across restarts and upgrades. Browsers and
FTPS clients warn about self-signed certificates; check the fingerprint once,
out of band, before accepting it:

```sh
docker compose exec nginx openssl x509 -noout -fingerprint -sha256 -enddate \
    -in /etc/nginx/tls/cert.pem
docker compose exec ftps openssl x509 -noout -fingerprint -sha256 -enddate \
    -in /etc/ssl/ftps/server.crt
```

To make a new certificate, for example before it expires or after changing
`ALLOWED_HOSTS`, remove its volume and restart the service:

```sh
docker compose rm -sf nginx && docker volume rm <project>_pixl-tls
docker compose up -d nginx
```

HSTS is not sent, because it would stop browsers allowing anyone past the
self-signed certificate warning.

## Upload DICOM data over FTPS

The FTPS server uses implicit FTPS (TLS from connection start, not SFTP).
Connect to the host on `FTP_PORT` (default `20021`) with the credentials from
`.env`, in passive mode, using passive ports `21100-21110`. Set
`FTP_PASV_ADDRESS` to the address clients connect to. The demo defaults,
`pixl_user` / `longpassword`, are only for a local test.

Upload each extract as its own folder. On **Sources**, each folder of zips
appears as its own source; scan it, give it a use case and review it. DICOM files
inside zips are read in place; the app mounts the upload volume read-only.

## Back up

Back up the database and the media volume together, after reviews you need to
keep:

```sh
docker compose exec -T db pg_dump -U pixl -Fc pixl_validate > pixl-validate.dump
docker run --rm -v <project>_pixl-media:/media -v "$PWD":/backup alpine \
    tar czf /backup/pixl-media.tar.gz -C /media .
```

`<project>` is the Compose project name, usually the repository folder name
(see `docker volume ls`). The database holds accounts, decisions and the audit
log; the media volume holds a copy of the first instance of every reviewed
series. Restore with `pg_restore` into an empty database and by extracting the
archive into the volume.

## Upgrade

Pull the changes and rebuild; data in the named volumes is kept and migrations
run automatically:

```sh
docker compose up --build -d
```

## Stop and remove

Stop the services without deleting data:

```sh
docker compose down
```

To delete every volume, including uploads, decisions, accounts and certificates:

```sh
docker compose down -v
```
