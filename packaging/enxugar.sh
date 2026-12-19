#!/bin/sh
# Roda no fim da construção do Flatpak: tira o que vem de carona no pacote base do PySide (e do whisper.cpp) e o
# ApposoFlix não usa. Se o app passar a usar outro módulo do Qt, acrescentar em MODULOS.
set -eu
MODULOS='Core|Gui|Widgets|DBus'
S=$(echo /app/lib/python3*/site-packages)

# navegador embutido (QtWebEngine), seus dicionários e traduções
rm -rf /app/qtwebengine_dictionaries /app/resources /app/translations/qtwebengine_locales /app/lib/qml
rm -f /app/bin/QtWebEngineProcess /app/lib/libexec/webenginedriver /app/lib/libexec/QtWebEngineProcess
rm -f /app/lib/*/libQt6WebEngine* /app/lib/*/libQt6Pdf* /app/lib/*/libQt6WebView*
rm -f /app/lib/libQt6WebEngine* /app/lib/libQt6Pdf* /app/lib/libQt6WebView*

# ferramentas de programação
rm -rf /app/mkspecs /app/include /app/lib/sbom
rm -f /app/lib/libLLVM* /app/lib/libclang* /app/bin/shiboken6*
rm -rf "$S"/shiboken6_generator* "$S"/OpenGL "$S"/pyopengl* "$S"/patchelf* "$S"/distro "$S"/distro-* "$S"/pyproject_hooks*
find "$S/numpy" -type d \( -name tests -o -name include \) -prune -exec rm -rf {} +

# do PySide, só os módulos usados
cd "$S/PySide6"
rm -rf Qt include typesystems glue
find . -maxdepth 1 -type f | grep -vE "^\./(Qt($MODULOS)\.abi3\.so|_.*\.py|lib.*\.so.*)$" | while read -r f; do rm -f "$f"; done

# programas do whisper.cpp que o app não chama
rm -f /app/bin/parakeet-* /app/bin/whisper-server /app/lib/libparakeet*

rm -f /app/enxugar.sh
