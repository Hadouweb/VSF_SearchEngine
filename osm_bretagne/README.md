# Sources OSM de la revue

La carte des dossiers lit le schéma PostgreSQL `osm`. Les comparaisons utilisent les coordonnées WGS84 et les index spatiaux PostGIS. Le répertoire de travail conserve les bilans et la comparaison CSV. La nature, le numéro de l’objet et la fonction identifient le lien OSM. Les centroïdes approximatifs et les voisins ne confirment pas une entrée.

## Référence VSF locale

Le moteur ouvre `vsf_reference` en lecture seule. Sur autorisation explicite, `python -m scripts.export_vsf` lit la sélection VSF par SSH et la charge dans `vsf_candidate` en une transaction. Vérifier les comptages et l’empreinte affichée. La commande locale `python -m scripts.export_vsf --activate SHA256` revalide le candidat puis déplace atomiquement les tables. Elle refuse d’écraser une référence précédente encore présente dans `vsf_previous`.

Après changement de référence, utiliser `python -m osm_bretagne.build CHEMIN_DU_PBF --previous` pour compléter `data/database/retired_osm.json`. Ce registre conserve la catégorie et les identifiants OSM associés aux retraits et fusions. Vérifier les correspondances avant de retirer le précédent export. Sans nouveau retrait, le registre et l’export courant suffisent à la reconstruction. Une absence dans le registre interrompt la construction.

## Index régional

La construction produit également `data/osm_contours.jsonl.gz` à partir du même extrait. Pour le reconstruire seul, exécuter `python -m osm_bretagne.contours CHEMIN_DU_PBF`. L’archive contient les contours des parkings, aires et campings, ainsi que leurs variantes de nom. Elle reste hors Git et accompagne les entrées privées du VPS, au même niveau que `proofs.json`. La synchronisation refuse de publier si les dates de l’index et des contours diffèrent. Sans fichier de contours, les vérifications géométriques ne sont pas disponibles.

Le PBF doit être situé dans `data/osm/bretagne`. La commande `python -m osm_bretagne.build CHEMIN_DU_PBF` utilise le numéro de séquence et les règles de sélection. Conserver le PBF actif, sa somme de contrôle et le schéma `osm_source` des objets correspondant aux règles courantes. Changer la version des règles si leur sélection évolue.

Sous Windows, `.\OSM-Bretagne.ps1` ouvre la revue locale. L’option `-Verifier` consulte la séquence distante. L’option `-Actualiser` applique les différences régionales sur demande explicite. En cas de trou de réplication, vérifier l’extrait et la somme de contrôle fournis par Geofabrik. Respecter l’attribution aux contributeurs OpenStreetMap et la licence ODbL.
