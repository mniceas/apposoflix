Baixe os arquivos na página de [releases](https://github.com/mniceas/apposoflix/releases/latest).

## Flatpak (qualquer distribuição)
Já inclui ffmpeg, whisper.cpp (transcrição) e Tesseract (leitura de legenda de imagem). O runtime do KDE vem do Flathub.
```
flatpak install --user ApposoFlix-0.6.6.flatpak
```
O Flatpak enxerga a sua pasta pessoal, `/mnt`, `/media` e `/run/media`. Vídeos em outros lugares não aparecem para ele.

## RPM (Fedora)
```
sudo dnf install ./apposoflix-0.6.6-1.fc45.noarch.rpm ./apposoflix-whisper-1.9.6-1.fc45.x86_64.rpm
```
O segundo pacote, `apposoflix-whisper`, é opcional: só serve para **gerar legenda pelo áudio**. Sem ele, o resto funciona igual.

## Opcionais
| Para | O que precisa |
|---|---|
| Traduzir legendas | [Ollama](https://ollama.com) instalado e rodando. O modelo se instala por botão em *Configurações → Tradução e transcrição* (3,3 GB) |
| Gerar legenda pelo áudio | Modelo de 1,6 GB, baixado na primeira vez. Placa de vídeo com Vulkan é bem mais rápida |
| Pôster, sinopse e nomes certos | Chave grátis do [TMDB](https://www.themoviedb.org/settings/api) |
| Buscar legendas na internet | Chave grátis do [OpenSubtitles](https://www.opensubtitles.com/consumers) e, opcional, do [SubDL](https://subdl.com) |

A transcrição pede um processador com AVX2 (a maioria desde 2013).

Em **Configurações → Status** dá para ver o que já está pronto.

## Atualizar
Toda vez que abre, o app pergunta ao GitHub, em segundo plano, se há uma versão nova. Achando, o botão **Procurar atualização** (no canto direito da barra de cima, ao lado da *Versão atual*) vira **Atualizar para a X**, em verde, e mostra as novidades. Nada é baixado sem você pedir. Clicado sem versão nova, ele confere na hora, e *Configurações → Geral* desliga a conferência ao abrir.

Em **Atualizar agora**, o app baixa o pacote do seu jeito de instalar e confere a soma SHA-256 da release:
- **Flatpak**: o pacote vai para *Downloads* e abre no instalador do sistema (Discover); é só clicar em *Instalar*. O Flatpak não se reinstala sozinho de dentro da caixa de proteção, e o app não pede permissão para isso;
- **RPM**: instala com o dnf, e o sistema pede a senha de administrador;
- **código-fonte**: `git pull`.

Depois, feche e abra o app. As novidades de cada versão ficam em *Ajuda → Novidades desta versão* e nas [releases](https://github.com/mniceas/apposoflix/releases).

## Conferir o download
Cada release traz a soma SHA-256 dos arquivos. Compare com `sha256sum nome-do-arquivo`.

Para rodar do código-fonte, veja [[Desenvolvimento]].
