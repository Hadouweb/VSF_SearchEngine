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

## DATAtourisme

Le client Python utilise la variable d’environnement `DATATOURISME_API_KEY` ou, sous Windows, l’identifiant générique `VSF_SearchEngine/DATATOURISME_API_KEY` de la session utilisateur. Pour enregistrer ou remplacer la clé dans le coffre Windows, utiliser la première commande. La seconde teste la lecture du catalogue avec un seul résultat.

```powershell
.\.venv\Scripts\python.exe -m crawler.datatourisme --enregistrer
.\.venv\Scripts\python.exe -m crawler.datatourisme
```

Le secret GitHub Actions du dépôt porte le même nom. Un workflow doit l’affecter explicitement à la variable d’environnement de l’étape qui en a besoin. Les deux copies sont indépendantes et doivent être renouvelées séparément. Ne pas exposer la clé dans le navigateur.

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
