# Discovery · VanSpot Finder

[Ouvrir la revue privée](https://discovery.vanspotfinder.com/vsf/revue) avec le certificat propriétaire de Tools. **Modifications** regroupe les fiches à vérifier et **Nouveaux** les propositions de création. Chaque fiche présente les sources, les réserves et les décisions du moteur. Une proposition ne modifie jamais VSF.

Le VPS relit VSF toutes les quinze minutes. Les preuves web, le catalogue DATAtourisme et les données OpenStreetMap gardent leur propre date. Le chargement de la revue ne lance aucune collecte.

## Utilisation locale

Avec Python 3.12, depuis la racine du dépôt sous Windows, sur un poste disposant des données privées, exécuter les commandes suivantes.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\Revue-VSF.ps1 -HorsLigne -Port 8017
```

[Ouvrir la revue locale](http://127.0.0.1:8017/vsf/revue). Le mode hors ligne lit `data/revue/docker.json`. La carte détaillée utilise le SDK MapTiler local et une clé de navigateur fournie par l’environnement. Un plan relatif reste disponible hors ligne.

Pour initialiser la copie depuis une sélection de preuves, utiliser `python scripts/read_local_vsf.py --proofs fichier.json`. Ce fichier privé contient `cards` et `events`. Chaque carte doit avoir un groupe unique et au moins un document géolocalisé. La lecture cible la base Docker locale en transaction de lecture seule. Sans argument, la sélection courante est réutilisée. Le nombre de groupes dépend des entrées.

## Données

- PostgreSQL 17 et PostGIS portent les index de recherche, les dossiers géographiques et les traces des URL. Une panne de la base configurée remonte à l’appelant.
- Le texte intégral et les références aux originaux compressés restent dans `data/database/documents.db` et `data/raw`. Les preuves complémentaires locales de `data/evidence` sont des lignes JSON compressées, consultables hors ligne. Elles ne sont jamais publiées par le serveur.
- Les sources publiques validées sont regroupées par le moteur de rapprochement. Sur le VPS, un lot accepté est monté en lecture seule. La collecte est exclusivement manuelle et distincte de la synchronisation VSF.
- Le client DATAtourisme utilise le coffre Windows ou la variable `DATATOURISME_API_KEY`. La revue lit le dernier catalogue préparé. Les coordonnées seules ne suffisent jamais à confirmer un lieu.
- Consulter les guides [OpenStreetMap et export VSF](osm_bretagne/README.md) et [déploiement](deploy/README.md).

## Vérification hors ligne

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover
node --test tests/*.mjs
```

Les tests de lecture réseau utilisent des réponses simulées. Les vérifications facultatives de Tika et de PostGIS nécessitent des services de test locaux et les indicateurs `DISCOVERY_TEST_TIKA=1` et `DISCOVERY_TEST_POSTGIS=1`. Une vérification d’expiration utilise l’horloge POSIX.
