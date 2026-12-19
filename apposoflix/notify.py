"""Aviso do sistema (a bolha de notificação). No Flatpak, pelo portal, que não pede permissão extra."""
from __future__ import annotations

import html
import json
import subprocess
import threading
from pathlib import Path

APP_ID = "io.github.mniceas.ApposoFlix"


def command(title: str, body: str, sandbox: bool) -> list[str]:
    call = ["gdbus", "call", "--session"]
    if sandbox:
        def text(x):                                     # texto no formato do gdbus: as aspas do JSON servem
            return f"<{json.dumps(x, ensure_ascii=False)}>"
        return call + ["--dest", "org.freedesktop.portal.Desktop", "--object-path", "/org/freedesktop/portal/desktop",
                       "--method", "org.freedesktop.portal.Notification.AddNotification", json.dumps("fim"),
                       f"{{'title': {text(title)}, 'body': {text(body)}}}"]
    return call + ["--dest", "org.freedesktop.Notifications", "--object-path", "/org/freedesktop/Notifications",
                   "--method", "org.freedesktop.Notifications.Notify", json.dumps("ApposoFlix"), "0", json.dumps(APP_ID),
                   json.dumps(title, ensure_ascii=False), json.dumps(html.escape(body, quote=False), ensure_ascii=False),
                   "@as []", f"{{'desktop-entry': <'{APP_ID}'>}}", "10000"]


def send(title: str, body: str) -> None:
    cmd = command(title, body, Path("/.flatpak-info").exists())

    def run():
        try:
            subprocess.run(cmd, capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            pass                                         # sem serviço de notificação: o app segue igual
    threading.Thread(target=run, daemon=True).start()
