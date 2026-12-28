## Perguntas comuns

**O app muda a qualidade do vídeo ou do áudio?**
Não. Só o vídeo é recomprimido, e só se você escolher uma opção em *Comprimir vídeo*.

**Por que um vídeo veio desmarcado?**
Porque não ganhou nenhuma legenda nova. Marque se quiser processar mesmo assim.

**A legenda não casou com o vídeo.**
Em séries, ela precisa ter o número do episódio no nome. Em filmes e séries, precisa estar na pasta do vídeo ou numa subpasta (como `Subs`). Senão, use *Adicionar legenda…* no vídeo.

**O Flatpak não mostra o meu disco.**
Ele só enxerga a pasta pessoal, `/mnt`, `/media` e `/run/media`.

**“Gerar legenda pelo áudio” não funciona no RPM.**
Instale também o pacote `apposoflix-whisper`. Veja [[Instalação]].

**A tradução não começa.**
Olhe *Configurações → Status*: o Ollama precisa estar rodando e o modelo, instalado. No Fedora: `sudo systemctl enable --now ollama`.

**A tradução ficou muito lenta.**
Um jogo ou outro programa deve estar usando a memória da placa de vídeo. Feche-o ou deixe para depois.

**Processei errado. Dá para voltar?**
Dá, enquanto o original estiver na lixeira: *Abrir → Histórico e desfazer* (`Ctrl+H`). Veja [[Primeiros passos]].

**Não cabe no disco.**
O app confere o espaço antes. Arquivos na lixeira continuam ocupando espaço.

**Como apago as legendas e imagens guardadas pelo app?**
*Configurações → Pastas → Espaço usado pelo app*.

**Posso modificar, distribuir ou vender o app?**
Pode, sob a [GPL-3.0](https://github.com/mniceas/apposoflix/blob/main/LICENSE): quem receber de você também tem que receber o código-fonte, com a mesma licença.

## Uso responsável
- Use só com vídeos e legendas que você tem o direito de usar. O app não baixa vídeos e não remove proteção contra cópia.
- As legendas são de quem as fez. Antes de redistribuir um vídeo com elas, veja se pode.
- A chave grátis do TMDB é para uso não comercial.
- O ApposoFlix é um projeto independente, sem ligação com Netflix, Jellyfin, Plex, Emby, Kodi, OpenSubtitles, SubDL ou TMDB. As marcas são dos seus donos.

## Privacidade
- A tradução, a transcrição e a leitura de legendas são feitas no seu computador.
- Buscar legendas envia ao OpenSubtitles um código calculado do arquivo, os dados da obra e o episódio; ao SubDL (se tiver a chave), os dados da obra e o episódio.
- Pôster e informações enviam ao TMDB o título da obra. Os dados do TMDB não são usados na tradução.
- O registro de erros fica no seu computador, feito para não guardar nomes de arquivos, chaves nem senhas.

## Relatar um problema
Use **Ajuda → Relatar um erro…**. O app monta o texto e abre uma *issue* no seu navegador; **nada é enviado sozinho**. Issues são públicas, então leia antes de enviar. Também dá para abrir direto em [Issues](https://github.com/mniceas/apposoflix/issues).
