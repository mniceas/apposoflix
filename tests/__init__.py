"""Os testes não dependem do que está aberto no computador nem mandam aviso para a área de trabalho.
Também não usam o whisper que estiver instalado: quem testa a transcrição ou o idioma do áudio põe um falso."""
import os

os.environ.setdefault("APPOSOFLIX_LANG", "pt")          # a interface em português; os testes em inglês pedem "en"

from apposoflix import i18n  # noqa: E402

i18n.system_language = lambda: "pt"

from apposoflix import notify, priority, transcribe  # noqa: E402

priority.crowded = lambda *_a, **_k: ""
notify.send = lambda *_a, **_k: None
os.environ.pop("APPOSOFLIX_WHISPER", None)
transcribe.find_whisper = lambda: None
transcribe.find_model = lambda *_a, **_k: None

# a procura de bibliotecas pelos discos deste computador também não entra (quem testa passa as pastas)
from apposoflix import shelves  # noqa: E402

_suggest = shelves.suggest
shelves.suggest = lambda where=None: [] if where is None else _suggest(where)

# a conferência das contas pela internet ao abrir o app também não (quem testa chama accounts.* direto)
from apposoflix import accounts  # noqa: E402

accounts.real_due, accounts.due = accounts.due, lambda *_a, **_k: False

# nem o Ollama de verdade (a sincronia pelo texto traduz a transcrição): quem testa põe um falso, em outra porta
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

_urlopen = urllib.request.urlopen


def _no_ollama(req, *a, **k):
    url = req.full_url if hasattr(req, "full_url") else str(req)
    if ":11434" in url:
        raise urllib.error.URLError("o Ollama de verdade não entra nos testes")
    if "github.com" in url:
        raise urllib.error.URLError("o GitHub de verdade não entra nos testes")
    if "pythonhosted.org" in url or "huggingface.co" in url:
        raise urllib.error.URLError("os extras de verdade (extras.py) não são baixados nos testes")
    return _urlopen(req, *a, **k)


urllib.request.urlopen = _no_ollama

# nem a procura de versão nova no GitHub ao abrir (quem testa liga updates.AUTO ou chama _check_updates(manual=True))
from apposoflix import updates  # noqa: E402

updates.AUTO = False

# extras (extras.py) e modelos ficam numa pasta de dados descartável: nada instala ou remove o que é da pessoa
import os as _os  # noqa: E402
import tempfile as _tempfile  # noqa: E402

_os.environ["XDG_DATA_HOME"] = _tempfile.mkdtemp(prefix="apposoflix-testes-dados-")
import atexit as _atexit  # noqa: E402
import shutil as _shutil  # noqa: E402

_atexit.register(_shutil.rmtree, _os.environ["XDG_DATA_HOME"], True)

# a estimativa de tamanho nunca usa a placa de vídeo nos testes (vídeo minúsculo já travou o codificador dela)
from apposoflix import estimate  # noqa: E402

_possible = estimate.possible
estimate.possible = lambda info, opt: opt.av1_encoder != "av1_vaapi" and _possible(info, opt)
