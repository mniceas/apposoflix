![Configurações, seção Status](config.jpg)

**Aplicar** grava e já vale, sem fechar a janela. **OK** grava e fecha. **Cancelar** descarta só o que mudou depois do último *Aplicar*.

| Seção | O que tem |
|---|---|
| **Status** | O que está pronto e o que falta |
| **Geral** | Idioma do aplicativo, notificação ao terminar, aviso de placa ou processador ocupado, procurar versão nova ao abrir, exportar e importar |
| **Aparência** | Modo de cor (igual ao sistema, claro, escuro, ou claro de dia e escuro à noite), esquema de cores (o do sistema, o do ApposoFlix ou um tema conhecido: Dracula, Catppuccin, Nord, Gruvbox, Solarized, Tokyo Night, Rosé Pine, One, Everforest, Kanagawa, além de Alto contraste e Negativo; todos têm versão clara e escura), cor de destaque e estilo dos controles (Union, Breeze, Darkly, Fusion) |
| **Idiomas e legendas** | Ordem dos idiomas, SDH, sincronia sozinha, áudio padrão, descobrir o idioma do áudio pelo som, limpar nomes de faixas, etiquetas no próprio arquivo, lembrar as escolhas de cada série, idioma dos metadados |
| **Pastas** | Programa de mídia, bibliotecas, aviso de vídeo novo em Downloads, pasta inicial, espaço usado pelo app |
| **Novas abas** | Com que opções de saída uma aba começa |
| **Contas e chaves (API)** | OpenSubtitles, TMDB e SubDL |
| **Tradução e transcrição** | Modelos e extras opcionais (instalar e remover) |
| **Atalhos de teclado** | Todos podem ser trocados |

![Esquemas de cores em Configurações, Aparência](aparencia.jpg)

## Idioma do aplicativo
*Geral → Idioma do aplicativo* troca entre português e inglês. O app oferece reiniciar e abre as mesmas pastas de novo; as escolhas feitas nas faixas não ficam. Os idiomas das legendas são outra coisa e ficam em *Idiomas e legendas*.

## Chave do TMDB (pôster, nomes e pastas)
1. Crie uma conta grátis em [themoviedb.org](https://www.themoviedb.org).
2. Em [Configurações → API](https://www.themoviedb.org/settings/api), peça uma chave.
3. Cole a *Chave da API* ou o *Token de leitura* em *Contas e chaves (API)* e clique em **Conectar**.

## Chave do OpenSubtitles (buscar legendas)
1. Crie uma conta em [opensubtitles.com](https://www.opensubtitles.com).
2. Em [consumers](https://www.opensubtitles.com/consumers), crie uma chave.
3. Cole a chave e clique em **Conectar**. Usuário e senha são opcionais e aumentam a cota do dia. Use o **nome de usuário**, não o e-mail.

## Chave do SubDL (opcional, mais legendas)
Com ela, *Buscar legendas* procura também no SubDL. O app nunca pede a senha do site.
1. Crie uma conta em [subdl.com](https://subdl.com) e gere a chave da API.
2. Cole em *Contas e chaves (API)* e clique em **Conectar**.

Ao abrir, o app confere sozinho as contas pela internet, em segundo plano e no máximo a cada 6 horas. Se alguma chave for recusada, o botão **Configurações** fica com um alerta e o *Status* mostra qual. Sem internet, nada muda.

As chaves ficam no arquivo de configurações, legível só pela sua conta, sem criptografia. A senha só é gravada se você marcar *Lembrar a senha*.

## Levar para outro computador
*Geral → Exportar…* gera um arquivo com idiomas, pastas, opções, modelo, avisos, aparência e atalhos. Contas, senhas e chaves **não** entram.
