# Source Taobao / Tmall (Taobao Union / 淘宝联盟)

**Statut :** le parsing, la signature et la construction de la requête sont testés hors ligne (`python -m unittest comparateur.tests.test_taobao -v`, 17 tests OK). Les signatures sont comparées à des valeurs calculées avec `openssl`. **L'appel réel n'a pas été testé faute de clés.** La structure de la réponse vient des SDK communautaires (Go `alexQi/tksdk` pour la version « upgrade », `bububa/opentaobao` pour l'ancienne), parce que open.taobao.com bloque les lecteurs automatiques. Il faudra confirmer les champs au premier appel réel.

## Méthode d'accès

API officielle **Taobao Open Platform (TOP)** avec les droits « 淘宝客 » (Taobao Union / Alimama). C'est l'API d'affiliation, et elle est gratuite.

- Passerelle : `POST https://eco.taobao.com/router/rest` (formulaire urlencodé UTF-8). `https://gw.api.taobao.com/router/rest` est équivalente.
- Méthode : `taobao.tbk.dg.material.optional.upgrade` (« 物料搜索升级版 », recherche par mots-clés). L'ancienne `taobao.tbk.dg.material.optional` est dépréciée par Alimama. `convertir()` comprend les deux formats, et on choisit la méthode avec `TAOBAO_METHODE`.
- Paramètres système : `method`, `app_key`, `timestamp` (`AAAA-MM-JJ HH:MM:SS`, **heure de Pékin**), `format=json`, `v=2.0`, `sign_method`, `sign`.
- Paramètres métier : `adzone_id` (obligatoire), `q`, `page_no`, `page_size` (100 au maximum), et en option `sort` (`total_sales_des`, `price_asc`, `price_des`, `tk_rate_des`...), `material_id`, `is_tmall`, `has_coupon`.
- Signature :
  - `md5` (par défaut) : on trie les paramètres par nom (sauf `sign` et les valeurs vides), on concatène `nomvaleur`, puis on calcule `MD5(secret + chaîne + secret)` en hexadécimal majuscule.
  - `hmac` : HMAC-MD5 de la chaîne, avec le secret comme clé.
  - `hmac-sha256` : HMAC-SHA256 de la chaîne, avec le secret comme clé.

## Variables d'environnement

| Variable | Obligatoire | Rôle |
|---|---|---|
| `TAOBAO_APP_KEY` | oui | App Key de l'application Open Platform |
| `TAOBAO_APP_SECRET` | oui | App Secret (ne jamais la committer) |
| `TAOBAO_ADZONE_ID` | oui | Le 3e nombre du PID `mm_xxx_yyy_zzz` (emplacement publicitaire) |
| `TAOBAO_METHODE` | non | Par défaut `taobao.tbk.dg.material.optional.upgrade` |
| `TAOBAO_SIGN_METHOD` | non | `md5` (par défaut), `hmac` ou `hmac-sha256` |
| `TAOBAO_TRI` | non | Valeur de `sort`, par exemple `total_sales_des` |
| `TAOBAO_MATERIAL_ID` | non | Identifiant du « matériel » (pool de produits). Vide = la valeur par défaut de l'API |
| `TAOBAO_TMALL_SEUL` | non | `1` = seulement les boutiques Tmall |
| `TAOBAO_AVEC_COUPON` | non | `1` = seulement les produits avec coupon |

## Obtenir les clés, étape par étape

1. **Compte Taobao** (taobao.com), vérifié par téléphone.
2. **Vérification d'identité (实名认证) par Alipay**, liée à ce compte. C'est le point bloquant : Alimama exige un compte Alipay vérifié pour encaisser les commissions. Un compte Alipay « international » vérifié avec un passeport peut suffire pour s'inscrire, mais les retours varient et les retraits de commissions demandent en pratique une carte bancaire chinoise.
3. **S'inscrire sur Taobao Union** : https://pub.alimama.com (« 淘宝联盟 »), en tant que particulier ou entreprise. Une entreprise doit fournir une licence commerciale chinoise (营业执照) : une société française seule ne peut pas s'inscrire comme entreprise.
4. **Créer un média et un emplacement** : 推广管理 → 媒体管理 → ajouter un site ou une app, puis 推广位管理 → créer un emplacement. On obtient un PID `mm_<membre>_<site>_<adzone>`. Le dernier nombre est `TAOBAO_ADZONE_ID`.
5. **Créer l'application** : 我的工具 / 联盟开放平台, ou https://open.taobao.com → 控制台 → 创建应用 (type 淘宝客 / 联盟应用). L'App Key et l'App Secret apparaissent dans « 应用管理 ». L'application doit être **validée** : quelques jours, avec parfois un site ou une app en ligne exigé.
6. Vérifier que le paquet de droits « 淘宝客-推广者-物料搜索 » contient bien `taobao.tbk.dg.material.optional.upgrade`. Sinon, en demander l'ajout dans la console.

**Réalisme pour un porteur de projet en France :** c'est faisable avec un compte personnel chinois ou un partenaire en Chine. Seul, sans identité chinoise ni Alipay vérifié, c'est **incertain** : plusieurs développeurs étrangers signalent des refus. En cas d'échec, les autres sources chinoises du projet (AliExpress Portals, JD Union, Pinduoduo) suivent la même logique.

## Coût, quotas, délais

- **Gratuit** : aucun frais d'API. Alimama gagne de l'argent sur les commissions.
- Quotas : ils dépendent de l'application et de son ancienneté. Une application débutante a souvent quelques milliers d'appels par jour pour les API 淘宝客. Le dépassement renvoie le code 7 (`accesscontrol.limited-by-app-access-count`). Pas de facturation au-delà du quota : les appels sont simplement refusés.
- Rapidité : une seule requête par recherche, `delai = 8 s`. La réponse prend en général moins d'une seconde.

## Données obtenues → `Produit`

| Champ Produit | Origine (format upgrade) | Remarque |
|---|---|---|
| `prix` (CNY) | `final_promotion_price` (prix final après coupons et remises), sinon `zk_final_price − coupons`, sinon `zk_final_price`, sinon `reserve_price` | Le prix réellement payé en Chine |
| `prix_barre` | Le plus grand de `reserve_price` et `zk_final_price`, s'il dépasse `prix` | |
| `extra.prix_avant_coupon` / `coupon` / `prix_apres_coupon` | `zk_final_price`, somme des étapes « 券 » de `final_promotion_path_list` | Ancien format : `coupon_amount`, appliqué seulement si `coupon_start_fee` (seuil « 满X减Y ») est atteint |
| `extra.tmall` / `type_boutique` | `user_type` (1 = Tmall, 0 = Taobao C2C) | Tmall = boutique d'entreprise vérifiée, plus fiable |
| `nb_ventes` | `volume` (ventes sur 30 jours) | Formats « 1.2万 » gérés |
| `vendeur`, `extra.ville` | `shop_title`, `provcity` | |
| `note_vendeur` | `shop_dsr` (ancien format seulement ; 48756 → 4,88/5 → 0,975) | Absent du format upgrade |
| `url` | `coupon_share_url` > `click_url` (lien affilié `s.click.taobao.com`) | Sinon page produit |
| `image` | `pict_url` (préfixe `https:` ajouté) | |
| `frais_livraison` | `real_post_fee` (ancien format), port **en Chine** | Souvent absent |
| `note`, `nb_avis` | — | Non fournis par l'API d'affiliation |

## Limites et pièges

- **Langue** : Taobao indexe en chinois. Une requête en français (« écouteurs bluetooth ») donne peu de résultats ou des résultats faux. Il faut traduire la requête en chinois (蓝牙耳机) avant l'appel. Ce n'est pas fait dans cette source, c'est à prévoir au niveau de la recherche.
- **Livraison vers la France** : Taobao livre en Chine continentale. Pour la France, il faut passer par un transitaire (集运) ou par « Taobao 全球 / 官方集运 ». Le prix ne comprend ni le fret international ni les droits et la TVA. Le champ `extra.livraison` le rappelle.
- **Identifiants chiffrés** : depuis 2023, `item_id` est souvent chiffré (`xxxx-123456789`). Sans lien affilié, on se replie sur `uland.taobao.com/item/edetail?id=...`.
- **Aucun résultat** : l'API renvoie parfois une `error_response` (`sub_msg` « 无结果 ») au lieu d'une liste vide. Elle est traitée comme 0 résultat, pas comme une panne.
- **Timestamp** : il doit être à l'heure de Pékin, à 10 minutes près. Sinon on obtient l'erreur 31 / « Invalid timestamp ».
- **Notes** : pas de note produit, et pas de DSR dans la version upgrade. La qualité repose sur les ventes et le statut Tmall (`extra.tmall`).

## Conditions d'utilisation

- Il faut afficher les liens affiliés fournis, ne pas les masquer et ne pas les réécrire. Ne pas stocker les données produit durablement : les prix et coupons changent plusieurs fois par jour.
- Interdits : le trafic artificiel, le spam et l'incitation à commander via des sites non déclarés. Le média (site ou app) doit être déclaré dans Taobao Union.
- Pas de scraping : seule l'API officielle est utilisée.
