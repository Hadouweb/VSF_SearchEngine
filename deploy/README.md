# Déployer Discovery

Le paquet applicatif, les entrées privées et les secrets ont des cycles de vie distincts. L’hôte expose seulement le frontal HTTPS avec certificat client obligatoire. PostgreSQL et le moteur restent sur des réseaux internes. Le conteneur web monte les sources et la revue en lecture seule.

## Poste de confiance

- `python -m deploy.bundle` assemble les fichiers applicatifs suivis par Git dans `data/deployment/app.tar.gz`. Vérifier une copie propre du commit et décompresser dans un répertoire neuf.
- `python -m deploy.package` prépare séparément les originaux liés, le catalogue, les preuves, le SDK et l’index OSM. La transaction SQL de lecture doit être revue lors d’un changement de sélection ou d’emprise. Le paquet privé et les fichiers SQL restent hors Git.
- Pour une base locale sous Linux, exécuter `python deploy/prepare_db.py data/pg-secrets` puis `docker compose up -d --wait postgres`. Définir `DISCOVERY_PG_HOST=127.0.0.1` et `DISCOVERY_PG_PORT=55432`. Les secrets exigent un répertoire privé.

## VPS

Conserver le projet Compose `discovery` et les chemins relatifs à `app/compose.yaml`. Les fichiers privés sont placés à côté de l’application. Les installations initiales utilisent `python deploy/prepare_db.py ../pg-secrets` dans le paquet, puis le service PostgreSQL et la construction du moteur. Le chargement des métadonnées par `python -m deploy.index` nécessite les entrées en lecture seule et la connexion de service. La commande de maintenance `migrate` réalise une sauvegarde et vérifie la parité lors d’une reconstruction.

Pour les mises à jour courantes, le workflow privé publie le SHA de main vérifié. Les fichiers de déploiement, le frontal et l’image du collecteur nécessitent une intervention administrative séparée. Vérifier les trois consultations `status`, `storage` et `logs`. Le contrôle du moteur compare la revue à PostgreSQL et vérifie la recherche par rayon. La route `/api/vsf/revue?section=status.txt` fournit les compteurs communaux de la dernière lecture.

Sauvegarder la base, les preuves, les originaux, le cache et le lot courant. Protéger séparément les secrets des rôles et les certificats. Conserver une image de retour arrière validée pour le dernier déploiement.
