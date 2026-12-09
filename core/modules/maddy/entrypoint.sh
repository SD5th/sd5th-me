#!/bin/sh
set -eu

if [ -z "${MADDY_ME_PASSWORD:-}" ]; then
  echo "MADDY_ME_PASSWORD is required" >&2
  exit 1
fi

mailbox="me@${MADDY_DOMAIN}"

if ! maddy -config /config/maddy.conf creds list | grep -Fxq "$mailbox"; then
  printf '%s\n%s\n' "$MADDY_ME_PASSWORD" "$MADDY_ME_PASSWORD" \
    | maddy -config /config/maddy.conf creds create "$mailbox"
fi

if ! maddy -config /config/maddy.conf imap-acct list | grep -Fxq "$mailbox"; then
  maddy -config /config/maddy.conf imap-acct create "$mailbox"
fi

exec /bin/maddy -config /config/maddy.conf run
