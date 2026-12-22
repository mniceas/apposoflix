# Novidades da versão 0.6.4

As versões anteriores, com os pacotes para baixar, estão nas [releases do GitHub](https://github.com/mniceas/apposoflix/releases). Para atualizar sem sair do app: o botão **Procurar atualização**, no canto direito da barra de cima (ao lado dele aparece a versão atual) (veja [[Instalação]]).

## Idiomas de qualquer lugar
- **Idioma do áudio descoberto pelo som**: áudio sem idioma marcado é ouvido em alguns trechos (segundos por vídeo) e ganha o idioma certo. Japonês, chinês, coreano, hindi, espanhol, francês, alemão e outros.
- **Transcrição e tradução de línguas distantes**: japonês, chinês, coreano e afins passam pelo inglês antes do português, bem mais fiel. Frases que o modelo inventa em música e créditos (agradecimentos, marcas d'água de site) saem.
- **Nomes da série na tradução**: os nomes de personagens e lugares vêm das legendas em português dos outros episódios da pasta, e o tradutor passa a escrevê-los igual (veja [[Traduzir e transcrever]]).
- **Legenda já na imagem**: vídeo com a legenda em português queimada na imagem é reconhecido, e o app avisa que não precisa de outra.
- **Português do Brasil ou de Portugal**: legenda marcada só como "português" tem a variante descoberta pelo texto.
- **Nome da faixa**: faixa sem nome vai com o nome do idioma em português ("Coreano", "Português Brasileiro").

## Legendas na internet e sincronia
- **SubDL** entra na busca, junto do OpenSubtitles, com a sua chave (*Configurações → Contas*).
- Quando nenhum site tem legenda nos seus idiomas, a busca mostra **o que o site tem** e aceita outro nome ("Não achou?").
- **Sincronia pelo texto**: quando nem o tempo das falas dá certeza, a transcrição traduzida mostra onde cada fala está. Acha legenda atrasada em minutos, por trechos ou feita para outro fps (veja [[Buscar e sincronizar legendas]]).
- A sincronia por trechos ficou mais firme: menos trechos falsos, e acha quando o atraso muda no meio do episódio.

## Biblioteca
- Na primeira vez em *Biblioteca do Jellyfin*, o app **acha suas bibliotecas** e mostra o tipo de cada uma.
- Série animada do Japão, da China, da Coreia… vai para **Animes**; a obra que já tem pasta vai para ela, mesmo com o título escrito diferente.
- Temporada reconhecida pelo nome em outras línguas (por exemplo, o nome em japonês escrito em letras latinas).
- Pasta de download com a marca do grupo na frente ("[Grupo] Série (2019) S01…") é reconhecida.
- Organizar não deixa para trás a pasta antiga só com sobras do servidor de mídia (miniaturas de navegação, capas).

## Na janela
- Vídeo processado fica com **fundo verde e ✔**; aba toda pronta, com o nome em verde.
- *Aplicar a todos* entre temporadas com legendas diferentes segue a sua escolha também para os idiomas que o modelo não tem.
- Marcar uma faixa não faz mais a lista de faixas voltar ao começo.
- **Contas conferidas sozinhas** ao abrir (no máximo a cada 6 horas); chave recusada vira alerta em *Configurações*.
- **Atualização dentro do app** (botão *Procurar atualização*, no canto direito da barra de cima, junto da versão atual) e esta página de novidades, em *Ajuda*.
- Testes bem mais rápidos para quem desenvolve: a bateria toda roda em menos de 1 minuto.
