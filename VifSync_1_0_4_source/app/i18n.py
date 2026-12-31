"""Langues : le texte français sert de clé ; lang/xx.json donne sa traduction."""
import json, locale, os, sys
from pathlib import Path

def _donnees():
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home()) / "VifSync"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "vifsync"

def _lire(f):
    try:
        d = json.loads(Path(f).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}

def langues():
    """{code: nom}. Les fichiers déposés dans le dossier de données complètent ou remplacent."""
    trouvees = {"fr": "Français"}
    for dossier in (Path(__file__).with_name("lang"), _donnees() / "lang"):
        for f in sorted(dossier.glob("*.json")):
            trouvees[f.stem] = _lire(f).get("_nom", f.stem)
    return trouvees

def choix():
    return _lire(_donnees() / "langue.json").get("langue", "")  # "" : comme le système

def regler(code):
    _donnees().mkdir(parents=True, exist_ok=True)
    (_donnees() / "langue.json").write_text(json.dumps({"langue": code}), encoding="utf-8")

def _systeme():
    if sys.platform == "win32":
        import ctypes
        return "fr" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff == 0x0c else "en"
    nom = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    code = nom.split("_")[0].split(".")[0]
    return "fr" if code in ("", "C", "POSIX") else code

code = choix() or _systeme()
if code not in langues():
    code = "en"
_textes = {}
for _d in (Path(__file__).with_name("lang"), _donnees() / "lang"):
    _textes.update(_lire(_d / f"{code}.json"))

def tr(texte):
    return _textes.get(texte, texte)
