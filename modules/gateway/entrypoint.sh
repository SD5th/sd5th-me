#!/bin/sh
set -eu

mkdir -p /data /config
chown -R "${PUID}:${PGID}" /data /config

exec setpriv --reuid="${PUID}" --regid="${PGID}" --clear-groups --inh-caps=-all "$@"
