Name:           apposoflix
Version:        0.7.2
Release:        1%{?dist}
Summary:        Batch subtitle and audio track muxer for MKV/MP4
# o app é GPL-3.0-only; o pykakasi que vai junto é GPL-3.0-or-later
License:        GPL-3.0-only AND GPL-3.0-or-later
URL:            https://github.com/mniceas/apposoflix
Source0:        %{name}-%{version}.tar.gz
# o Fedora não tem pykakasi (nomes japoneses em letras latinas): vai junto, em %{_datadir}/apposoflix/python
Source1:        https://files.pythonhosted.org/packages/0f/e8/11644fe823e05c583b330e9fb81e3e8fc5d079036512a8300fc157be349d/pykakasi-2.3.0-py3-none-any.whl
BuildArch:      noarch

BuildRequires:  python3-devel
BuildRequires:  pyproject-rpm-macros
BuildRequires:  desktop-file-utils
Requires:       python3-pyside6
Requires:       python3-numpy
Requires:       python3-jaconv
Requires:       python3-deprecated
Provides:       bundled(python3dist(pykakasi)) = 2.3.0
# ffmpeg completo (RPM Fusion) ou ffmpeg-free (Fedora); ambos trazem ffmpeg e ffprobe
Requires:       /usr/bin/ffmpeg
Requires:       /usr/bin/ffprobe
Recommends:     glib2
# ler legenda de imagem (PGS de Blu-ray) como texto
Recommends:     tesseract-libs
Recommends:     tesseract-langpack-eng
Recommends:     tesseract-langpack-por
# gerar legenda pelo áudio (whisper-cli)
Recommends:     apposoflix-whisper

%description
Drop a show, movie or anime folder: ApposoFlix matches each subtitle to its video,
sets language/default/forced flags for all videos at once, lets you choose
which audio tracks to keep and writes MKV or MP4 without re-encoding the audio.

%prep
%autosetup

%generate_buildrequires
%pyproject_buildrequires -R

%build
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files apposoflix
install -Dm644 data/io.github.mniceas.ApposoFlix.desktop %{buildroot}%{_datadir}/applications/io.github.mniceas.ApposoFlix.desktop
install -Dm644 icons/apposoflix.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/io.github.mniceas.ApposoFlix.svg
install -Dm644 icons/png/48x48/apposoflix.png %{buildroot}%{_datadir}/icons/hicolor/48x48/apps/io.github.mniceas.ApposoFlix.png
install -Dm644 icons/png/128x128/apposoflix.png %{buildroot}%{_datadir}/icons/hicolor/128x128/apps/io.github.mniceas.ApposoFlix.png
install -Dm644 icons/png/256x256/apposoflix.png %{buildroot}%{_datadir}/icons/hicolor/256x256/apps/io.github.mniceas.ApposoFlix.png
install -Dm644 icons/png/512x512/apposoflix.png %{buildroot}%{_datadir}/icons/hicolor/512x512/apps/io.github.mniceas.ApposoFlix.png
install -Dm644 data/io.github.mniceas.ApposoFlix.metainfo.xml %{buildroot}%{_metainfodir}/io.github.mniceas.ApposoFlix.metainfo.xml
mkdir -p %{buildroot}%{_datadir}/apposoflix/python
%{python3} -m zipfile -e %{SOURCE1} %{buildroot}%{_datadir}/apposoflix/python
%py_byte_compile %{python3} %{buildroot}%{_datadir}/apposoflix/python

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/io.github.mniceas.ApposoFlix.desktop
%{py3_test_envvars} %{python3} -m unittest discover -s tests -t . -k naming

