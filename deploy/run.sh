#!/usr/bin/env bash
# Запуск плейбуков. Переменные окружения должны прийти из Infisical.
set -euo pipefail

cd "$(dirname "$0")"

usage() {
  echo "usage: $0 <bootstrap|deploy-clone|deploy-start|deploy-build|deploy-stop|deploy-sh> [ansible-playbook args...]" >&2
  exit 1
}

[[ $# -ge 1 ]] || usage
playbook="$1"
shift
case "$playbook" in
  bootstrap | deploy-clone | deploy-start | deploy-build | deploy-stop | deploy-sh) ;;
  *) usage ;;
esac

require() {
  local name
  for name in "$@"; do
    if [[ -z "${!name:-}" ]]; then
      echo "error: переменная $name не задана (проверьте Infisical)" >&2
      exit 1
    fi
  done
}

require VPS_HOST ROOT_PASSWORD ADMIN_PASSWORD ANSIBLE_WORKER_SSH_PUBLIC_KEY ANSIBLE_WORKER_SSH_PRIVATE_KEY DEPLOY_REPO_SSH_PRIVATE_KEY ADMIN_SSH_PUBLIC_KEY

# ansible требует файл ключа: кладём его в tmpfs и удаляем при выходе
tmp="$(mktemp -d "${XDG_RUNTIME_DIR:-/dev/shm}/sd5th-me.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT

# ANSIBLE_WORKER_SSH_PRIVATE_KEY хранится в Infisical в base64
printf '%s' "$ANSIBLE_WORKER_SSH_PRIVATE_KEY" | base64 -d > "$tmp/ansible-worker.key"
chmod 600 "$tmp/ansible-worker.key"

export ANSIBLE_WORKER_KEY_FILE="$tmp/ansible-worker.key"
export ANSIBLE_CONFIG="$PWD/ansible.cfg"
mkdir -p logs

# Повторный bootstrap идёт через ansible-worker.
# Root-плейбук запускается только для первичной настройки, пока worker недоступен.
if [[ "$playbook" == bootstrap ]]; then
  if ansible -i "${VPS_HOST}," all -m ansible.builtin.ping \
    -e ansible_user=ansible-worker \
    -e "ansible_ssh_private_key_file=$tmp/ansible-worker.key" \
    >/dev/null 2>&1; then
    exec ansible-playbook -i "${VPS_HOST}," playbooks/bootstrap-worker.yml "$@"
  fi

  ansible-playbook -i "${VPS_HOST}," playbooks/bootstrap.yml "$@"
  exec ansible-playbook -i "${VPS_HOST}," playbooks/bootstrap-worker.yml "$@"
fi

exec ansible-playbook -i "${VPS_HOST}," "playbooks/$playbook.yml" "$@"
