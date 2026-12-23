"""Legenda em português que parece tradução automática malfeita: inglês passado palavra por palavra ("Quero dizer, ...", "Vamos apenas",
"Quão legal é isso?") e erros de concordância que uma pessoa não faz ("vocês não tenho", "eu não acho precisamos").
Só lê o texto, em milissegundos; não sabe se a tradução é fiel nem pega toda tradução ruim.

Medido em 234 legendas (2026-12-22): avisa em 10, todas lidas e ruins (2,1 a 7,7 por mil palavras). As outras ficam abaixo de 1,8 ou têm
menos de 6 falas assim; as feitas por gente para os mesmos episódios, de 0 a 0,4."""
from __future__ import annotations

import re

LIMIT, HITS = 2.0, 6             # pontos por mil palavras; e falas, para um acaso em legenda curta não contar

_CALQUES = [
    r"\bqu[ãa]o \w+ (?:é|são|foi|era|isso|isto|você|ele|ela|eu)\b",
    r"\boh,? meu deus\b",
    r"(?:^|[.?!,] )(?:então, |e, |mas, |quero dizer, )?você sabe,",
    r"(?:^|[.?!] )(?:e |mas |bem, )?quero dizer,",
    r"\beu nos (?:amo|vejo)\b",
    r"\bvamos (?:fazê|pegá|matá|consegui)-l[oa]s?\b|\bfaça isso (?:acontecer|parar)\b",
    r"(?:^|[.?!-] )tão (?:bom|legal|fofo|engraçado|bonito|quente)[.!]",
    r"\b(?:eu|vamos) apenas\b|(?:^|[.?!] )apenas (?:me|não|admita|diga|cuspa|faça|deixe|discorde|vá|venha|espere|seja|pare|continue"
    r"|respire|olhe|lembre|saiba|pense)\b",
    r"\bvocê (?:daria|poderia|iria) (?:dar )?(?:uma olhada|olhar)|\bvocê pode acreditar\b|\badivinha o quê\b|\bcomo você (?:está|vai) fazendo\b",
    r"\best(?:ou|á|amos) (?:bem|legal|bom) com (?:isso|isto)\b",
    r"\beu penso\b|\beu sinto (?:como|que)\b|\btipo de (?:como|tipo)\b",
]
_FREE = "".join(f"(?<!{w} )" for w in ("com", "de", "por", "para", "pra", "sem", "a", "em", "que", "como", "entre"))   # "com você quero" é certo
_ERRORS = [
    r"(?<!meu )(?<!nem )" + _FREE + r"\beu (?:não |já |só |também |recentemente |realmente |nunca |sempre )?"
    r"(?!sou\b|estou\b|vou\b|dou\b|ou\b)"
    r"(?:[a-zà-ü]{2,}ou|iniciou|foi|fez|está|vai|tem|quer|pode|sabe|precisa|deve|teve|esteve|viu)\b",
    _FREE + r"\b(?:você|vocês|eles|elas) (?:não |já |só |também )?"
    r"(?:tenho|sou|estou|vou|posso|quero|sei|preciso|devo|fui|fiz|tive|somos|temos)\b",
    r"\bnão acho (?:precisamos|devemos|podemos|você|ele|ela|eles|elas|eu|nós|temos|está|vai|há)\b",
]
_CALQUES = [re.compile(p) for p in _CALQUES]
_ERRORS = [re.compile(p) for p in _ERRORS]


def rate(lines: list[str]) -> tuple[float, list[str]]:
    """(pontos por mil palavras, falas com o problema: primeiro as de português errado)."""
    calques, errors, words, points = [], [], 0, 0
    for line in lines:
        line = re.sub(r"\{[^}]*\}|<[^>]*>", "", line).replace("\n", " ").strip()
        low = line.lower()
        words += len(re.findall(r"\w+", low))
        wrong = sum(len(p.findall(low)) for p in _ERRORS)
        literal = sum(len(p.findall(low)) for p in _CALQUES)
        points += literal + 2 * wrong
        if wrong:
            errors.append(line)
        elif literal:
            calques.append(line)
    return 1000 * points / max(words, 1), errors + calques


def looks_bad(lines: list[str]) -> str:
    """Exemplos, se parece tradução automática malfeita; "" se não."""
    points, examples = rate(lines)
    if points < LIMIT or len(examples) < HITS:
        return ""
    return "; ".join(f"“{x}”" for x in dict.fromkeys(e for e in examples if len(e) <= 70) or examples[:3])[:220].rsplit(";", 1)[0]
