# VanSpot Finder · Moteur documentaire

Prototype Python 3.12 de collecte Web et de comparaison des spots et services VSF avec OpenStreetMap. L’interface **Découvertes** présente les fiches à vérifier et leurs preuves.

## Démarrage local

Depuis PowerShell à la racine du dépôt, avec une copie de revue déjà disponible sur le poste, exécuter les commandes suivantes.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\Revue-VSF.ps1 -HorsLigne -Port 8017
```

Ouvrir [Découvertes](http://127.0.0.1:8017/vsf/revue). Le mode hors ligne lit `data/revue/docker.json` sans interroger le backend VSF. Le fond MapTiler est facultatif. Les archives, les bases SQLite, l’index OSM, les captures et les résultats des benchmarks restent sur le poste. Un clone seul ne contient donc pas les 205 dossiers.

## Organisation

- `crawler/`, `extraction/`, `storage/` et `search/` assurent la collecte, l’archivage, l’extraction et la recherche.
- `matching/` rapproche les observations des fiches VSF. Le [dictionnaire métier](docs/metier/dictionnaire-vsf-v0.1.json) décrit les faits recherchés.
- `osm_bretagne/` compare l’extrait régional avec l’export VSF. Voir le [guide OSM](osm_bretagne/README.md).
- `api/` et `frontend/` servent la revue. Voir le [guide de lecture](REVUE-VSF.md) et les [instantanés VSF](EXPORT_VSF.md).

La revue ne publie aucune modification dans VSF. Le script d’export manuel utilise une configuration SSH privée exclue du dépôt.
