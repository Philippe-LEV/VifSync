"""Analyse et exécution des synchronisations (sans interface)."""
from i18n import tr
import filecmp, fnmatch, json, os, shutil, stat, sys, tempfile
import planif
from datetime import datetime
from functools import lru_cache
from pathlib import Path

ARCHIVES = ".vifsync-archives"
ANCIENNES = ".syncfichiers-archives"
PARTIEL = ".sfpart"
MODES = {"maj": tr("Mise à jour (écraser, ne rien effacer)"),
         "ajout": tr("Ajout sans écraser (garder les deux versions)"),
         "miroir": tr("Miroir (écraser et effacer)")}

class Erreur(Exception):
    pass

class Annule(Exception):
    pass

def donnees():
    if sys.platform == "win32":
        base, nom, ancien = os.environ.get("APPDATA") or Path.home(), "VifSync", "SyncFichiers"
    else:
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
        nom, ancien = "vifsync", "syncfichiers"
    d = Path(base) / nom
    if not d.exists() and (Path(base) / ancien).is_dir():
        (Path(base) / ancien).rename(d)  # reprend les tâches de la version précédente
    d.mkdir(parents=True, exist_ok=True)
    return d

def lire_json(nom, sinon):
    try:
        return json.loads((donnees() / nom).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return sinon
    except (OSError, ValueError) as e:
        raise Erreur(tr("Fichier illisible : {} ({})").format(donnees() / nom, e))

def ecrire_json(nom, valeur):
    f = donnees() / nom
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(valeur), encoding="utf-8")
    os.replace(tmp, f)

def lire_taches():
    """Les anciennes tâches « B → A » deviennent Source = B, Destination = A."""
    taches = lire_json("taches.json", [])
    for t in taches:
        if t.get("sens") == "ba":
            t.update(a=t["b"], b=t["a"], sens="ab")
    return taches

def arret(stop):
    if stop and stop.is_set():
        raise Annule()

def protege(src, rel):
    """Vrai si ce fichier existe dans la source, ou passe par un lien cassé."""
    chemin = src
    for partie in Path(rel).parts:
        chemin = os.path.join(chemin, partie)
        if not os.path.lexists(chemin):
            return False
        if os.path.islink(chemin) and not os.path.exists(chemin):
            return True
    return True

def parcourir(racine, exclusions, stop=None, suivi=None, interdit=None):
    """interdit : indiqué pour la source, dont on suit alors les liens et jonctions."""
    """{chemin relatif: (taille, date en ns)}. Une erreur de lecture arrête tout :
    un dossier illisible ne doit pas passer pour un dossier vidé."""
    fichiers, pile, vus = {}, [""], set()
    while pile:
        arret(stop)
        rel = pile.pop()
        with os.scandir(os.path.join(racine, rel)) as entrees:
            for e in entrees:
                arret(stop)
                if suivi:
                    suivi(len(fichiers), rel)
                r = os.path.join(rel, e.name)
                if e.name in (ARCHIVES, ANCIENNES) or e.name.endswith(PARTIEL) or (e.is_symlink() and not interdit) or any(
                        fnmatch.fnmatch(e.name, m) or fnmatch.fnmatch(r, m) for m in exclusions):
                    continue
                jonction = getattr(e.stat(follow_symlinks=False), "st_reparse_tag", 0) == 0xA0000003
                if jonction and not interdit:
                    continue  # dans la destination, ni lien ni jonction n'est suivi
                if (jonction or e.is_symlink()) and e.is_dir():
                    cible = os.path.realpath(e.path)
                    ici = os.path.realpath(os.path.dirname(e.path))
                    if cible in vus or contient(cible, ici) or contient(cible, interdit) or contient(interdit, cible):
                        continue  # boucle, ou lien vers la destination
                    vus.add(cible)
                if e.is_dir():
                    pile.append(r)
                elif e.is_file():
                    s = e.stat()
                    fichiers[r] = (s.st_size, s.st_mtime_ns)
    return fichiers

