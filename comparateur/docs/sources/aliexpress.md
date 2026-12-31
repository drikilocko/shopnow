# Source AliExpress

**Statut :** le parsing est testé hors ligne (`python -m unittest comparateur.tests.test_aliexpress -v`, 12 tests OK) et la signature est vérifiée contre des valeurs calculées avec `openssl`. **L'appel réel n'a pas été testé faute de clés.**

## Méthode d'accès

API officielle **AliExpress Open Platform**, programme d'affiliation (AliExpress Portals).

- Passerelle : `POST https://api-sg.aliexpress.com/sync` (formulaire urlencodé). L'ancienne passerelle Taobao `gw.api.taobao.com/router/rest` est abandonnée.
- Méthode : `aliexpress.affiliate.product.query` (recherche par mots-clés). `aliexpress.affiliate.hotproduct.query` renvoie la même structure (produits « hot », mieux commissionnés) et `convertir()` la gère aussi.
- Paramètres système : `app_key`, `method`, `timestamp` (millisecondes epoch), `sign_method` (`sha256`), `sign`, `format=json`, `v=2.0`.
- Paramètres métier : `keywords`, `page_no`, `page_size` (50 au maximum), `target_currency`, `target_language`, `ship_to_country`, `tracking_id`, et en option `sort` (`SALE_PRICE_ASC`, `SALE_PRICE_DESC`, `LAST_VOLUME_ASC`, `LAST_VOLUME_DESC`), `min_sale_price`, `max_sale_price`, `category_ids`.
- Signature : on trie tous les paramètres par nom (sauf `sign` et les valeurs vides), on concatène `nomvaleur` sans séparateur, puis on calcule **HMAC-SHA256 avec l'App Secret comme clé**, en hexadécimal majuscule. `method` fait partie des paramètres signés. L'ancien mode MD5 (`MD5(secret + chaîne + secret)`) est disponible via `ALIEXPRESS_SIGN_METHOD=md5`.

## Variables d'environnement

| Variable | Obligatoire | Rôle |
|---|---|---|
| `ALIEXPRESS_APP_KEY` | oui | App Key de l'application Open Platform |
| `ALIEXPRESS_APP_SECRET` | oui | App Secret (ne jamais la committer) |
| `ALIEXPRESS_TRACKING_ID` | oui | Tracking ID Portals : sans lui, pas de `promotion_link` et des résultats parfois vides sans message d'erreur |
| `ALIEXPRESS_PAYS` | non | `ship_to_country`, `CM` (Cameroun) par défaut |
| `ALIEXPRESS_DEVISE` | non | `target_currency`, `USD` par défaut. Le XAF n'est pas proposé par AliExpress : la conversion se fait dans `devises.py` |
| `ALIEXPRESS_LANGUE` | non | `target_language`, `FR` par défaut |
| `ALIEXPRESS_TRI` | non | valeur de `sort`, par exemple `LAST_VOLUME_DESC` |
| `ALIEXPRESS_SIGN_METHOD` | non | `sha256` (par défaut) ou `md5` |

## Obtenir les clés, étape par étape

1. Créer un compte affilié sur **https://portals.aliexpress.com** (compte AliExpress classique, puis « Join now »). Renseigner son site, sa page ou son application comme canal de promotion.
2. Dans Portals, menu *Account > Tracking ID*, créer un Tracking ID. C'est `ALIEXPRESS_TRACKING_ID`.
3. Aller sur **https://openservice.aliexpress.com**, se connecter avec le même compte et s'enregistrer comme développeur (*Affiliate / Portals developer*).
4. *App Management > Create App*, catégorie **Affiliates API**. Décrire l'usage (comparateur de prix renvoyant vers AliExpress). La validation prend en général de 1 à quelques jours ouvrés.
5. Une fois l'application validée, récupérer l'**App Key** et l'**App Secret** dans la console.
6. Les exporter (fichier `.env` non versionné ou variables système), puis relancer `python -m comparateur`.

## Coût et quotas

- **Gratuit.** L'affilié touche une commission (souvent de 3 à 10 %, champ `commission_rate`) sur les achats faits via `promotion_link`.
- Quota : limité par application. La valeur courante est d'environ 5 000 appels par jour, avec des limites par seconde. Elle n'est pas publiée de façon stable : il faut regarder la console (*App > API permission / Flow control*). En cas de dépassement, l'API renvoie une erreur de type `ApiCallLimit` : mettre les résultats en cache.

## Contraintes légales et conditions d'utilisation

- Il faut respecter le contrat AliExpress Portals : afficher les liens affiliés tels quels, ne pas se faire passer pour AliExpress, ne pas utiliser sa marque de façon trompeuse, signaler la nature affiliée des liens à l'utilisateur (transparence) et ne pas pratiquer le cookie stuffing.
- Les données (prix, images) servent à promouvoir les produits. Ne pas les revendre ni les stocker durablement comme base de données. Les prix changent souvent : les rafraîchir.
- Aucun scraping, aucun contournement de captcha, aucune connexion avec le compte d'un utilisateur : ce n'est ni nécessaire ni fait ici.

## Données disponibles et correspondance avec `Produit`

| API | Produit | Remarque |
|---|---|---|
| `product_id` | `id` | |
| `product_title` | `titre` | dans `target_language` |
| `target_sale_price` / `sale_price` / `app_sale_price` | `prix` | `target_*` en priorité (devise demandée) |
| `*_currency` | `devise` | |
| `target_original_price` / `original_price` | `prix_barre` | ignoré s'il n'est pas supérieur au prix |
| `promotion_link`, sinon `product_detail_url` | `url` | le lien affilié est prioritaire |
| `product_main_image_url` | `image` | |
| `evaluate_rate` (« 96.5% ») | `note` | taux d'avis positifs ramené sur 5 : 96,5 % → 4,83 |
| `lastest_volume` | `nb_ventes` | ventes récentes (environ 30 jours), orthographe d'origine |
| `shop_name`, sinon `shop_id` | `vendeur` | |
| `discount`, `commission_rate`, catégorie, `shop_url`, vidéo | `extra` | |
| absent | `frais_livraison` = None, `nb_avis` = None | |

## Pièges connus

- **Pas de nombre d'avis ni de frais de livraison** dans l'API d'affiliation. `score.py` ignore la note quand `nb_avis` est vide : la note AliExpress (taux positif) pèse donc peu et l'alerte « frais de livraison inconnus » s'affiche.
- `evaluate_rate` est un **taux d'avis positifs**, pas une moyenne d'étoiles : une conversion linéaire sur 5 le surestime un peu.
- `ship_to_country=CM` : certains produits ne livrent pas au Cameroun et sont filtrés. Si une recherche renvoie trop peu de résultats, tester `ALIEXPRESS_PAYS=FR` ou un autre pays pour comparer.
- `resp_code` 405 signifie « aucun résultat » et n'est pas une panne : la fonction renvoie une liste vide.
- Erreurs de signature (`IncompleteSignature`) : horloge du PC décalée, paramètre vide signé, ou mauvais `sign_method`. Les paramètres vides sont exclus avant de signer.
- Les champs varient selon la version de l'API (`shop_name`, `tax_rate`, `product_small_image_urls`…). La conversion tolère les champs absents et ignore un produit mal formé plutôt que de planter.
- Le timestamp est en millisecondes epoch (format IOP). L'ancien format `AAAA-MM-JJ HH:MM:SS` (heure de Pékin) correspond à la passerelle Taobao.
