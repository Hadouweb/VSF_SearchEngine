# VanSpot Finder · Moteur documentaire

Prototype Python 3.12 de collecte Web et de comparaison des spots et services VSF avec OpenStreetMap. L’interface **Découvertes** présente les fiches à vérifier et leurs preuves.

[Discovery sur VPS3](https://discovery.vanspotfinder.com/vsf/revue) utilise le certificat client de Tools. Les données VSF sont relues en production toutes les 15 minutes. Voir le [guide de déploiement](deploy/README.md).

## Démarrage local

Depuis PowerShell à la racine du dépôt, avec une copie de revue déjà disponible sur le poste, exécuter les commandes suivantes.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\Revue-VSF.ps1 -HorsLigne -Port 8017
```

Ouvrir [Découvertes](http://127.0.0.1:8017/vsf/revue). Le mode hors ligne lit `data/revue/docker.json` sans interroger le backend VSF. Le fond MapTiler est facultatif. Les archives, les bases SQLite, l’index OSM, les captures et les résultats des benchmarks restent sur le poste. Un clone seul ne contient donc pas les 205 dossiers.

## PostgreSQL 17 et PostGIS 3.5

Découvertes réunit les spots et services issus des sources publiques avec les fiches VSF de Pléhédel, Lanloup et Paimpol. La base dédiée conserve les dossiers, les preuves courtes et les traces techniques des pages. La lecture de VSF est indépendante. Après installation des dépendances Python et de Docker Compose, activer la base locale avant de démarrer la revue.

```powershell
.\.venv\Scripts\python.exe deploy/prepare_db.py data/pg-secrets
docker compose up -d --wait postgres
$env:DISCOVERY_PG_HOST="127.0.0.1"
$env:DISCOVERY_PG_PORT="55432"
```

Sous Linux, utiliser Python 3.12 avec les mêmes commandes et `export DISCOVERY_PG_HOST=127.0.0.1 DISCOVERY_PG_PORT=55432`. Les fichiers de secrets doivent rester privés et hors Git. Pour importer les traces d’un journal existant, lancer `python -m crawler.import_urls data/exploration/retention.json`. Le serveur synchronise les dossiers à partir de la revue. Sans variable d’hôte, la consultation reste disponible depuis le cache. Une panne de la base configurée est signalée.

## DATAtourisme

Le client Python utilise la variable d’environnement `DATATOURISME_API_KEY` ou, sous Windows, l’identifiant générique `VSF_SearchEngine/DATATOURISME_API_KEY` de la session utilisateur. Pour enregistrer ou remplacer la clé dans le coffre Windows, utiliser la première commande. La seconde teste la lecture du catalogue avec un seul résultat.

```powershell
.\.venv\Scripts\python.exe -m crawler.datatourisme --enregistrer
.\.venv\Scripts\python.exe -m crawler.datatourisme
```

Le secret GitHub Actions du dépôt porte le même nom. Un workflow doit l’affecter explicitement à la variable d’environnement de l’étape qui en a besoin. Les deux copies sont indépendantes et doivent être renouvelées séparément. Ne pas exposer la clé dans le navigateur.

Pour actualiser les sources dans Découvertes, exécuter `.\.venv\Scripts\python.exe -m crawler.datatourisme --collecter`. Le moteur demande le catalogue par zone et par type de lieu ou d’équipement. Les réponses sont archivées sous `data/datatourisme/`, hors Git. Une collecte interrompue laisse l’instantané précédent disponible. Recharger la revue après la collecte. La consultation se fait hors ligne.

- [Comparer les spots](http://127.0.0.1:8017/vsf/revue?section=fiabilite&niveau=dt&groupe=928) et [les services](http://127.0.0.1:8017/vsf/revue?section=fiabilite&niveau=dt&groupe=903&service=83786). La colonne et le repère D concernent la fiche touristique. Cliquer sur son en-tête pour lire le producteur, la date de mise à jour et l’archive JSON.
- Une correspondance concerne le **dossier documentaire**. Elle suppose une commune et un nom concordants, avec un écart de 300 m au plus. Les cas ambigus ou les lieux voisins restent des pistes sans points. Le lien du dossier à VSF est évalué séparément. Les données d’un camping ne deviennent pas les coordonnées, le tarif ou les horaires d’un service.
- Les portails déjà référencés peuvent diffuser la même fiche que DATAtourisme. Par prudence, le calcul compte ces reprises dans la même famille que la source Web du dossier. Les saisons sont converties à l’heure de Paris. Les prix non attribuables à une prestation précise restent dans l’archive. Les montants, relevés et résultats IA historiques ne sont pas réécrits.

### Repérer les créations

Après la collecte, lancer depuis la racine du moteur `.\.venv\Scripts\python.exe -B -m scripts.discover_datatourisme --capture`. Cette commande lit la zone de la copie Docker en transaction PostgreSQL `READ ONLY`, terminée par `ROLLBACK`. Sans `--capture`, elle réutilise le dernier relevé local de la même zone. Le relevé et les résultats restent sous `data/datatourisme/discovery/`, hors Git. L’interface ne se connecte jamais à Docker.

Ouvrir **Nouveaux** puis choisir la source **DATAtourisme** pour les [spots](http://127.0.0.1:8017/vsf/revue?section=new&cible=spot&source=datatourisme) ou les [services](http://127.0.0.1:8017/vsf/revue?section=new&cible=service&source=datatourisme). Les propositions restent séparées des 205 dossiers de référence. Une nouvelle collecte invalide la liste précédente tant qu’elle n’a pas été recalculée.

- Un spot requiert un indice d’accueil des camping-cars. Une aire de pique-nique seule ne suffit pas. Les services doivent être signalés sur le lieu. Il faut vérifier leur position exacte et les conditions d’accès avant toute création.
- Exclure les spots à moins de 300 m d’un spot VSF, les campings ou aires spécialisées à 500 m et les services de même type à 500 m ou déjà rattachés au lieu. Le moteur compare aussi les noms, sites, propositions documentaires, autres fiches du catalogue et objets de l’index OSM local. Les noms identiques de lieux spécialisés sont contrôlés jusqu’à 15 km.
- Les distances et règles de rapprochement sont des heuristiques. Elles peuvent masquer deux établissements proches ou manquer des doublons portant des noms différents. La couverture OSM est limitée à l’extrait local.

## Faits métier

Chaque observation de la revue est reliée en mémoire à une cible, aux clés du dictionnaire et à une preuve datée. Dans Découvertes, ouvrir une cellule documentaire pour retrouver cette lecture. Une référence à un service voisin ne confirme pas son rattachement.

- [Dossier G191 en JSON](http://127.0.0.1:8017/api/vsf/faits?groupe=191)
- [Toutes les observations](http://127.0.0.1:8017/api/vsf/faits)

`lectures` contient les interprétations possibles d’une observation. Deux usages de vidange peuvent partager une preuve. `valeur_documentaire` conserve le texte du benchmark. `valeur_actuelle` vient uniquement de la copie locale. `etat_lecture` distingue un champ vide, une valeur masquée, inconnue, absente du relevé ou non lue et une cible non identifiée. La date de collecte ne fixe pas la période de validité.

Ce premier moteur classe les preuves existantes. Il ne fait aucun appel IA et ne décide pas de la publication.

## Organisation

- `crawler/`, `extraction/`, `storage/` et `search/` assurent la collecte, l’archivage, l’extraction et la recherche.
- `matching/` rapproche les observations des fiches VSF. Le [dictionnaire métier](docs/metier/dictionnaire-vsf-v0.1.json) décrit les faits recherchés.
- `osm_bretagne/` compare l’extrait régional avec l’export VSF. Voir le [guide OSM](osm_bretagne/README.md).
- `api/` et `frontend/` servent la revue. Voir le [guide de lecture](REVUE-VSF.md) et les [instantanés VSF](EXPORT_VSF.md).

La revue ne publie aucune modification dans VSF. Le script d’export manuel utilise une configuration SSH privée exclue du dépôt.
