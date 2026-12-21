"""Glossário da série: nomes e termos tirados das legendas em português BOAS de outros episódios da mesma pasta.

Vai junto do pedido ao tradutor para ele escrever os nomes do jeito da série. Medido numa série chinesa real (episódios 1, 5 e 7,
nomes tirados dos episódios 2, 3, 6 e 8): a nota geral não muda (35,2/36,9/37,1 × 35,4/36,6/38,1), mas os nomes acertam muito mais
(um lugar 6 → 10 de 11 vezes; dois personagens 0 → 2 e 0 → 4), e é o que mais se nota lendo. Só usa arquivos da própria pessoa:
nada do TMDB (os termos dele proíbem mandar os dados a um modelo de IA).
"""
from __future__ import annotations

import re
from collections import Counter

MOST = 40           # nomes no pedido (o glossário de uma temporada inteira tinha 26)
LEAST = 3           # vezes que o nome precisa aparecer
SOURCES = 6         # legendas lidas, no máximo
FULL = 100          # falas: menos que isto é legenda só de placas ou incompleta

# Palavras que começam frase com maiúscula e não são nomes
COMMON = set("""Eu Você Vocês Ele Ela Eles Elas Nós Isso Isto Aquilo Esse Essa Este Esta Não Sim Mas Por Para Com Que Quem Como
Quando Onde O A Os As Um Uma Se Já Então Agora Aqui Ali Lá Muito Mais Bem Ah Oh Ei Hã Hum Vamos Vai Venha Olha Olhe Espere
Obrigado Obrigada Desculpe Meu Minha Seu Sua Nosso Nossa De Do Da Dos Das No Na Em E É Foi Ser Estar Tem Há Só Também Mesmo
Ainda Depois Antes Porque Tudo Nada Todos Cada Qual Quê Pai Mãe Senhor Senhora Irmão Irmã Mestre Jovem Velho Grande Pequeno
Certo Ok Até Sem Nunca Sempre Talvez Tchau Oi Olá Pare Calma Cuidado Rápido Socorro Deus Meus Nossos
Pensei Acho Sei Fui Vi Disse Ouvi Achei Consegui Senti Entendi Perdi Corri Esperei Cheguei Voltei""".split())
_CONNECT = ("de", "da", "do", "dos", "das")
_NAME = re.compile(r"[A-ZÀ-Ý][\wÀ-ÿ'’-]*(?:\s+(?:de|da|do|dos|das)?\s*[A-ZÀ-Ý][\wÀ-ÿ'’-]*)*")
_CREDIT = re.compile(r"Revisad|Legenda|Tradu|Equipe|Intérprete|Episódio|Sincroniz|Viki|Subs\b|www|\.com", re.I)
_SOUND = re.compile(r"(\w{1,3})\1{2,}|^B |^[A-Z]{2,4}$")      # "BoBoBoBo", "MUA": som, não nome
PT = {"por", "pt-br", "pt-pt", "pt"}


def names(subtitles: list[list[str]], least: int = LEAST, most: int = MOST) -> list[str]:
    """Nomes próprios que aparecem pelo menos `least` vezes nas legendas (cada uma = lista de falas), do mais comum ao menos."""
    found: Counter = Counter()
    lower: set[str] = set()
    for lines in subtitles:
        for raw in lines:
            text = re.sub(r"<[^>]+>|\{[^}]*\}|\\N", " ", raw)
            lower |= set(re.findall(r"\b[a-zà-ÿ][\wà-ÿ'’-]*", text))
            for sentence in re.split(r"(?<=[.!?…])\s+|\n|^-\s*", text):
                first = re.match(r"\s*-?\s*([\wÀ-ÿ'’-]+)", sentence)
                for w in _NAME.findall(sentence):
                    w = re.sub(r"\s+", " ", w).strip()
                    parts = w.split()
                    if all(x in COMMON for x in parts):
                        continue
                    if first and len(parts) == 1 and parts[0] == first.group(1) and w in COMMON:
                        continue
                    found[w] += 1

    def proper(w: str) -> bool:
        """Algum pedaço nunca aparece em minúscula: é nome, não um verbo no começo da frase."""
        return any(x.lower() not in lower and x not in COMMON for x in w.split() if x not in _CONNECT)

    out = []
    for w, n in found.most_common():
        if n < least or len(w) <= 2 or "-" in w or _CREDIT.search(w) or _SOUND.search(w) or not proper(w):
            continue
        # palavra solta só se não tiver cara de palavra portuguesa (Duan, Liu, Nian); "Seguiremos" sai
        if " " not in w and re.search(r"[aeosmr]$|[áéíóúâêôãõç]", w):
            continue
        w = re.sub(r"^(O|A|Os|As) ", "", w)
        if w not in out:
            out.append(w)
        if len(out) >= most:
            break
    return out


def romanized(glossary: list[str]) -> list[str]:
    """Os que servem para a etapa em inglês: nomes, não expressões em português ("Pavilhão do Céu")."""
    return [g for g in glossary if not re.search(r"[a-zà-ÿ]{4,} |[ãõçáéíóúâêô]", g)]
