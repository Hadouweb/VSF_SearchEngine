# Discovery · VanSpot Finder

[Ouvrir la revue privée](https://discovery.vanspotfinder.com/vsf/revue) avec le certificat propriétaire de Tools. **Modifications** regroupe les fiches à vérifier et **Nouveaux** les propositions de création. Chaque fiche présente les sources, les réserves et les décisions du moteur. Une proposition ne modifie jamais VSF.

Le VPS relit VSF toutes les quinze minutes. Les preuves web, le catalogue DATAtourisme et les données OpenStreetMap gardent leur propre date. Le chargement de la revue ne lance aucune collecte.

## Confiance par champ

Chaque relevé contient un index `confiance` par nature et identifiant VSF, par exemple `spot-42` et `service-42`. La clé `vsf.existence` reprend le score de confiance brut, y compris zéro et les valeurs au-delà de 100. Le score de fiabilité documentaire reste indépendant.

La lecture privée de `point_sources` associe les champs de `affected_fields` à trois familles. Seuls ces codes sont exportés, sans référence de compte, URL, photo ni avis. Les champs renseignés reçoivent 55/100 pour OpenStreetMap ou 70/100 pour une contribution VSF. La meilleure des deux notes s’applique sans cumul. Les autres sources seules restent sans note initiale. En l’absence d’attribution, la famille de création de la fiche sert d’origine supposée. Le dernier éditeur ne détermine pas la source du champ. Les champs vides, inconnus, masqués ou non lus restent sans note.

Les preuves sont recalculées à chaque lecture. Pour une valeur comparable, la proposition doit atteindre 65 et dépasser strictement la note initiale. En cas d’égalité entre valeurs différentes, d’identité incertaine, de déplacement GPS, de changement de catégorie, de réserve ou de conflit entre sources indépendantes, une vérification reste nécessaire. Une copie de la même valeur sur l’objet OSM d’origine ne constitue pas un vote supplémentaire. Les confirmations implicites laissent le champ vide.

Les valeurs retenues, leurs scores et leurs références figurent dans `retenus`. Les autres champs gardent la valeur du relevé. En production, la revue garde les dix derniers changements de note et de références par champ dans son cache. Cet historique de contrôle ne contribue pas au calcul suivant. Les dossiers communaux ont leur propre comparaison avec les preuves du pilote. Les anciens exports sans attribution restent lisibles. La lecture fixe `read.sql` générée par le paquet privé couvre les points détaillés et le territoire pilote dans une même transaction en lecture seule.

## Utilisation locale

Avec Python 3.12, depuis la racine du dépôt sous Windows, sur un poste disposant des données privées, exécuter les commandes suivantes.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe deploy/prepare_db.py data/pg-secrets
docker compose up -d --wait postgres
.\Revue-VSF.ps1 -HorsLigne -Port 8017
```

[Ouvrir la revue locale](http://127.0.0.1:8017/vsf/revue). Le poste utilise par défaut PostgreSQL sur `127.0.0.1:55432` avec le secret privé `data/pg-secrets/app`. La première initialisation crée les schémas vides. Restaurer la sauvegarde privée avant de consulter les données. Le mode hors ligne lit `data/revue/docker.json`. La carte détaillée utilise le SDK MapTiler local et une clé de navigateur fournie par l’environnement. Un plan relatif reste disponible hors ligne.

Pour initialiser la copie depuis une sélection de preuves, utiliser `python scripts/read_local_vsf.py --proofs fichier.json`. Ce fichier privé contient `cards` et `events`. Chaque carte doit avoir un groupe unique et au moins un document géolocalisé. La lecture cible la base Docker locale en transaction de lecture seule. Sans argument, la sélection courante est réutilisée. Le nombre de groupes dépend des entrées.

## Données

- PostgreSQL 17 et PostGIS portent les index de recherche, les dossiers géographiques et les traces des URL. Une panne de la base configurée remonte à l’appelant.
- Le schéma `corpus` conserve le texte intégral, les versions, les liens, les images et les références aux originaux compressés dans `data/raw`. Les schémas `osm`, `osm_source` et `vsf_reference` portent la comparaison, les objets régionaux et la copie VSF locale. Les preuves complémentaires locales de `data/evidence` sont des lignes JSON compressées, consultables hors ligne. Elles ne sont jamais publiées par le serveur.
- Les sources publiques validées sont regroupées par le moteur de rapprochement. Sur le VPS, un lot accepté est monté en lecture seule. La collecte est exclusivement manuelle et distincte de la synchronisation VSF.
- Pour les communes françaises, la collecte Web privilégie une seule version française par fiche et par site. Elle reconnaît les identifiants d’offre et TFO, les chemins localisés et les alternatives `hreflang`. Les variantes étrangères attendent la lecture des autres liens et restent disponibles si aucune version française autorisée n’est identifiée. Quand seul le HTML révèle la version française, la première requête est nécessaire et le contenu de la traduction est écarté avant extraction. La relecture des anciens lots filtre aussi les traductions identifiables par leur URL.
- Lors du recalcul de la revue, Discovery sélectionne les documents avant de comparer les faits ou de calculer la confiance. Le filtre utilise aussi la langue enregistrée dans les archives. Un conflit dû uniquement aux traductions écartées redevient une observation à contrôler. Les contradictions entre sources françaises ou dans une même page restent signalées.
- Sur une fiche identifiée, une ouverture sans restriction « 24 h/24 » ou « toute l’année » confirme implicitement le champ vide correspondant, quel que soit le score. La preuve reste consultable et aucune valeur n’est proposée. Une réserve, une contradiction ou un champ non lu empêche cette confirmation. À partir de 65/100, une observation pratique à vérifier qui concorde avec une valeur déjà renseignée peut être classée comme confirmation. L’ouverture continue ne vaut ni autorisation de nuitée ni absence de durée maximale.
- Le client DATAtourisme utilise le coffre Windows ou la variable `DATATOURISME_API_KEY`. La revue lit le dernier catalogue préparé. Les coordonnées seules ne suffisent jamais à confirmer un lieu.
- Consulter les guides [OpenStreetMap et export VSF](osm_bretagne/README.md) et [déploiement](deploy/README.md).

## Mairies du 22

La revue territoriale est accessible depuis le bandeau ou via `/vsf/revue?section=mairies22`. Les rapprochements proposés reposent sur des références datées et restent séparés de la revue synchronisée. Les extraits sont privés. Ce parcours n’appelle aucun site et n’écrit pas dans VSF.

Sur le poste documentaire, garder le manifeste dans `data/territoires/22/manifest.json`, le journal complet compressé `events.jsonl.gz` et les annotations vérifiées `qualification.json` dans le sous-répertoire `travail`. Le fichier d’annotations contient les classements par URL et empreinte et les faits attribués à chaque lieu avec ses URL de preuve. Une modification des sources prioritaires impose leur requalification. Conserver ces fichiers hors Git avec les sauvegardes privées.

Avec le PBF Bretagne déjà présent, Shapely 2 et les références locales VSF, OSM et DATAtourisme, utiliser `python -m scripts.mairies_reference` pour reconstruire les contours et les candidats régionaux. Puis `python -m scripts.mairies22` produit le fichier privé `data/mairies22.json` à partir des entrées figées. Vérifier la répartition des dossiers et la stabilité de son empreinte au second passage. Installer le lot validé dans les entrées privées du moteur sous le même nom. La revue le lit à la demande sans modifier le cache VSF.

## Vérification hors ligne

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover
node --test tests/*.mjs
```

Pour exécuter les tests SQL, définir `DISCOVERY_TEST_POSTGIS=1`, `DISCOVERY_PG_HOST=127.0.0.1` et `DISCOVERY_PG_PORT=55432`. Les fixtures utilisent `discovery_tests` avec annulation de la transaction. Les tests de lecture réseau utilisent des réponses simulées. Les vérifications facultatives de Tika et de PostGIS nécessitent des services de test locaux et les indicateurs `DISCOVERY_TEST_TIKA=1` et `DISCOVERY_TEST_POSTGIS=1`. Une vérification d’expiration utilise l’horloge POSIX.
