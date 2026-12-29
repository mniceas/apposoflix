## Running from the source code
```
sudo dnf install ffmpeg python3-pyside6 python3-numpy tesseract-libs tesseract-langpack-eng
git clone https://github.com/mniceas/apposoflix
cd apposoflix
python3 -m apposoflix [folder]
```

## Tests
```
python3 -m unittest discover -s tests -t .
```
The tests create synthetic videos with ffmpeg; none of your files is used.

## Translating the app
The source texts are in Portuguese, and `apposoflix/idiomas/en.json` holds the English ones. `python3 tools/textos.py en` lists what is missing. `APPOSOFLIX_LANG=en python3 -m apposoflix` opens the app in English on any system. The pages of this documentation are in `apposoflix/ajuda/en`.

## Building the packages
`tools/empacotar.sh [rpm|whisper|flatpak|tudo]` writes to `dist/`.

| Package | Recipe | Needs |
|---|---|---|
| App RPM | `packaging/apposoflix.spec` | `rpm-build` |
| Transcription RPM (just `whisper-cli`, with Vulkan) | `packaging/apposoflix-whisper.spec` | `rpm-build` |
| Flatpak | `packaging/io.github.mniceas.ApposoFlix.yml` | `flatpak-builder` |

## Third-party licenses
ApposoFlix is [GPL-3.0](https://github.com/mniceas/apposoflix/blob/main/LICENSE) (version 3 only). The Flatpak includes, among others:

| Program | License |
|---|---|
| [ffmpeg](https://ffmpeg.org) | GPL |
| [Qt/PySide6](https://www.qt.io) | LGPL |
| [SVT-AV1](https://gitlab.com/AOMediaCodec/SVT-AV1) | BSD |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | MIT |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) | Apache 2.0 |
| [Leptonica](https://github.com/DanBloomberg/leptonica) | BSD |
| [NumPy](https://numpy.org) | BSD |

The address and version of the source code of each program compiled into the package are in the [Flatpak recipe](https://github.com/mniceas/apposoflix/blob/main/packaging/io.github.mniceas.ApposoFlix.yml).
