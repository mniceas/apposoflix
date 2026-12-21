As pastas saem no padrão que Jellyfin, Plex, Emby e Kodi reconhecem. Os exemplos desta página usam o Jellyfin.

Em *Saída desta aba → Salvar*:

| Opção | Resultado |
|---|---|
| Na mesma pasta do vídeo | O arquivo novo fica ao lado do original |
| Numa pasta nova junto do vídeo | Cria, por exemplo, `Temporada 1-apposoflix` |
| Em outra pasta… | Recria lá as subpastas |
| **Pastas do Jellyfin, junto do vídeo** | Monta a pasta completa ali mesmo, pronta para copiar |
| **Na biblioteca do Jellyfin** | Monta a pasta completa direto na biblioteca |

## Como ficam as pastas
```
Séries/
  Viagem ao Arquipélago (2025) [tmdbid-9001]/
    Season 01/
      Viagem ao Arquipélago S01E02.mkv
Filmes/
  O Farol do Norte (1998) [tmdbid-9002]/
    O Farol do Norte (1998).mkv
```

## Qual programa de mídia?
Em *Configurações → Pastas → Organizar para*. No *Automático*, o app usa o programa que encontrar neste computador (ou o Jellyfin, se não achar nenhum). O nome dele aparece nas opções de salvar. As pastas são iguais em todos; muda só o número do TMDB:

| Programa | Série | Filme |
|---|---|---|
| Jellyfin e Emby | `[tmdbid-9001]` | `[tmdbid-9002]` |
| Plex | `{tmdb-9001}` | `{tmdb-9002}` |
| Kodi (21 ou mais novo) | sem número | `{tmdb=9002}` |
| Outro ou nenhum | sem número | sem número |

Trocar de programa não renomeia o que já existe: se a obra já tem pasta com o número do TMDB, os episódios novos vão para ela.

### O que é o `[tmdbid-…]`?
É o número da obra no TMDB. Não é obrigatório, mas o programa de mídia o usa para identificar a obra certa sem depender do nome, o que evita confusão com remakes, títulos repetidos e nomes traduzidos. Ele aparece só no nome da pasta. Sem a chave do TMDB configurada, a pasta sai sem o número.

Evite renomear a pasta depois que ela já está na biblioteca: o programa pode tratá-la como uma obra nova.

## Bibliotecas
![Bibliotecas em Configurações, Pastas](pastas.jpg)

Na primeira vez que você salva *Na biblioteca*, o app procura sozinho as bibliotecas (discos montados, a pasta Vídeos, pastas com nome de servidor de mídia) e mostra o que achou, com o tipo de cada uma: *Usar estas*, *Mudar…* (abre *Configurações → Pastas*) ou *Escolher uma pasta só*. Depois, é lá em *Configurações → Pastas* que você muda o tipo, tira ou põe bibliotecas. Com *Biblioteca: Automática*:
1. se a obra já está numa biblioteca, o vídeo vai para lá;
2. se é nova, vai para a do tipo dela. Anime e dorama são reconhecidos pelo TMDB: anime é série animada do Japão, da China, da Coreia ou de outro país do leste da Ásia (filme animado de lá vai para Filmes); dorama é série de lá que não é animação.

Uma biblioteca do tipo *Só quando eu escolher* nunca recebe nada sozinha.

## O nome ou a obra saiu errado?
- *Não é esse? Corrigir…*, embaixo do pôster, troca a obra.
- O nome do arquivo e a pasta de cada vídeo podem ser editados. A opção passa a mostrar *Personalizado neste vídeo*; escolha outra para desfazer.

Para não ver legenda repetida no player (a de dentro do vídeo e a do arquivo), marque *Mandar as legendas usadas para a lixeira*, ao lado do botão de processar.
