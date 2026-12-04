#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
    echo 'Execute este instalador como root.' >&2
    exit 1
fi

source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source_file="$source_dir/wolf.container.d/50-api-socket.conf"
target_file=/etc/containers/systemd/wolf.container.d/50-api-socket.conf

if [[ -e "$target_file" ]]; then
    if cmp -s "$source_file" "$target_file"; then
        echo 'A configuração do socket já está instalada.'
        exit 0
    fi
    echo "Já existe uma configuração diferente em $target_file; não sobrescrevi." >&2
    exit 1
fi

install -D -o root -g root -m 0644 "$source_file" "$target_file"
if ! systemctl daemon-reload || ! systemctl restart wolf.service || ! systemctl is-active --quiet wolf.service; then
    rm -f "$target_file"
    systemctl daemon-reload || true
    systemctl restart wolf.service || true
    echo 'A ativação falhou; removi o drop-in e tentei restaurar o serviço anterior.' >&2
    exit 1
fi

echo 'Socket Unix local do Wolf ativado e serviço reiniciado.'
