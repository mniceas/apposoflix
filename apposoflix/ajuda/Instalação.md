Baixe os arquivos na página de [releases](https://github.com/mniceas/apposoflix/releases/latest).

## Flatpak (qualquer distribuição)
Já inclui ffmpeg, whisper.cpp (transcrição) e Tesseract (leitura de legenda de imagem). O runtime do KDE vem do Flathub.
```
flatpak install --user ApposoFlix-0.6.1.flatpak
```
O Flatpak enxerga a sua pasta pessoal, `/mnt`, `/media` e `/run/media`. Vídeos em outros lugares não aparecem para ele.

## RPM (Fedora)
```
sudo dnf install ./apposoflix-0.6.1-1.fc45.noarch.rpm ./apposoflix-whisper-1.9.6-1.fc45.x86_64.rpm
```
O segundo pacote, `apposoflix-whisper`, é opcional: só serve para **gerar legenda pelo áudio**. Sem ele, o resto funciona igual.

## Opcionais
| Para | O que precisa |
|---|---|
| Traduzir legendas | [Ollama](https://ollama.com) instalado e rodando. O modelo se instala por botão em *Configurações → Tradução e transcrição* (3,3 GB) |
| Gerar legenda pelo áudio | Modelo de 1,6 GB, baixado na primeira vez. Placa de vídeo com Vulkan é bem mais rápida |
| Pôster, sinopse e nomes certos | Chave grátis do [TMDB](https://www.themoviedb.org/settings/api) |
| Buscar legendas na internet | Chave grátis do [OpenSubtitles](https://www.opensubtitles.com/consumers) |

A transcrição pede um processador com AVX2 (a maioria desde 2013).

Em **Configurações → Status** dá para ver o que já está pronto.

## Conferir o download
Cada release traz a soma SHA-256 dos arquivos. Compare com `sha256sum nome-do-arquivo`.

Para rodar do código-fonte, veja [[Desenvolvimento]].
