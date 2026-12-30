# Discovery

La [revue privée](https://discovery.vanspotfinder.com/vsf/revue) présente les décisions du moteur et les dates des sources. Le navigateur doit disposer du certificat client propriétaire de Tools. Après un changement dans VSF, actualiser la page après la prochaine lecture, toutes les 15 minutes. Les preuves Web, OSM et DATAtourisme proviennent des dernières collectes importées.

Le projet Compose est indépendant du poste de développement. Il regroupe une API FastAPI, un index Meilisearch sans port publié et un frontal HTTPS. Le navigateur n’accède jamais à la base de production. L’API monte les sources et les résultats en lecture seule.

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

Dans le conteneur applicatif Discovery déjà en service, la commande fixe `python -m matching.communal_status` lit `/cache/review.json` et les sources locales en lecture seule. Elle vérifie la provenance et le mode de lecture, puis affiche la date et les totaux de spots et services par commune. Elle ne reçoit aucun argument ni commande du client. Si le corpus est disponible, la commande ajoute les totaux d’Exploration sans identifiants. L’API privée sert les agrégats de Couverture sur `/api/vsf/revue?section=status`.

Le gestionnaire SSH restreint, installé séparément dans l’infrastructure privée, doit appeler ce module **dans le conteneur engine**, après ses contrôles habituels de l’opération `status`, pour inclure ces lignes dans sa sortie. Conserver l’identité non privilégiée du conteneur et les montages en lecture seule. La livraison applicative ne change pas la commande SSH forcée. Vérifier la sortie par une demande `status` après installation du raccordement.