def contient(dossier, chemin):
    dossier, chemin = os.path.normcase(dossier), os.path.normcase(chemin)
    # commonpath échoue sur la racine d'un partage réseau (\\\\pc\\partage)
    sep = os.path.sep
    return (chemin.rstrip(sep) + sep).startswith(dossier.rstrip(sep) + sep)

def deverrouiller(chemin):
    """Windows refuse d'écraser ou d'effacer un fichier en lecture seule."""
    if sys.platform == "win32" and os.path.exists(chemin):
        os.chmod(chemin, stat.S_IWRITE)

def long(chemin):
    """Windows : préfixe \\\\?\\, sinon les espaces et points en fin de nom sont supprimés
    et les chemins de plus de 260 caractères échouent."""
    if sys.platform != "win32" or chemin.startswith("\\\\?\\"):
        return chemin
    if chemin.startswith("\\\\"):
        return "\\\\?\\UNC\\" + chemin[2:]
    return "\\\\?\\" + chemin

def court(chemin):
    """Chemin sans le préfixe, pour l'affichage, le journal et l'Explorateur."""
    if chemin.startswith("\\\\?\\UNC\\"):
        return "\\\\" + chemin[8:]
    return chemin.removeprefix("\\\\?\\")

def racines(tache):
    """(source, destination) après les contrôles de sécurité."""
    a, b = tache["a"], tache["b"]
    for d in (a, b):
        if not d or not os.path.isdir(d):
            raise Erreur(tr("Dossier introuvable (disque débranché ?) :\n{}").format(d))
    a, b = long(os.path.realpath(a)), long(os.path.realpath(b))
    if contient(a, b) or contient(b, a):
        raise Erreur(tr("La source et la destination doivent être deux dossiers distincts, non contenus l'un dans l'autre."))
    return (a, b) if tache["sens"] == "ab" else (b, a)

def lstat_ou_rien(chemin):
    try:
        return os.lstat(chemin)
    except FileNotFoundError:
        return None

def obstacle(dst, rel, lstat=lstat_ou_rien, reel=os.path.realpath):
    """Chemin complet du lien ou de la jonction qui empêche d'écrire dst/rel, sinon None."""
    chemin = dst
    for partie in Path(rel).parts:
        chemin = os.path.join(chemin, partie)
        s = lstat(chemin)
        if s is None:
            break
        if stat.S_ISLNK(s.st_mode) or getattr(s, "st_reparse_tag", 0) == 0xA0000003:
            return chemin
    cible = os.path.join(dst, rel)
    return None if contient(dst, reel(os.path.dirname(cible))) else cible

