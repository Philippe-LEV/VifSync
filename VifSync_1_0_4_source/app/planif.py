"""Calcul des échéances. jours : 0 à 6 (lundi à dimanche) ou 1 à 31 (0 = dernier du mois)."""
from datetime import datetime, time, timedelta

HEURES = [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 30)]

def valide(p):
    try:
        jours = range(7) if p["type"] == "semaine" else range(32)
        return (p["type"] in ("semaine", "mois") and bool(p["jours"]) and bool(p["heures"])
                and all(j in jours for j in p["jours"]) and all(h in HEURES for h in p["heures"]))
    except (KeyError, TypeError):
        return False

def jour_choisi(p, d):
    if p["type"] == "semaine":
        return d.weekday() in p["jours"]
    return d.day in p["jours"] or (0 in p["jours"] and (d + timedelta(days=1)).day == 1)

def prochaine(p, apres):
    for n in range(400):
        d = apres.date() + timedelta(days=n)
        if jour_choisi(p, d):
            for h in sorted(p["heures"]):
                quand = datetime.combine(d, time.fromisoformat(h))
                if quand > apres:
                    return quand