%files -f %{pyproject_files}
%license LICENSE
%doc README.md
%{_bindir}/apposoflix
%{_datadir}/applications/io.github.mniceas.ApposoFlix.desktop
%{_datadir}/icons/hicolor/scalable/apps/io.github.mniceas.ApposoFlix.svg
%{_datadir}/icons/hicolor/*/apps/io.github.mniceas.ApposoFlix.png
%{_metainfodir}/io.github.mniceas.ApposoFlix.metainfo.xml
%{_datadir}/apposoflix/

%changelog
* Wed Dec 30 2026 Matheus Nicéas - 0.7.2-1
- Sincronia de filmes ouvindo só trechos; a medição do tamanho espera as outras tarefas

* Wed Dec 30 2026 Matheus Nicéas - 0.7.1-1
- Tradução também para o inglês; reiniciar abre as mesmas pastas

* Tue Dec 29 2026 Matheus Nicéas - 0.7.0-1
- Interface e ajuda em inglês, seguindo o idioma do sistema

* Tue Dec 29 2026 Matheus Nicéas - 0.6.16-1
- Tamanho estimado da compressão; HDR em 10 bits na placa; Dolby Vision mantido no processador

* Mon Dec 28 2026 Matheus Nicéas - 0.6.15-1
- Editor de falas das legendas

* Mon Dec 28 2026 Matheus Nicéas - 0.6.14-1
- Editor de capítulos; aviso de dublagem; séries baixadas por parte reconhecidas

* Mon Dec 28 2026 Matheus Nicéas - 0.6.13-1
- Histórico com desfazer; capítulos na lista de faixas

* Wed Dec 23 2026 Matheus Nicéas - 0.6.12-1
- Aviso de vídeo novo na pasta de downloads e escolhas de faixas por série

* Wed Dec 23 2026 Matheus Nicéas - 0.6.11-1
- Lista do que falta por problema e código da obra (.nfo) junto do vídeo

* Wed Dec 23 2026 Matheus Nicéas - 0.6.10-1
- Legenda de imagem (PGS) vira texto; leitura também em português
- Opção de compressão AV1 mais rápida

* Wed Dec 23 2026 Matheus Nicéas - 0.6.9-1
- Etiquetas de MKV alteradas no próprio arquivo, sem copiar o vídeo
- Nomes de grupo e de site saem do nome das faixas; pastas abrem mais rápido

* Wed Dec 23 2026 Matheus Nicéas - 0.6.8-1
- Aviso de versão nova logo ao abrir; plano B da atualização do Flatpak sem o Discover

* Wed Dec 23 2026 Matheus Nicéas - 0.6.7-1
- Atualização sem sair do app, num painel junto do botão

* Wed Dec 23 2026 Matheus Nicéas - 0.6.6-1
- Juntar dois vídeos: o outro entra inteiro nas faixas e a imagem se escolhe na lista
- Pasta de dublagens arrastada até as faixas; numeração corrida
- Barra de status e ícone mostram a tarefa em andamento
- Testar um trecho; português do Brasil ou de Portugal; ajustes para telas pequenas

* Wed Dec 23 2026 Matheus Nicéas - 0.6.5-1
- Áudio, legenda ou imagem de outro vídeo, com a sincronia acertada pelo som dos dois
- Aparência: claro, escuro ou pelo horário, 13 esquemas de cores, cor de destaque e estilo dos controles
- Verificar legendas na própria aba; aviso de legenda com tradução ruim
- Avisos dentro da janela; menus da barra abrem ao passar o mouse
- Episódios em partes (pt1, pt2); modelos opcionais que se instalam e removem pelo app
- pykakasi incluído (temporada pelo nome em japonês escrito em letras latinas)

* Mon Dec 21 2026 Matheus Nicéas - 0.6.4-1
- Idioma do áudio descoberto pelo som (6 trechos, conferidos pelo texto); áudio marcado errado avisa
- Transcrição no idioma ouvido; tradução de japonês, chinês, coreano e afins passando pelo inglês
- Sincronia por trechos quando o atraso muda no meio do episódio; trechos falsos na abertura saem
- Temporada pelo nome da parte em qualquer língua do TMDB (e em romaji, com o pykakasi)
- Na primeira vez salvando na biblioteca, o app procura as bibliotecas e oferece as que achou
- Legenda já queimada na imagem reconhecida: o app avisa que não precisa de outra
- SubDL na busca de legendas; a busca mostra o que o site tem quando nada sai nos seus idiomas
- Sincronia pelo texto da transcrição traduzida e nomes da série na tradução (das legendas dos outros episódios)
- Variante do português (Brasil ou Portugal) pelo texto; faixa sem nome ganha o nome do idioma
- Série animada asiática vai para Animes; pasta "[Grupo] Série (Ano)…" reconhecida
- Vídeos processados em verde; contas conferidas sozinhas ao abrir
- Atualização dentro do app (botão no canto da barra) e página de novidades na Ajuda

* Mon Dec 21 2026 Matheus Nicéas - 0.6.3-1
- Telas pequenas: a janela se adapta ao tamanho, sem barras de rolagem nos painéis
- Nomes de download (BrRip, 6CH, Dual Audio…) não viram mais número de episódio; filme não é tratado como série
- Bibliotecas escolhidas pelo conteúdo (Desenhos, Infantil, Filmes de Anime…); filme não vai mais para a pasta de séries
- O arquivo novo entra no lugar antes de o original ir para a lixeira; temporários parados podem ir para a lixeira
- Legendas ao lado de um vídeo aberto sozinho e legendas arrastadas de outra pasta entram no vídeo certo
- TMDB: temporada pelo nome da parte ou pela numeração corrida, numeração do TMDB quando ele junta temporadas, aviso de episódio que não existe
- Verificar: avisa áudio de comentários e legenda de outro episódio
- Mais de 300 testes, com uma bancada que clica em todos os botões e processa vídeos de ponta a ponta
* Sun Dec 20 2026 Matheus Nicéas - 0.6.2-1
- Verificação muito mais rápida: lê as legendas pelo índice do MKV e mostra o resultado em segundos, com o tempo que falta
- Uma aba por temporada; idioma descoberto pelo nome da faixa
- Aplicar a todos: casa pelo nome da faixa, avisa quando as faixas são diferentes e ninguém perde a única legenda
- Botão direito numa faixa: remover deste vídeo ou de todos os da aba
- Painel de saída em duas partes; as opções da lixeira ficam ao lado do botão Processar
- Comparar com a transcrição: vai direto a ela, mostra a resposta de cada vídeo e deixa confirmar à mão
- Sincronia por trechos não se perde mais com legenda ASS de falas fora de ordem, nem recorta a que já encaixa
- A roda do mouse não muda mais o idioma nem a sincronia das faixas

* Sat Dec 19 2026 Matheus Nicéas - 0.6.1-1
- Verificar biblioteca, pasta ou arquivo: acha e corrige legenda que falta, solta, fora de sincronia ou com defeito, e nomes fora do padrão
- Organizar para Jellyfin, Plex, Emby ou Kodi, com detecção automática
- Busca acha a obra mesmo quando o OpenSubtitles a conhece por outro nome
- Sincronia, transcrição e tradução mostram etapa, porcentagem e tempo que falta
- Documentação dentro do app, no menu Ajuda; botões Abrir, Abas e Verificar na barra
- Tradução não usa mais dados do TMDB; logotipo e avisos na janela Sobre

* Sat Dec 19 2026 Matheus Nicéas - 0.6.0-1
- Aba livre durante a tradução e a transcrição, com fila e Parar próprios
- Pasta completa do Jellyfin junto do vídeo; bibliotecas à escolha, com tipo
- Configurações por seções, com Aplicar, atalhos, modelos, espaço usado, exportar e importar
- Sincronia sozinha das legendas novas; pergunta antes de disputar a placa com um jogo
- Aviso ao fechar ou limpar com vídeos não processados; notificação ao terminar
- Transcrição no RPM pelo pacote apposoflix-whisper
- Licença passa de MIT para GPL-3.0

* Fri Dec 18 2026 Matheus Nicéas - 0.4.0-1
- Pôster e informações do TMDB; organizar para a biblioteca do Jellyfin (séries e filmes)
- Busca de legendas por qualidade/fps, resultados guardados, várias por vídeo, cota nas Configurações
- Sincronia pela transcrição em desenhos/vídeos com música; nome do arquivo editável; várias pastas

* Fri Dec 18 2026 Matheus Nicéas - 0.3.0-1
- Buscar legendas no OpenSubtitles.com (hash do arquivo, série/episódio)
- Gerar legenda pelo áudio (whisper.cpp, na placa de vídeo)
- Traduzir legendas para português do Brasil no computador (Ollama)

* Fri Dec 18 2026 Matheus Nicéas - 0.2.0-1
- Abas de trabalho processadas em paralelo, progresso na barra de tarefas
- Sincronia automática de legendas (áudio ou outra legenda), manter só alguns idiomas
- Coluna de formato, bandeiras, ordenação, menu do botão direito

* Thu Dec 17 2026 Matheus Nicéas - 0.1.0-1
- Primeira versão
