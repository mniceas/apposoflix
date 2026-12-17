#!/bin/sh
# Lançador do Flatpak: o pacote Python fica em /app/share/apposoflix
export PYTHONPATH="/app/share/apposoflix${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m apposoflix "$@"
