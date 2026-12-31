import os, sys, tempfile, threading
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, "app")
os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp()
import moteur as m

def monde(mode, sens="ab"):
    r = Path(tempfile.mkdtemp()); a, b = r / "a", r / "b"
    for p, t, date in ((a / "neuf.txt", "n", 1000), (a / "s/mod.txt", "version A", 2000),
                       (b / "s/mod.txt", "vB", 1000), (b / "vieux/x.txt", "x", 1000),
                       (a / "pareil", "p", 100), (b / "pareil", "p", 9000)):
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t); os.utime(p, (date, date))
    return a, b, {"id": mode + sens, "a": str(a), "b": str(b), "mode": mode, "sens": sens}

def jouer(t):
    plan = m.analyser(t)
    res = m.executer(t, plan, plan["actions"])
    assert not res["erreurs"], res
    return res

a, b, t = monde("maj"); jouer(t)
assert (b / "s/mod.txt").read_text() == "version A" and (b / "vieux/x.txt").exists()
assert next((b / m.ARCHIVES).rglob("mod.txt")).read_text() == "vB"
assert m.analyser(t)["actions"] == []
a, b, t = monde("ajout"); jouer(t)
assert (b / "s/mod.txt").read_text() == "vB" and len(list((b / "s").iterdir())) == 2
assert m.analyser(t)["actions"] == []
a, b, t = monde("miroir"); jouer(t)
assert not (b / "vieux").exists() and (b / "neuf.txt").exists()
assert next((b / m.ARCHIVES).rglob("x.txt")).read_text() == "x"
assert m.analyser(t)["actions"] == []
a, b, t = monde("miroir", "ba"); jouer(t)
assert (a / "s/mod.txt").read_text() == "vB" and not (a / "neuf.txt").exists()
# sécurités
for change in ({"a": tempfile.mkdtemp()}, {"b": "/absent"}, "meme"):
    u = monde("miroir")[2]
    u.update({"b": u["a"]} if change == "meme" else change)
    try:
        m.analyser(u); raise AssertionError(change)
    except m.Erreur:
        pass
a, b, t = monde("maj"); plan = m.analyser(t); (b / "s/mod.txt").write_text("changé après")
assert m.executer(t, plan, plan["actions"])["erreurs"] and (b / "s/mod.txt").read_text() == "changé après"
a, b, t = monde("miroir"); t["exclusions"] = "vieux"; jouer(t); assert (b / "vieux/x.txt").exists()
e = threading.Event(); e.set()
try:
    m.analyser(t, e); raise AssertionError
except m.Annule:
    pass
print("moteur : tous les tests passent")
# archives, sauvegarde de la liste, versions
a, b, t = monde("maj"); jouer(t)
date, rel, chemin, _ = m.lister_archives(t)[0]
m.restaurer(t, chemin, rel); assert (b / rel).read_text() == "vB" and len(m.lister_archives(t)) == 2
assert m.purger(t, 1) == 0 and m.purger(t, 0) == 2 and m.lister_archives(t) == []
f = Path(tempfile.mkdtemp()) / "l.json"
t.update(nom="x", groupe="Musique"); m.exporter([t], f)
liste, n = m.importer([], f); assert n == 1 and liste[0]["groupe"] == "Musique"
f.write_text('{"vifsync": 1, "taches": [{"id": "../x"}]}')
try:
    m.importer([], f); raise AssertionError
except m.Erreur:
    pass
import maj
assert maj.numero("v1.10.0") > maj.numero(maj.VERSION) > maj.numero("0.2.0")
print("archives, liste et versions : OK")
# suivi de l'analyse
a, b, t = monde("maj"); vus = []
m.analyser(t, info=lambda *x: vus.append(x))
assert {x[0] for x in vus} == {1, 2, 3} and vus[0][2] == 0
vus.clear(); m.analyser(t, info=lambda *x: vus.append(x))
assert vus[0][2] == 3
print("suivi de l'analyse : OK")
# planification
import planif
from datetime import datetime as D
p = {"type": "semaine", "jours": [0], "heures": ["08:30"]}
assert planif.prochaine(p, D(2026, 12, 31, 12)) == D(2027, 1, 4, 8, 30)
p = {"type": "mois", "jours": [0], "heures": ["00:00", "23:30"]}
assert planif.prochaine(p, D(2027, 2, 1)) == D(2027, 2, 28, 0, 0)
assert not planif.valide({"type": "mois", "jours": [], "heures": []})
# lien dans la source : suivi, jamais effacé
a, b, t = monde("miroir"); jouer(t)
ext = Path(tempfile.mkdtemp()); (ext / "m.mp3").write_text("m"); os.symlink(ext, a / "lien")
jouer(t); assert (b / "lien/m.mp3").read_text() == "m" and m.analyser(t)["actions"] == []
ext.rename(str(ext) + "-parti")
r = m.analyser(t); assert r["actions"] == [] and r["ignores"]
print("planification et liens : OK")
# espace libre
import shutil, collections
a, b, t = monde("maj"); plan = m.analyser(t); vrai = shutil.disk_usage
shutil.disk_usage = lambda d: collections.namedtuple("U", "free")(0)
try:
    m.executer(t, plan, plan["actions"]); raise AssertionError
except m.Erreur as e:
    assert "Espace" in str(e) and not (b / "neuf.txt").exists()
shutil.disk_usage = vrai
print("espace libre : OK")

# traductions : aucun texte oublié dans lang/en.json
import ast, json
app = Path(__file__).resolve().parent / "app"
en = json.loads((app / "lang/en.json").read_text(encoding="utf-8"))
for f in app.glob("*.py"):
    for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr" and isinstance(n.args[0], ast.Constant):
            cle = n.args[0].value
            assert cle in en, (f.name, cle)
            assert en[cle].count("{") == cle.count("{"), cle
print("traductions : OK")
# liens dans la destination : signalés à l'analyse, ignorés sans erreur
a, b, t = monde("miroir"); dehors = Path(tempfile.mkdtemp()); (dehors / "f").write_text("intact")
(a / "d").mkdir(); (a / "d/1").write_text("1"); (a / "d/2").write_text("2")
os.symlink(dehors, b / "d"); os.symlink(dehors / "f", b / "neuf.txt")
plan = m.analyser(t)
assert plan["liens"] == sorted([os.path.join(plan["dst"], "d"), os.path.join(plan["dst"], "neuf.txt")])
res = m.executer(t, plan, plan["actions"])
assert not res["erreurs"] and res["liens"] == plan["liens"] and (b / "s/mod.txt").read_text() == "version A"
assert (dehors / "f").read_text() == "intact" and len(list(dehors.iterdir())) == 1
print("liens dans la destination : OK")
# Windows : destination à la racine d'un partage réseau
import ntpath
vrai_chemin = m.os.path; m.os = type("O", (), {"path": ntpath})
assert m.contient(r"\\pc\bd", r"\\pc\bd\Album") and not m.contient(r"\\pc\bd", r"\\pc\bd2")
m.os = os
print("partage réseau : OK")
