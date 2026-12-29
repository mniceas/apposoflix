#!/bin/bash
# Leva apposoflix/ajuda/ para a wiki do GitHub (cópia em build/wiki). Uso: tools/publicar_wiki.sh [--enviar]
# Sem --enviar só mostra o que mudaria. Se alguém editou a wiki pelo site, traga a mudança para apposoflix/ajuda antes.
set -euo pipefail
cd "$(dirname "$0")/.."
W=build/wiki
[ -d $W/.git ] || git clone https://github.com/mniceas/apposoflix.wiki.git $W
git -C $W pull -q --no-edit origin master
TELAS="https://raw.githubusercontent.com/mniceas/apposoflix/main/docs/screenshots"
for f in apposoflix/ajuda/*.md; do
    sed -E "s#\]\(logo\.png\)#](https://raw.githubusercontent.com/mniceas/apposoflix/main/icons/png/128x128/apposoflix.png)#; s#\]\(([a-z]+)\.jpg\)#](${TELAS}/\1.png)#g" "$f" > "$W/$(basename "$f")"
done
# páginas em inglês: a inicial vira English.md, e as telas em inglês ficam em docs/screenshots/en
for f in apposoflix/ajuda/en/*.md; do
    n=$(basename "$f"); [ "$n" = Home.md ] && n=English.md
    sed -E "s#\]\(logo\.png\)#](https://raw.githubusercontent.com/mniceas/apposoflix/main/icons/png/128x128/apposoflix.png)#; s#\]\(([a-z]+)\.jpg\)#](${TELAS}/en/\1.png)#g" "$f" > "$W/$n"
done
rm -f "$W/Organizar-para-o-Jellyfin.md"       # virou Organizar-a-biblioteca na 0.6.1
git -C $W add -A
git -C $W --no-pager diff --cached --stat
if [ "${1:-}" = --enviar ]; then
    git -C $W diff --cached --quiet || git -C $W commit -qm "Wiki: $(python3 -c 'import apposoflix; print(apposoflix.__version__)')"
    git -C $W push origin master
fi
