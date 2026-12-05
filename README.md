# Bédéthèque CLI

Inventorier des BD physiques avec Python 3.10+, une douchette clavier et SQLite. Aucune dépendance à l’exécution. Le prototype mobile est indépendant de ce projet.

## Démarrer

Depuis ce dossier, sans installation :

```bash
python3 -m bdtheque --help
python3 -m bdtheque add 9780306406157 --location Salon
python3 -m bdtheque scan --location Salon
```

Une douchette USB/Bluetooth configurée en mode clavier saisit un ISBN puis Entrée. `scan` lit une ligne à la fois jusqu’à Ctrl-D. Il conserve les ajouts réussis, poursuit après un code invalide et retourne 1 si au moins une ligne échoue. Il ne décode pas les images ni la caméra.

Installation facultative dans un environnement virtuel :

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/bdtheque --help
```

## Commandes

```bash
python3 -m bdtheque lookup 9780306406157
python3 -m bdtheque enrich 1
python3 -m bdtheque add --title "Album sans ISBN" --series "Ma série" --volume 2
python3 -m bdtheque add 9780306406157 --offline
python3 -m bdtheque add 9780306406157 --allow-duplicate
python3 -m bdtheque --json list --needs-review
python3 -m bdtheque list --series "Ma série"
python3 -m bdtheque list --query "Album"
python3 -m bdtheque show 1
python3 -m bdtheque edit 1 --title "Titre corrigé" --series "Ma série" --volume 2 --reviewed
python3 -m bdtheque edit 1 --location Bureau --condition "Bon état" --read yes
python3 -m bdtheque export --format csv > inventaire.csv
python3 -m bdtheque export --format json > inventaire.json
python3 -m bdtheque remove 1
```

`--db` et `--json` se placent **avant** la sous-commande. `BDTHEQUE_DB` configure également le chemin. Par défaut : `$XDG_DATA_HOME/bdtheque/inventory.sqlite3`, ou `~/.local/share/bdtheque/inventory.sqlite3`.

Les ISBN-10 et ISBN-13 sont validés ; les ISBN-10 sont normalisés en ISBN-13. Les codes EAN hors livres sont refusés. La BnF est interrogée par ISBN, puis Google Books si aucune notice exploitable n’est trouvée ou si la BnF est indisponible. Chaque appel a un délai maximal de 15 secondes ; une fiche n’est retenue que si son ISBN correspond. La disponibilité réelle des métadonnées dépend du service. L’ISBN est transmis aux services interrogés lors de la recherche ; `--offline` évite cet appel.

`enrich ID` complète les champs vides (titre, auteurs, éditeur, date) de l’édition de cet exemplaire sans écraser les champs renseignés. Les autres exemplaires de cette édition en bénéficient aussi. La fiche reste à vérifier. Aucun exemplaire n’est créé. Les séries et tomes restent manuels. Il n’y a pas encore de cache, d’enrichissement par lot ni de nouvelle tentative automatique après un HTTP 429.

Une absence de résultat ou une panne réseau conserve une fiche à compléter avec un avertissement. Toutes les nouvelles éditions sont à vérifier. Série et tome se renseignent explicitement : ils ne sont pas déduits du titre. Un doublon est refusé sauf avec `--allow-duplicate`, qui crée un second exemplaire de la même édition.

Les titres, auteurs, éditeurs, dates, séries et tomes sont communs aux exemplaires d’une édition : `edit` les modifie pour tous. L’emplacement, l’état, les notes et le statut de lecture sont propres à l’exemplaire. `remove` supprime uniquement l’exemplaire, sans confirmation interactive, et garde sa fiche d’édition.

## Agent IA

Le skill se trouve dans `skills/bdtheque/SKILL.md`. Il est fourni dans le dépôt et n’est pas installé globalement. On peut demander à l’agent de lire ce fichier ou copier son dossier dans le répertoire de skills de l’agent.

Avec `--json`, les résultats sont en JSON ; `scan` émet un objet par ligne (JSONL), y compris ses erreurs par code scanné. Les erreurs générales vont sur stderr. Codes de sortie : 0 succès, 1 erreur opérationnelle ou scan partiellement échoué, 2 arguments invalides.

## Sauvegarde et tests

Pour une sauvegarde complète, copier le fichier SQLite lorsque le CLI est arrêté. Les exports sont des copies lisibles de l’inventaire ; cette version ne propose pas encore d’import ni de synchronisation.

```bash
python3 -m unittest discover -s tests -v
```

Les tests utilisent une base temporaire et simulent le service bibliographique. Ils ne vérifient pas sa disponibilité en direct.
