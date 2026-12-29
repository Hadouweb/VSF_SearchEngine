# Découvertes VSF

Ouvrir [la revue](http://127.0.0.1:8017/vsf/revue) après avoir lancé `.\Revue-VSF.ps1 -HorsLigne -Port 8017` depuis le dossier Search Engine Test. Le port par défaut reste 8000 si on omet `-Port`.

Découvertes est l’unique interface. Les anciens chemins de consultation y redirigent. Les preuves peuvent se lire intégralement dans la fiche. Les comparaisons OSM restent visibles lorsqu’un lien existe. La carte intégrée utilise les fonds MapTiler. Les données sources sont conservées.

Le [dictionnaire métier proposé](docs/metier/dictionnaire-vsf-v0.1.json) décrit les champs de la copie 086, les faits documentaires et les règles de décision envisagées. Les exemples détaillés restent sur le poste dans `docs/metier/DICTIONNAIRE-VSF.md`. Aucune publication automatique n’est activée.

## Démarrage

- `.\Revue-VSF.ps1` actualise les fiches locales et démarre le moteur si nécessaire. Si le serveur tourne déjà, recharger la page.
- `.\Revue-VSF.ps1 -HorsLigne` utilise la dernière copie sans appeler Docker.
- `.\.venv\Scripts\python.exe -B scripts/read_local_vsf.py` actualise uniquement les fiches.

## Lecture

Le bouton **Voir l’envoi IA** ouvre l’aperçu V3. **Prompt** affiche et copie en texte les consignes, toutes les données et le format de réponse. **JSON complet** montre le corps technique de la requête. Si les archives locales sont présentes, la liste des versions permet de comparer la V1 reconstituée aux requêtes enregistrées des lots V2 et V3. Les essais antérieurs peuvent contenir des coordonnées. La consultation ne contacte aucun modèle.

Une requête par cible réunit les extraits de tous les documents du dossier, avec leurs identifiants, langues et dates de collecte. Voir [Pors Mabo](http://127.0.0.1:8017/vsf/revue?groupe=191&cible=spot#ia) et [Paimpol avec trois documents](http://127.0.0.1:8017/vsf/revue?groupe=103&cible=spot#ia). Le modèle doit comparer les sources et signaler les désaccords. Seul un champ éditable omis de la copie détaillée de la cible existante est considéré vide. Les valeurs masquées ou inconnues restent explicites. La réponse attendue est une liste de propositions qui peut être vide.

Choisir une rubrique, puis **Spots** ou **Services**. Les compteurs portent sur les fiches par dossier. Un dossier peut ainsi présenter une modification de spot et plusieurs créations de services.

- **Modifications** regroupe les fiches existantes. Filtrer la liste par enrichissement, correction, contradiction, vérification, restriction ou confirmation. Les autres observations de la fiche restent visibles.
- **Nouveaux** sépare les propositions de spots des services. Chaque type de service proposé dans un dossier a une fiche avec ses propres preuves. Le filtre de rattachement distingue les spots VSF identifiés, les nouveaux spots proposés et les lieux à vérifier. Les coordonnées du lieu et sa tarification ne sont pas reprises automatiquement pour le service.
- **Suppressions** exige un signalement explicite et une fiche cible. L’historique des retraits et fusions déjà enregistrés est consultable séparément.
- **À qualifier** garde accessibles les dossiers qui n’ont ni spot identifié ni proposition de spot.

Rechercher un nom, une commune, un champ, un document, `G210`, `spot 149892` ou `service 82940`. Les fiches de services renvoient à leur lieu d’origine. Une simple proximité ou la mention d’un équipement différent ne suffit pas pour attribuer une modification à un service. La barre verticale fait défiler la page. Pour un grand nombre de sources, la barre horizontale au-dessus des colonnes et les flèches permettent de parcourir les documents.

La revue charge les 205 groupes et les observations de la lecture complémentaire du 21 décembre 2026, dans le répertoire acces_086 du benchmark. Le moteur conserve les identifications initiales et la lecture documentaire. Il vérifie les identifiants, les capacités chiffrées, les domaines disponibles, la gratuité explicite et les liens entre équipements et spots. Une comparaison tarifaire, de période ou de portée nécessite encore une lecture humaine. Les textes de décision, les classements initiaux et le registre de retraits restent historiques. Le panneau Docker présente la copie datée. « Repère du benchmark » indique que la valeur comparée est historique. Une absence ne déclenche jamais une suppression. Le filtre de suppression est prévu pour les propositions explicites, absentes du corpus actuel.

## Carte des environs

La carte réutilise la même instance du SDK MapTiler par onglet, en mode session. Le passage entre les fiches conserve le fond Plan ou Satellite. Le clic sur un voisin le localise et ouvre un aperçu avec le lien public. Le bouton de recentrage revient à la fiche étudiée et aux voisins de la copie. Le cercle orange en pointillé indique une simulation à la position documentaire. Il ne crée aucune fiche. Les positions des nouveaux services sont indicatives. Les distances affichées sur la carte sont calculées à vol d’oiseau depuis le repère central.

Le script de démarrage prépare le SDK dans `data/revue/sdk` si nécessaire, avec les dépendances installées du site Web voisin. Pour le reconstruire, utiliser `node scripts/build-review-map.cjs`. La clé navigateur de la machine vient de `VITE_MAPTILER_API_KEY` ou `MAPTILER_API_KEY`. Le serveur local la transmet à la revue pour les requêtes vers MapTiler. Utiliser une clé navigateur limitée aux origines locales. Aucune clé administrateur ni session de compte VSF n’est nécessaire.

## Isolation

Le serveur FastAPI lit le fichier local `data/revue/docker.json` et expose la revue en GET. Il ne lance aucune commande Docker. L’option `-HorsLigne` évite la lecture Docker. Le SDK demande les tuiles de la zone visible à MapTiler si le réseau est disponible. Sans fond, un plan relatif reste consultable. Les liens externes et les téléchargements d’archives sont ouverts uniquement sur action du lecteur.

Seul le script manuel utilise Docker Desktop, via le contexte desktop-linux et le conteneur vsf-carte-local-db-1. Il exécute des SELECT en transaction REPEATABLE READ READ ONLY terminée par ROLLBACK dans vsf_api_test. Le compte du conteneur possède des privilèges étendus. La limitation de lecture est celle de cette transaction. Aucun rôle, volume, port, schéma ou fichier de configuration du backend n’est créé ou modifié. Les paramètres du navigateur ne sont jamais transmis au script. Aucun accès à la production.

Les distances PostGIS utilisent les coordonnées de toutes les variantes. Le périmètre couvre les spots à 2 km, les 99 références historiques, les services hors antennes à 500 m et les équipements des spots identifiés au-delà de ce rayon. Les données de test de Pléhédel sont exclues. Le fichier est remplacé atomiquement après une lecture réussie. Les preuves, les résultats des benchmarks et les anciens exports restent séparés. Conserver cette copie sur le poste, hors Git. Elle contient des descriptions, adresses, coordonnées et contacts.

## Contrôles

Exécuter `.\.venv\Scripts\python.exe -B -m unittest tests.test_revue tests.test_vsf_snapshot tests.test_osm_bretagne` puis `node --test tests/propositions.test.mjs`.

- [Le Guen](http://127.0.0.1:8017/vsf/revue?spot=149892) pour les tarifs et les indisponibilités.
- [Service d’eau](http://127.0.0.1:8017/vsf/revue?service=82940&groupe=103) pour le rattachement par identifiant.
- [Maison Kerloïck](http://127.0.0.1:8017/vsf/revue?groupe=210) pour un candidat sans spot attribué.
- [Kerdual](http://127.0.0.1:8017/vsf/revue?groupe=1273&type=history) pour un retrait historique.
