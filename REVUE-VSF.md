# Découvertes VSF

Ouvrir [la revue](http://127.0.0.1:8017/vsf/revue) après avoir lancé `.\Revue-VSF.ps1 -HorsLigne -Port 8017` depuis le dossier Search Engine Test. Le port par défaut reste 8000 si on omet `-Port`.

Découvertes est l’unique interface. Les anciens chemins de consultation y redirigent. Les preuves peuvent se lire intégralement dans la fiche. Les comparaisons OSM restent visibles lorsqu’un lien existe. La carte intégrée utilise les fonds MapTiler. Les archives historiques restent disponibles.

La comparaison distingue les champs de la fiche des « Éléments pour la description ». Cette section ne présente que les éléments documentés. Le suffixe `#description` y mène directement, par exemple pour [le spot de Paimpol](http://127.0.0.1:8017/vsf/revue?groupe=103#description) ou [la vidange de Pléneuf-Val-André](http://127.0.0.1:8017/vsf/revue?groupe=365&service=82831#description). Les mentions de services restant à attribuer et les données de rapprochement sont consultables dans les volets repliés en bas du tableau. Les requêtes et décisions V4 archivées conservent leur périmètre initial.

Le [dictionnaire métier proposé](docs/metier/dictionnaire-vsf-v0.1.json) décrit les champs de la copie 086, les faits documentaires et les règles de décision envisagées. Les exemples détaillés restent sur le poste dans `docs/metier/DICTIONNAIRE-VSF.md`. Aucune publication automatique n’est activée.

## Écran unique

[Découvertes](https://discovery.vanspotfinder.com/vsf/revue) présente toutes les fiches dans le même tableau. Le filtre Modifications regroupe les fiches VSF, y compris les alertes de suppression. Nouveaux rassemble les découvertes sans correspondance et les identités à vérifier. Les boutons Spots et Services changent la cible. Une cellule ouvre la preuve et sa source.

Les liens historiques par groupe ou par fiche rejoignent cette vue. Une découverte web rattachée à une fiche VSF conserve son identifiant web comme alias. Les collectes restent manuelles. Les sections techniques ci-dessous décrivent aussi les calculs historiques et leurs anciens écrans. Le [guide de déploiement](deploy/README.md) décrit le passage du cache à PostgreSQL et PostGIS.

## Démarrage

- `.\Revue-VSF.ps1` actualise les fiches locales et démarre le moteur si nécessaire. Si le serveur tourne déjà, recharger la page.
- `.\Revue-VSF.ps1 -HorsLigne` utilise la dernière copie sans appeler Docker.
- `.\.venv\Scripts\python.exe -B scripts/read_local_vsf.py` actualise uniquement les fiches.

## Lecture

La colonne **Décision IA** affiche les résultats locaux GPT-6 Luna V4. Cliquer sur **Ajouter**, **Modifier**, **Conserver** ou **Vérifier** pour lire le motif, les preuves et les éventuelles réserves de relecture. Une proposition de candidature reste à instruire. Aucune action n’écrit dans VSF. Voir [Keremma](http://127.0.0.1:8017/vsf/revue?groupe=686&cible=spot), [Kermagen](http://127.0.0.1:8017/vsf/revue?groupe=245&cible=spot) et [l’électricité à Plestan](http://127.0.0.1:8017/vsf/revue?groupe=210&nouveau=electricity).

Un tiret indique un champ hors sélection. **Non analysé** signifie que la requête préparée ne dispose pas de résultat correspondant. Le moteur compare la cible, les données et la consigne à l’essai enregistré avant d’afficher une décision. Les résultats restent dans le répertoire local ignoré par Git `data/essais/luna20-v4-20261229`. L’absence d’archives laisse l’aperçu utilisable.

Le bouton **Voir l’envoi IA** ouvre l’aperçu V4. **Prompt** affiche et copie en texte les consignes, les données et les actions autorisées par champ. **JSON complet** montre le corps de la requête. La liste des versions donne accès aux essais conservés, y compris les autres cibles du dossier. Pour une cible retirée, choisir l’essai V4 correspondant et ouvrir **Données**. Les essais antérieurs peuvent contenir des coordonnées. La consultation ne contacte aucun modèle.

V4 regroupe les extraits utiles dans une seule requête par cible, avec leurs identifiants, langues, domaines et dates de collecte. Voir [Pors Mabo](http://127.0.0.1:8017/vsf/revue?groupe=191&cible=spot#ia) et [Paimpol avec trois documents](http://127.0.0.1:8017/vsf/revue?groupe=103&cible=spot#ia). Le filtre écarte les confirmations, les équipements hors cible, les champs sans indice nouveau et les adresses moins complètes. Un texte source peut encore évoquer d’autres équipements. Un horaire ou une durée identique à ceux de l’hôte sur le même objet OSM peut être soumis pour contrôle de portée. Les conflits signalés et les liens incertains restreignent les actions proposées. Chaque champ retenu attend une décision, y compris les informations documentaires sans colonne SQL dédiée. Sans écart, aucune requête n’est préparée.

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

## Fiabilité des fiches

La rubrique [Fiabilité](http://127.0.0.1:8017/vsf/revue?section=fiabilite) rapproche les spots existants et les services rattachés ou explicitement référencés des sources locales. Une confirmation reste visible même sans modification de champ. Les candidats et les simples voisins n’entrent pas dans le classement. Les scores et contributions sont recalculés à la lecture des archives et de l’index OSM. Aucune valeur n’est enregistrée dans VSF.

Le barème expérimental de `matching/fiabilite.py` attribue jusqu’à 20 points à la qualité OSM, 25 à la source web, 30 à l’usage, 15 aux confirmations et 10 à la fraîcheur des relevés. La fraîcheur est celle de la collecte web ou de la révision OSM. Une même famille de sites ou une empreinte identique n’apporte pas plusieurs confirmations. Les reprises entre domaines distincts peuvent encore échapper à la détection.

Un accès privé ou conditionnel appelle une vérification (−15). Une incompatibilité explicite (−40) mène à une étude de suppression, ou à un statut contradictoire si des preuves d’usage s’y opposent. Une absence de source ne provoque aucune suppression. Les niveaux 50 et 75 sont des seuils de tri, pas des probabilités. Le statut fiable exige également deux origines et un usage étayé.

Les rangs sont calculés avant filtrage par type de fiche, avec ex æquo. Une série uniforme n’a pas de rang discriminant. Le score historique brut reste distinct de la V2 sur 100. Exemples [Pors Mabo](http://127.0.0.1:8017/vsf/revue?section=fiabilite&groupe=191#fiabilite) et [Pen Lan](http://127.0.0.1:8017/vsf/revue?section=fiabilite&groupe=234&niveau=documenter&tri=historique#fiabilite).

## Confiance et décisions par champ

Dans Découvertes, les filtres « Tous les champs du moteur » et « Décisions du moteur » s’appliquent ensemble à la même ligne. Cliquer sur un score pour consulter ses preuves ou sur « Décisions du moteur » pour comparer le spot et ses services. Exemples locaux [Pors Mabo](http://127.0.0.1:8017/vsf/revue?groupe=191#moteur) et [accès au service de vidange](http://127.0.0.1:8017/vsf/revue?groupe=137&service=78904&champ=access&decision=conserver#access). Les scores sont recalculés à la date du jour. La colonne IA conserve les décisions V4 archivées.

Les horaires, les restrictions et la saison sont évalués pour les deux types de fiches. La durée et la hauteur maximales concernent les spots. Les conditions d’accès concernent les services. Une nuitée reste distincte de 24 heures. Les dates échues ou futures, les fermetures nocturnes imprécises et les bornes sans rattachement certain demandent un arbitrage. Sur un objet OSM partagé avec le spot, seules les indications propres à un équipement sont évaluées pour ce service. Les périodes mensuelles seules dans `opening_hours` sont rapprochées de la saison.

### Nom, catégorie, GPS et site web

Le moteur lit les titres, les rubriques et les liens du prestataire dans les pages HTML archivées. Les variantes de casse, d’accents ou d’articles peuvent confirmer le nom actuel. Une simple mention de camping-cars ne suffit pas à reclasser un parking. Les domaines sont comparés en tenant compte des chemins pour distinguer deux établissements sur un même site. La disponibilité des liens n’est pas testée en ligne.

Les distances sont mesurées depuis les coordonnées VSF avant arrondi. Une différence de plus d’un mètre ou l’absence de position initiale impose une vérification sur la carte. Pour un équipement mentionné sur l’objet OSM du spot, le type peut être confirmé. Le moteur écarte les coordonnées du spot et ne retient que les noms et sites propres au service. Les liens directs acceptent `#name`, `#category`, `#gps` et `#website`, par exemple [Pors Mabo](http://127.0.0.1:8017/vsf/revue?groupe=191#gps) ou [West Camping](http://127.0.0.1:8017/vsf/revue?groupe=211&champ=website&decision=ajouter#website).

### Comparaison tarifaire avec la V4

Depuis la racine du moteur, lancer `.\.venv\Scripts\python.exe -B -m benchmarks.benchmark_tarifs --date 2026-12-29`. La date de référence est celle de la comparaison V4. Le benchmark affiche ses compteurs en console. Seule l’option explicite `--rapport` crée un dossier horodaté sous `benchmarks/runs/<instantané>/tarifs/`. Ouvrir `rapport.html` pour filtrer les dossiers et déplier les preuves. Le fichier `resultats.json` contient les valeurs, le détail des scores, les références Web et OSM, les décisions et la comparaison V4. Ces sorties privées restent hors Git.

Le calcul utilise les faits documentaires déjà qualifiés de la copie locale et les tags de l’index OSM régional. Les prix de mobil-homes, animaux et autres offres non qualifiées ne sont pas assimilés au tarif camping-car. Les services rattachés, explicitement référencés ou candidats tarifaires sont évalués séparément. La proximité seule ne suffit pas. Le programme ne rafraîchit aucun export, ne contacte ni VSF ni GPT et ne propose aucune création de fiche effective.

Le barème expérimental est paramétré dans [price_sources.json](config/price_sources.json). Chaque domaine connu y possède un type et une famille d’origine. Les traductions d'un même domaine et les preuves de même empreinte ne cumulent pas les confirmations. Les reprises entre domaines distincts peuvent encore échapper à cette règle. VSF sert de valeur de départ et ne donne aucun bonus de confirmation. Une date de collecte Web ou de révision OSM ne constitue pas une date d’effet tarifaire.

La meilleure preuve par valeur cumule autorité (35), identification (20), actualité (15) et précision (15). Le bonus de confirmation vaut 0, 8, 12 ou 15 pour une, deux, trois ou au moins quatre familles concordantes. Le score mesure la force des preuves sur 100. Il reste à calibrer sur des données validées. Le moteur conserve une valeur confirmée, propose un ajout à partir de 65 et exige au moins 85 avec un gestionnaire récent pour remplacer une valeur comparable. Les conflits, les unités manquantes et les attributions incertaines passent en arbitrage. Le statut sans preuve ne vaut ni décision de gratuité ni confirmation.

Le benchmark compare uniquement les décisions `charge` et `pricing` émises pour la même cible dans les archives locales `data/essais/luna20-v4-20261229`. Les archives sont lues après le calcul. Les liens du rapport renvoient à Découvertes sur le port 8017. Lancer les tests ciblés avec `.\.venv\Scripts\python.exe -B -m unittest tests.test_tarifs`.

## Exploration ciblée de Fiabilité

Les URL de départ, la commune et les équipements recherchés figurent dans [sources_fiabilite.json](config/sources_fiabilite.json). Les numéros de groupe correspondent à la campagne des 205 dossiers. Vérifier cette correspondance avant de changer de campagne.

1. Lancer `.\.venv\Scripts\python.exe -B -m crawler.fiabilite` pour archiver les pages HTML et PDF. Ajouter `--groupes 372 624 --limite 8` pour limiter la collecte. Les rapports locaux sous `data/explorations/` conservent les textes, empreintes, URL et erreurs. Les pages nécessitant JavaScript peuvent rester vides.
2. Exécuter `.\.venv\Scripts\python.exe -B -m matching.exploration` pour reconstruire les preuves à partir de la dernière exploration non vide de chaque URL. Recharger Découvertes. Le score avant exploration est recalculé à la même date, sur les mêmes archives initiales.
3. Dans Fiabilité, choisir [les services confirmés](http://127.0.0.1:8017/vsf/revue?section=fiabilite&cible=service&niveau=retenu) ou [les pistes sur les spots](http://127.0.0.1:8017/vsf/revue?section=fiabilite&niveau=piste). Ouvrir « Calcul et preuves ».

Une mention explicite sur le site du gestionnaire peut conforter une fiche déjà rapprochée. Les repères des guides multi-sites servent uniquement à isoler la bonne ligne pour la revue. Les pistes incertaines et les absences de résultat ne changent aucun score. Cette collecte locale ne met à jour ni les champs VSF, ni les anciens exports, ni les benchmarks.

## Contrôles

Exécuter `.\.venv\Scripts\python.exe -B -m unittest tests.test_revue tests.test_vsf_snapshot tests.test_osm_bretagne` puis `node --test tests/propositions.test.mjs`.

- [Le Guen](http://127.0.0.1:8017/vsf/revue?spot=149892) pour les tarifs et les indisponibilités.
- [Service d’eau](http://127.0.0.1:8017/vsf/revue?service=82940&groupe=103) pour le rattachement par identifiant.
- [Maison Kerloïck](http://127.0.0.1:8017/vsf/revue?groupe=210) pour un candidat sans spot attribué.
- [Kerdual](http://127.0.0.1:8017/vsf/revue?groupe=1273&type=history) pour un retrait historique.

## Couverture communale

[Couverture](/vsf/revue?section=couverture) accepte les paramètres `commune=plehedel`, `commune=lanloup` ou `commune=paimpol`. Une fiche se partage avec `fiche=spot-123` ou `fiche=service-123`. Les coordonnées VSF déterminent la commune selon les polygones de l’API Découpage administratif. Les îles et les trous sont pris en compte.

À chaque recalcul, la lecture de voisinage conserve les points de ces communes dans `nouveautes_dt.territoire`, séparés des candidats. L’API assemble automatiquement les dossiers à la première ouverture de Couverture pour chaque instantané. Le cache est remplacé à la prochaine lecture. Aucun accès SQL supplémentaire à VSF. Le relevé détaillé des dossiers de référence complète la zone, qui couvre les spots et six types de services. Un champ non lu reste à vérifier. Les 205 dossiers de référence restent séparés de cet inventaire.

La proportion affichée mesure les fiches avec au moins une source retenue, y compris OSM. Les compteurs par source se recoupent. Le score de fiabilité est calculé séparément. La proximité d’une page géolocalisée est une piste. Les fiches Web supplémentaires sont retenues pour les spots si le titre normalisé correspond à un nom distinctif, la source est reconnue et sa seule position est à 80 m au plus. Les équipements d’un spot nécessitent leur propre preuve. Les dates de collecte sont indépendantes de la lecture VSF.

En local, renouveler le fichier des candidats avec `python -m scripts.discover_datatourisme` à partir d’une capture déjà disponible. Un ancien instantané sans territoire affiche un avertissement et les seules fiches du relevé détaillé.

### Statistiques et recherche de liens

Dans Couverture, « Dossiers par commune » affiche les trois totaux indépendamment des filtres. « Pistes Internet » regroupe les pages par commune et indique les rapprochements possibles. Aucun lien découvert ici ne vaut confirmation. Les URL présentes dans le corpus sont écartées par domaine et chemin.

- Hors du VPS, `python -m crawler.communes` renouvelle le petit catalogue public de liens municipaux et touristiques. Cette commande respecte les consignes robots, limite les requêtes à des domaines définis et conserve l’instantané précédent si la collecte échoue. Examiner les liens et versionner le catalogue avant publication. Le collecteur ne reçoit aucune fiche VSF.
- Le serveur rapproche les liens des spots par commune, nom et position. Une proximité seule de 100 m ou moins donne une piste. Au-delà, il faut un indice dans le titre et une distance maximale de 500 m. Sans coordonnées, un indice de nom est nécessaire. Le score de confiance reste indépendant.
- Dans Couverture, après un clic sur « Compléter depuis ce navigateur », le navigateur interroge les recherches publiques WordPress des mairies de Pléhédel et de Lanloup, de Guingamp-Paimpol Agglomération et de Côtes d’Armor Destination. Les requêtes dépendent des types de spots et, si disponibles, de mots de titres publics. Aucune coordonnée, aucun ID ou nom brut VSF n’est transmis. Les sites voient l’adresse réseau du navigateur. Les requêtes sont mutualisées par commune et les réponses sont mises en cache localement 24 h. Une recherche partielle est signalée si un site est indisponible. Ces résultats ne sont pas archivés sur le VPS.

### Exploration des trois communes

La rubrique `/vsf/revue?section=exploration` présente le bilan de la dernière collecte publique. L’API protégée lit ce catalogue et rapproche les pistes des spots de la dernière lecture VSF. Le champ « spots avec piste » compte les identifiants distincts, y compris les pages déjà connues. Les archives restent hors VPS. Seuls les faits attribués entrent dans les décisions par champ de Couverture. VSF reste en lecture seule.

Le lancement est manuel, sans planification. Sur le poste Cloud, dans le dépôt déjà initialisé avec son répertoire persistant `data/exploration`, utiliser `python -m crawler.exploration --minutes 60`. Depuis le téléphone, le formulaire de la rubrique permet de préparer une demande à coller dans la conversation Discovery. Il ne lance aucune requête de collecte. Le VPS reste en lecture seule et ne dispose pas d’une route pour démarrer une collecte.

La durée se choisit en minutes entières positives. La collecte ciblée vérifie ses entrées toutes les quinze minutes. Sans durée, elle se termine après un passage. Les compteurs de trafic et de requêtes sont informatifs. La journée change à minuit, heure de Paris, sans arrêter la collecte. Un fichier local `data/exploration/PAUSE` suspend le travail. Plusieurs lancements manuels sont possibles le même jour.

Le seul quota est le stockage de 2 Go de fichiers du collecteur sur le poste Cloud, avec une alerte à 80 % et 1 Mo de réserve pour le journal. Chaque réponse doit pouvoir tenir dans l’espace restant. Les archives identiques sont mutualisées. Les seuls fichiers effacés automatiquement sont les copies temporaires dont le délai de reprise est écoulé. Les délais réseau, les règles robots et les contrôles d’hôte s’appliquent à chaque requête. En cas de perte du journal ou des archives, rétablir les fichiers locaux avant de reprendre.

### Parcours des trois mairies

Depuis le même poste, lancer `python -m crawler.mairies --minutes 10`. Le parcours suit les plans XML et les liens internes de plehedel.fr, www.lanloup.bzh et www.ville-paimpol.fr en parallèle, avec au moins deux secondes entre les départs de requêtes par domaine. Il lit aussi les pages aux titres génériques. Il écarte les liens externes, les recherches, les calendriers répétitifs, les médias et les espaces d’administration. Les pages uniquement générées par JavaScript et les contenus non reliés au site peuvent lui échapper.

Chaque mairie conserve sa propre file dans `data/exploration/mairie-*.json`, avec empreintes et en-têtes HTTP. Une nouvelle session termine le cycle interrompu. Pour une file épuisée, elle ouvre un cycle de mise à jour et réessaie les erreurs. Une réponse 304 ou une empreinte identique évite de refaire l’analyse. Les anciens résultats restent datés.

Les PDF nécessitent Poppler (`pdftotext`, `pdfinfo`, `pdftoppm`). Pour les scans sans texte, installer Tesseract et le modèle français. Le collecteur accepte aussi `data/tessdata/fra.traineddata` ou un répertoire indiqué via `TESSDATA_PREFIX`. Le relevé par page peut comporter des erreurs de lecture. Les mots-clés et les lieux cités constituent des pistes à vérifier, y compris pour les arrêtés anciens. Les extraits privés, les textes intégraux et les files restent hors du dépôt. [Progression par mairie et accès aux pages des PDF](https://discovery.vanspotfinder.com/vsf/revue?section=exploration#mairies).

Seul `crawler/sources_pilotes.json` est à versionner pour un renouvellement. Ce bilan public contient les références publiques et les compteurs. Ne jamais y intégrer les résultats de rapprochement ou une capture VSF. Vérifier la révision, le diff, les tests du pilote et le registre privé avant publication par le circuit Discovery. La publication ne modifie ni le réseau ni les volumes du VPS.

### Annuaire des sources

Dans [Exploration](https://discovery.vanspotfinder.com/vsf/revue?section=exploration&annuaire=1#annuaire), filtrer les domaines par état, origine ou nom. Choisir « Voir les pistes » pour retrouver les pages d’un site. Les domaines désignent les noms d’hôtes exacts. Deux sous-domaines peuvent donc apparaître séparément. Les origines peuvent se recouper.

Les 35 domaines initiaux ont été retrouvés dans les pages publiques de la première campagne. Les noms d’hôtes et leurs référents sont conservés dans `crawler/annuaire_pilote.json`. Chaque nouvelle collecte complète le bilan avec les domaines cités, en conservant les précédents. Les domaines écartés restent exclus. Le parcours général est réservé aux hôtes de `crawler.annuaire.STARTS`. La qualification peut ouvrir des URL exactes pour la collecte suivante.

- Les plans de l’office de tourisme Guingamp – Baie de Paimpol et de Tourisme Bretagne sont lus sur deux niveaux. Le nom de la commune doit terminer le libellé de la fiche en français. Les coordonnées structurées, lorsqu’elles sont présentes, doivent correspondre à la commune.
- Les exploitants de Cruckin, du Neptune et de Kerloury sont limités à leurs pages d’accueil, de camping ou d’informations pratiques sélectionnées. La commune d’implantation prime sur les villes voisines citées dans le titre.
- Un fichier robots absent (404 ou 410) ne bloque pas la consultation. Une autre erreur de lecture suspend les visites du site. Les redirections hors domaine restent interdites.

Pour renouveler la partie DATAtourisme, utiliser l’export Bretagne de [DATAtourisme, ADN Tourisme, Licence Ouverte](https://www.data.gouv.fr/datasets/datatourisme-la-plateforme-nationale-des-donnees-touristiques). Exécuter `python -m crawler.annuaire --csv chemin/vers/datatourisme-reg-bre.csv --date AAAA-MM-JJ` avec la date de l’export avant la collecte manuelle. Vérifier également le diff de `crawler/annuaire_pilote.json` lors de ce renouvellement. Le filtre géographique utilise les trois polygones communaux. Seuls les nombres de fiches, noms de domaines publics et communes associées sont conservés. Le fichier CSV reste hors Git. Cet import est indépendant du catalogue documentaire privé du VPS.

### Qualification et apports

Une collecte manuelle avec durée examine, au premier passage, les domaines du précédent bilan encore sans évaluation. Pour réexaminer les domaines en attente seuls, utiliser `python -m crawler.qualification` (dix minutes par défaut). Les deux modes partagent le verrou, la pause, le stockage, le délai entre requêtes et les règles robots. La qualification lit la page d’accueil et ses liens thématiques sur le même domaine. Quand le proxy résout les noms, tout nouvel hôte hors de la liste relue reste en attente. Conserver le journal et les échantillons de `data/exploration` sur le poste Cloud.

Le score additionne référence institutionnelle (25), commune (25), thème (25), identité (15) et actualité (10). Dès 75, une page identifiée, accessible, locale et pertinente peut être relue directement lors de la prochaine collecte. Toute erreur maintient le domaine en attente. Sous 40, deux pages substantielles sans indice géographique ou thématique permettent une exclusion du pilote.

Les pages sont identifiées par leur empreinte SHA-256. Les archives conservées sont vérifiées avant leur relecture. La revue privée rapproche les pages par nom et commune et contrôle les distances. Un service doit être explicitement cité, unique pour ce type, rattaché au bon spot et proche de celui-ci. Les tarifs du lieu ne sont pas transférés au service. Les décisions tarifaires, pratiques et d’identité existantes sont recalculées en mémoire dans Couverture. La confiance globale reste distincte. Un relevé partiel bloque les conclusions sur les champs non lus.

Dans Exploration, « Apports aux dossiers » compte chaque champ une fois par dossier. Une contradiction ou une réserve prend priorité en cas de résultats multiples. Les mêmes dossiers peuvent apparaître sur plusieurs sites. Le stockage par domaine correspond aux archives compressées distinctes des pages affichées. Les preuves, leurs dates, les valeurs et les motifs sont accessibles dans Couverture. Aucun résultat de rapprochement privé ne doit être publié dans Git.


### Extraction métier des documents municipaux

Le collecteur applique l’extracteur de passages V4 aux pages HTML et aux pages des PDF, scans compris. Installer les dépendances du poste documentaire via `requirements.txt`. Depuis le même poste, `python -m crawler.mairies --reprocess` vérifie les empreintes des archives et recalcule les observations sans requête réseau. Il conserve la file, les cycles et les dates de collecte. Les commandes de parcours ciblé et de qualification conservent les observations municipales à empreinte identique.

Les règles de lieu, tarifs, accès et services réutilisent les modules du pilote. Le rapprochement s’effectue par observation pour distinguer les lieux d’une même page. Pour l’aire de l’étang à Pléhédel, les fiches touristiques situent l’aire à Roudou Hellou. Le rapprochement par cette variante de nom exige une distance maximale de 100 m. Une mention de service doit correspondre à un unique équipement rattaché à ce spot à 150 m au plus. Les projets et les restrictions sans attribution sûre restent consultables comme contexte. Une capacité de camping-cars n’est pas assimilée à la capacité totale d’un parking.

Le [bilan Mairies](https://discovery.vanspotfinder.com/vsf/revue?section=exploration&sources=mairies#dossiers) sépare les spots et les services. Le champ `municipal` de la réponse privée `section=status` est calculé sur le relevé courant. Un ajout déjà proposé sans les mairies ne compte pas comme un nouvel enrichissement municipal. Les confirmations et contradictions se rapportent aux valeurs comparables du dossier. Les observations sont comptées par URL et par page, les dossiers par nature et identifiant. Aucun nombre de dossiers ne se déduit des seules archives publiques.

### Débit du pilote et conservation

Sur le poste documentaire, lancer manuellement `python -m crawler.mesure --seconds 150`. Le test utilise dix hôtes en parallèle, dont les trois mairies en parcours interne, six sources ciblées et les URL qualifiées de l’abbaye de Beauport. Il respecte les consignes robots, la temporisation par hôte, le verrou, la pause et l’espace restant du pilote. Le catalogue est relu avant suppression du répertoire temporaire. Seules les mesures agrégées restent dans `data/mesure-pilote.json`. La file existante reste intacte.

Le débit compte les HTML et PDF traités par seconde écoulée. Les plans, redirections, robots et échecs ne comptent pas comme documents. Les durées réseau se chevauchent entre hôtes. Le pic ne garantit pas dix sites actifs pendant tout le test. Les observations incluent les éléments de contexte. Le test s’arrête au catalogue local, avant publication et rapprochement avec VSF.

L’option `--soak` maintient le contrôle jusqu’à la fin de la fenêtre si les files sont toutes épuisées. Elle relit les preuves sans relancer les mêmes requêtes. Le test compare la taille des originaux compressés et dédupliqués en mémoire à la totalité des fichiers du test, catalogue et journaux inclus. `seconds` mesure la collecte et `windowSeconds` inclut les contrôles suivants.

### Conservation sélective

[Stockage du pilote](https://discovery.vanspotfinder.com/vsf/revue?section=exploration#stockage) distingue les données persistantes du dernier essai isolé. Le journal local `data/exploration/retention.json` conserve les URL finales, dates et empreintes SHA-256. Les files de reprise restent locales. Aucun texte libre du journal, rapprochement VSF ou identifiant privé ne doit être publié dans Git.

- Une page sans thème utile laisse une entrée technique. Les liens admissibles sont visités et le corps est écarté.
- Une piste sans observation garde un extrait contigu du texte normalisé ou son titre quand seul celui-ci correspond. Les PDF indiquent la page de l’extrait quand il vient du corps.
- Pour chaque version qui fournit des observations, le journal conserve le passage, les faits, la date, les réserves et l’empreinte. Une nouvelle empreinte ne remplace pas les preuves de la version précédente. La nouvelle collecte écarte aussi le corps des PDF et des pages en contradiction après extraction.
- Le collecteur public ne reçoit aucune fiche VSF. Les contradictions avec VSF sont déterminées ensuite dans la revue privée. La preuve correspondante comprend l’extrait, la référence, la page si disponible, la date, l’empreinte et le score calculé à ce stade. Une contradiction découverte après coup ne rétablit pas un original écarté.
- Les échecs de lecture laissent une trace technique. Le collecteur ne crée plus de fichier de reprise contenant le document. Les anciens originaux peuvent encore servir à une relecture locale.

`python -m crawler.mairies --reprocess` peut relire hors ligne les originaux restants et les scans en attente. Il saute les entrées sans archive, dont les observations restent disponibles. Une nouvelle version de l’extracteur entraîne une relecture réseau au prochain passage. Pour une page municipale modifiée sans thème, l’ancienne piste disparaît du catalogue actif.

Pour les anciennes archives du pilote, `python -m crawler.compact` simule la conversion sans requête réseau. `python -m crawler.compact --apply` vérifie les empreintes et compare les faits avant écriture. Le nouveau catalogue et les preuves sont relus avant de supprimer les seuls originaux reconnus et désormais inutiles. Les archives partagées avec une preuve, les fichiers inconnus et les documents illisibles antérieurs sont conservés.

## Départ de zéro

Ouvrir `/vsf/revue?section=depart` dans Discovery. Le test démarre manuellement sur le poste de collecte et le bilan reste visible jusqu’à la publication suivante. Les seules entrées sont les dix URL publiques de `crawler/depart_zero.py`, les trois communes et les règles de lecture. Le test ne lit ni catalogue de spots, ni file précédente, ni relevé VSF. Le volume du pilote existant est déduit du plafond de stockage commun.

1. Lancer `python -m crawler.depart_zero --minutes 30`. Un travailleur par domaine vérifie robots.txt et les redirections. Les liens externes ne sont pas suivis. Les sites institutionnels et touristiques sont filtrés par thème et secteur. Les mairies peuvent fournir des plans, des pages et des PDF. Les requêtes comprennent les contrôles d’accès et les redirections. Les documents excluent les plans et les erreurs. La file restante est indiquée à la fin de la fenêtre.
2. Lancer `python -m crawler.bilan_zero data/exploration/zero-AAAAMMJJ-HHMMSS.json` avec le nouveau journal. Conserver celui-ci hors Git. Les originaux temporaires disparaissent en fin de session. Vérifier les titres, les coordonnées, les preuves courtes et les URL publiques de `crawler/depart_zero.json` avant publication. Le fichier ne contient ni texte intégral ni correspondance VSF.
3. Les variantes d’un même nom dans la commune sont regroupées à 300 m au plus entre toutes les sources. Un écart supérieur à 100 m est signalé. La position retenue provient d’une des fiches. Les parkings nommés dans une liste municipale sans GPS restent à part. Les PDF fournissent des extraits de contexte, jamais un lieu par simple occurrence du mot « parking ». Un service correspond à une catégorie explicitement citée dans les prestations d’un lieu. Son accès public et ses coordonnées propres restent à vérifier.
4. Le serveur compare ce bilan figé au cache privé en lecture seule au démarrage puis à la consultation si le cache a changé. Il faut une seule fiche de nom et catégorie compatibles à 150 m au plus pour reconnaître un spot. Les homonymes, les voisins à 500 m et les affectations multiples font l’objet d’un contrôle. Un service reconnu doit être rattaché au bon spot et proche d’une source qui le cite. La couverture de zone n’inclut pas les poubelles. Une absence dans le relevé reste une candidature. Aucune écriture dans VSF.
5. Le bilan agrégé privé est téléchargeable dans `/api/vsf/revue?section=depart.txt`. Il ne contient aucun identifiant de fiche. Le total « web » exclut les mentions sans GPS. Les chiffres de comparaison peuvent évoluer lors des lectures ultérieures de VSF.
