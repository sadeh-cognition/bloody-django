#!/usr/bin/env bash
# A loopback-only demo. Repeated starts keep database state.
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")/../framework"
# A checkout can contain an ignored executable from an older commit. Let
# Blood's cache decide what to rebuild. A standalone archive ships its binary.
if [[ -e ../.git || ! -x ./polls ]]; then
    blood pkg fetch
    blood build --frozen -o polls
fi
root="${XDG_STATE_HOME:-$HOME/.local/state}/briar"
mkdir -p "$root"
database="$root/polls.db"
if [[ ! -e "$database" ]]; then
    ./polls migrate "$database"
    ./polls seed "$database"
fi
if [[ "${1:-}" = "--admin" ]]; then
    read -r -p "New administrator username: " admin
    read -r -s -p "New local password (12 characters minimum): " secret
    printf '\n'
    BRIAR_PASSWORD="$secret" ./polls createsuperuser "$database" "$admin"
    unset secret
fi
printf 'Data stored in %s\n' "$database"
exec ./polls serve "${BRIAR_PORT:-8000}" "$database"
