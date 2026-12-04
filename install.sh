#!/usr/bin/env bash
# Instala o Canivety para o usuário atual, sem sudo.
# Uso: ./install.sh [--desinstalar | --ajuda]
#      PREFIX=/algum/lugar ./install.sh   (padrão: ~/.local)
set -eu

AQUI=$(cd "$(dirname "$0")" && pwd)
PREFIX=${PREFIX:-$HOME/.local}
DEST="$PREFIX/share/canivety"
BIN="$PREFIX/bin/canivety"
APP_ID=local.moralzin.Canivety
DESKTOP="$PREFIX/share/applications/$APP_ID.desktop"
ICONE="$PREFIX/share/icons/hicolor/scalable/apps/$APP_ID.svg"
METAINFO="$PREFIX/share/metainfo/$APP_ID.metainfo.xml"

ajuda() {
    cat <<EOF
Uso: ./install.sh [opção]

  (sem opção)      instala o Canivety em \$PREFIX (padrão: $HOME/.local)
  --desinstalar    remove tudo que a instalação colocou
  --ajuda          mostra esta ajuda

A variável PREFIX muda o destino. Exemplo: PREFIX=/tmp/canivety-teste ./install.sh
EOF
}

atualizar_caches() {
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q "$PREFIX/share/applications" 2>/dev/null || true
    fi
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -f -t "$PREFIX/share/icons/hicolor" 2>/dev/null || true
    fi
}

desinstalar() {
    echo "Removendo o Canivety de $PREFIX..."
    rm -f "$BIN" "$DESKTOP" "$ICONE" "$METAINFO"
    rm -rf "$DEST"
    # Caches gerados pelas ferramentas na instalação; são refeitos sozinhos se preciso.
    rm -f "$PREFIX/share/applications/mimeinfo.cache" "$PREFIX/share/icons/hicolor/icon-theme.cache"
    # Apaga as pastas que a instalação criou, só se estiverem vazias.
    rmdir --ignore-fail-on-non-empty "$PREFIX/share/metainfo" 2>/dev/null || true
    rmdir --ignore-fail-on-non-empty "$PREFIX/share/icons/hicolor/scalable/apps" 2>/dev/null || true
    rmdir --ignore-fail-on-non-empty "$PREFIX/share/icons/hicolor/scalable" 2>/dev/null || true
    rmdir --ignore-fail-on-non-empty "$PREFIX/share/icons/hicolor" 2>/dev/null || true
    rmdir --ignore-fail-on-non-empty "$PREFIX/share/icons" 2>/dev/null || true
    rmdir --ignore-fail-on-non-empty "$PREFIX/share/applications" 2>/dev/null || true
    rmdir --ignore-fail-on-non-empty "$DEST" 2>/dev/null || true
    rmdir --ignore-fail-on-non-empty "$PREFIX/bin" 2>/dev/null || true
    rmdir --ignore-fail-on-non-empty "$PREFIX/share" 2>/dev/null || true
    rmdir --ignore-fail-on-non-empty "$PREFIX" 2>/dev/null || true
    atualizar_caches
    echo "Canivety desinstalado."
}

verificar_dependencias() {
    if ! command -v python3 >/dev/null 2>&1; then
        echo "Erro: python3 não encontrado. Instale o Python 3 e tente de novo." >&2
        exit 1
    fi
    if python3 -c 'import gi; gi.require_version("Adw","1")' 2>/dev/null; then
        return
    fi

    echo "Erro: não encontrei GTK 4 e libadwaita para Python (gi com Adw 1)." >&2
    local id="" like=""
    if [ -r /etc/os-release ]; then
        . /etc/os-release
        id=${ID:-}
        like=${ID_LIKE:-}
    fi
    case "$id $like" in
        *fedora*|*nobara*)
            echo "Instale: sudo dnf install python3-gobject gtk4 libadwaita" >&2 ;;
        *debian*|*ubuntu*)
            echo "Instale: sudo apt install python3-gi gir1.2-adw-1" >&2 ;;
        *arch*)
            echo "Instale: sudo pacman -S python-gobject libadwaita" >&2 ;;
        *)
            echo "Distribuição não reconhecida. Instale o pacote de python-gobject (gi), GTK 4 e libadwaita." >&2 ;;
    esac
    exit 1
}

instalar() {
    verificar_dependencias

    echo "Instalando o Canivety em $PREFIX..."
    mkdir -p "$DEST" "$(dirname "$BIN")" "$(dirname "$DESKTOP")" \
        "$(dirname "$ICONE")" "$(dirname "$METAINFO")"

    # Copia o código; remove versões antigas de modulos/ para não sobrar arquivo velho.
    rm -rf "$DEST/modulos"
    cp "$AQUI/canivety.py" "$AQUI/comum.py" "$AQUI/LICENSE" "$DEST/"
    cp -r "$AQUI/modulos" "$DEST/"
    find "$DEST/modulos" -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
    chmod 755 "$DEST/canivety.py"
    if [ -d "$AQUI/locale" ]; then
        rm -rf "$DEST/locale"
        cp -r "$AQUI/locale" "$DEST/"
    fi

    # Wrapper de terminal: o caminho do projeto é fixado na hora da instalação.
    printf '#!/bin/sh\nexec python3 "%s/canivety.py" "$@"\n' "$DEST" > "$BIN"
    chmod 755 "$BIN"

    # O .desktop precisa de caminho absoluto (@DIR@); a pasta com canivety.py serve.
    sed "s|@DIR@|$DEST|g" "$AQUI/local.moralzin.Canivety.desktop" > "$DESKTOP"
    cp "$AQUI/data/icons/hicolor/scalable/apps/$APP_ID.svg" "$ICONE"
    cp "$AQUI/data/$APP_ID.metainfo.xml" "$METAINFO"

    atualizar_caches

    echo "Pronto. Abra pelo menu de aplicativos ou rode: $BIN"
}

case "${1:-}" in
    "")               instalar ;;
    --desinstalar)    desinstalar ;;
    --ajuda|-h)       ajuda ;;
    *)                echo "Opção desconhecida: $1" >&2; ajuda >&2; exit 2 ;;
esac
