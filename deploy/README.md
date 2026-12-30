# Discovery

La [revue privée](https://discovery.vanspotfinder.com/vsf/revue) présente les décisions du moteur et les dates des sources. Le navigateur doit disposer du certificat client propriétaire de Tools. Après un changement dans VSF, actualiser la page après la prochaine lecture, toutes les 15 minutes. Les preuves Web, OSM et DATAtourisme proviennent des dernières collectes importées.

Le projet Compose réunit FastAPI, PostgreSQL 17 avec PostGIS 3.5 et le frontal HTTPS. La base Discovery reste sur un réseau interne, sans port publié. Seul le compte applicatif dédié est monté dans le moteur. Les données VSF et les archives historiques sont montées en lecture seule.

## Bascule de l’infrastructure privée

La commande SSH `publish` livre les modules applicatifs et l’interface. Elle laisse les conteneurs en place. Sans `DISCOVERY_PG_HOST`, Découvertes lit le cache existant. L’installation complète nécessite le déploiement du paquet et de sa configuration Compose par l’administrateur du projet Discovery.

Sauvegarder la configuration en service, les volumes, l’image applicative précédente et le cache. Conserver le même projet Compose, le frontal protégé et les montages privés. Vérifier la place disponible pour faire coexister les deux installations. Depuis la racine du paquet décompressé, avec les fichiers privés habituels déjà installés, exécuter les commandes suivantes.

```sh
python3 deploy/prepare_db.py ../pg-secrets
docker compose config --quiet
docker compose up -d --wait postgres
docker compose build engine
docker compose run --rm --no-deps engine python -m deploy.index
docker compose up -d --wait engine
docker compose exec -T engine python -m deploy.check_postgis
```

Le répertoire privé des secrets doit rester en mode 0700. Sauvegarder ses deux fichiers séparément sans les afficher. Le script d’initialisation SQL s’applique uniquement à un volume neuf. L’import facultatif `deploy.index` demande la base documentaire historique sous `../inputs/database/documents.db` et copie uniquement ses métadonnées. Les dossiers sont calculés indépendamment à partir du cache. Le contrôle vérifie le moteur actif, les identifiants uniques, le nombre de fiches et une recherche géographique. Il affiche des agrégats par commune.

Vérifier l’accès avec le certificat propriétaire, le refus sans certificat et la date après le prochain cycle de lecture. Adapter les contrôles privés de publication et de statut qui interrogent l’ancien index. Une fois ces vérifications réussies, arrêter uniquement l’ancien service d’indexation avec sa configuration précédente. Conserver son volume pendant la période de retour arrière. En cas d’échec, restaurer la configuration et l’image précédentes puis redémarrer les anciens services. Ne supprimer aucun volume et ne modifier aucune table VSF.

## Préparation des paquets

Pour préparer les éléments hors Git sur le poste documentaire, exécuter depuis la racine du moteur les commandes suivantes.

```powershell
python -m deploy.bundle
python -m deploy.package
python -m deploy.history
```

- `bundle` rassemble le code applicatif, avec une configuration propre à Discovery.
- `package` prépare les textes indexables, les archives des documents liés aux dossiers, la zone OSM, les preuves et les deux requêtes de lecture. Les points Docker locaux et la base VSF ne sont pas inclus.
- `history` prépare les aperçus IA historiques consultables dans la revue.

Les fichiers produits restent dans `data/deployment`. L’installation et les accès sont gérés séparément dans le dépôt privé d’infrastructure. Pour une livraison applicative seule, régénérer uniquement le paquet de code. Le calcul ponctuel lit une transaction de production sur son entrée standard, vérifie la source et le mode de lecture, puis remplace la revue après un calcul réussi. L’index documentaire et le recalcul des décisions sont indépendants.

## Statistiques communales de Discovery

Dans le conteneur applicatif Discovery déjà en service, la commande fixe `python -m matching.communal_status` lit `/cache/review.json` et les sources locales en lecture seule. Elle vérifie la provenance et le mode de lecture, puis affiche la date et les totaux de spots et services par commune. Elle ne reçoit aucun argument ni commande du client. Si le corpus est disponible, la commande ajoute les totaux d’Exploration sans identifiants. L’API privée sert les mêmes agrégats de Couverture et d’Exploration sur `/api/vsf/revue?section=status`.

Le gestionnaire SSH restreint, installé séparément dans l’infrastructure privée, doit appeler ce module **dans le conteneur engine**, après ses contrôles habituels de l’opération `status`, pour inclure ces lignes dans sa sortie. Conserver l’identité non privilégiée du conteneur et les montages en lecture seule. La livraison applicative ne change pas la commande SSH forcée. Vérifier la sortie par une demande `status` après installation du raccordement.

La branche SSH `status` doit conserver la révision et le contrôle de lecture seule. Ajouter au moyen du lanceur Compose du projet, sous le compte Discovery, l'appel fixe suivant à cette seule branche.

```sh
docker compose exec -T engine python -m matching.communal_status
```

Aucun paramètre utilisateur ne complète cette commande. Contrôler que la sortie comporte six lignes « Exploration » et six lignes « Champs » sur un relevé complet. Si une source est indisponible, signaler le bilan incomplet. Vérifier la concordance avec `/vsf/revue?section=exploration#dossiers` à date de lecture égale.

Chaque dossier est identifié par sa nature et son identifiant. Le compteur « enrichis » exige une proposition d’ajout absente du calcul de référence sur la même lecture sans les pages du pilote. Un ajout déjà proposé, une confirmation ou un champ à arbitrer ne suffit pas. Les dossiers avec confirmation ou contradiction se comptent séparément et peuvent se recouper. Les lignes « Champs » dédupliquent les URL portant la même information. Aucun identifiant n’est transmis au journal.

Le lien « Télécharger le bilan complet » dans Exploration utilise [le texte privé](https://discovery.vanspotfinder.com/api/vsf/revue?section=status.txt) calculé sur la même lecture que les tableaux. Le téléchargement requiert le certificat propriétaire. Le script de rafraîchissement du paquet complet écrit également le texte par remplacement atomique dans `/cache/status.txt`. Il indique une indisponibilité en cas d’échec de calcul. Vérifier la date avant utilisation. Le conteneur HTTP conserve son montage en lecture seule. La publication des seuls modules applicatifs ne garantit pas la mise à jour du script de rafraîchissement. Le fichier ne crée aucune nouvelle permission SSH.