def analyser(tache, stop=None, info=None):
    """info(étape 1 à 3, fichiers faits, total ou 0 si inconnu, dossier en cours)."""
    src, dst = racines(tache)
    excl = [m.strip() for m in tache.get("exclusions", "").split(",") if m.strip()]
    nom, cle = f"journal-{tache['id']}.json", [court(src), court(dst)]
    j = lire_json(nom, {})
    avant = j if j.get("racines") == cle else {}  # comptes de la dernière analyse
    def lecture(etape, total):
        if info:
            info(etape, 0, total, "")
            return lambda n, rel: info(etape, n, total, rel)
    s = parcourir(src, excl, stop, lecture(1, avant.get("nb_source", 0)), dst)
    d = parcourir(dst, excl, stop, lecture(2, avant.get("nb_dest", 0) or len(s)))
    nb_source, nb_dest = len(s), len(d)
    noms = {os.path.normcase(r): r for r in s}
    d = {noms.get(os.path.normcase(r), r): v for r, v in d.items()}
    mode = tache["mode"]
    if mode == "miroir" and not s and d:
        raise Erreur(tr("La source est vide : le miroir effacerait toute la destination. Synchronisation bloquée."))
    connus, ignores = avant.get("fichiers", {}), []
    journal, actions = {}, []
    for i, (rel, sig) in enumerate(sorted(s.items())):
        arret(stop)
        if info:
            info(3, i, len(s), os.path.dirname(rel))
        autre = d.get(rel)
        ancien = connus.get(rel)
        if autre is None:
            actions.append({"type": "copier", "rel": rel, "src": sig, "dst": None})
            continue
        paire = [list(sig), list(autre)]
        identique = sig[0] == autre[0] and (
            abs(sig[1] - autre[1]) <= 2_000_000_000  # précision des clés USB (FAT)
            or bool(ancien and ancien["paire"] == paire)  # déjà comparés : pas de relecture
            or filecmp.cmp(os.path.join(src, rel), os.path.join(dst, rel), shallow=False))
        if identique:
            journal[rel] = {"paire": paire}
            continue
        if ancien:
            journal[rel] = ancien
        conflit = bool(ancien and ancien["paire"][0] != paire[0] and ancien["paire"][1] != paire[1])
        if mode == "ajout":
            if ancien and ancien.get("copie") == list(sig):
                continue  # cette version a déjà été copiée à côté
            genre = "conserver"
        else:
            genre = "ecraser"
        actions.append({"type": genre, "rel": rel, "src": sig, "dst": autre, "conflit": conflit})
    if mode == "miroir":
        absents = [r for r in sorted(d) if r not in s]
        ignores = [r for r in absents if protege(src, r)]
        actions = [{"type": "effacer", "rel": r, "src": None, "dst": d[r]}
                   for r in absents if r not in set(ignores)] + actions
    liens, possibles = set(), []
    # Sur un partage réseau chaque accès coûte : un dossier n'est vérifié qu'une fois
    lstat, reel = lru_cache(None)(lstat_ou_rien), lru_cache(None)(os.path.realpath)
    for i, a in enumerate(actions):
        arret(stop)
        if info:
            info(3, i, len(actions), os.path.dirname(a["rel"]))
        lien = obstacle(dst, a["rel"], lstat, reel)
        if lien:
            liens.add(lien)  # signalé et ignoré
        else:
            possibles.append(a)
    actions = possibles
    ecrire_json(nom, {"racines": cle, "fichiers": journal, "nb_source": nb_source, "nb_dest": nb_dest})
    return {"src": src, "dst": dst, "actions": actions, "total_dst": len(d), "journal": journal, "ignores": ignores,
            "liens": sorted(map(court, liens))}

def signature(chemin):
    try:
        s = os.stat(chemin)
    except FileNotFoundError:
        return None
    return (s.st_size, s.st_mtime_ns)

def copier(source, cible):
    os.makedirs(os.path.dirname(cible), exist_ok=True)
    f, tmp = tempfile.mkstemp(suffix=PARTIEL, dir=os.path.dirname(cible))
    os.close(f)
    try:
        shutil.copy2(source, tmp)
        deverrouiller(cible)
        os.replace(tmp, cible)
    finally:
        if os.path.exists(tmp):
            deverrouiller(tmp)
            os.unlink(tmp)

def nom_libre(chemin):
    base, ext = os.path.splitext(chemin)
    essai, n = tr("{} (de la source {:%Y-%m-%d}){}").format(base, datetime.now(), ext), 2
    while os.path.lexists(essai):
        essai, n = tr("{} (de la source {:%Y-%m-%d} {}){}").format(base, datetime.now(), n, ext), n + 1
    return essai

