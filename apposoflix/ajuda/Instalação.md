Baixe os arquivos na página de [releases](https://github.com/mniceas/apposoflix/releases/latest).

## Flatpak (qualquer distribuição)
Já inclui ffmpeg, whisper.cpp (transcrição) e Tesseract (leitura de legenda de imagem). O runtime do KDE vem do Flathub.
```
flatpak install --user --from https://mniceas.github.io/apposoflix-flatpak/ApposoFlix.flatpakref
```
Assim, a loja do sistema (como o Discover) mostra a logo e o número das versões. Se preferir baixar o arquivo da release:
```
flatpak install --user ApposoFlix-0.7.1.flatpak
```
O Flatpak enxerga a sua pasta pessoal, `/mnt`, `/media` e `/run/media`. Vídeos em outros lugares não aparecem para ele.

## RPM (Fedora)
```
sudo dnf install ./apposoflix-0.7.1-1.fc45.noarch.rpm ./apposoflix-whisper-1.9.6-1.fc45.x86_64.rpm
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
Toda vez que abre, o app pergunta ao GitHub, em segundo plano, se há uma versão nova. Achando, o botão **Procurar atualização** (no canto direito da barra de cima, ao lado da *Versão atual*) vira **Atualizar para a X**, pintado de verde. Clicado, ele abre ali mesmo um painel com as novidades; dá para fechar o painel e continuar usando o app enquanto baixa. Nada é baixado sem você pedir. Clicado sem versão nova, ele confere na hora, e *Configurações → Geral* desliga a conferência ao abrir.

Em **Atualizar agora**, o app baixa o pacote do seu jeito de instalar e confere a soma SHA-256 da release:
- **Flatpak**: baixa e instala ali mesmo, e o botão vira **Reiniciar o aplicativo**. Quem instala é o sistema, que confere a assinatura; na primeira vez, ele pergunta se o app pode se atualizar (é só confirmar). O Discover também passa a avisar das versões novas;
- **RPM**: instala com o dnf, e o sistema pede a senha de administrador;
- **código-fonte**: `git pull`.

### Instalei a versão nova e o app continua na antiga
Acontece ao vir da 0.6.4, 0.6.5 ou 0.6.6 pelo Flatpak: essas versões abrem o Discover, e ele não atualiza um app que já estava instalado por pacote. Só desta vez, com o pacote em *Downloads*, cole no terminal (as configurações ficam; se avisar que a cópia do sistema não está instalada, tudo bem):

    flatpak install --user -y ~/Downloads/ApposoFlix-*.flatpak
    flatpak uninstall --system -y io.github.mniceas.ApposoFlix

Se houver mais de um pacote do ApposoFlix em *Downloads*, escreva o nome do mais novo. Depois disso, o app se atualiza sozinho.

### O Discover mostra um ícone genérico e "master" no lugar da versão
Acontece com quem instalou pelo arquivo `.flatpak`: o sistema não baixa a lista de informações do app. Para ligar, uma vez só, cole no terminal e abra o Discover de novo:

    flatpak remote-modify --user --enumerate apposoflix-origin
    flatpak update --user --appstream apposoflix-origin

As novidades de cada versão ficam em *Ajuda → Novidades desta versão* e nas [releases](https://github.com/mniceas/apposoflix/releases).

## Conferir o download
Cada release traz a soma SHA-256 dos arquivos. Compare com `sha256sum nome-do-arquivo`.

Para rodar do código-fonte, veja [[Desenvolvimento]].
