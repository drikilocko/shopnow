# Source « Boutiques françaises (flux) »

**Statut : fonctionnelle. Il faut d'abord importer au moins un flux.** Code : `comparateur/flux.py` (import et index) et
`comparateur/sources/flux_affiliation.py` (source). Tests : `comparateur/tests/test_flux.py`.
Échantillons : `tests/echantillons/flux_awin.csv` et `flux_effiliation.xml`.

## Principe

Les grands marchands français confient leur catalogue complet (titre, prix, frais de port, image, stock, EAN,
parfois note et nombre d'avis) aux **réseaux d'affiliation**. Ces réseaux le mettent **gratuitement** à disposition
des éditeurs (les sites partenaires) sous forme de fichiers CSV ou XML, souvent compressés en gzip ou zip, mis à jour
chaque jour. On télécharge ces fichiers et on les range dans une base SQLite locale avec un index plein texte FTS5.

Au moment de la recherche, il n'y a **aucun appel réseau** et **aucun quota**, et la réponse prend quelques millisecondes.
Les liens enregistrés sont des liens affiliés : un achat fait depuis l'app rapporte une commission. C'est le modèle
économique gratuit de tous les comparateurs de prix (Idealo, LeDénicheur, iGraal…).

| | |
|---|---|
| Coût | gratuit, sans limite de requêtes |
| Marché | France (`fr`), prix en EUR |
| Fraîcheur | celle du dernier import (en pratique 24 h) |
| Délai de recherche | < 50 ms sur 1 M de produits (mesures plus bas) |
| Données | prix, prix barré, frais de port, stock, marque, EAN, catégorie ; note et avis seulement si le marchand les fournit |

## Réseaux et marchands

Les programmes changent souvent. **Vérifiez dans l'annuaire du réseau** (rubrique « Annonceurs » ou « Programmes »)
quel marchand y est présent et s'il fournit un flux produits. Indications au moment de l'écriture :

| Réseau | Inscription éditeur | Flux | Marchands FR souvent présents |
|---|---|---|---|
| **Awin** (le plus grand en France) | https://www.awin.com/fr/editeurs | Create-a-Feed : CSV/XML, gzip, URL de téléchargement avec clé API | Fnac, Darty, Rakuten France, ManoMano, Decathlon, La Redoute, Cdiscount, Boulanger, Leroy Merlin, Sephora, Nike… |
| **Effiliation** | https://www.effiliation.com (espace « Éditeurs ») | « Flux produits » CSV/XML par programme | Electro Dépôt, enseignes mode et maison, e-commerçants moyens |
| **Kwanko** | https://www.kwanko.com/fr/editeurs | flux produits (souvent au format Google Merchant) | e-commerce FR, voyage |
| **Tradedoubler** | https://www.tradedoubler.com/fr/ (« Publishers ») | Products Feed : CSV/XML/JSON, jeton | quelques grandes enseignes européennes |
| **CJ (Commission Junction)** | https://www.cj.com (« Publishers ») | Product Feed, souvent au format Google | marques internationales vendant en France |
| **Rakuten Advertising** | https://rakutenadvertising.com/fr/ | flux FTP / Google | marques mode et beauté |
| **Amazon Partenaires** | voir `docs/sources/amazon.md` | pas de flux fichier (API) | — |

## S'inscrire comme éditeur (gratuit)

1. Créer un compte éditeur sur le réseau. Il faut déclarer un **site ou une app** (une page de présentation de
   l'app suffit souvent), le pays (France) et le type de promotion (« comparateur de prix / price comparison »).
   Certains réseaux (Awin par exemple) demandent un petit dépôt de vérification, remboursé ensuite, selon le
   pays. Vérifiez au moment de l'inscription.
2. Attendre la validation du compte (de quelques heures à quelques jours).
3. **Postuler aux programmes** des marchands visés (bouton « Rejoindre » ou « Postuler »). Chaque marchand accepte
   ou refuse, en général en 1 à 7 jours. Une présentation claire de l'app (comparateur, liens directs vers la fiche
   produit) augmente nettement le taux d'acceptation.
4. Une fois accepté, récupérer l'URL du flux du marchand (voir plus bas).

Aucune carte bancaire n'est demandée, et l'éditeur ne paie rien. C'est le marchand qui paie le réseau.

## Obtenir les URL de flux

### Awin

- Menu **Outils > Create-a-Feed** (ou « Product Feeds »). Choisir les annonceurs acceptés, les colonnes, le format
  **CSV**, la compression **gzip**, puis copier l'URL. Elle a la forme
  `https://productdata.awin.com/datafeed/download/apikey/<CLÉ>/language/fr/fid/<IDS>/columns/<colonnes>/format/csv/delimiter/%2C/compression/gzip/`.
- Colonnes conseillées : `aw_deep_link, product_name, aw_product_id, merchant_product_id, merchant_image_url,
  merchant_category, search_price, merchant_name, currency, delivery_cost, brand_name, rrp_price,
  product_price_old, ean, in_stock, stock_status, average_rating, reviews, delivery_time`.
- La liste de tous vos flux et de leur date de mise à jour est disponible en CSV sur
  `https://productdata.awin.com/datafeed/list/apikey/<CLÉ>`.

### Effiliation, Kwanko, Tradedoubler, CJ, Rakuten

Dans l'espace éditeur, rubrique **Flux produits / Product feeds**, sur la fiche du programme : copier l'URL du
fichier (CSV, XML ou gzip). Les noms de colonnes varient selon le marchand. L'import les reconnaît automatiquement
(noms français `nom_produit`, `prix`, `prix_barre`, `frais_de_port`, `url_produit`, `url_image`, `disponibilite`…,
format Google `g:id`, `title`, `link`, `g:price`, `g:sale_price`…, format Tradedoubler `name`, `productUrl`,
`programName`…). En cas d'échec, le message d'erreur liste les colonnes trouvées. On peut alors forcer le réseau
avec `--reseau`.

## Utilisation

```
# importer un flux (URL ou fichier local ; .csv, .csv.gz, .zip, .xml)
python -m comparateur.flux importer "https://productdata.awin.com/datafeed/download/apikey/.../" --reseau awin
python -m comparateur.flux importer catalogue.csv --reseau csv --boutique "Ma Boutique"

# lister les flux à rafraîchir : variable FLUX_URLS (séparées par des virgules)
# ou fichier comparateur/flux_urls.txt (une URL par ligne, réseau facultatif après un espace, # = commentaire)
python -m comparateur.flux mettre_a_jour

python -m comparateur.flux chercher "aspirateur sans fil"   # test, avec le temps de réponse
python -m comparateur.flux stats                            # produits, boutiques, flux importés
```

| Variable | Rôle |
|---|---|
| `FLUX_DB` | chemin de la base (par défaut `comparateur/donnees/flux.db`, ignorée par git avec `*.db`) |
| `FLUX_URLS` | URL des flux, séparées par des virgules. Chaque URL peut être suivie d'un espace et du réseau |

Les URL de flux contiennent une **clé personnelle**. Elles ne doivent jamais aller dans git. Mettez-les dans
`.env` (`FLUX_URLS=...`) ou dans `flux_urls.txt` (à ajouter au `.gitignore`). La base n'enregistre que des URL masquées
(`/apikey/***/`, `token=***`).

**Fréquence de mise à jour** : une fois par jour suffit, car les marchands régénèrent leurs flux toutes les 24 h
(certains toutes les 4 à 6 h). Planifiez la tâche la nuit, avec le Planificateur de tâches Windows ou cron :
`python -m comparateur.flux mettre_a_jour`. Awin recommande de ne pas lancer la tâche pile à l'heure, et
d'attendre 5 minutes avant de réessayer après une erreur.

## Fonctionnement

- **Lecture en flux** : le fichier est téléchargé sur disque (jamais en mémoire), puis décompressé à la volée
  (gzip, ou le plus gros CSV/XML d'un zip). Le CSV est lu par `csv.DictReader`. Le séparateur (`, ; | tab`) et
  l'encodage (UTF-8, ou Windows-1252 à défaut) sont détectés automatiquement. Le XML est lu par `iterparse`,
  élément par élément, et chaque `<product>`, `<item>`, `<produit>` ou `<entry>` est libéré après traitement.
  Le pic de mémoire Python reste de quelques Mo, quelle que soit la taille du flux.
- **Correspondance des colonnes** : une table par réseau (Awin, Tradedoubler, Effiliation, Google Merchant), puis
  une table générique qui les réunit, complétée de synonymes français, pour remplir ce qui manque.
  Le réseau est détecté à partir des en-têtes. Quand un prix promo est présent, il devient le prix, et le prix
  normal devient le prix barré. Une note sur 10 ou sur 100 est ramenée sur 5. Un délai écrit en texte
  (« 3 à 5 jours », « 24h ») est converti en jours.
- **Upsert** : la clé est `boutique:id_produit`. L'import se fait par lots de 5 000 lignes dans **une seule
  transaction** (WAL). Les recherches en cours voient l'ancien catalogue jusqu'à la fin de l'import. Les produits
  absents du nouveau fichier d'un même flux sont supprimés. Les lignes sans titre, sans prix ou sans URL sont ignorées
  et comptées.
- **Index** : table FTS5 à contenu externe (`titre, marque, boutique, catégorie`), tokenizer
  `unicode61 remove_diacritics 2` (« écouteurs » = « ecouteurs »), index de préfixes de 2 et 3 caractères.
  L'index est reconstruit en fin d'import.
- **Recherche** : chaque mot est cherché comme préfixe (« perc bosch » trouve « Perceuse … Bosch ») et tous les mots
  doivent être présents. Les mots vides (« de », « pour », « avec »…) sont ignorés. Le tri passe par un score de
  pertinence simple : mot en tête du titre, puis dans le titre, puis dans la marque, puis dans la catégorie ; à
  égalité, le titre le plus court passe devant. bm25 n'est pas utilisé ici, car il coûte trop cher sur les mots
  fréquents. Si une requête correspond à plus de 1 500 produits, on en prend 1 500 à intervalles réguliers parmi les
  30 000 premiers, de façon à représenter toutes les boutiques. Le score prix/qualité final est calculé ensuite par
  `score.py`. **Si rien ne correspond**, on retire les derniers mots un à un,
  puis on essaie chaque mot seul : une requête trop précise donne quand même des résultats. Les produits en rupture
  sont exclus. Si SQLite a été compilé sans FTS5, la recherche passe par `LIKE` sans accents, plus lente mais correcte.

## Mesures (portable de test chargé à ~50 % par d'autres tâches, Python 3.13, SQLite 3.50.4)

Flux Awin synthétique gzip à 15 colonnes, 8 boutiques. Les titres sont volontairement très répétitifs : 15 noms,
13 marques, et le mot « modèle » dans tous les titres. C'est le pire cas pour la recherche.

| Taille | Import (gz -> SQLite + FTS, sans téléchargement) | Base | Recherche, 20 résultats (médiane) |
|---|---|---|---|
| 200 000 lignes (5,8 Mo gz) | 18 s (~11 000 lignes/s) | 80 Mo | 7 à 37 ms |
| 1 000 000 lignes (29 Mo gz) | ~90 à 150 s | 406 Mo | 35 à 115 ms (requête de 5 mots courants : ~115 ms) |

Le pic de mémoire Python pendant l'import est de 4 Mo (tracemalloc), quelle que soit la taille du flux.
Une requête sans aucun résultat répond en moins de 1 ms. La recherche lit au plus 30 000 identifiants et note au
plus 1 500 lignes, donc son coût est borné. La connexion de lecture est gardée par thread, ce qui garde le cache chaud.

## Conditions d'utilisation (à respecter)

- **Liens** : il faut toujours utiliser le lien affilié fourni (`aw_deep_link`, `url_produit`…), sans le modifier,
  sans le raccourcir avec un service qui masque la destination, et sans ajouter de cookies forcés (*cookie stuffing*).
  Sinon la commission est perdue et le compte peut être fermé.
- **Prix et disponibilité** : il faut afficher la date de mise à jour ou un avertissement du type « prix indicatif,
  vérifié le … ». Il ne faut pas afficher un prix plus vieux que ce qu'autorise le marchand (souvent 24 à 48 h),
  d'où l'import quotidien.
- **Marques et images** : les images et logos sont fournis pour présenter le produit du marchand. Ils ne doivent
  pas servir à autre chose, ni être modifiés de façon trompeuse.
- **Restrictions par programme** : certains marchands interdisent l'enchère sur leur marque (SEA), les applications
  de cashback, ou certains pays. Lisez les conditions de chaque programme avant de le rejoindre.
- **Transparence** : il faut indiquer dans l'app que les liens sont affiliés (obligation légale en France, loi
  n° 2023-451 sur l'influence commerciale, et exigence des réseaux). Les comparateurs doivent aussi indiquer leurs
  critères de classement (article L111-7 du Code de la consommation) : afficher le principe du score
  (`docs/score.md`).
- **Données** : les flux sont réservés à la promotion des produits du marchand. Il est interdit de les revendre ou
  de les republier en masse.

## Limites

- Il faut être **accepté** par chaque marchand : le catalogue disponible dépend des programmes acceptés.
- Les **notes et avis** manquent souvent dans les flux (Awin les prévoit, mais beaucoup de marchands ne les
  remplissent pas). Le score de qualité s'appuie alors davantage sur la marque, le prix barré et la boutique.
- Prix au mieux du jour, pas en temps réel. Les ventes flash et les stocks peuvent changer dans la journée.
- France uniquement. La Chine (Taobao, JD, Pinduoduo) passe par d'autres sources.
