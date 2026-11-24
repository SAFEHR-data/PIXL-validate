FROM alpine:3.22

RUN apk update && apk add --no-cache vsftpd openssl

COPY vsftpd.conf /etc/vsftpd/vsftpd.conf
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

EXPOSE 990 21100-21110
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
