#!/usr/bin/env python3
"""VifSync (Windows et Linux, Qt)."""
import i18n
from i18n import tr
import json, os, sys, threading, time, uuid
from datetime import datetime, timedelta
from pathlib import Path
try:  # PySide6 sous Windows, PyQt5 sous Linux
    from PySide6.QtCore import QLibraryInfo, QTranslator, QSize, Qt, QTimer, QUrl
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPalette, QPixmap
    from PySide6.QtWidgets import *
except ImportError:
    from PyQt5.QtCore import QLibraryInfo, QTranslator, QSize, Qt, QTimer, QUrl
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket
    from PyQt5.QtGui import QColor, QDesktopServices, QIcon, QPalette, QPixmap
    from PyQt5.QtWidgets import *
import maj, moteur, planif
from maj import VERSION

ICONE = str(next((p for p in (Path(__file__).with_name("vifsync.png"),
                              Path(__file__).resolve().parent.parent / "windows" / "vifsync.png")
                  if p.exists()), "vifsync.png"))
NOMS = {"copier": tr("Copier"), "ecraser": tr("Écraser"), "conserver": tr("Garder les deux"), "effacer": tr("Effacer")}
COULEURS = {"copier": "#16a34a", "ecraser": "#d97706", "conserver": "#2f6f43", "effacer": "#dc2626"}
STYLE = """
#barre { background: #1f2937; }
#barre QLabel { color: white; }
#barre QLabel#titre { color: #8FD694; font-size: 20px; font-weight: bold; }
#barre QLabel#mention { color: #9ca3af; font-size: 11px; }
#barre QPushButton { background: transparent; color: white; border: none; border-radius: 4px;
  text-align: left; padding: 10px 12px; }
#barre QPushButton:hover { background: #374151; }
#barre QPushButton:checked { background: #2f6f43; }
QLabel#alerte { color: #dc2626; font-weight: bold; }
"""

THEMES = {"systeme": tr("Comme le système"), "clair": tr("Clair"), "fonce": tr("Foncé")}

def systeme_sombre():
    if sys.platform != "win32":
        import subprocess
        for nom in ("color-scheme", "gtk-theme"):
            try:
                v = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", nom],
                                   capture_output=True, text=True, timeout=2).stdout.lower()
                if "dark" in v:
                    return True
            except (OSError, subprocess.SubprocessError):
                pass
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as cle:
            return winreg.QueryValueEx(cle, "AppsUseLightTheme")[0] == 0
    except (ImportError, OSError):
        return False

def appliquer_theme(choix):
    sombre = systeme_sombre() if choix == "systeme" else choix == "fonce"
    roles = ("Window", "WindowText", "Base", "AlternateBase", "Text", "Button", "ButtonText",
             "ToolTipBase", "ToolTipText", "PlaceholderText", "Light", "Midlight", "Mid", "Dark", "Shadow")
    couleurs = (("#2b2b2b", "#eeeeee", "#1f1f1f", "#273a2d", "#eeeeee", "#3a3a3a", "#eeeeee",
                 "#3a3a3a", "#eeeeee", "#999999", "#555555", "#474747", "#333333", "#1a1a1a", "#000000") if sombre else
                ("#f0f0f0", "#1f2937", "#ffffff", "#D3E4D6", "#1f2937", "#e9ecea", "#1f2937",
                 "#ffffff", "#1f2937", "#8a8f98", "#ffffff", "#f4f5f4", "#c3c9c5", "#9aa19c", "#6b716d"))
    p = QPalette()
    for role, couleur in zip(roles, couleurs):
        p.setColor(getattr(QPalette, role), QColor(couleur))
    p.setColor(QPalette.Highlight, QColor("#2f6f43"))
    p.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    for role in ("Text", "ButtonText", "WindowText"):
        p.setColor(QPalette.Disabled, getattr(QPalette, role), QColor("#9ca3af"))
    indications = QApplication.styleHints()
    if hasattr(indications, "setColorScheme"):  # Qt 6.8 : barre de titre et fenêtres assorties
        indications.setColorScheme(Qt.ColorScheme.Dark if sombre else Qt.ColorScheme.Light)
    QApplication.instance().setPalette(p)

def dire(parent, texte, icone=QMessageBox.Information):
    QMessageBox(icone, "VifSync", texte, QMessageBox.Ok, parent).exec()

def demander(parent, texte, oui=tr("Oui"), non=tr("Non")):
    b = QMessageBox(QMessageBox.Warning, "VifSync", texte, parent=parent)
    accepter = b.addButton(oui, QMessageBox.AcceptRole)
    b.setDefaultButton(b.addButton(non, QMessageBox.RejectRole))
    b.exec()
    return b.clickedButton() == accepter

def bouton(texte, action):
    b = QPushButton(texte)
    b.clicked.connect(lambda _=False: action())
    return b

def tableau(titres):
    t = QTableWidget(0, len(titres))
    t.setHorizontalHeaderLabels(titres)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setAlternatingRowColors(True)
    return t

def largeurs(vue):
    """Largeurs des colonnes, sauf la dernière qui occupe la place restante."""
    return [vue.columnWidth(c) for c in range(vue.columnCount() - 1)]

def regler_colonnes(vue, nom, defaut):
    entete = vue.header() if isinstance(vue, QTreeWidget) else vue.horizontalHeader()
    entete.setSectionResizeMode(QHeaderView.Interactive)  # redimensionnables à la souris
    entete.setStretchLastSection(True)
    choix = moteur.lire_json("parametres.json", {}).get("colonnes", {}).get(nom)
    for c, largeur in enumerate(choix or defaut):
        vue.setColumnWidth(c, largeur)
    vue.nom_colonnes, vue.largeurs_auto = nom, largeurs(vue)

def garder_colonnes(*vues):
    """Ne mémorise que les tableaux dont l'utilisateur a changé les largeurs."""
    modifiees = {v.nom_colonnes: largeurs(v) for v in vues if largeurs(v) != v.largeurs_auto}
    if modifiees:
        p = moteur.lire_json("parametres.json", {})
        p.setdefault("colonnes", {}).update(modifiees)
        moteur.ecrire_json("parametres.json", p)

def remplir(t, lignes):
    t.setRowCount(len(lignes))
    for r, ligne in enumerate(lignes):
        for c, texte in enumerate(ligne):
            t.setItem(r, c, QTableWidgetItem(str(texte)))

