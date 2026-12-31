# VifSync

VifSync synchronise vos dossiers entre disques, partages réseau et ordinateurs, sous Windows et Ubuntu.

**[Télécharger](https://github.com/Philippe-LEV/VifSync/releases)**

## Fonctions

- Trois modes : mise à jour (écraser, ne rien effacer), ajout sans écraser (garder les deux versions), miroir (écraser et effacer).
- Aperçu des actions avant de synchroniser.
- Tâches regroupées, exécution d’un groupe entier.
- Planification par semaine ou par mois, à la demi-heure, quand VifSync est ouvert.
- Interface en français et en anglais, traduisible avec un fichier .json.
- Archives des fichiers, historique, notifications, sauvegarde et import de la liste des tâches.

## Installation

- **Windows** : lancez `VifSync_1.0.0_setup.exe`.
- **Ubuntu** : `sudo apt install ./vifsync_1.0.0_all.deb`

## Utilisation

1. Cliquez sur « Nouvelle tâche » et choisissez la source, la destination et le mode.
2. Cliquez sur « Analyser », puis vérifiez la liste dans « Aperçu ».
3. Cliquez sur « Synchroniser ».
4. Facultatif : réglez l’horaire avec « Planification ».

## Langues et traduction

VifSync suit la langue du système (français, sinon anglais par défaut). Le choix se fait dans Paramètres et s’applique au prochain lancement.

1. Copiez app/lang/en.json sous le code de la langue, par exemple es.json.
2. Remplacez la valeur de _nom par le nom de la langue (Español), puis traduisez les valeurs. Ne changez pas les clés (textes français) et conservez les {}, par exemple {} ou {:02d}.
3. Placez le fichier dans `%APPDATA%\VifSync\lang` (Windows) ou ~/.local/share/vifsync/lang (Ubuntu), sans recompiler.
4. Relancez VifSync et choisissez la langue dans Paramètres.

Pour partager une traduction, proposez le fichier dans app/lang par une pull request.

> **Attention :** Le mode miroir efface dans la destination ce qui n’existe plus dans la source. Vérifiez l’aperçu et gardez une sauvegarde.

## Captures d’écran

### Liste des tâches

![Liste des tâches](docs/captures/taches.png)

### Analyse en cours

![Analyse en cours](docs/captures/apercu.png)

### Planification par semaine

![Planification par semaine](docs/captures/planification_semaine.png)

### Planification par mois

![Planification par mois](docs/captures/planification_mois.png)

### Historique

![Historique](docs/captures/historique.png)

### Paramètres

![Paramètres](docs/captures/parametres.png)

## Licence

[MIT](LICENSE) – © 2026 Philippe LEVEQUE
