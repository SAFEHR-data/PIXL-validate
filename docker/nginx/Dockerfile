FROM nginx:1.28-alpine

RUN apk add --no-cache openssl

# The nginx image runs /docker-entrypoint.d/*.sh before starting.
COPY 10-tls-certificate.sh /docker-entrypoint.d/10-tls-certificate.sh
COPY default.conf /etc/nginx/conf.d/default.conf
RUN chmod +x /docker-entrypoint.d/10-tls-certificate.sh

EXPOSE 8443
