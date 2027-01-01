# Déployer Discovery

Le paquet applicatif, les entrées privées et les secrets ont des cycles de vie distincts. L’hôte expose seulement le frontal HTTPS avec certificat client obligatoire. PostgreSQL et le moteur restent sur des réseaux internes. Le conteneur web monte les sources et la revue en lecture seule.

## Poste de confiance

- `python -m deploy.bundle` assemble les fichiers applicatifs suivis par Git dans `data/deployment/app.tar.gz`. Vérifier une copie propre du commit et décompresser dans un répertoire neuf.
- `python -m deploy.package` prépare séparément les originaux liés, le catalogue, les preuves, le SDK, les documents et les tables de l’index OSM. Les références VSF régionales et les objets de calcul complets restent sur le poste. La transaction SQL de lecture doit être revue lors d’un changement de sélection ou d’emprise. Le paquet privé et les fichiers SQL restent hors Git.
- Pour une base locale sous Windows ou Linux, exécuter `python deploy/prepare_db.py data/pg-secrets` puis `docker compose up -d --wait postgres`. Définir `DISCOVERY_PG_HOST=127.0.0.1` et `DISCOVERY_PG_PORT=55432`. Les secrets exigent un répertoire privé.

## VPS

Les rapprochements manuels sont enregistrés dans la table privée `discovery.gps_reviews` par le moteur uniquement. La synchronisation garde son rôle de lecture. La revue rejoue les choix sur le cache courant si la source, le spot et leurs positions correspondent toujours. Le frontal exige le certificat client propriétaire et autorise uniquement `POST /api/vsf/rapprochement` depuis la revue de même origine. Lors d’une mise à jour du frontal, valider le Caddyfile puis recréer uniquement le service `https`.

Conserver le projet Compose `discovery` et les chemins relatifs à `app/compose.yaml`. Les fichiers privés sont placés à côté de l’application. Les installations initiales utilisent `python deploy/prepare_db.py ../pg-secrets` dans le paquet, puis le service PostgreSQL et la construction du moteur. Appliquer `deploy/schemas.sql` avec le compte d’administration de la base Discovery. Pour une première installation, extraire le paquet privé dans les entrées et exécuter `python -m deploy.index --install /app/data/import` dans le moteur. Cette opération exige des schémas corpus et osm vides, vérifie les totaux et refuse tout écrasement. Retirer le répertoire de transfert après validation. Préparer ensuite le rôle de lecture de la synchronisation avec `sync-role.sh` dans le dépôt d’infrastructure. Pour réindexer les seuls documents déjà importés, utiliser `python -m deploy.index`. La commande de maintenance `migrate` réalise une sauvegarde et vérifie la parité lors d’une reconstruction.

Pour les mises à jour courantes, le workflow privé publie le SHA de main vérifié. Les fichiers de déploiement, le frontal et l’image du collecteur nécessitent une intervention administrative séparée. Vérifier les trois consultations `status`, `storage` et `logs`. Le contrôle du moteur compare la revue à PostgreSQL et vérifie la recherche par rayon. La route `/api/vsf/revue?section=status.txt` fournit les compteurs communaux de la dernière lecture.

Sauvegarder la base, les preuves, les originaux, le cache et le lot courant. Protéger séparément les secrets des rôles et les certificats. Conserver une image de retour arrière validée pour le dernier déploiement.

Pour tester la restauration, créer une base isolée depuis `template0`, avec les rôles nécessaires déjà créés, puis appliquer le dump avec `pg_restore --exit-on-error`. Une base préinitialisée par l’image PostGIS contient déjà des schémas que le dump doit recréer. Comparer les tables du corpus, les références et les index avec les comptages de départ.
