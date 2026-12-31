# Source JD.com (京东)

**Statut :** le parsing est testé hors ligne (`python -m unittest comparateur.tests.test_jd -v`, 14 tests OK). La signature MD5 est vérifiée contre une valeur calculée avec `openssl md5`. **L'appel réel n'a pas été testé faute de clés.** La structure des champs vient des SDK publics (XiBao/jos, dtapps/go-library, union-jd-go) et de la doc JD Union. Elle n'a pas été comparée à une vraie réponse.

## Méthode d'accès

API officielle **JD Union (京东联盟) Open API**, c'est-à-dire le programme d'affiliation de JD.

- Passerelle : `POST https://api.jd.com/routerjson` (formulaire urlencodé ; GET accepté aussi).
- Méthode : `jd.union.open.goods.query` (« 关键词商品查询 », recherche par mot-clé). Le paramètre métier est un objet `goodsReqDTO`, sérialisé en JSON dans `360buy_param_json`.
- Paramètres système : `app_key`, `method`, `timestamp` au format `AAAA-MM-JJ HH:MM:SS` **à l'heure de Pékin (GMT+8)**, `format=json`, `v=1.0`, `sign_method=md5`, `sign`.
- Paramètres métier utilisés : `keyword`, `pageIndex`, `pageSize` (**30 au maximum**), et en option `sortName`/`sort` et `owner=g`. L'API en accepte d'autres : `pricefrom`, `priceto`, `isCoupon`, `cid1/2/3`, `shopLevelFrom`, etc.
- Signature : on trie les paramètres par nom (sans `sign` ni les valeurs vides), on les concatène en `nomvaleur`, puis on calcule `MD5(secret + chaîne + secret)` en hexadécimal majuscule. `360buy_param_json` est signé **exactement** sous la forme envoyée : le JSON est compact et reste en UTF-8.
- Réponse : `{"jd_union_open_goods_query_responce": {"code": "0", "queryResult": "<chaîne JSON>"}}`. L'orthographe « responce » est celle de JD. `queryResult` est **une chaîne qu'il faut décoder une seconde fois** : elle contient `code` (200 = OK), `message`, `totalCount` et `data` (la liste des produits).

## Variables d'environnement

| Variable | Obligatoire | Rôle |
|---|---|---|
| `JD_APP_KEY` | oui | App Key de l'application JD Union |
| `JD_APP_SECRET` | oui | App Secret (ne jamais la committer) |
| `JD_TRI` | non | `sortName` : `price`, `commissionShare`, `commission`, `inOrderCount30Days`, `comments`, `goodComments` |
| `JD_ORDRE` | non | `asc` ou `desc` (`desc` par défaut) |
| `JD_AUTOGERE_SEUL` | non | `1` = seulement les produits vendus par JD lui-même (自营, `owner=g`) |

## Inscription, étape par étape