class Tache(QDialog):
    def __init__(self, parent, v, groupes):
        super().__init__(parent)
        self.v = v
        self.setWindowTitle(tr("Tâche"))
        self.setMinimumWidth(600)
        f = QFormLayout(self)
        self.nom = QLineEdit(v["nom"])
        f.addRow(tr("Nom"), self.nom)
        self.groupe = QComboBox()
        self.groupe.setEditable(True)
        self.groupe.addItems([""] + groupes)
        self.groupe.setCurrentText(v.get("groupe", ""))
        f.addRow(tr("Groupe (facultatif)"), self.groupe)
        self.a = self.dossier(f, tr("Source"), v["a"])
        self.b = self.dossier(f, tr("Destination"), v["b"])
        def inverser():
            x, y = self.a.text(), self.b.text()
            self.a.setText(y)
            self.b.setText(x)
        f.addRow(bouton(tr("Inverser source et destination"), inverser))
        self.mode = self.liste(f, tr("Mode"), moteur.MODES, v["mode"])
        self.excl = QLineEdit(v["exclusions"])
        f.addRow(tr("Exclure (séparés par ,)"), self.excl)
        self.arch = QCheckBox(tr("Archiver les fichiers écrasés ou effacés"), checked=v["archiver"])
        self.conf = QCheckBox(tr("Demander confirmation avant d'effacer"), checked=v["confirmer"])
        f.addRow(self.arch)
        f.addRow(self.conf)
        boutons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        boutons.accepted.connect(self.valider)
        boutons.rejected.connect(self.reject)
        f.addRow(boutons)

    def dossier(self, f, texte, valeur):
        champ, ligne = QLineEdit(valeur), QHBoxLayout()
        def parcourir():
            d = QFileDialog.getExistingDirectory(self, texte, champ.text())
            if d:
                champ.setText(d)
        ligne.addWidget(champ)
        ligne.addWidget(bouton(tr("Parcourir…"), parcourir))
        f.addRow(texte, ligne)
        return champ

    def liste(self, f, texte, choix, valeur):
        w = QComboBox()
        for cle, libelle in choix.items():
            w.addItem(libelle, cle)
        w.setCurrentIndex(w.findData(valeur))
        f.addRow(texte, w)
        return w

    def resultat(self):
        return {**self.v, "groupe": self.groupe.currentText().strip(), "id": self.v.get("id") or uuid.uuid4().hex, "nom": self.nom.text().strip(),
                "a": self.a.text().strip(), "b": self.b.text().strip(), "sens": "ab",
                "mode": self.mode.currentData(), "exclusions": self.excl.text(),
                "archiver": self.arch.isChecked(), "confirmer": self.conf.isChecked()}

    def valider(self):
        r = self.resultat()
        if r["nom"] and r["a"] and r["b"]:
            self.accept()
        else:
            dire(self, tr("Indiquez un nom et les deux dossiers."))

