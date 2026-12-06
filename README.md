# Bédéthèque CLI

Inventorier des BD physiques avec Python 3.10+, une douchette clavier et SQLite. La configuration `.env` utilise `python-dotenv`. Le prototype mobile est indépendant de ce projet.

## Démarrer

Installer le projet et sa dépendance dans un environnement virtuel :

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Depuis ce dossier :

```bash
python3 -m bdtheque --help
python3 -m bdtheque add 9780306406157 --location Salon
python3 -m bdtheque scan --location Salon
```

Une douchette USB/Bluetooth configurée en mode clavier saisit un ISBN puis Entrée. `scan` lit une ligne à la fois jusqu’à Ctrl-D. Il conserve les ajouts réussis, poursuit après un code invalide et retourne 1 si au moins une ligne échoue. Il ne décode pas les images ni la caméra.

L’exécutable installé est également disponible sans activer l’environnement :

```bash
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

Les ISBN-10 et ISBN-13 sont validés ; les ISBN-10 sont normalisés en ISBN-13. Les codes EAN hors livres sont refusés. La BnF est interrogée par ISBN, puis Open Library et Google Books tant que des champs bibliographiques manquent. Chaque source complète les champs vides sans remplacer les valeurs des sources précédentes. Les sources ayant contribué sont indiquées dans `source` ; les erreurs des autres sources apparaissent dans `warning`, même si une fiche partielle est trouvée. Chaque appel a un délai maximal de 15 secondes ; une fiche n’est retenue que si son ISBN correspond. La disponibilité réelle des métadonnées dépend du service. L’ISBN est transmis aux services interrogés lors de la recherche ; `--offline` évite cet appel.

`enrich ID` complète les champs vides (titre, auteurs, éditeur, date de parution, dépôt légal) de l’édition de cet exemplaire sans écraser les champs renseignés. Les autres exemplaires de cette édition en bénéficient aussi. La fiche reste à vérifier. Aucun exemplaire n’est créé. Les séries et tomes restent manuels. Il n’y a pas encore de cache, d’enrichissement par lot ni de nouvelle tentative automatique après un HTTP 429.

Une absence de résultat ou une panne réseau conserve une fiche à compléter avec un avertissement. Toutes les nouvelles éditions sont à vérifier. Série et tome se renseignent explicitement : ils ne sont pas déduits du titre. Un doublon est refusé sauf avec `--allow-duplicate`, qui crée un second exemplaire de la même édition.

Les titres, auteurs, éditeurs, dates, séries et tomes sont communs aux exemplaires d’une édition : `edit` les modifie pour tous. L’emplacement, l’état, les notes et le statut de lecture sont propres à l’exemplaire. `remove` supprime uniquement l’exemplaire, sans confirmation interactive, et garde sa fiche d’édition.

Les dates sont séparées : `published_date` désigne la parution, et `legal_deposit` le dépôt légal. Par exemple, la mention BnF `DL 2025` donne `legal_deposit: "2025"` et laisse la parution vide pour qu’une autre source puisse la compléter. Une année seule reste une année : aucun jour ni mois n’est inventé. `created_at` est la date de saisie de l’exemplaire, en UTC.

À la première ouverture, les bases existantes passent automatiquement au schéma version 1 : ajout de `legal_deposit` et transfert des mentions `DL …` depuis `published_date`, sans supprimer leur contenu. Les autres dates restent inchangées. Ces deux champs figurent dans `show` et les exports CSV/JSON. Ils se corrigent avec `edit ID --published-date 2025-10-15 --legal-deposit 2025`. Une date de parution déjà renseignée n’est pas remplacée par `enrich`.

La lecture des auteurs BnF privilégie les points d’accès UNIMARC 700/701/702 : auteurs (070) et illustrateurs (440), avec dédoublonnage des noms. Sans code de fonction, seuls les points d’accès principaux 700/701 sont retenus. Les noms sont affichés prénom puis nom, sans dates biographiques. Les mentions de responsabilité 200$f/$g servent de repli quand aucun nom de personne structuré n’est présent ; ce texte peut encore inclure des rôles et doit être vérifié. Les autres contributeurs ne sont pas ajoutés comme auteurs sur la seule base de leur présence dans la notice.

## Configurer une clé Google Books

La clé est facultative pour lancer le CLI, mais les appels Google Books sans clé peuvent être refusés (HTTP 429). La BnF et Open Library n’utilisent pas cette clé.

1. Ouvrir la [console Google Cloud](https://console.cloud.google.com/) et créer ou sélectionner un projet, par exemple `bdtheque`.
2. Dans **API et services → Bibliothèque**, rechercher **Books API** (`books.googleapis.com`) et l’activer pour ce projet.
3. Dans **API et services → Identifiants**, choisir **Créer des identifiants → Clé API**. Une clé standard suffit ; aucun compte de service ni consentement OAuth n’est nécessaire pour ces recherches publiques.
4. Modifier la clé : dans **Restrictions relatives aux API**, sélectionner **Restreindre la clé**, puis **Books API**. Les restrictions par référent HTTP conviennent aux sites web, pas à ce CLI. Une restriction par adresse IP est possible si votre adresse IP publique est fixe.
5. Dans la page **Books API → Quotas et limites du système**, vérifier le quota de requêtes du projet. Une clé ne garantit pas un quota disponible : si la limite journalière est à zéro ou épuisée, vérifier le projet et les possibilités d’ajustement dans la console.

Dans Bash, saisir la clé sans l’afficher ni l’inscrire dans l’historique :

```bash
read -r -s -p "Clé Google Books : " GOOGLE_BOOKS_API_KEY
printf '\n'
export GOOGLE_BOOKS_API_KEY
python3 -m bdtheque lookup 9782808500487
```

La variable reste disponible dans ce terminal et ses processus enfants. Vous pouvez aussi créer un fichier `.env` dans le dossier depuis lequel vous lancez le CLI, en vous aidant de `.env.example` :

```dotenv
GOOGLE_BOOKS_API_KEY=votre_cle_google_books
```

Au démarrage, le CLI charge ce fichier avec `python-dotenv`, avant de lire sa configuration. Les variables déjà présentes dans l’environnement sont prioritaires, y compris si elles sont vides. Aucun fichier parent n’est recherché. Le fichier `.env` est ignoré par Git. Ne pas mettre la vraie clé dans `.env.example`, un commit ou les notes des albums. Le CLI transmet la clé à Google via HTTPS.

`lookup` consulte les sources dans l’ordre habituel et peut s’arrêter avant Google si les autres sources ont fourni tous les champs. Pour tester uniquement Google Books, sans modifier l’inventaire :

```bash
python3 - <<'PYTHON'
import json
from dotenv import load_dotenv
from bdtheque.cli import lookup_google
load_dotenv(".env", override=False)
print(json.dumps(lookup_google("9782808500487"), ensure_ascii=False, indent=2))
PYTHON
```

Un résultat `null` indique une absence de correspondance ISBN, pas une erreur d’authentification. Un HTTP 400/403 invite à vérifier la clé, l’activation de Books API et ses restrictions ; un HTTP 429 invite à consulter les quotas du projet. Ne pas publier une URL de requête contenant `key=...` lors d’un diagnostic.

Références : [utilisation de Books API et clés](https://developers.google.com/books/docs/v1/using#APIKey), [gestion et restrictions des clés Google Cloud](https://cloud.google.com/docs/authentication/api-keys).

## Agent IA

Le skill se trouve dans `skills/bdtheque/SKILL.md`. Il est fourni dans le dépôt et n’est pas installé globalement. On peut demander à l’agent de lire ce fichier ou copier son dossier dans le répertoire de skills de l’agent.

Pour les fiches restant incomplètes, le skill décrit un complément par recherche web réalisé par l’agent : correspondance ISBN exacte, sources officielles privilégiées, préservation des corrections et ajout de justificatifs datés avec URL dans les notes. Ce parcours n’est pas automatisé dans `enrich`. Les justificatifs sont propres à l’exemplaire ; les champs bibliographiques complétés restent partagés par l’édition.

Avec `--json`, les résultats sont en JSON ; `scan` émet un objet par ligne (JSONL), y compris ses erreurs par code scanné. Les erreurs générales vont sur stderr. Codes de sortie : 0 succès, 1 erreur opérationnelle ou scan partiellement échoué, 2 arguments invalides.

## Sauvegarde et tests

Pour une sauvegarde complète, copier le fichier SQLite lorsque le CLI est arrêté. Les exports sont des copies lisibles de l’inventaire ; cette version ne propose pas encore d’import ni de synchronisation.

```bash
python3 -m unittest discover -s tests -v
```

Les tests utilisent une base temporaire et simulent le service bibliographique. Ils ne vérifient pas sa disponibilité en direct.
