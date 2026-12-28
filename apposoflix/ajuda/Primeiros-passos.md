Vale para séries, filmes, animes e qualquer outro vídeo. O exemplo é uma temporada com as legendas soltas na mesma pasta; com filmes é igual.

1. **Abra a pasta.** Arraste para a janela ou use *Abrir*. Cada legenda é casada com o episódio **pelo número** (S01E05, 1x05, “- 05 [BD]”, “Episode 5”…), mesmo com nomes diferentes. Filme não precisa de número: com um filme por pasta, a legenda que estiver junto é a dele.
2. **Confira a lista.** Só vêm marcados os vídeos que ganharam legenda. `★` é a faixa padrão, `F` a forçada e `+` a que veio de arquivo.
3. **Clique num vídeo** e ajuste as faixas embaixo: o que manter, idioma, nome, padrão e forçada.
4. **Repita nos outros** com *Aplicar a todos os vídeos*.
5. **Espere a sincronia.** As legendas novas são conferidas sozinhas; o resultado aparece na coluna *Status*.
6. **Teste antes**, se quiser: *Testar um trecho* abre 1min30 no seu player.
7. **Escolha onde salvar**, em *Saída desta aba*. Veja [[Organizar a biblioteca]].
8. **Processar vídeos marcados.**

Cada vídeo pronto fica com a linha **verde** e um ✔ verde. Quando todos os vídeos da aba ficam prontos, a aba também fica verde.

## Várias coisas ao mesmo tempo
- **Abas:** uma série numa, um filme na outra. Cada aba tem as suas opções e elas processam ao mesmo tempo.
- **Várias pastas:** na seta do botão *Abrir*; escolha com Ctrl ou Shift, ou arraste todas juntas.

![Aba com dois filmes](filmes.jpg)

## Aviso de vídeo novo em Downloads
Ligue em *Configurações → Pastas → Vídeos novos* (vem desligado) e escolha a pasta. Quando um vídeo termina de baixar, o app avisa e mostra o botão **Abrir**; a opção também fica no menu *Abrir*. Cada série abre numa aba.

- Só funciona com o app aberto. Ao abrir, ele avisa dos vídeos que chegaram enquanto estava fechado.
- O que já estava na pasta quando você ligou o aviso não conta.
- O app só lê nomes, tamanhos e datas, e não abre nada sozinho.
- Um torrent pausado que já reservou todo o espaço no disco pode parecer pronto antes da hora.

## Histórico e desfazer
Na seta do botão *Abrir*, **Histórico e desfazer** (`Ctrl+H`) lista o que o app já processou, com a data. Escolha um vídeo, ou a linha da data para todos daquela vez: embaixo aparece o que vai acontecer, antes de você confirmar. Também dá pelo botão direito num vídeo já processado: *Desfazer o processamento*.

![Histórico: os vídeos processados, por data, e o que desfazer vai fazer](historico.jpg)

- O arquivo novo vai para a **lixeira**, e o original e as legendas voltam dela para onde estavam.
- Quando só as etiquetas mudaram, as antigas voltam ao próprio arquivo.
- As pastas e os `.nfo` que o app criou saem, se nada mais precisar deles.
- **Só dá enquanto o original estiver na lixeira**: depois de esvaziar, não há o que devolver. O app confere antes e não toca em nada se não der para ir até o fim.
- Um arquivo com o mesmo nome que você mandou *Substituir* não volta.
- Entram os vídeos processados a partir da versão 0.6.13. A lista fica só no seu computador, com os 500 últimos vídeos, e *Limpar o histórico* a esquece sem mexer nos vídeos.

## Os originais estão seguros
O app cria arquivos novos. O original só vai para a **lixeira** se você marcar essa opção, e só depois que o novo ficar pronto. Quando só mudam as etiquetas de um MKV que seria substituído, o app altera o próprio arquivo e avisa antes (veja [[Faixas e idiomas]]). Se o destino já existe, ele pergunta se substitui ou pula.

Fechar o app, fechar uma aba ou limpar a lista com vídeos ainda não processados pede confirmação:

![Aviso com a lista do que ainda não foi processado](fechar.jpg)
