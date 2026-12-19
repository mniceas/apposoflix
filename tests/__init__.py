"""Os testes não dependem do que está aberto no computador nem mandam aviso para a área de trabalho."""
from apposoflix import notify, priority

priority.crowded = lambda *_a, **_k: ""
notify.send = lambda *_a, **_k: None
