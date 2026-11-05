#!/bin/sh
set -eu

FTP_USER_NAME="${FTP_USER_NAME:-pixl_user}"
FTP_USER_PASSWORD="${FTP_USER_PASSWORD:?FTP_USER_PASSWORD must be set}"
FTP_PASV_ADDRESS="${FTP_PASV_ADDRESS:-127.0.0.1}"
FTP_HOME="/home/${FTP_USER_NAME}"

if ! id "$FTP_USER_NAME" >/dev/null 2>&1; then
    adduser -D -h "$FTP_HOME" -s /sbin/nologin "$FTP_USER_NAME"
fi
echo "${FTP_USER_NAME}:${FTP_USER_PASSWORD}" | chpasswd
chown "$FTP_USER_NAME" "$FTP_HOME"
chmod 755 "$FTP_HOME"

# Generate a throwaway self-signed certificate unless one is supplied.
mkdir -p /etc/ssl/ftps
if [ ! -f /etc/ssl/ftps/server.crt ]; then
    openssl req -x509 -newkey rsa:4096 -nodes -days 30 \
        -subj "/CN=localhost" \
        -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" \
        -keyout /etc/ssl/ftps/server.key -out /etc/ssl/ftps/server.crt
    chmod 600 /etc/ssl/ftps/server.key
fi

# vsftpd cannot log to a pipe, so forward its log file to the container logs.
touch /var/log/vsftpd.log
tail -F /var/log/vsftpd.log &

exec vsftpd -opasv_address="$FTP_PASV_ADDRESS" /etc/vsftpd/vsftpd.conf
