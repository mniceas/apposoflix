#!/bin/bash
# Repositório Flatpak de onde o app instalado se atualiza (GitHub Pages de mniceas/apposoflix-flatpak).
# Rodar depois de "tools/empacotar.sh flatpak":  tools/publicar_flatpak.sh [--enviar]
# Sem --enviar, só monta em build/pages. Guarda as últimas versões e um só commit no git (o repositório não cresce).
set -euo pipefail
cd "$(dirname "$0")/.."
REF="app/io.github.mniceas.ApposoFlix/$(uname -m)/master"
CHAVE="${APPOSOFLIX_CHAVE:-$HOME/.local/share/apposoflix-assinatura}"
ID=$(gpg --show-keys --with-colons packaging/apposoflix-flatpak.gpg | awk -F: '/^fpr/{print $10; exit}')
VERSAO=$(python3 -c 'import apposoflix; print(apposoflix.__version__)')
PAGES=build/pages
[ -d "$PAGES/objects" ] || { mkdir -p "$PAGES"; ostree --repo="$PAGES" init --mode=archive-z2; }
flatpak build-commit-from --src-repo=build/repo --src-ref="$REF" --subject="ApposoFlix $VERSAO" \
    --gpg-sign="$ID" --gpg-homedir="$CHAVE" "$PAGES" "$REF"
flatpak build-update-repo --title=ApposoFlix --gpg-sign="$ID" --gpg-homedir="$CHAVE" --prune --prune-depth=2 "$PAGES"
touch "$PAGES/.nojekyll"
du -sh "$PAGES"
maior=$(find "$PAGES" -type f -size +95M | head -1)
[ -z "$maior" ] || { echo "o GitHub não aceita arquivos de mais de 100 MB: $maior" >&2; exit 1; }
if [ "${1:-}" = --enviar ]; then
    rm -rf "$PAGES/.git"
    git -C "$PAGES" init -q -b main
    git -C "$PAGES" config user.name "$(git config user.name)"
    git -C "$PAGES" config user.email "$(git config user.email)"
    git -C "$PAGES" add -A
    git -C "$PAGES" commit -q -m "ApposoFlix $VERSAO"
    git -C "$PAGES" push -q -f https://github.com/mniceas/apposoflix-flatpak.git main
fi
