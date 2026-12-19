"""Memória do que já foi lido de um vídeo (falas, sinal de voz, imagens): a segunda legenda do mesmo
vídeo, ou a tradução depois da sincronia, não lê de novo um arquivo de 2 GB."""
from __future__ import annotations

import os
import threading
from collections import OrderedDict
from pathlib import Path


class Memo:
    def __init__(self, keep: int):
        self.keep, self.items, self.lock = keep, OrderedDict(), threading.Lock()

    def get(self, path: Path, extra, make):
        """O valor guardado para este arquivo (do jeito que ele está agora) ou make(). Não altere o que voltar."""
        try:
            st = os.stat(path)
        except OSError:
            return make()
        key = (str(path), st.st_size, st.st_mtime_ns, extra)
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
                return self.items[key]
        value = make()                      # fora da trava: pode demorar
        with self.lock:
            self.items[key] = value
            while len(self.items) > self.keep:
                self.items.popitem(last=False)
        return value

    def clear(self):
        with self.lock:
            self.items.clear()
