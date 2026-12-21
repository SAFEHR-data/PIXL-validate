#!/bin/sh
# Generate a self-signed certificate once; /etc/nginx/tls is a volume, so the
# same certificate (and fingerprint) is reused across restarts for two years.
# Delete the pixl-tls volume to make a new one, for example after a host rename.
set -eu

dir=/etc/nginx/tls
mkdir -p "$dir"
if [ -s "$dir/cert.pem" ] && [ -s "$dir/key.pem" ]; then
    exit 0
fi

# Subject alternative names: localhost plus each ALLOWED_HOSTS entry
# (wildcard and leading-dot entries are skipped).
san="DNS:localhost,IP:127.0.0.1"
for host in $(echo "${TLS_HOSTNAMES:-}" | tr ',' ' '); do
    case "$host" in
        localhost | 127.0.0.1 | '*'* | .*) ;;
        *[!0-9.]*) san="$san,DNS:$host" ;;
        *) san="$san,IP:$host" ;;
    esac
done

openssl req -x509 -newkey rsa:3072 -nodes -days 730 \
    -subj "/CN=PIXL Validate" \
    -addext "subjectAltName=$san" \
    -keyout "$dir/key.pem" -out "$dir/cert.pem"
chmod 600 "$dir/key.pem"
echo "Generated a self-signed certificate for: $san"
