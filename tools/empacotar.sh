#!/bin/bash
# Gera os pacotes em dist/:  tools/empacotar.sh [rpm|flatpak|tudo]
set -euo pipefail
cd "$(dirname "$0")/.."
ALVO=${1:-tudo}
VERSAO=$(python3 -c 'import apposoflix; print(apposoflix.__version__)')
APP=io.github.mniceas.ApposoFlix
mkdir -p dist

arquivos() {  # o que vai para o pacote (sem notas locais, testes de mídia e saídas)
    printf '%s\n' apposoflix data icons/apposoflix.svg icons/png packaging tests tools pyproject.toml README.md LICENSE
}

rpm_() {
    local top="$PWD/build/rpmbuild" nome="apposoflix-$VERSAO"
    rm -rf "$top"; mkdir -p "$top"/{SOURCES,SPECS}
    tar --exclude='__pycache__' --exclude='tests/_media' --transform "s|^|$nome/|" \
        -czf "$top/SOURCES/$nome.tar.gz" $(arquivos)
    sed "s/^Version:.*/Version:        $VERSAO/" packaging/apposoflix.spec > "$top/SPECS/apposoflix.spec"
    rpmbuild --define "_topdir $top" -ba "$top/SPECS/apposoflix.spec"
    cp "$top"/RPMS/noarch/*.rpm "$top"/SRPMS/*.src.rpm dist/
}

flatpak_() {
    flatpak-builder --user --force-clean --repo=build/repo --install-deps-from=flathub \
        build/flatpak packaging/$APP.yml
    flatpak build-bundle --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
        build/repo "dist/ApposoFlix-$VERSAO.flatpak" $APP
}

case "$ALVO" in
    rpm) rpm_ ;;
    flatpak) flatpak_ ;;
    tudo) rpm_; flatpak_ ;;
    *) echo "uso: $0 [rpm|flatpak|tudo]"; exit 1 ;;
esac
ls -lh dist/
