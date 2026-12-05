FROM caddy:2-builder AS builder
RUN xcaddy build --with github.com/caddy-dns/acmedns

FROM caddy:2
COPY --from=builder /usr/bin/caddy /usr/bin/caddy
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh \
	&& apk add --no-cache libcap util-linux \
	&& setcap cap_net_bind_service=+ep /usr/bin/caddy
ENTRYPOINT ["/entrypoint.sh"]
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
