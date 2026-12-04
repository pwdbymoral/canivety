#!/usr/bin/env bash
# Gera o catálogo de traduções: po/canivety.pot a partir do código,
# atualiza cada po/<idioma>.po e compila locale/<idioma>/LC_MESSAGES/canivety.mo.
set -eu

cd "$(dirname "$0")/.."

mkdir -p po
xgettext --from-code=UTF-8 --language=Python --keyword=_ --package-name=canivety \
    -o po/canivety.pot canivety.py comum.py modulos/*.py modulos/wolf/__init__.py
echo "Gerado: po/canivety.pot"

for po in po/*.po; do
    # Sem arquivos .po ainda, o padrão não casa e o laço não faz nada.
    [ -e "$po" ] || continue
    idioma=$(basename "$po" .po)
    msgmerge --update --backup=none "$po" po/canivety.pot
    mkdir -p "locale/$idioma/LC_MESSAGES"
    msgfmt -o "locale/$idioma/LC_MESSAGES/canivety.mo" "$po"
    echo "Compilado: locale/$idioma/LC_MESSAGES/canivety.mo"
done
