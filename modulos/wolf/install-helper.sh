#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
    echo 'Execute este instalador com sudo.' >&2
    exit 1
fi

source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
install -D -o root -g root -m 0755 "$source_dir/helper.py" /usr/libexec/wolf-gnome-gui-helper
install -D -o root -g root -m 0644 "$source_dir/org.wolfgnome.gui.helper.policy" /usr/share/polkit-1/actions/org.wolfgnome.gui.helper.policy
echo 'Helper e política Polkit instalados. Nenhuma configuração do Wolf ou socket foi alterada.'
