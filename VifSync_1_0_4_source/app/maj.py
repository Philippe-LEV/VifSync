"""Version, vérification sur GitHub, installation et désinstallation."""
from i18n import tr
import hashlib, json, os, shutil, subprocess, sys, tempfile, urllib.error, urllib.request
from pathlib import Path
import moteur

VERSION = "1.0.4"
API = "https://api.github.com/repos/Philippe-LEV/VifSync/releases/latest"
FIN = "setup.exe" if sys.platform == "win32" else "_all.deb"

def numero(v):
    try:
        return tuple(int(x) for x in v.lstrip("vV").split("."))
    except ValueError:
        return ()

def ouvrir(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "VifSync"}), timeout=15)

def verifier():
    """None si à jour, sinon {version, url, nom, empreinte}."""
    try:
        with ouvrir(API) as r:
            rel = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise moteur.Erreur(tr("Aucune version n'est encore publiée sur GitHub."))
        raise moteur.Erreur(tr("GitHub a répondu par une erreur ({}).").format(e.code))
    except (OSError, ValueError) as e:
        raise moteur.Erreur(tr("Vérification impossible (connexion ?) : {}").format(e))
    if numero(rel.get("tag_name", "")) <= numero(VERSION):
        return None
    for a in rel.get("assets", []):
        if a["name"].lower().endswith(FIN):
            return {"version": rel["tag_name"], "url": a["browser_download_url"],
                    "nom": os.path.basename(a["name"]), "empreinte": a.get("digest")}
    raise moteur.Erreur(tr("La version {} ne contient pas de fichier pour ce système.").format(rel['tag_name']))

def telecharger(info, stop=None, progres=None):
    if not info["url"].startswith("https://github.com/"):
        raise moteur.Erreur(tr("Adresse de téléchargement inattendue."))
    dossier = tempfile.mkdtemp()
    os.chmod(dossier, 0o755)  # lisible par apt
    fichier, empreinte, lu = os.path.join(dossier, info["nom"]), hashlib.sha256(), 0
    with ouvrir(info["url"]) as r, open(fichier, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        while bloc := r.read(65536):
            moteur.arret(stop)
            f.write(bloc)
            empreinte.update(bloc)
            lu += len(bloc)
            if progres:
                progres(lu, total or lu, info["nom"])
    if info["empreinte"] and info["empreinte"] != "sha256:" + empreinte.hexdigest():
        raise moteur.Erreur(tr("Fichier téléchargé corrompu (empreinte différente)."))
    return fichier

def admin(*arguments):
    if not shutil.which("pkexec"):
        raise moteur.Erreur(tr("pkexec est introuvable."))
    r = subprocess.run(["pkexec", "apt-get", *arguments], capture_output=True, text=True)
    if r.returncode:
        raise moteur.Erreur(tr("Opération refusée ou échouée.\n") + r.stderr[-800:])

def installer(fichier):
    if sys.platform == "win32":
        subprocess.Popen([fichier])
    else:
        admin("install", "-y", fichier)

def desinstallateur():
    """Chemin de l'élément installé, ou None si VifSync est lancé depuis les sources."""
    if sys.platform == "win32":
        u = Path(sys.executable).with_name("unins000.exe")
        return u if getattr(sys, "frozen", False) and u.exists() else None
    ici = Path(__file__).resolve().parent
    return ici if str(ici) == "/opt/vifsync" else None

def desinstaller():
    if sys.platform == "win32":
        subprocess.Popen([str(desinstallateur())])
    else:
        admin("remove", "-y", "vifsync")

# Lancement à l'ouverture de session
CLE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"

def fichier_session():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart/vifsync.desktop"

def session_active():
    if sys.platform != "win32":
        return fichier_session().exists()
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLE_RUN) as cle:
            winreg.QueryValueEx(cle, "VifSync")
        return True
    except OSError:
        return False

def regler_session(oui):
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLE_RUN, 0, winreg.KEY_SET_VALUE) as cle:
            if oui:
                winreg.SetValueEx(cle, "VifSync", 0, winreg.REG_SZ, f'"{sys.executable}" --reduit')
            elif session_active():
                winreg.DeleteValue(cle, "VifSync")
    elif oui:
        fichier_session().parent.mkdir(parents=True, exist_ok=True)
        fichier_session().write_text("[Desktop Entry]\nType=Application\nName=VifSync\nExec=vifsync --reduit\n")
    else:
        fichier_session().unlink(missing_ok=True)