def verifier_espace(dst, actions, archiver):
    """Refuse de commencer si la destination n'a manifestement pas assez de place."""
    besoin = plus_gros = 0
    for a in actions:
        neuf = a["src"][0] if a["src"] else 0
        ancien = a["dst"][0] if a["dst"] else 0
        garde = a["type"] == "conserver" or (archiver and a["type"] == "ecraser")
        besoin += 0 if a["type"] == "effacer" and archiver else neuf if garde else neuf - ancien
        plus_gros = max(plus_gros, neuf, ancien)  # copie temporaire
    try:
        libre = shutil.disk_usage(dst).free
    except OSError:
        return  # certains partages réseau ne l'indiquent pas
    if besoin > 0 and besoin + plus_gros > libre:
        raise Erreur(tr("Espace insuffisant sur la destination : {} Mo nécessaires, {} Mo libres.").format((besoin + plus_gros) // 1_000_000 + 1, libre // 1_000_000))

def executer(tache, plan, actions, stop=None, progres=None):
    """Exécute les actions retenues. Renvoie un compte rendu."""
    src, dst, journal = plan["src"], plan["dst"], plan["journal"]
    if racines(tache) != (src, dst):
        raise Erreur(tr("La tâche a changé : relancez l'analyse."))
    verifier_espace(dst, actions, tache.get("archiver", True))
    archive = os.path.join(dst, ARCHIVES, f"{datetime.now():%Y-%m-%d_%H-%M-%S_%f}")
    bilan = {"copier": 0, "ecraser": 0, "conserver": 0, "effacer": 0, "erreurs": [], "annule": False,
             "liens": plan["liens"]}
    for i, a in enumerate(actions):
        if stop and stop.is_set():
            bilan["annule"] = True
            break
        rel, genre = a["rel"], a["type"]
        source, cible = os.path.join(src, rel), os.path.join(dst, rel)
        if progres:
            progres(i, len(actions), rel)
        try:
            lien = obstacle(dst, rel)  # apparu depuis l'analyse
            if lien:
                raise Erreur(tr("lien symbolique dans la destination") + f" ({lien})")
            if signature(cible) != (tuple(a["dst"]) if a["dst"] else None) or (
                    genre != "effacer" and signature(source) != tuple(a["src"])) or (
                    genre == "effacer" and os.path.lexists(source)):
                raise Erreur(tr("modifié depuis l'analyse, ignoré"))
            if genre in ("ecraser", "effacer") and tache.get("archiver", True):
                copier(cible, os.path.join(archive, rel))
            if genre == "effacer":
                deverrouiller(cible)
                os.remove(cible)
                journal.pop(rel, None)
                dossier = os.path.dirname(rel)
                while dossier and not os.path.isdir(os.path.join(src, dossier)):
                    try:
                        os.rmdir(os.path.join(dst, dossier))
                    except OSError:
                        break
                    dossier = os.path.dirname(dossier)
            elif genre == "conserver":
                copier(source, nom_libre(cible))
                journal[rel] = {"paire": [list(a["src"]), list(a["dst"])], "copie": list(a["src"])}
            else:
                copier(source, cible)
                journal[rel] = {"paire": [list(a["src"]), list(signature(cible))]}
            bilan[genre] += 1
        except (OSError, Erreur) as e:
            bilan["erreurs"].append(f"{rel} : {e}")
    nom = f"journal-{tache['id']}.json"
    ecrire_json(nom, {**lire_json(nom, {}), "racines": [court(src), court(dst)], "fichiers": journal})
    return bilan

# Archives
def dossier_destination(tache):
    d = tache["b"] if tache.get("sens", "ab") == "ab" else tache["a"]
    if not os.path.isdir(d):
        raise Erreur(tr("Dossier introuvable (disque débranché ?) :\n{}").format(d))
    return long(os.path.realpath(d))

def date_archive(nom):
    try:
        return datetime.strptime(nom, "%Y-%m-%d_%H-%M-%S_%f")
    except ValueError:
        return None

def lister_archives(tache):
    """[(date, chemin relatif, chemin complet, taille)], les plus récentes d'abord."""
    dst, liste = dossier_destination(tache), []
    for racine in (os.path.join(dst, ARCHIVES), os.path.join(dst, ANCIENNES)):
        if not os.path.isdir(racine) or os.path.islink(racine):
            continue
        for nom in os.listdir(racine):
            date, d = date_archive(nom), os.path.join(racine, nom)
            if date and os.path.isdir(d):
                for ici, _, fichiers in os.walk(d):
                    for f in fichiers:
                        c = os.path.join(ici, f)
                        liste.append((date, os.path.relpath(c, d), c, os.lstat(c).st_size))
    return sorted(liste, key=lambda x: (-x[0].timestamp(), x[1]))

def restaurer(tache, chemin, rel):
    """Remet un fichier archivé à sa place ; la version remplacée est archivée."""
    dst = dossier_destination(tache)
    cible = os.path.join(dst, rel)
    if not contient(dst, os.path.realpath(os.path.dirname(cible))) or os.path.islink(cible):
        raise Erreur(tr("Restauration refusée : lien symbolique dans la destination."))
    if os.path.exists(cible):
        copier(cible, os.path.join(dst, ARCHIVES, f"{datetime.now():%Y-%m-%d_%H-%M-%S_%f}", rel))
    copier(chemin, cible)

def purger(tache, jours):
    """Efface les archives de plus de `jours` jours. Renvoie le nombre de dossiers effacés."""
    dst, n = dossier_destination(tache), 0
    def forcer(fonction, chemin, _):
        deverrouiller(chemin)
        fonction(chemin)
    for racine in (os.path.join(dst, ARCHIVES), os.path.join(dst, ANCIENNES)):
        if not os.path.isdir(racine) or os.path.islink(racine):
            continue
        for nom in os.listdir(racine):
            date, d = date_archive(nom), os.path.join(racine, nom)
            if date and (datetime.now() - date).days >= jours and os.path.isdir(d) and not os.path.islink(d):
                shutil.rmtree(d, onerror=forcer)
                n += 1
    return n

# Sauvegarde de la liste des tâches
def exporter(taches, fichier, groupes=None):
    Path(fichier).write_text(json.dumps({"vifsync": 1, "taches": taches, "groupes": groupes or {}}, indent=2), encoding="utf-8")

def importer(taches, fichier):
    """Fusionne le fichier avec la liste ; une tâche de même identifiant est remplacée."""
    try:
        contenu = json.loads(Path(fichier).read_text(encoding="utf-8"))
        assert contenu["vifsync"] == 1
        nouvelles = contenu["taches"]
        for t in nouvelles:
            assert all(isinstance(t[k], str) for k in ("id", "nom", "a", "b")) and t["id"].isalnum()
            assert t["mode"] in MODES and t.get("sens", "ab") in ("ab", "ba")
            assert isinstance(t.get("groupe", ""), str) and isinstance(t.get("exclusions", ""), str)
            if t.get("sens") == "ba":
                t.update(a=t["b"], b=t["a"])
            t["sens"] = "ab"
            t["archiver"] = bool(t.get("archiver", True))
            t["confirmer"] = bool(t.get("confirmer", True))
            t.setdefault("exclusions", "")
            t["effacer_auto"] = False  # à réautoriser sur ce poste
            if not planif.valide(t.get("planif")):
                t.pop("planif", None)
    except (OSError, ValueError, KeyError, TypeError, AssertionError, AttributeError):
        raise Erreur(tr("Ce fichier n'est pas une sauvegarde VifSync valide."))
    par_id = {t["id"]: t for t in taches}
    par_id.update({t["id"]: t for t in nouvelles})
    return list(par_id.values()), len(nouvelles)

def groupes_du_fichier(fichier):
    """Planifications de groupes d'une sauvegarde déjà validée par importer()."""
    g = json.loads(Path(fichier).read_text(encoding="utf-8")).get("groupes")
    return {n: {"planif": v["planif"], "effacer": False} for n, v in g.items()
            if isinstance(v, dict) and planif.valide(v.get("planif"))} if isinstance(g, dict) else {}