1. Créer un compte JD (jd.com) puis s'inscrire comme affilié sur **https://union.jd.com**. Il faut un numéro de téléphone (+86 en pratique) et passer la **vérification d'identité (实名认证)**.
2. Dans *推广管理 > 网站管理* ou *APP管理*, déclarer un site ou une application. On obtient un `siteId`, qui sert à créer des liens affiliés.
3. Dans *我的工具 > 我的API* (https://union.jd.com/manager/webMng), demander une clé API. On obtient l'**App Key** et l'**App Secret**.
4. Demander l'autorisation de la méthode **`jd.union.open.goods.query`**. Les SDK la marquent « 【申请】 » (accès sur demande) : elle n'est pas ouverte par défaut, contrairement à `goods.jingfen.query` et `goods.material.query`, qui n'acceptent pas de mot-clé. JD l'accorde selon l'activité du compte (trafic, commandes) et motive peu ses refus.
5. Exporter les clés (fichier `.env` non versionné), puis lancer `python -m comparateur`.

### Exigences réelles — à lire avant de compter sur cette source

- **Identité chinoise de fait.** Le 实名认证 demande une carte d'identité de Chine continentale (身份证) ou une entreprise chinoise (营业执照), plus un compte bancaire ou Alipay/WeChat Pay chinois pour toucher les commissions. Les comptes étrangers, avec un passeport ou de Hong Kong et Macao, sont parfois acceptés au cas par cas, sans garantie.
- **Une société française seule ne peut pas, en pratique, s'inscrire.** Les solutions réalistes sont un associé ou un partenaire en Chine qui possède le compte, ou une entité chinoise (WFOE).
- L'interface et la documentation sont **en chinois uniquement**.

## Coût et quotas

- **Gratuit.** L'affilié touche une commission (`commissionInfo.commissionShare`, en %) sur les achats faits via un lien affilié.
- Quotas : limités par compte et par méthode, non publiés de façon stable. L'ordre de grandeur courant est de quelques dizaines de milliers d'appels par jour et de quelques appels par seconde. Il faut mettre les résultats en cache.
- Rapidité : l'appel unique dure en général moins d'une seconde depuis l'Europe (`delai = 8` s au maximum dans le comparateur).

## Conditions d'utilisation

- Respecter le contrat JD Union : ne pas se faire passer pour JD, signaler la nature affiliée des liens, ne pas faire de faux clics ni de cookie stuffing, ne pas revendre les données.
- Les prix changent souvent (秒杀, coupons) : afficher l'heure de la donnée ou la rafraîchir.
- Aucun scraping et aucune connexion avec le compte d'un utilisateur ne sont faits ici.

## Données et correspondance avec `Produit`

| API (`data[]`) | Produit | Remarque |
|---|---|---|
| `skuId` | `id` | |
| `skuName` | `titre` | en chinois |
| min(`priceInfo.lowestCouponPrice`, `lowestPrice`, `price`) | `prix` | en **CNY** ; c'est le meilleur prix payable, coupon ou promo compris |
| `priceInfo.price` | `prix_barre` | seulement s'il est supérieur au prix retenu |
| `materialUrl` (sans schéma, `https://` ajouté), sinon `item.jd.com/{skuId}.html` | `url` | lien **non affilié** (voir pièges) |
| `imageInfo.imageList[0].url`, sinon `whiteImage` | `image` | |
| `comments` (ou `commentCount`) | `nb_avis` | **vrai nombre d'avis** |
| `goodCommentsShare` | `note` | taux d'avis positifs en %, converti par `note = taux / 100 × 5` (98 % → 4,9). Une valeur ≤ 1 est lue comme une fraction |
| `inOrderCount30Days` | `nb_ventes` | commandes sur 30 jours |
| `shopInfo.shopName`, sinon `shopId` | `vendeur` | |
| `owner == "g"` → 0,95 ; sinon `shopInfo.shopLevel` / 5 (ou / 10) | `note_vendeur` | 自营 = vendu et expédié par JD, la fiabilité la plus haute |
| coupon `isBest`, commission, catégorie, marque, `lowestPriceType` | `extra` | `lowestPriceType` : 1 = prix normal, 2 = 拼购 (achat groupé), 3 = 秒杀 (vente flash) |
| absent | `frais_livraison`, `delai_livraison_jours` = None | |

## Pièges connus

- **Accès à `goods.query`** : sans l'autorisation, l'API renvoie une erreur de permission (`queryResult.code` différent de 200, par exemple 403). `convertir()` la remonte en `RuntimeError` : la recherche continue avec les autres sources.
- **Double décodage JSON** de `queryResult`. Les variantes avec un objet déjà décodé ou avec l'enveloppe « response » sont acceptées aussi.
- **Horodatage** : il doit être à l'heure de Pékin. Un décalage de plus de 10 minutes donne une erreur de signature ou de timestamp. L'horloge du PC doit être juste.
- **Prix « coupon »** : `lowestCouponPrice` suppose que l'acheteur récupère le coupon (lien dans `extra.coupon_lien`). Un prix de type 2 (拼购) suppose un achat groupé. Le prix sans coupon reste dans `extra.prix_jd`.
- **Liens affiliés** : `materialUrl` n'est pas un lien commissionné. Pour en obtenir un, il faut un second appel à `jd.union.open.promotion.common.get` (avec `siteId`), volontairement omis pour que la recherche reste rapide. Il peut se faire au clic.
- **France** : JD.com livre la Chine continentale. Pour la France, le prix sert de **référence du marché chinois** (sourcing, comparaison) et non d'offre livrable : pas de frais de port, pas de douane. JD déploie aussi en Europe la boutique **Joybuy**. Nous n'avons pas trouvé d'API affiliée publique équivalente pour elle (à vérifier).
- **Note** : un taux d'avis positifs converti linéairement surestime un peu une moyenne d'étoiles. En revanche `nb_avis` est réel, donc `score.py` peut pondérer la note correctement.
