#!/usr/bin/env bash
# Запуск плейбуков с локальными настройками и секретами из deploy/.env.
set -euo pipefail

cd "$(dirname "$0")"

if [[ ! -f .env ]]; then
  echo "error: deploy/.env отсутствует; выполните make sync-env" >&2
  exit 1
fi

set -a
source .env
set +a

usage() {
  echo "usage: $0 <create-worker|bootstrap|deploy-up|deploy-build|deploy-down|deploy-sh|backup-restore> [ansible-playbook args...]" >&2
  exit 1
}

[[ $# -ge 1 ]] || usage
playbook="$1"
shift
case "$playbook" in
  create-worker | bootstrap | deploy-up | deploy-build | deploy-down | deploy-sh | backup-restore) ;;
  *) usage ;;
esac

require() {
  local name
  for name in "$@"; do
    if [[ -z "${!name:-}" ]]; then
      echo "error: переменная $name отсутствует в deploy/.env (выполните make sync-env)" >&2
      exit 1
    fi
    if [[ "${!name}" == FROM_INFISICAL ]]; then
      echo "error: переменная $name не заполнена в deploy/.env (выполните make sync-env)" >&2
      exit 1
    fi
  done
}

require VPS_HOST
export ANSIBLE_CONFIG="$PWD/ansible.cfg"
mkdir -p logs

if [[ "$playbook" == create-worker ]]; then
  require ROOT_PASSWORD ANSIBLE_WORKER_SSH_PUBLIC_KEY
  exec ansible-playbook -i "${VPS_HOST}," playbooks/create-worker.yml "$@"
fi

require ANSIBLE_WORKER_SSH_PRIVATE_KEY
if [[ "$playbook" == bootstrap ]]; then
  require ADMIN_PASSWORD ADMIN_SSH_PUBLIC_KEY ANSIBLE_WORKER_SSH_PUBLIC_KEY \
    DEPLOY_REPO_SSH_PRIVATE_KEY DEPLOY_REPO_URL DEPLOY_REPO_KEY_PATH \
    DEPLOY_APP_DIR DEPLOY_ANSIBLE_BECOME_USER
else
  if grep -q '=FROM_INFISICAL$' .env; then
    echo "error: deploy/.env contains unfilled Infisical values; fill them and rerun make sync-env" >&2
    exit 1
  fi
  require DEPLOY_ANSIBLE_USER DEPLOY_ANSIBLE_BECOME DEPLOY_ANSIBLE_BECOME_USER \
    DEPLOY_APP_DIR DEPLOY_APP_CORE_DIR DEPLOY_REPO_KEY_PATH DEPLOY_APP_SECRET_KEYS
fi

# ansible требует файл ключа: кладём его в tmpfs и удаляем при выходе
tmp="$(mktemp -d "${XDG_RUNTIME_DIR:-/dev/shm}/sd5th-me.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT

# ANSIBLE_WORKER_SSH_PRIVATE_KEY хранится в Infisical в base64
printf '%s' "$ANSIBLE_WORKER_SSH_PRIVATE_KEY" | base64 -d > "$tmp/ansible-worker.key"
chmod 600 "$tmp/ansible-worker.key"

export ANSIBLE_WORKER_KEY_FILE="$tmp/ansible-worker.key"
if [[ "$playbook" == bootstrap ]]; then
  ansible-playbook -i "${VPS_HOST}," playbooks/bootstrap.yml "$@"
  exit 0
fi

# Keep generated Ansible variables, including app secrets, only in tmpfs.
python3 - "$tmp/deploy-vars.json" <<'PY'
import json
import os
import sys

become = os.environ["DEPLOY_ANSIBLE_BECOME"].lower()
if become not in {"true", "false"}:
    raise SystemExit("DEPLOY_ANSIBLE_BECOME must be true or false")

secret_names = os.environ["DEPLOY_APP_SECRET_KEYS"].split()
variables = {
    "ansible_user": os.environ["DEPLOY_ANSIBLE_USER"],
    "ansible_become": become == "true",
    "ansible_become_user": os.environ["DEPLOY_ANSIBLE_BECOME_USER"],
    "ansible_ssh_private_key_file": os.environ["ANSIBLE_WORKER_KEY_FILE"],
    "app_dir": os.environ["DEPLOY_APP_DIR"],
    "app_core_dir": os.environ["DEPLOY_APP_CORE_DIR"],
    "repo_key_path": os.environ["DEPLOY_REPO_KEY_PATH"],
    "app_secrets": {name: os.environ.get(name, "") for name in secret_names},
}
with open(sys.argv[1], "w", encoding="utf-8") as config:
    json.dump(variables, config)
os.chmod(sys.argv[1], 0o600)
PY

ansible-playbook -i "${VPS_HOST}," "playbooks/$playbook.yml" \
  -e "@$tmp/deploy-vars.json" "$@"
