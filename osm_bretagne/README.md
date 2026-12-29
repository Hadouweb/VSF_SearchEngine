# OpenStreetMap Bretagne · revue VanSpot Finder

[Ouvrir la vue OSM](http://127.0.0.1:8017/vsf/osm) · [Ouvrir les découvertes](http://127.0.0.1:8017/vsf/revue) · [Dossier des données](../data/osm/bretagne/)

Depuis PowerShell à la racine de Search Engine Test, avec le Python 3.12 du projet et osmium 4.4.0 installé.

- `.\OSM-Bretagne.ps1` ouvre le service local sur 127.0.0.1:8017 s’il est arrêté. Les données existantes suffisent, même hors ligne.
- `.\OSM-Bretagne.ps1 -Verifier` consulte le numéro de séquence Geofabrik sans importer de données.
- `.\OSM-Bretagne.ps1 -Actualiser` récupère les différences depuis la séquence active, produit un nouveau PBF et reconstruit l’index de comparaison local. Actualiser le navigateur à la fin. Aucun planificateur installé.
- `.\.venv\Scripts\python.exe -B -X utf8 -m osm_bretagne.build data/osm/bretagne/bretagne-261222.osm.pbf` reconstruit le premier lot. Attention, une reconstruction active ce lot, même si un lot plus récent existe. Utiliser le fichier du dernier bilan pour la comparaison courante.
- `.\.venv\Scripts\python.exe -B -m unittest tests.test_osm_bretagne tests.test_revue tests.test_vsf_snapshot` contrôle les règles et la réplication simulée hors ligne.

## Dossiers et dépendances

Le code régional est ici. Les interfaces sont dans [frontend](../frontend/) et FastAPI inclut les routes dans [api/main.py](../api/main.py). L’index est autonome après génération. Aucun accès de l’application web à la réplication, au socket Docker ou à la production.

Les fichiers volumineux sont dans [data/osm/bretagne](../data/osm/bretagne/), hors Git. Le fichier actif.txt désigne le lot publié sous runs. Chaque lot complet contient index.sqlite, bilan.json et comparaison.csv (UTF-8 BOM, séparateur point-virgule). Seul le lot désigné fait foi. Les essais antérieurs et fichiers partiels sont laissés en place. La clé stable d’une ligne OSM est le triplet type OSM et numéro, nature VSF, fonction. Ne pas utiliser le rang numérique de la ligne entre deux versions.

- [extract.py](extract.py) sélectionne les objets éligibles, les anciennes références connues et les membres utiles aux relations. Les nœuds gardent leur position. Les chemins utilisent le milieu de leur boîte englobante, les relations une approximation à partir des membres directs. Ne pas publier ces centres comme entrées ou emplacements précis.
- [rules.py](rules.py) conserve les fonctions multiples, restrictions et anomalies. Les tags restent dans les fichiers SQLite. Versionner VERSION si les règles de sélection changent.
- [build.py](build.py) joint l’export SQLite VSF actif du 21 décembre 2026 à la source OSM via les identifiants typés et les membres des groupes de tables. L’ancien export sert à retrouver les retraits et fusions. Les données de la revue, issues de data/revue/docker.json, fournissent les liens documentaires. Les coordonnées seules donnent un indice de voisinage. La copie Docker est visible dans la revue, distincte de l’export régional.
- [routes.py](routes.py) expose les listes, les détails et les rapprochements par dossier en GET. Les vues sont [osm.html](../frontend/osm.html) et [revue.html](../frontend/revue.html).
- [update.py](update.py) utilise uniquement le flux de la région d’origine. Des contrôles d’en-tête, empreinte, séquence et intégrité précèdent le changement du pointeur actif. En cas de trou dans le flux ou de retard trop important, télécharger un [nouvel extrait Bretagne](https://download.geofabrik.de/europe/france/bretagne.html) et sa somme MD5 sous des noms datés distincts. La réplication des fichiers est incrémentale, l’index régional est recalculé en entier. Chaque version prend de la place. Aucune purge automatique.

## Analyse d’Extract-OSM

Révision étudiée [f136f13](https://github.com/Hadouweb/Extract-OSM/tree/f136f13e80628afbe559ee30b5f1f6f39d691185). Consultation avec Git sans exécuter le projet Next.js. Les fichiers source sont consultables par exemple avec `git -C data/osm/reference-extract show HEAD:src/lib/feature-filters.ts`. Cette copie de référence sans extraction de l’arbre de travail est indépendante du moteur.

1. L’ancienne route src/app/api/export/route.ts appelle result-layer.ts. L’extraction repère les parkings, aires de camping-cars, campings et aires de repos. feature-filters.ts écarte les accès interdits, certains parkings couverts, les hauteurs sous 2,80 m et les capacités entièrement réservées. Les campings ont besoin d’un indice d’accueil. Les parkings ont aussi des conditions de durée et d’ouverture. Les parkings internes sont écartés à l’affichage. La couche SU4 aide à rapprocher les points, son contenu n’est pas repris ici.
2. feature-categories.ts peut ranger un caravan_site sans capacité dans les services. Le score dans Score/confiance.ts additionne les indices de type, surface, véhicule, équipements et environnement. Ce score décrit le potentiel d’accueil et ne certifie pas l’identité du lieu.
3. service-types.ts cible eau, WC, électricité, douche, vidange et poubelles. parking-point-cache.ts génère aussi des services depuis les tags d’un site et évite les doublons explicites à 20 m de la géométrie. fee.ts peut présumer le caractère payant d’un camping.
4. La nouvelle version distingue un objet, une mention et une ancienne fonction. Elle conserve les tags litigieux et signale les parkings ordinaires, gabarits et horaires à examiner. La présence d’un robinet ne prouve pas sa potabilité. Aucun tarif de séjour n’est appliqué automatiquement au service. Les tables de pique-nique sont ajoutées, une aire de pique-nique seule reste un indice. Les 2,80 m sont un seuil de tri historique, pas une constante valable pour tout véhicule.
5. Les contrôles de voisinage de cette première version utilisent des points représentatifs et aucune inclusion polygonale. Les absences du fichier régional ne déclenchent jamais une suppression. Les doublons, les services privés et les accueils chez des particuliers demandent une vérification.

## Lire les chiffres

Le lot initial traite l’emprise de l’extrait Geofabrik Bretagne, qui peut inclure une marge aux frontières. La sélection conserve aussi des objets déjà référencés dans VSF. Une même géométrie peut porter plusieurs fonctions et un groupe VSF peut réunir plusieurs objets. Les 65 lignes « Écarts de tags » concernent 52 objets. On compare uniquement les clés surveillées présentes des deux côtés et non masquées. Un écart peut provenir d’un ancien traitement VSF. Il ne date pas nécessairement de la veille. Les affectations des 205 dossiers ont été reprises. Un lien identifiant vers un dossier peut aussi concerner un service cité indirectement.

- [Crozon](http://127.0.0.1:8017/vsf/osm?status=changed&q=Crozon) montre des écarts de tarifs.
- [Pors Mabo](http://127.0.0.1:8017/vsf/revue?groupe=191) permet de confronter la copie Docker, l’extrait OSM et le document. VSF et OSM ont une origine historique commune.
- [Kerdual](http://127.0.0.1:8017/vsf/osm?kind=service&category=shower&q=way:176874590) conserve la décision de retrait de la douche 83404.
- [Sept spots à examiner](http://127.0.0.1:8017/vsf/osm?kind=spot&status=candidate) sans lien direct ni spot dans un rayon de 100 m. Six ont un voisin à moins de 500 m. Ne pas les créer sans vérifier nom, accès, périmètre et usage. Les 1 120 services candidats incluent les éléments de mobilier urbain.
- La catégorie schéma signale des valeurs à interpréter. Une même formulation de redevance locale sur de nombreuses poubelles explique l’essentiel du volume. Ce décompte ne mesure pas un taux d’erreur OSM.

Source cartographique © [contributeurs OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL, extrait [Geofabrik Bretagne](https://download.geofabrik.de/europe/france/bretagne.html) du 22 décembre 2026 à 21 h 21 UTC, séquence 5004. L’index comparatif et le CSV incluent des références VSF locales. Les garder dans l’environnement de travail.
