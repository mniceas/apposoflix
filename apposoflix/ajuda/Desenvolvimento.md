## Rodar do código-fonte
```
sudo dnf install ffmpeg python3-pyside6 python3-numpy tesseract-libs tesseract-langpack-eng
git clone https://github.com/mniceas/apposoflix
cd apposoflix
python3 -m apposoflix [pasta]
```

## Testes
```
python3 -m unittest discover -s tests -t .
```
Os testes criam vídeos sintéticos com o ffmpeg; nenhum arquivo seu é usado.

## Gerar os pacotes
`tools/empacotar.sh [rpm|whisper|flatpak|tudo]` grava em `dist/`.

| Pacote | Receita | Precisa de |
|---|---|---|
| RPM do app | `packaging/apposoflix.spec` | `rpm-build` |
| RPM da transcrição (só o `whisper-cli`, com Vulkan) | `packaging/apposoflix-whisper.spec` | `rpm-build` |
| Flatpak | `packaging/io.github.mniceas.ApposoFlix.yml` | `flatpak-builder` |

## Licenças de terceiros
O ApposoFlix é [GPL-3.0](https://github.com/mniceas/apposoflix/blob/main/LICENSE) (somente a versão 3). O Flatpak inclui, entre outros:

| Programa | Licença |
|---|---|
| [ffmpeg](https://ffmpeg.org) | GPL |
| [Qt/PySide6](https://www.qt.io) | LGPL |
| [SVT-AV1](https://gitlab.com/AOMediaCodec/SVT-AV1) | BSD |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | MIT |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) | Apache 2.0 |
| [Leptonica](https://github.com/DanBloomberg/leptonica) | BSD |
| [NumPy](https://numpy.org) | BSD |

O endereço e a versão do código de cada programa compilado no pacote estão na [receita do Flatpak](https://github.com/mniceas/apposoflix/blob/main/packaging/io.github.mniceas.ApposoFlix.yml).
