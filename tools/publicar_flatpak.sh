#!/bin/bash
# Repositório Flatpak de onde o app instalado se atualiza (GitHub Pages de mniceas/apposoflix-flatpak).
# Quem monta é "tools/empacotar.sh flatpak"; depois, para publicar:  tools/publicar_flatpak.sh --enviar
# Sem --enviar, só monta em build/pages (conteúdo igual ao último = nenhum commit novo: o pacote de dist/ continua valendo). Guarda as últimas versões e um só commit no git (o repositório não cresce).
set -euo pipefail
cd "$(dirname "$0")/.."
REF="app/io.github.mniceas.ApposoFlix/$(uname -m)/master"
CHAVE="${APPOSOFLIX_CHAVE:-$HOME/.local/share/apposoflix-assinatura}"
ID=$(gpg --show-keys --with-colons packaging/apposoflix-flatpak.gpg | awk -F: '/^fpr/{print $10; exit}')
VERSAO=$(python3 -c 'import apposoflix; print(apposoflix.__version__)')
PAGES=build/pages
URL=https://mniceas.github.io/apposoflix-flatpak/
[ -d "$PAGES/objects" ] || { mkdir -p "$PAGES"; ostree --repo="$PAGES" init --mode=archive-z2; }
flatpak build-commit-from --src-repo=build/repo --src-ref="$REF" --subject="ApposoFlix $VERSAO" \
    --gpg-sign="$ID" --gpg-homedir="$CHAVE" "$PAGES" "$REF"
flatpak build-update-repo --title=ApposoFlix --gpg-sign="$ID" --gpg-homedir="$CHAVE" --prune --prune-depth=2 "$PAGES"
touch "$PAGES/.nojekyll"
# instalar direto daqui: diferente do pacote .flatpak, o Discover passa a mostrar a logo e o número das versões
cat > "$PAGES/ApposoFlix.flatpakref" <<FIM
[Flatpak Ref]
Title=ApposoFlix
Name=io.github.mniceas.ApposoFlix
Branch=master
Url=$URL
SuggestRemoteName=apposoflix
Homepage=https://github.com/mniceas/apposoflix
IsRuntime=false
RuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo
GPGKey=$(base64 -w0 packaging/apposoflix-flatpak.gpg)
FIM
du -sh "$PAGES"
maior=$(find "$PAGES" -type f -size +95M | head -1)
[ -z "$maior" ] || { echo "o GitHub não aceita arquivos de mais de 100 MB: $maior" >&2; exit 1; }
if [ "${1:-}" = --enviar ]; then
    pacote="dist/ApposoFlix-$VERSAO.flatpak"      # publicar um pacote de outro commit traria de volta a atualização falsa
    grep -qaF "$(ostree --repo="$PAGES" rev-parse "$REF")" "$pacote.commit" 2>/dev/null \
        || { echo "$pacote não é deste commit: rode tools/empacotar.sh flatpak de novo" >&2; exit 1; }
    rm -rf "$PAGES/.git"
    git -C "$PAGES" init -q -b main
    git -C "$PAGES" config user.name "$(git config user.name)"
    git -C "$PAGES" config user.email "$(git config user.email)"
    git -C "$PAGES" add -A
    git -C "$PAGES" commit -q -m "ApposoFlix $VERSAO"
    git -C "$PAGES" push -q -f https://github.com/mniceas/apposoflix-flatpak.git main
fi
