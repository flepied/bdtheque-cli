# Plan de développement

Objectif : inventorier les BD physiques avec un CLI Python utilisable par une douchette clavier et par un agent IA.

## Implémenté

- [x] CLI Python avec `python-dotenv` pour charger le `.env` du dossier courant.
- [x] Stockage SQLite séparant les éditions et les exemplaires physiques.
- [x] Validation des ISBN-10 et ISBN-13, normalisation en ISBN-13.
- [x] Recherche de métadonnées Google Books avec vérification de l’ISBN retourné.
- [x] Ajout manuel sans ISBN et ajout hors ligne.
- [x] Scan en série : lecture d’un ISBN par ligne sur l’entrée standard.
- [x] Conservation d’une fiche à compléter si le service est indisponible ou l’ISBN inconnu.
- [x] Détection des doublons et ajout explicite d’un autre exemplaire.
- [x] Consultation, recherche et filtres par série, emplacement et fiches à vérifier.
- [x] Correction des métadonnées et suivi de l’emplacement, de l’état, des notes et de la lecture.
- [x] Suppression d’un exemplaire.
- [x] Export CSV et JSON, sorties JSON et JSONL pour l’agent.
- [x] Documentation et skill `skills/bdtheque/SKILL.md` fourni dans le dépôt.
- [x] Dix-sept tests automatisés réussis, avec base temporaire et service bibliographique simulé.
- [x] Validation du format du skill.

## Priorité 1 — Valider l’usage réel

- [ ] Tester la recherche Google Books en direct sur plusieurs ISBN de BD possédées ; relever les fiches absentes et les erreurs d’édition.
- [ ] Tester une douchette réelle : saisie, suffixe Entrée, scans successifs et reprise après erreur.
- [ ] Tester l’installation dans un environnement virtuel et l’exécutable `bdtheque`.
- [ ] Faire un inventaire pilote de quelques dizaines d’albums, incluant des albums anciens sans ISBN, des doublons et des rééditions.
- [ ] Vérifier le parcours complet avec l’agent : ajout, correction, consultation et export à l’aide du skill.

Critère de réussite : chaque exemplaire du lot pilote est retrouvé dans la base et dans l’export, avec les bonnes informations d’édition et d’emplacement.

## Priorité 2 — Compléter et fiabiliser les fiches

- [x] Ajouter `enrich ID` : compléter les champs vides par ISBN sans écraser les champs renseignés.
- [x] Interroger la BnF en premier, puis Google Books en secours ; vérifier l’ISBN de chaque notice.
- [x] Ajouter Open Library entre la BnF et Google Books.
- [x] Compléter les champs manquants auprès des sources suivantes, sans remplacer les valeurs déjà trouvées ; signaler les erreurs même si une notice partielle est conservée.
- [x] Compléter la lecture des auteurs BnF avec les champs UNIMARC 700/701/702, en plus de la mention de responsabilité 200$f/$g ; éviter les doublons et vérifier les rôles des contributeurs.
- [x] Formaliser dans le skill le complément des fiches par recherche web de l’agent : vérifier l’ISBN exact, privilégier les sources officielles, préserver les valeurs renseignées et conserver les URL et la provenance des informations ajoutées.
- [ ] Ajouter un cache local avec expiration et une limitation de cadence ; ne pas mémoriser les erreurs comme des absences de résultat.
- [ ] Gérer les HTTP 429 avec attente bornée et prise en compte de Retry-After.
- [ ] Ajouter un enrichissement par lot des éditions incomplètes, avec rapport des échecs.
- [ ] Permettre d’ajouter ou de corriger un ISBN sur une fiche existante, avec validation et gestion des collisions entre éditions.
- [ ] Permettre de corriger l’association d’un exemplaire à une édition et de fusionner des fiches créées en double.
- [ ] Comparer la couverture BnF, Open Library et Google Books sur les ISBN du lot pilote ; vérifier séries, tomes et rééditions.
- [ ] Décider si les couvertures apportent une utilité dans le CLI ou pour l’agent ; elles ne sont actuellement ni récupérées ni stockées.

Critère de réussite : une fiche incomplète peut être finalisée sans devoir supprimer puis recréer son exemplaire.

## Priorité 3 — Sauvegarde et récupération

- [ ] Ajouter une commande de sauvegarde cohérente de SQLite.
- [ ] Ajouter une restauration documentée et vérifier la récupération de tous les exemplaires.
- [ ] Ajouter un import CSV/JSON avec validation, rapport des erreurs et règle explicite de gestion des doublons.
- [x] Versionner le schéma SQLite et migrer les anciennes mentions `DL …` vers un champ de dépôt légal distinct de la date de parution.

Actuellement, la sauvegarde consiste à copier la base lorsque le CLI est arrêté. Les exports sont disponibles, mais aucun import ou mécanisme de restauration dédié n’est implémenté.

## Évolutions facultatives selon les besoins

- [ ] Prêts : personne, date de sortie et retour.
- [ ] Statistiques d’inventaire et aide au repérage des tomes manquants, avec un catalogue de référence suffisamment fiable.
- [ ] Lecture d’images de codes-barres ou caméra, si la douchette clavier ne suffit pas.
- [ ] Synchronisation entre machines.
- [ ] Installation du skill dans l’environnement de l’agent ; il est actuellement seulement livré dans le projet.

Ces évolutions ne sont pas nécessaires pour commencer un inventaire local avec une douchette.
