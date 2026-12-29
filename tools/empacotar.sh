#!/bin/bash
# Gera os pacotes em dist/:  tools/empacotar.sh [rpm|whisper|flatpak|tudo]
set -euo pipefail
cd "$(dirname "$0")/.."
ALVO=${1:-tudo}
VERSAO=$(python3 -c 'import apposoflix; print(apposoflix.__version__)')
APP=io.github.mniceas.ApposoFlix
REPO_URL=https://mniceas.github.io/apposoflix-flatpak/   # de onde o app instalado se atualiza (tools/publicar_flatpak.sh)
CHAVE="${APPOSOFLIX_CHAVE:-$HOME/.local/share/apposoflix-assinatura}"   # chave privada: nunca no git; guardar uma cópia
mkdir -p dist

arquivos() {  # o que vai para o pacote (sem notas locais, testes de mídia e saídas)
    printf '%s\n' apposoflix data icons/apposoflix.svg icons/png packaging tests tools pyproject.toml README.md LICENSE
}

rpm_() {
    local top="$PWD/build/rpmbuild" nome="apposoflix-$VERSAO"
    rm -rf "$top"; mkdir -p "$top"/{SOURCES,SPECS}
    tar --exclude='__pycache__' --exclude='tests/_media' --transform "s|^|$nome/|" \
        -czf "$top/SOURCES/$nome.tar.gz" $(arquivos)
    # pykakasi (Source1): baixado uma vez para build/fontes e conferido pelo SHA-256 do PyPI
    local url whl
    url=$(sed -n 's/^Source1: *//p' packaging/apposoflix.spec)
    whl="build/fontes/${url##*/}"
    [ -f "$whl" ] || { mkdir -p build/fontes; curl -fL -o "$whl" "$url"; }
    echo "26d21b090048ff45c6a4d8e962426b7951767216008ec30358e8a9d74af77f29  $whl" | sha256sum -c --quiet
    cp "$whl" "$top/SOURCES/"
    sed "s/^Version:.*/Version:        $VERSAO/" packaging/apposoflix.spec > "$top/SPECS/apposoflix.spec"
    rpmbuild --define "_topdir $top" -ba "$top/SPECS/apposoflix.spec"
    cp "$top"/RPMS/noarch/*.rpm "$top"/SRPMS/*.src.rpm dist/
}

whisper_() {  # RPM só com o whisper-cli; muda raramente
    local top="$PWD/build/rpmbuild-whisper" spec=packaging/apposoflix-whisper.spec tag src
    tag=$(sed -n 's/^%global tag //p' $spec)
    src="$top/SOURCES/whisper.cpp-${tag#v}.tar.gz"
    rm -rf "$top"; mkdir -p "$top/SOURCES"
    if git -C build/whisper.cpp rev-parse -q --verify "$tag^{commit}" >/dev/null 2>&1; then
        git -C build/whisper.cpp archive --prefix="whisper.cpp-${tag#v}/" -o "$src" "$tag"
    else
        curl -fL -o "$src" "https://github.com/ggml-org/whisper.cpp/archive/$tag/whisper.cpp-${tag#v}.tar.gz"
    fi
    rpmbuild --define "_topdir $top" -ba $spec
    find "$top/RPMS" "$top/SRPMS" -name '*.rpm' ! -name '*debug*' -exec cp {} dist/ \;
}

flatpak_() {
    [ -d "$CHAVE" ] || { echo "falta a chave de assinatura em $CHAVE: sem ela, quem já tem o app não consegue atualizar" >&2; exit 1; }
    local id
    id=$(gpg --show-keys --with-colons packaging/apposoflix-flatpak.gpg | awk -F: '/^fpr/{print $10; exit}')
    flatpak-builder --user --force-clean --repo=build/repo --gpg-sign="$id" --gpg-homedir="$CHAVE" --install-deps-from=flathub \
        build/flatpak packaging/$APP.yml
    # o pacote sai do repositório de atualizações (montado aqui, sem enviar): com o mesmo commit do publicado, o Discover não
    # oferece "atualizar" para a versão que a pessoa acabou de instalar
    tools/publicar_flatpak.sh
    # --repo-url liga o app instalado ao repositório (também o de quem instala por cima de uma versão antiga)
    flatpak build-bundle --repo-url="$REPO_URL" --gpg-keys=packaging/apposoflix-flatpak.gpg \
        --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
        build/pages "dist/ApposoFlix-$VERSAO.flatpak" $APP
    ostree --repo=build/pages rev-parse "app/$APP/$(uname -m)/master" > "dist/ApposoFlix-$VERSAO.flatpak.commit"
}

case "$ALVO" in
    rpm) rpm_ ;;
    whisper) whisper_ ;;
    flatpak) flatpak_ ;;
    tudo) rpm_; whisper_; flatpak_ ;;
    *) echo "uso: $0 [rpm|whisper|flatpak|tudo]"; exit 1 ;;
esac
ls -lh dist/
