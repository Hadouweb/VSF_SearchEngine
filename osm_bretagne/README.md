# Sources OSM de la revue

La carte de chaque dossier lit uniquement l’index indiqué par `data/osm/bretagne/actif.txt`. Son répertoire contient `index.sqlite`, `bilan.json` et la comparaison CSV. La nature, le numéro de l’objet et la fonction identifient le lien OSM. Les centroïdes approximatifs et les voisins ne confirment pas une entrée.

## Référence VSF locale

Le fichier privé `data/database/vsf_active.txt` désigne l’export VSF de référence. Le lecteur ouvre les fichiers en lecture seule. Un export autorisé par le propriétaire utilise `python scripts/export_vsf.py` et la configuration SSH privée du poste. L’export valide le schéma et les références puis écrit une empreinte. Il ne change pas la sélection.

Après changement de référence, utiliser `python -m osm_bretagne.build CHEMIN_DU_PBF --previous CHEMIN_EXPORT_PRECEDENT` pour compléter `data/database/retired_osm.json`. Ce registre conserve la catégorie et les identifiants OSM associés aux retraits et fusions. Vérifier les correspondances avant de retirer le précédent export. Sans nouveau retrait, le registre et l’export courant suffisent à la reconstruction. Une absence dans le registre interrompt la construction.

## Index régional

Le PBF doit être situé dans `data/osm/bretagne`. La commande `python -m osm_bretagne.build CHEMIN_DU_PBF` utilise le numéro de séquence et les règles de sélection. Conserver le PBF actif, sa somme de contrôle et le cache d’objets correspondant aux règles courantes. Changer la version des règles si leur sélection évolue.

Sous Windows, `.\OSM-Bretagne.ps1` ouvre la revue locale. L’option `-Verifier` consulte la séquence distante. L’option `-Actualiser` applique les différences régionales sur demande explicite. En cas de trou de réplication, vérifier l’extrait et la somme de contrôle fournis par Geofabrik. Respecter l’attribution aux contributeurs OpenStreetMap et la licence ODbL.
