# Instantanés VSF et comparaison documentaire

Les fichiers de données et de revue restent privés. Le lecteur local utilise `data/database/vsf_active.txt` au lancement. Pour reproduire la lecture du 19 décembre sans changer ce fichier, définir `$env:VSF_SNAPSHOT = 'vsf_spots.db'` dans une session PowerShell dédiée. En l’absence de sélection, le lecteur reprend cet ancien export. Le moteur ouvre les deux formats en lecture seule et refuse les journaux SQLite non vides.

## Contrôles locaux

Depuis la racine du moteur, exécuter uniquement les commandes souhaitées.

```powershell
.\.venv\Scripts\python.exe -B -m unittest -v tests.test_vsf_snapshot
.\.venv\Scripts\python.exe -B -m benchmarks.review_snapshot
```

La deuxième commande exige le format 086. Elle produit un nouveau `review.json` sous `benchmarks/runs/<instantané>/review_205/<horodatage>/`. Elle relit les groupes et les anciens identifiants dans les dossiers du benchmark métier. Elle ne modifie aucun résultat historique. Elle ne valide ni les identités ni les 1 319 observations. Les rapprochements forts historiques servent d’hypothèses pour examiner les rattachements. Les identités incertaines restent séparées.

- `owned` contient les services du spot par `owner_spot_id`, même hors rayon, publics ou réservés.
- `nearby_public` contient les services publics voisins. La distance minimale entre variantes ne prouve aucune appartenance.
- `other_or_unassigned` isole les services réservés dont le rattachement au spot examiné est absent ou différent.
- `previous_decisions` recense les identifiants historiques fusionnés ou retirés. Vérifier la cible et la justification avant toute création. L’absence de décision ne valide aucune création.

L’interface locale `/vsf` indique la date de l’export. Les correspondances de `matching.db` restent historiques et sont jointes uniquement sur les identifiants encore présents. La recherche par catégorie accepte « Accueil privé » et « Hosted Stopover ». Les nouvelles exécutions des benchmarks de rapprochement et de `benchmark_qwen` disposent de dossiers datés distincts. Les scripts figés dans `benchmarks/results` restent inchangés et ne doivent pas être relancés en place.

## Données

Le schéma de référence est défini dans `scripts/export_vsf.py`. Le modèle 086 ajoute `pricing_type` sur les spots et services, `owner_spot_id` et `access_type` sur les services, et `retired_points(kind,id,keeper)`. Un `keeper` nul désigne un retrait sans cible. L’API signale un identifiant retiré ou fusionné par HTTP 410. Les anciens booléens ne constituent pas une preuve de gratuité ou d’accès public. Le lecteur donne priorité aux conditions explicites et renvoie un prix inconnu si nécessaire. Pour l’ancien export, les associations historiques sont marquées comme des indications de proximité.

## Export de production

La liste des arguments SSH de ce poste se trouve dans `config/export_vsf.local.json`, hors Git. Elle est lue uniquement lors de l’exécution manuelle de l’export.

La commande `.\.venv\Scripts\python.exe -B -u scripts/export_vsf.py` accède à la production. Elle est réservée à une demande explicite d’export. Elle ne s’exécute pas au démarrage ni pendant les tests. Les accès SSH et PostgreSQL utilisent la configuration locale autorisée. Une transaction unique `REPEATABLE READ READ ONLY` exporte le flux par la sortie standard et se termine par `ROLLBACK`. Les données sont filtrées avant leur insertion sur disque. Un échec laisse au plus un fichier de travail local non sélectionné. Ne jamais activer un fichier partiel.

Le fichier SQLite est daté en UTC. Le reçu JSON contient les comptages, les masquages et le SHA-256. Vérifier ce reçu, le résultat de la revue et les tests avant de désigner le nom du nouveau fichier dans `vsf_active.txt` puis de relancer le lecteur. Aucun fichier historique n’est remplacé.

Les comptes, les auteurs, les contacts structurés, les avis individuels, les chemins photo et les données de provenance privées sont exclus. Les avis sont agrégés par cible existante. Les fiches de source utilisateur ont un nom et un identifiant source génériques et leur description et site sont omis. Les autres sites sont réduits au domaine. Les données brutes sont limitées à une liste de clés. Les textes font l’objet d’un masquage automatique. Les coordonnées précises, les identifiants des points et les noms publics restent nécessaires au rapprochement. Cette copie de travail n’offre pas de garantie d’anonymat absolu, notamment dans les textes libres et pour les accueils privés.