class Archives(QDialog):
    def __init__(self, parent, tache):
        super().__init__(parent)
        self.tache = tache
        self.setWindowTitle(tr("Archives – {}").format(tache['nom']))
        self.resize(760, 480)
        boite, barre = QVBoxLayout(self), QHBoxLayout()
        self.vue = tableau([tr("Archivé le"), tr("Fichier"), tr("Taille (Ko)")])
        regler_colonnes(self.vue, "archives", [160, 460])
        self.jours = QSpinBox()
        self.jours.setRange(1, 3650)
        self.jours.setValue(90)
        self.jours.setSuffix(tr(" jours"))
        for w in (bouton(tr("Restaurer"), self.restaurer), bouton(tr("Ouvrir le dossier"), self.ouvrir)):
            barre.addWidget(w)
        barre.addStretch()
        barre.addWidget(QLabel(tr("Plus de")))
        barre.addWidget(self.jours)
        barre.addWidget(bouton(tr("Purger"), self.purger))
        boite.addWidget(self.vue)
        boite.addLayout(barre)
        self.lister()

    def done(self, code):
        garder_colonnes(self.vue)
        super().done(code)

    def lister(self):
        self.liste = moteur.lister_archives(self.tache)
        remplir(self.vue, [(f"{d:%d/%m/%Y %H:%M:%S}", rel.encode("utf-8", "replace").decode(),
                            max(1, n // 1024)) for d, rel, _, n in self.liste])

    def essayer(self, action):
        try:
            action()
            self.lister()
        except (OSError, moteur.Erreur) as e:
            dire(self, str(e), QMessageBox.Warning)

    def choisi(self):
        lignes = self.vue.selectionModel().selectedRows()
        return self.liste[lignes[0].row()] if lignes else None

    def ouvrir(self):
        a = self.choisi()
        d = Path(moteur.court(a[2])).parent if a else Path(moteur.court(moteur.dossier_destination(self.tache))) / moteur.ARCHIVES
        if d.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))
        else:
            dire(self, tr("Aucune archive pour cette tâche."))

    def restaurer(self):
        a = self.choisi()
        if a and demander(self, tr("Restaurer « {} » dans la destination ?\n\nLa prochaine synchronisation peut le remplacer ou l'effacer à nouveau.").format(a[1])):
            self.essayer(lambda: moteur.restaurer(self.tache, a[2], a[1]))

    def purger(self):
        n = self.jours.value()
        if demander(self, tr("Effacer définitivement les archives de plus de {} jours ?").format(n)):
            self.essayer(lambda: moteur.purger(self.tache, n))

class Planification(QDialog):
    def __init__(self, parent, titre, p, effacer, archive):
        super().__init__(parent)
        self.setWindowTitle(tr("Planification – {}").format(titre))
        boite = QVBoxLayout(self)
        self.type = QComboBox()
        for cle, libelle in (("", tr("Aucune")), ("semaine", tr("Par semaine")), ("mois", tr("Par mois"))):
            self.type.addItem(libelle, cle)
        boite.addWidget(self.type)
        def grille(textes, valeurs, colonnes, choisies):
            w = QWidget()
            g, cases = QGridLayout(w), {}
            for i, (texte, v) in enumerate(zip(textes, valeurs)):
                cases[v] = QCheckBox(texte, checked=v in choisies)
                g.addWidget(cases[v], i // colonnes, i % colonnes)
            boite.addWidget(w)
            return w, cases
        sorte, jours = p.get("type", ""), p.get("jours", [])
        self.semaine = grille([tr("Lun"), tr("Mar"), tr("Mer"), tr("Jeu"), tr("Ven"), tr("Sam"), tr("Dim")], range(7), 7,
                              jours if sorte == "semaine" else [])
        self.mois = grille([str(j) for j in range(1, 32)] + [tr("Dernier")], list(range(1, 32)) + [0], 8,
                           jours if sorte == "mois" else [])
        self.heures = grille(planif.HEURES, planif.HEURES, 8, p.get("heures", []))
        self.effacer = QCheckBox(tr("Autoriser les effacements sans confirmation (archivage obligatoire)"),
                                 checked=effacer and archive)
        self.effacer.setEnabled(archive)
        boite.addWidget(self.effacer)
        boutons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        boutons.accepted.connect(self.valider)
        boutons.rejected.connect(self.reject)
        boite.addWidget(boutons)
        self.type.setCurrentIndex(max(0, self.type.findData(sorte)))
        self.type.currentIndexChanged.connect(lambda _: self.montrer())
        self.montrer()

    def montrer(self):
        sorte = self.type.currentData()
        self.semaine[0].setVisible(sorte == "semaine")
        self.mois[0].setVisible(sorte == "mois")
        self.heures[0].setVisible(bool(sorte))
        self.adjustSize()

    def resultat(self):
        sorte = self.type.currentData()
        if not sorte:
            return None
        jours = (self.semaine if sorte == "semaine" else self.mois)[1]
        return {"type": sorte, "jours": [v for v, c in jours.items() if c.isChecked()],
                "heures": [v for v, c in self.heures[1].items() if c.isChecked()]}

    def valider(self):
        r = self.resultat()
        if r is None or planif.valide(r):
            self.accept()
        else:
            dire(self, tr("Cochez au moins un jour et une heure."))

class Fenetre(QMainWindow):
    def __init__(self):
        super().__init__()
        self.taches = moteur.lire_taches()
        self.historique = moteur.lire_json("historique.json", [])
        self.plans, self.fil, self.suivis = [], None, []
        self.attente, self.sortir, self.icone = [], False, None
        self.a_notifier, self.page_clic, self.debut = [], None, 0
        self.stop = threading.Event()
        self.setWindowTitle("VifSync")
        self.resize(1150, 660)
        barre = QWidget(objectName="barre")
        barre.setAttribute(Qt.WA_StyledBackground, True)
        barre.setFixedWidth(200)
        cote = QVBoxLayout(barre)
        logo = QLabel(alignment=Qt.AlignCenter)
        logo.setPixmap(QPixmap(ICONE).scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        cote.addWidget(logo)
        cote.addWidget(QLabel("VifSync", objectName="titre", alignment=Qt.AlignCenter))
        self.pages, groupe, self.menus = QStackedWidget(), QButtonGroup(self), []
        for i, (nom, page) in enumerate(((tr("Tâches"), self.page_taches()), (tr("Aperçu"), self.page_apercu()),
                                         (tr("Historique"), self.page_historique()),
                                         (tr("Paramètres"), self.page_parametres()))):
            self.pages.addWidget(page)
            b = bouton(nom, lambda n=i: self.montrer(n))
            b.setCheckable(True)
            b.setChecked(i == 0)
            groupe.addButton(b)
            cote.addWidget(b)
            self.menus.append(b)
        cote.addStretch()
        cote.addWidget(QLabel(tr("Version {}\n© 2026 Philippe LEVEQUE\nLicence MIT\nAvec l'aide de Claude AI").format(VERSION),
                              objectName="mention", alignment=Qt.AlignCenter))
        droite, bas = QVBoxLayout(), QHBoxLayout()
        droite.setContentsMargins(0, 0, 12, 10)
        droite.addWidget(self.pages)
        self.progres = QProgressBar(maximum=1000)
        self.etat = QLabel(tr("Prêt"))
        self.etat.setTextFormat(Qt.PlainText)
        self.etat.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.annuler = bouton(tr("Annuler"), self.stop.set)
        self.annuler.setEnabled(False)
        bas.addWidget(self.etat, 1)
        bas.addWidget(self.progres, 2)
        bas.addWidget(self.annuler)
        droite.addLayout(bas)
        central = QWidget()
        corps = QHBoxLayout(central)
        corps.setContentsMargins(0, 0, 0, 0)
        corps.addWidget(barre)
        corps.addLayout(droite)
        self.setCentralWidget(central)
        self.setStyleSheet(STYLE)
        self.minuteur = QTimer(self)
        self.minuteur.timeout.connect(self.suivre)
        self.lister()
        remplir(self.hist, self.historique)
        if self.auto.isChecked():
            self.verifier_au_demarrage()
        self.installer_icone()
        self.horloge = QTimer(self)
        self.horloge.timeout.connect(self.verifier_planif)
        self.horloge.start(15000)
        QTimer.singleShot(1500, self.verifier_planif)

    def montrer(self, i):
        self.pages.setCurrentIndex(i)
        self.menus[i].setChecked(True)

    def page_taches(self):
        page = QWidget()
        boite, barre, bas = QVBoxLayout(page), QHBoxLayout(), QHBoxLayout()
        for texte, action in ((tr("Nouvelle tâche"), lambda: self.editer(None)), (tr("Modifier"), self.modifier),
                              (tr("Supprimer"), self.supprimer), (tr("Analyser"), self.analyser),
                              (tr("Exécuter le groupe"), self.executer_groupe), (tr("Planification"), self.planifier),
                              (tr("Archives"), self.archives)):
            barre.addWidget(bouton(texte, action))
        barre.addStretch()
        for texte, action in ((tr("Sauvegarder la liste"), self.sauvegarder), (tr("Importer"), self.importer)):
            bas.addWidget(bouton(texte, action))
        bas.addStretch()
        self.vue = QTreeWidget()
        self.vue.setHeaderLabels([tr("Nom"), tr("Source"), tr("Destination"), tr("Mode"), tr("Prochaine exécution"), tr("Dernière exécution"), tr("Résultat")])
        self.vue.setAlternatingRowColors(True)
        regler_colonnes(self.vue, "taches2", [160, 180, 180, 180, 130, 130])
        self.vue.itemDoubleClicked.connect(self.double_clic)
        boite.addLayout(barre)
        boite.addWidget(self.vue)
        boite.addLayout(bas)
        return page

    def page_apercu(self):
        page = QWidget()
        boite = QVBoxLayout(page)
        self.resume = QLabel(tr("Choisissez une tâche puis « Analyser »."), wordWrap=True)
        self.resume.setTextFormat(Qt.PlainText)
        self.alerte = QLabel(objectName="alerte", wordWrap=True)
        self.actions = tableau([tr("Faire – Action"), tr("Tâche"), tr("Fichier")])
        self.synchro = bouton(tr("Synchroniser"), self.synchroniser)
        self.synchro.setEnabled(False)
        self.panneau = tableau([tr("Tâche"), tr("État"), tr("Avancement"), tr("Fichiers"), tr("Durée"), tr("Dossier en cours")])
        self.panneau.setSelectionMode(QAbstractItemView.NoSelection)
        self.panneau.hide()
        regler_colonnes(self.panneau, "suivi", [180, 100, 220, 130, 70])
        regler_colonnes(self.actions, "apercu", [180, 180])
        for w in (self.resume, self.panneau, self.alerte, self.actions, self.synchro):
            boite.addWidget(w)
        return page

    def page_historique(self):
        self.hist = tableau([tr("Date"), tr("Tâche"), tr("Résultat"), tr("Erreurs")])
        regler_colonnes(self.hist, "historique", [140, 180, 420])
        page, bas = QWidget(), QHBoxLayout()
        boite = QVBoxLayout(page)
        boite.addWidget(self.hist)
        effacer = QPushButton(tr("Effacer l'historique"))
        effacer.clicked.connect(lambda _=False: self.effacer_historique())
        bas.addStretch()
        bas.addWidget(effacer)
        boite.addLayout(bas)
        return page

    def effacer_historique(self):
        if not self.historique:
            dire(self, tr("L'historique est déjà vide."))
        elif demander(self, tr("Effacer tout l'historique ?\nVos tâches et vos fichiers ne sont pas touchés.")):
            try:
                moteur.ecrire_json("historique.json", [])
            except OSError as e:
                dire(self, str(e), QMessageBox.Warning)
                return
            self.historique.clear()
            remplir(self.hist, self.historique)

    def page_parametres(self):
        page = QWidget()
        f = QFormLayout(page)
        self.theme = QComboBox()
        for cle, libelle in THEMES.items():
            self.theme.addItem(libelle, cle)
        choix = moteur.lire_json("parametres.json", {}).get("theme", "systeme")
        self.theme.setCurrentIndex(max(0, self.theme.findData(choix)))
        appliquer_theme(self.theme.currentData())
        self.theme.currentIndexChanged.connect(lambda _: self.changer_theme())
        self.theme.setFixedWidth(220)
        f.addRow(tr("Thème"), self.theme)
        langue = QComboBox()
        for code, nom in [("", tr("Comme le système")), *i18n.langues().items()]:
            langue.addItem(nom, code)
        langue.setCurrentIndex(max(0, langue.findData(i18n.choix())))
        langue.setFixedWidth(220)
        def changer_langue(_):
            i18n.regler(langue.currentData())
            dire(self, tr("Appliqué au prochain lancement."))
        langue.currentIndexChanged.connect(changer_langue)
        f.addRow(tr("Langue"), langue)
        session = QCheckBox(tr("Lancer VifSync à l'ouverture de session"), checked=maj.session_active())
        session.setEnabled(bool(maj.desinstallateur()))  # version installée seulement
        session.toggled.connect(maj.regler_session)
        f.addRow(session)
        notif = moteur.lire_json("parametres.json", {}).get("notif", {})
        for cle, texte, defaut in (("analyse", tr("Notifier la fin d'une analyse"), True),
                                   ("debut", tr("Notifier le démarrage d'une synchronisation"), True),
                                   ("fin", tr("Notifier la fin d'une synchronisation"), True),
                                   ("alerte", tr("Toujours signaler les échecs et effacements en attente"), True),
                                   ("discret", tr("Ne pas notifier quand VifSync est au premier plan"), False)):
            case = QCheckBox(texte, checked=notif.get(cle, defaut))
            case.toggled.connect(lambda oui, c=cle: self.regler(
                "notif", {**moteur.lire_json("parametres.json", {}).get("notif", {}), c: oui}))
            f.addRow(case)
        self.auto = QCheckBox(tr("Vérifier les mises à jour au démarrage"),
                              checked=moteur.lire_json("parametres.json", {}).get("verif_maj", False))
        self.auto.toggled.connect(lambda oui: self.regler("verif_maj", oui))
        f.addRow(self.auto)
        for texte, action in ((tr("Vérifier les mises à jour"), self.mettre_a_jour),
                              (tr("Désinstaller VifSync"), self.desinstaller)):
            ligne = QHBoxLayout()
            b = bouton(texte, action)
            b.setFixedWidth(220)
            ligne.addWidget(b)
            ligne.addStretch()  # le bouton ne s'étire pas sur toute la page
            f.addRow(ligne)
        return page

    def regler(self, cle, valeur):
        p = moteur.lire_json("parametres.json", {})
        p[cle] = valeur
        moteur.ecrire_json("parametres.json", p)

    def changer_theme(self):
        choix = self.theme.currentData()
        self.regler("theme", choix)
        appliquer_theme(choix)

    def lister(self):
        courant = self.vue.currentItem()
        courant = courant.data(0, Qt.UserRole) if courant else None
        reglages = moteur.lire_json("groupes.json", {})
        def echeance(p):
            return f"{planif.prochaine(p, datetime.now()):%d/%m/%Y %H:%M}" if planif.valide(p) else ""
        self.vue.clear()
        groupes = {}
        for t in sorted(self.taches, key=lambda t: (t.get("groupe", "").lower(), t["nom"].lower())):
            g = t.get("groupe", "")
            if g not in groupes:
                groupes[g] = QTreeWidgetItem(self.vue, [g or tr("Sans groupe")])
                groupes[g].setData(0, Qt.UserRole, ["g", g])
                police = groupes[g].font(0)
                police.setBold(True)
                groupes[g].setFont(0, police)
                groupes[g].setText(4, echeance(reglages.get(g, {}).get("planif")))
                groupes[g].setSizeHint(0, QSize(0, 30))
                if courant == ["g", g]:
                    self.vue.setCurrentItem(groupes[g])
            resultat = t.get("resultat", "")
            e = QTreeWidgetItem(groupes[g], [t["nom"], t["a"], t["b"], moteur.MODES[t["mode"]],
                                             echeance(t.get("planif")), t.get("derniere", tr("Jamais")), resultat])
            e.setSizeHint(0, QSize(0, 30))  # lignes un peu plus hautes
            e.setData(0, Qt.UserRole, ["t", t["id"]])
            if resultat:
                e.setForeground(6, QColor("#16a34a" if resultat in ("Réussi", "Succeeded") else
                                          "#d97706" if resultat.startswith(("En attente", "Waiting")) else "#dc2626"))
            if courant == ["t", t["id"]]:
                self.vue.setCurrentItem(e)
        self.vue.expandAll()

    def selection(self):
        e = self.vue.currentItem()
        if e is None:
            dire(self, tr("Sélectionnez d'abord une tâche."))
            return None
        return e.data(0, Qt.UserRole)

    def choisie(self):
        s = self.selection()
        if s is None:
            return None
        if s[0] != "t":
            dire(self, tr("Sélectionnez une tâche, pas un groupe."))
            return None
        return next(i for i, t in enumerate(self.taches) if t["id"] == s[1])

    def modifier(self):
        i = self.choisie()
        if i is not None:
            self.editer(i)

    def editer(self, i):
        v = self.taches[i] if i is not None else {"nom": "", "a": "", "b": "", "mode": "maj",
                                                  "exclusions": "*.tmp, Thumbs.db", "archiver": True,
                                                  "confirmer": True}
        d = Tache(self, v, sorted({t["groupe"] for t in self.taches if t.get("groupe")}))
        if d.exec():
            if i is None:
                self.taches.append(d.resultat())
            else:
                self.taches[i] = d.resultat()
            self.enregistrer()

    def supprimer(self):
        i = self.choisie()
        if i is not None and demander(self, tr("Supprimer la tâche « {} » ?\nLes dossiers ne sont pas touchés.").format(self.taches[i]['nom'])):
            del self.taches[i]
            self.enregistrer()

    def enregistrer(self):
        moteur.ecrire_json("taches.json", self.taches)
        self.oublier_plan()
        self.lister()

    def archives(self):
        i = self.choisie()
        if i is not None:
            try:
                Archives(self, self.taches[i]).exec()
            except (OSError, moteur.Erreur) as e:
                dire(self, str(e), QMessageBox.Warning)

    def sauvegarder(self):
        f = QFileDialog.getSaveFileName(self, tr("Sauvegarder la liste"),
                                        str(Path.home() / "vifsync-taches.json"), "JSON (*.json)")[0]
        if f:
            try:
                moteur.exporter(self.taches, f, moteur.lire_json("groupes.json", {}))
                dire(self, tr("Liste sauvegardée dans :\n{}").format(f))
            except OSError as e:
                dire(self, str(e), QMessageBox.Warning)

    def importer(self):
        f = QFileDialog.getOpenFileName(self, tr("Importer une liste"), str(Path.home()), "JSON (*.json)")[0]
        if f and demander(self, tr("Ajouter les tâches de ce fichier ?\nLes tâches déjà présentes seront remplacées.")):
            try:
                self.taches, n = moteur.importer(self.taches, f)
                moteur.ecrire_json("groupes.json", {**moteur.lire_json("groupes.json", {}),
                                                    **moteur.groupes_du_fichier(f)})
                self.enregistrer()
                dire(self, tr("{} tâche(s) importée(s). Vérifiez leurs dossiers avant de synchroniser.").format(n))
            except moteur.Erreur as e:
                dire(self, str(e), QMessageBox.Warning)

    # Mise à jour et désinstallation
    def verifier_au_demarrage(self):
        sortie = []
        def fil():
            try:
                sortie.append(maj.verifier())
            except Exception:  # silencieux au démarrage
                sortie.append(None)
        def attendre():
            if not sortie or (sortie[0] and self.fil):
                QTimer.singleShot(500, attendre)
            elif sortie[0]:
                self.proposer(sortie[0])
        threading.Thread(target=fil, daemon=True).start()
        attendre()

    def mettre_a_jour(self):
        self.lancer(lambda p: maj.verifier(), self.proposer)

    def proposer(self, info):
        if not info:
            dire(self, tr("VifSync {} est à jour.").format(VERSION))
        elif demander(self, tr("La version {} est disponible. La télécharger et l'installer ?").format(info['version'])):
            self.lancer(lambda p: maj.telecharger(info, self.stop, p), self.installer)

    def installer(self, fichier):
        if sys.platform == "win32":
            maj.installer(fichier)
            self.arreter()
        else:
            self.lancer(lambda p: maj.installer(fichier),
                        lambda _: (dire(self, tr("Mise à jour installée. Relancez VifSync.")), self.arreter()))

    def desinstaller(self):
        if not maj.desinstallateur():
            dire(self, tr("VifSync n'est pas installé (lancé depuis les sources ou en version portable)."))
        elif demander(self, tr("Désinstaller VifSync ?\nVos tâches et votre historique sont conservés.")):
            if sys.platform == "win32":
                maj.regler_session(False)
                maj.desinstaller()
                self.arreter()
            else:
                self.lancer(lambda p: maj.desinstaller(),
                            lambda _: (maj.regler_session(False), dire(self, tr("VifSync est désinstallé.")), self.arreter()))

    def oublier_plan(self):
        self.plans = []
        self.panneau.hide()
        self.actions.setRowCount(0)
        self.synchro.setEnabled(False)
        self.alerte.setText("")
        self.resume.setText(tr("Choisissez une tâche puis « Analyser »."))

    # Travail en arrière-plan, suivi par un minuteur
    def lancer(self, travail, fini, suivis=None):
        self.stop.clear()
        self.suivi, self.sortie, self.fini = (None, ""), [], fini
        def progres(i, n, rel):
            self.suivi = (i / n if n else None, rel)  # None : total inconnu
        def fil():
            try:
                self.sortie.append((travail(progres), None))
            except moteur.Annule:
                self.sortie.append((None, tr("Opération annulée.")))
            except Exception as e:  # tout signaler à l'utilisateur
                self.sortie.append((None, str(e)))
        self.suivis = suivis or []
        # pendant une analyse la page reste active, pour que le panneau ne soit pas grisé
        self.occuper(True, pages=not suivis)
        self.fil = threading.Thread(target=fil, daemon=True)
        self.fil.start()
        self.minuteur.start(100)

    def occuper(self, oui, pages=True):
        self.annuler.setEnabled(oui)
        self.pages.setEnabled(not (oui and pages))
        for b in self.menus:
            b.setEnabled(not oui)

    def suivre(self):
        part, rel = self.suivi
        if part is None:  # barre animée tant que le total est inconnu
            self.progres.setRange(0, 0)
        else:
            self.progres.setRange(0, 1000)
            self.progres.setValue(int(part * 1000))
        self.etat.setText(rel.encode("utf-8", "replace").decode() or tr("Traitement…"))
        if self.suivis:
            if self.sortie:
                for v in self.suivis:
                    if v["etat"] in (tr("En cours"), tr("En attente")):
                        v.update(etat=tr("Annulée"), fin=time.monotonic())
            self.dessiner()
        self.vider_notifications()
        if self.icone:
            avance = "" if part is None else f" {int(part * 100)} %"
            self.icone.setToolTip(tr("VifSync{} – {}").format(avance, rel)[:120])
        if not self.sortie:
            return
        self.minuteur.stop()
        self.fil = None
        self.occuper(False)
        self.progres.setRange(0, 1000)
        self.progres.setValue(0)
        self.etat.setText(tr("Prêt"))
        self.infobulle()
        resultat, erreur = self.sortie[0]
        if erreur:
            dire(self, erreur, QMessageBox.Warning)
        else:
            self.fini(resultat)

    def double_clic(self, element, _):
        if element.data(0, Qt.UserRole)[0] == "t":
            self.analyser()

    def analyser(self):
        s = self.selection()
        if s:
            cle = "id" if s[0] == "t" else "groupe"
            self.preparer([t for t in self.taches if t.get(cle, "") == s[1]])

    def executer_groupe(self):
        s = self.selection()
        if s:
            g = s[1] if s[0] == "g" else next(t for t in self.taches if t["id"] == s[1]).get("groupe", "")
            if s[0] == "t" and not g:
                dire(self, tr("Cette tâche n'appartient à aucun groupe."))
                return
            self.preparer([t for t in self.taches if t.get("groupe", "") == g])

    def preparer(self, taches):
        if self.fil:
            return
        self.oublier_plan()
        taches = [dict(t) for t in sorted(taches, key=lambda t: t["nom"].lower())]
        def travail(progres):
            plans = []
            for t, v in zip(taches, suivis):
                v.update(etat=tr("En cours"), debut=time.monotonic())
                def info(etape, fait, total, dossier, v=v):
                    v.update(etape=etape, fait=fait, total=total, dossier=dossier)
                try:
                    plans.append((t, moteur.analyser(t, self.stop, info), None))
                    v.update(etat=tr("Terminée"), fin=time.monotonic())
                except (OSError, moteur.Erreur) as e:  # les autres tâches continuent
                    plans.append((t, None, str(e)))
                    v.update(etat=tr("Échec"), fin=time.monotonic())
            return plans
        suivis = [{"etat": tr("En attente"), "etape": 0, "fait": 0, "total": 0, "dossier": ""} for _ in taches]
        self.panneau.setRowCount(len(taches))
        for r, t in enumerate(taches):
            for c, texte in enumerate((t["nom"], tr("En attente"), "", "", "", "")):
                self.panneau.setItem(r, c, QTableWidgetItem(texte))
            self.panneau.setCellWidget(r, 2, QProgressBar())
        self.panneau.setFixedHeight(40 + 32 * min(len(taches), 6))
        self.panneau.show()
        self.resume.setText(tr("Analyse en cours…"))
        self.montrer(1)
        self.lancer(travail, self.afficher, suivis)

    def dessiner(self):
        total_general, occupe = 0, False
        for r, v in enumerate(self.suivis):
            barre, etape, total = self.panneau.cellWidget(r, 2), v["etape"], v["total"]
            fini = v["etat"] in (tr("Terminée"), tr("Échec"))
            # total estimé aux étapes 1 et 2 : plafonné à 99 % tant que ce n'est pas fini
            part = min(v["fait"] / total, 0.99) if total else None
            if v["etat"] == tr("En cours"):
                occupe = part is None
                total_general += (max(etape - 1, 0) + (part or 0)) / 3
                barre.setRange(0, 0 if part is None else 100)
                barre.setValue(int((part or 0) * 100))
                noms = {1: tr("1/3 source"), 2: tr("2/3 destination"), 3: tr("3/3 comparaison")}
                barre.setFormat(f"{noms.get(etape, 'ouverture')} – %p %")
            else:
                total_general += 1 if fini else 0
                barre.setRange(0, 100)
                barre.setValue(100 if v["etat"] == tr("Terminée") else 0)
                barre.setFormat("%p %")
            duree = int(v.get("fin", time.monotonic()) - v["debut"]) if "debut" in v else None
            compte = f"{v['fait']}" + (f" / {'' if etape == 3 else '≈ '}{total}" if total else "")
            for c, texte in ((1, v["etat"]), (3, compte if v["etat"] == tr("En cours") else ""),
                             (4, "" if duree is None else f"{duree // 60}:{duree % 60:02d}"),
                             (5, "" if fini else v["dossier"])):
                self.panneau.item(r, c).setText(texte.encode("utf-8", "replace").decode())
        if occupe and len(self.suivis) == 1:
            self.progres.setRange(0, 0)
        else:
            self.progres.setRange(0, 1000)
            self.progres.setValue(int(total_general / len(self.suivis) * 1000))
        faites = sum(v["etat"] in (tr("Terminée"), tr("Échec")) for v in self.suivis)
        self.etat.setText(tr("Analyse : {} / {} tâche(s) terminée(s)").format(faites, len(self.suivis)))

    def afficher(self, plans):
        self.plans = plans
        compte = {k: 0 for k in NOMS}
        lignes = [(p, n, t, a) for p, (t, plan, _) in enumerate(plans) if plan
                  for n, a in enumerate(plan["actions"])]
        self.actions.setRowCount(len(lignes))
        for r, (p, n, t, a) in enumerate(lignes):
            g = a["type"]
            compte[g] += 1
            case = QTableWidgetItem(NOMS[g] + (tr(" (conflit)") if a.get("conflit") else ""))
            case.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            case.setCheckState(Qt.Checked)
            case.setForeground(QColor(COULEURS[g]))
            case.setData(Qt.UserRole, [p, n])
            self.actions.setItem(r, 0, case)
            self.actions.setItem(r, 1, QTableWidgetItem(t["nom"]))
            self.actions.setItem(r, 2, QTableWidgetItem(a["rel"].encode("utf-8", "replace").decode()))
        # sans réglage de l'utilisateur, « Action » et « Tâche » s'ajustent à leur contenu
        if largeurs(self.actions) == self.actions.largeurs_auto and \
                "apercu" not in moteur.lire_json("parametres.json", {}).get("colonnes", {}):
            for c in (0, 1):
                self.actions.resizeColumnToContents(c)
            self.actions.largeurs_auto = largeurs(self.actions)
        detail = ", ".join(f"{NOMS[k]} : {n}" for k, n in compte.items() if n) or tr("aucune action")
        self.resume.setText(tr("{} tâche(s) analysée(s) – {}").format(len(plans), detail))
        alertes = [f"{t['nom']} : {erreur}" for t, _, erreur in plans if erreur]
        for t, plan, _ in plans:
            if plan and plan["ignores"]:
                alertes.append(tr("{} : {} fichier(s) présents dans la source mais non lus (lien ou jonction), non effacés.").format(t['nom'], len(plan['ignores'])))
        liens = [texte_liens(t["nom"], plan["liens"]) for t, plan, _ in plans if plan and plan["liens"]]
        alertes += liens
        if compte["effacer"]:
            alertes.append(tr("Attention : {} fichier(s) seront effacés.").format(compte['effacer']))
        self.alerte.setText("\n".join(alertes))
        self.synchro.setEnabled(any(plan for _, plan, _ in plans))
        self.montrer(1)
        erreurs = [f"{t['nom']} : {e}" for t, _, e in plans if e]
        self.notifier("analyse", "\n".join([tr("Analyse terminée – {}").format(self.nom_lot([t for t, _, _ in plans])), detail]
                                           + erreurs + liens), 1, bool(erreurs))

    def synchroniser(self):
        choix = [[] for _ in self.plans]
        for r in range(self.actions.rowCount()):
            case = self.actions.item(r, 0)
            if case.checkState() == Qt.Checked:
                p, n = case.data(Qt.UserRole)
                choix[p].append(self.plans[p][1]["actions"][n])
        textes, confirmer = [], False
        for (t, plan, _), actions in zip(self.plans, choix):
            n = sum(a["type"] == "effacer" for a in actions)
            if not n:
                continue
            massif = n > 10 and n > plan["total_dst"] / 2
            texte = tr("{} : {} fichier(s) EFFACÉS dans {}").format(t['nom'], n, moteur.court(plan['dst']))
            if massif:
                texte += tr(" (plus de la moitié du dossier !)")
            if not t["archiver"]:
                texte += tr(" (sans archive : définitif)")
            textes.append(texte)
            confirmer = confirmer or t["confirmer"] or massif
        if confirmer and not demander(self, "\n".join(textes) + tr("\n\nContinuer ?"),
                                      tr("Effacer et synchroniser"), tr("Annuler")):
            return
        travaux = list(zip(self.plans, choix))
        self.debut = time.monotonic()
        self.notifier("debut", tr("Synchronisation démarrée – {}\n{} action(s)").format(self.nom_lot([t for t, _, _ in self.plans]), sum(map(len, choix))), 1)
        def travail(progres):
            bilans = []
            for (t, plan, erreur), actions in travaux:
                if self.stop.is_set():
                    break
                if plan:
                    try:
                        bilans.append((t, moteur.executer(t, plan, actions, self.stop, progres)))
                        continue
                    except (OSError, moteur.Erreur) as e:
                        erreur = str(e)
                bilans.append((t, {**{k: 0 for k in NOMS}, "erreurs": [erreur], "annule": False}))
            return bilans
        self.lancer(travail, self.terminee)

    def noter(self, t, b, attente=0):
        """Enregistre le résultat d'une tâche et renvoie le texte à afficher."""
        date = f"{datetime.now():%d/%m/%Y %H:%M}"
        texte = ", ".join(f"{NOMS[k]} : {b[k]}" for k in NOMS if b[k]) or tr("aucune action")
        resultat = (tr("Abandonné") if b["annule"] else tr("Échec") if b["erreurs"] else
                    tr("En attente ({} à effacer)").format(attente) if attente else tr("Réussi"))
        for tache in self.taches:
            if tache["id"] == t["id"]:
                tache.update(derniere=date, resultat=resultat)
        self.historique.insert(0, [date, t["nom"], f"{resultat} – {texte}", str(len(b["erreurs"]))])
        del self.historique[200:]
        moteur.ecrire_json("historique.json", self.historique)
        remplir(self.hist, self.historique)
        liens = [texte_liens(t["nom"], b["liens"])] if b.get("liens") else []
        return "\n".join([f"{t['nom']} : {resultat} – {texte}"] + b["erreurs"][:5] + liens)

    def nom_lot(self, taches):
        if len(taches) == 1:
            return taches[0]["nom"]
        return tr("groupe {}").format(taches[0].get('groupe') or tr("sans nom")) if taches else tr("aucune tâche")

    def bilan_lot(self, bilans, attente=0):
        """Une seule notification de fin, pour une tâche comme pour un groupe."""
        total = {k: sum(b[k] for _, b in bilans) for k in NOMS}
        erreurs = [f"{t['nom']} : {b['erreurs'][0]}" for t, b in bilans if b["erreurs"]]
        nb = sum(len(b["erreurs"]) for _, b in bilans)
        duree = int(time.monotonic() - self.debut)
        titre = "interrompue" if any(b["annule"] for _, b in bilans) else tr("en échec") if nb else tr("terminée")
        lignes = [tr("Synchronisation {} – {}").format(titre, self.nom_lot([t for t, _ in bilans])),
                  ", ".join(f"{NOMS[k]} : {n}" for k, n in total.items() if n) or tr("aucune action"),
                  tr("Durée {}:{:02d}, {} erreur(s)").format(duree // 60, duree % 60, nb)]
        nb_liens = sum(len(b.get("liens", [])) for _, b in bilans)
        if nb_liens:
            lignes.append(tr("{} lien(s) ignoré(s) dans la destination.").format(nb_liens))
        if attente:
            lignes.append(tr("{} effacement(s) en attente : lancez « Analyser ».").format(attente))
        self.notifier("fin", "\n".join(lignes + erreurs[:2]), 2, bool(nb or attente))

    def terminee(self, bilans):
        textes = [self.noter(t, b) for t, b in bilans]
        self.enregistrer()
        if bilans:
            self.bilan_lot(bilans)
        if self.isVisible() and not self.isMinimized():  # sinon la notification suffit
            dire(self, "\n\n".join(textes).encode("utf-8", "replace").decode() or tr("Aucune tâche exécutée."))

    # Planification
    def planifier(self):
        s = self.selection()
        if not s:
            return
        reglages = moteur.lire_json("groupes.json", {})
        if s[0] == "t":
            cible = next(t for t in self.taches if t["id"] == s[1])
            titre, effacer, archive = cible["nom"], cible.get("effacer_auto", False), cible["archiver"]
        elif not s[1]:
            dire(self, tr("Donnez d'abord un nom de groupe à ces tâches."))
            return
        else:
            cible = reglages.get(s[1], {})
            titre, effacer, archive = tr("groupe {}").format(s[1]), cible.get("effacer", False), True
        d = Planification(self, titre, cible.get("planif") or {}, effacer, archive)
        if not d.exec():
            return
        cible["planif"] = d.resultat()
        cible["effacer_auto" if s[0] == "t" else "effacer"] = d.effacer.isChecked()
        if s[0] == "g":
            reglages[s[1]] = cible
            moteur.ecrire_json("groupes.json", reglages)
        self.enregistrer()
        self.verifier_planif()

    def planifies(self):
        for t in self.taches:
            if planif.valide(t.get("planif")):
                yield "t:" + t["id"], t["planif"], t["nom"]
        noms = {t.get("groupe") for t in self.taches}
        for g, r in moteur.lire_json("groupes.json", {}).items():
            if g in noms and planif.valide(r.get("planif")):
                yield "g:" + g, r["planif"], tr("groupe {}").format(g)

    def verifier_planif(self):
        if QApplication.activeModalWidget():
            return  # on attend la fermeture de la fenêtre ouverte
        maintenant, etat = datetime.now(), moteur.lire_json("planif.json", {})
        nouveau, manquees = {}, []
        for cle, p, nom in self.planifies():
            signature, ancien = json.dumps(p, sort_keys=True), etat.get(cle)
            quand = (datetime.fromisoformat(ancien[1]) if ancien and ancien[0] == signature
                     else planif.prochaine(p, maintenant))
            if quand <= maintenant:
                if maintenant - quand > timedelta(minutes=10):
                    manquees.append((cle, nom, quand))
                elif cle not in self.attente:
                    self.attente.append(cle)
                quand = planif.prochaine(p, maintenant)
            nouveau[cle] = [signature, quand.isoformat()]
        if nouveau != etat:
            moteur.ecrire_json("planif.json", nouveau)
            self.lister()
        if not self.fil:
            self.infobulle()
        for cle, nom, quand in manquees:
            self.ouvrir()
            if demander(self, tr("L'exécution de « {} » prévue le {:%d/%m à %H:%M} a été manquée.\nLa lancer maintenant ?").format(nom, quand)) and cle not in self.attente:
                self.attente.append(cle)
        if self.attente and not self.fil:
            self.executer_planifie(self.attente.pop(0))

    def executer_planifie(self, cle):
        genre, valeur = cle[0], cle[2:]
        champ = "id" if genre == "t" else "groupe"
        taches = [dict(t) for t in self.taches if t.get(champ, "") == valeur]
        permis_groupe = moteur.lire_json("groupes.json", {}).get(valeur, {}).get("effacer", False)
        self.debut = time.monotonic()
        lot = self.nom_lot(taches)
        def travail(progres):
            vide = {**{k: 0 for k in NOMS}, "erreurs": [], "annule": False}
            prets, bilans = [], []
            for t in taches:  # tout analyser d'abord : une seule notification par étape
                def info(etape, fait, total, dossier, t=t):
                    progres(min(fait, total), total, tr("{} – analyse {}/3 {}").format(t['nom'], etape, dossier))
                plan, actions, attente, echec = None, [], 0, None
                try:
                    plan = moteur.analyser(t, self.stop, info)
                    actions = plan["actions"]
                    n = sum(a["type"] == "effacer" for a in actions)
                    permis = permis_groupe if genre == "g" else t.get("effacer_auto", False)
                    massif = n > 10 and n > plan["total_dst"] / 2
                    if n and (massif or not (permis and t["archiver"])):
                        actions, attente = [a for a in actions if a["type"] != "effacer"], n
                except moteur.Annule:
                    echec = {**vide, "annule": True}
                except Exception as e:  # signalé dans le résultat, sans fenêtre bloquante
                    echec = {**vide, "erreurs": [str(e)]}
                prets.append((t, plan, actions, attente, echec))
            erreurs = [f"{t['nom']} : {e['erreurs'][0]}" for t, _, _, _, e in prets if e and e["erreurs"]]
            faire, retenus = sum(len(p[2]) for p in prets), sum(p[3] for p in prets)
            detail = tr("{} action(s)").format(faire) + (tr(", {} effacement(s) en attente").format(retenus) if retenus else "")
            self.a_notifier.append(("analyse", "\n".join([tr("Analyse terminée – {}").format(lot), detail] + erreurs[:2]
                                                + [texte_liens(t["nom"], p["liens"]) for t, p, _, _, _ in prets
                                                   if p and p["liens"]]),
                                    1, bool(erreurs or retenus)))
            if faire and not self.stop.is_set():
                self.a_notifier.append(("debut", tr("Synchronisation démarrée – {}\n{} action(s)").format(lot, faire), 2, False))
            for t, plan, actions, attente, echec in prets:
                bilan = echec
                if bilan is None:
                    try:
                        bilan = moteur.executer(t, plan, actions, self.stop, progres)
                    except Exception as e:
                        bilan = {**vide, "erreurs": [str(e)]}
                bilans.append((t, bilan, attente))
            return bilans
        self.lancer(travail, self.fin_planifiee)

    def fin_planifiee(self, bilans):
        self.vider_notifications()
        for t, b, n in bilans:
            self.noter(t, b, n)
        self.enregistrer()
        if bilans:
            self.bilan_lot([(t, b) for t, b, _ in bilans], sum(n for _, _, n in bilans))

    # Zone de notification
    def installer_icone(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.icone = QSystemTrayIcon(QIcon(ICONE), self)
        self.icone.setToolTip("VifSync")
        self.menu_icone = QMenu()
        self.menu_icone.addAction(tr("Ouvrir")).triggered.connect(lambda _=False: self.ouvrir())
        self.menu_icone.addAction(tr("Quitter")).triggered.connect(lambda _=False: self.quitter())
        self.icone.setContextMenu(self.menu_icone)
        self.icone.activated.connect(self.clic_icone)
        self.icone.messageClicked.connect(self.clic_notification)
        self.icone.show()
        QApplication.setQuitOnLastWindowClosed(False)

    def clic_icone(self, raison):
        if raison == QSystemTrayIcon.DoubleClick:
            self.ouvrir()

    def notifier(self, genre, texte, page=None, alerte=False):
        r = moteur.lire_json("parametres.json", {}).get("notif", {})
        if genre != "info":
            urgente = alerte and r.get("alerte", True)
            if not urgente and (not r.get(genre, True) or (r.get("discret") and self.isActiveWindow())):
                return
        self.page_clic = page
        if self.icone:
            self.icone.showMessage("VifSync", texte[:250],
                                   QSystemTrayIcon.Warning if alerte else QSystemTrayIcon.Information)
        else:
            self.etat.setText(texte.replace("\n", " · "))

    def vider_notifications(self):
        while self.a_notifier:
            self.notifier(*self.a_notifier.pop(0))

    def clic_notification(self):
        self.ouvrir()
        if self.page_clic is not None and not self.fil:
            self.montrer(self.page_clic)

    def infobulle(self):
        if not self.icone:
            return
        dates = [(planif.prochaine(p, datetime.now()), nom) for _, p, nom in self.planifies()]
        suite = tr("Prochaine : {}, le {:%d/%m à %H:%M}").format(min(dates)[1], min(dates)[0]) if dates else tr("Aucune planification")
        self.icone.setToolTip(f"VifSync\n{suite}"[:120])

    def ouvrir(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quitter(self):
        if self.fil:
            self.ouvrir()
            self.stop.set()
            dire(self, tr("Arrêt demandé. Quittez à nouveau quand l'opération est terminée."))
        else:
            self.arreter()

    def arreter(self):
        self.sortir = True
        garder_colonnes(self.vue, self.panneau, self.actions, self.hist)
        if self.icone:
            self.icone.hide()
        QApplication.quit()

    def closeEvent(self, e):
        if self.sortir:
            e.accept()
        elif self.icone:  # réduction dans la zone de notification
            e.ignore()
            garder_colonnes(self.vue, self.panneau, self.actions, self.hist)
            self.hide()
            self.notifier("info", tr("VifSync reste actif ici. Clic droit sur l'icône pour quitter."))
        elif self.fil:
            self.quitter()
            e.ignore()
        else:
            self.arreter()

def texte_liens(nom, liens):
    lignes = [tr("{} : {} lien(s) dans la destination, ignoré(s) :").format(nom, len(liens))] + liens[:5]
    if len(liens) > 5:
        lignes.append(tr("… et {} autre(s)").format(len(liens) - 5))
    return "\n".join(lignes).encode("utf-8", "replace").decode()

def main():
    if sys.platform != "win32" and os.environ.get("XDG_SESSION_TYPE") == "wayland":
        os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")  # natif : suit l'échelle de l'écran
    qt = QApplication(sys.argv)
    traducteur = QTranslator(qt)  # boutons standard de Qt (OK, Annuler)
    chemin = QLibraryInfo.path if hasattr(QLibraryInfo, "path") else QLibraryInfo.location
    ou = QLibraryInfo.LibraryPath.TranslationsPath if hasattr(QLibraryInfo, "LibraryPath") else QLibraryInfo.TranslationsPath
    if traducteur.load("qtbase_" + i18n.code, chemin(ou)):
        qt.installTranslator(traducteur)
    qt.setDesktopFileName("vifsync")  # icône correcte dans le dock sous Wayland
    qt.setStyle("Fusion")
    qt.setWindowIcon(QIcon(ICONE))
    nom = "vifsync-" + Path.home().name
    autre = QLocalSocket()
    autre.connectToServer(nom)
    if autre.waitForConnected(300):
        sys.exit(0)  # déjà lancé : l'autre instance s'affiche
    QLocalServer.removeServer(nom)
    serveur = QLocalServer()
    serveur.listen(nom)
    try:
        f = Fenetre()
    except moteur.Erreur as e:
        dire(None, str(e), QMessageBox.Critical)
        sys.exit(1)
    serveur.newConnection.connect(f.ouvrir)
    if "--reduit" not in sys.argv:
        f.show()
    elif not f.icone:
        f.showMinimized()
    sys.exit(qt.exec())

if __name__ == "__main__":
    main()
