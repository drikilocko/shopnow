# Pinduoduo (拼多多) — API 多多进宝 (Duoduo Jinbao)

**Statut : adaptateur écrit et testé hors ligne (13 tests). Jamais testé contre l'API réelle (pas de clés).**
Fichier : `comparateur/sources/pinduoduo.py`.

## Accès

API officielle d'affiliation de Pinduoduo (多多进宝 = programme « CPS » : l'affilié touche une
commission sur les ventes). Aucun scraping.

- Passerelle : `https://gw-api.pinduoduo.com/api/router` (POST formulaire).
- Recherche : `pdd.ddk.goods.search` (mot-clé, `page_size` 10 à 100, `sort_type` : 0 pertinence,
  6 ventes décroissantes, 3/4 prix…, réglable par `PINDUODUO_TRI`).
- Lien affilié : `pdd.ddk.goods.promotion.url.generate` (second appel, voir « Pièges »).
- Signature : `MD5(client_secret + clé1valeur1 + clé2valeur2… (clés triées) + client_secret)`, en
  hexadécimal majuscule. `timestamp` en **secondes**.

## Inscription (gratuite, mais réservée de fait à la Chine)

1. Créer un compte sur https://jinbao.pinduoduo.com/ (connexion par numéro de mobile chinois +86,
   généralement avec vérification d'identité chinoise — un résident hors Chine aura besoin d'un
   partenaire en Chine).
2. Créer un **pid** (推广位) dans l'espace 多多进宝.
3. Sur https://open.pinduoduo.com/, créer une application de type « 多多客 / 推广者 » pour obtenir
   `client_id` et `client_secret`, et demander les droits sur `pdd.ddk.goods.search`.
4. **备案 (enregistrement) du pid** : depuis 2020, la recherche et la génération de liens exigent
   que le pid soit « autorisé » (`pdd.ddk.member.authority.query` → `bind = 1`). Sans cela, l'API
   renvoie une erreur demandant le 备案. L'autorisation se fait via un lien
   (`pdd.ddk.rp.prom.url.generate` avec `channel_type=10`) ouvert et validé par le titulaire du
   compte dans l'app Pinduoduo. `custom_parameters` (`{"uid":"..."}`) doit ensuite accompagner
   chaque appel : l'adaptateur l'envoie toujours (`PINDUODUO_UID`, défaut `comparateur`).

## Variables d'environnement

| Variable | Obligatoire | Rôle |
|---|---|---|
| `PINDUODUO_CLIENT_ID` | oui | client_id de l'application |
| `PINDUODUO_CLIENT_SECRET` | oui | secret de signature (ne jamais le commiter) |
| `PINDUODUO_PID` | oui | pid 多多进宝 ayant fait son 备案 |
| `PINDUODUO_UID` | non | uid de `custom_parameters` (doit être celui utilisé lors du 备案) |
| `PINDUODUO_TRI` | non | `sort_type` (défaut 0) |
| `PINDUODUO_LIENS` | non | `0` = pas de second appel de lien (plus rapide) |

## Coût et limites

- **Gratuit** (`cout = "gratuit"`) : aucune facturation, c'est un programme d'affiliation.
- Quotas d'appels fixés par la plateforme selon le niveau du compte (non publiés de façon
  stable) ; un usage MVP est très en dessous.
- Délai : 5 s pour la recherche + 3 s max pour les liens (`delai = 8`). Depuis la France, compter
  ~0,5–1,5 s par appel (serveurs en Chine).

## Données obtenues

| Produit | Champ API | Remarque |
|---|---|---|
| `id` | `goods_sign` | `goods_id` est retiré ; goods_sign est l'identifiant chiffré |
| `prix` | `min_group_price` − `coupon_discount` | en **fen** ÷ 100 ; coupon appliqué seulement si `has_coupon` et `coupon_min_order_amount` ≤ prix |
| `prix_barre` | `min_normal_price` | prix d'achat seul (hors achat groupé), si supérieur |
| `devise` | — | toujours `CNY` |
| `nb_ventes` | `sales_tip` | texte « 10万+ » : 万 = 10 000, 亿 = 100 000 000 (borne basse) |
| `vendeur` | `mall_name` | |
| `note_vendeur` | `desc_txt`/`serv_txt`/`lgst_txt` | DSR texte vs moyenne du secteur : 高 = 1, 中 = 0,7, 低 = 0,4, moyenne |
| `image` | `goods_thumbnail_url` | |
| extra | `merchant_type`, `brand_name`, `unified_tags`, `promotion_rate`… | |

Pas de note produit ni de nombre d'avis, pas de frais de port (souvent 包邮 en Chine, aucun envoi
vers la France).

## Pièges

- **Pas d'URL produit dans la recherche.** Aucune URL publique construite à partir de `goods_sign`
  n'est documentée. L'adaptateur fait **un seul** appel groupé `promotion.url.generate`
  (`goods_sign_list` = tous les résultats, `search_id` de la recherche, délai 3 s). En cas d'échec
  ou avec `PINDUODUO_LIENS=0`, l'URL est une page de recherche du site mobile
  (`mobile.yangkeduo.com/search_result.html?search_key=…`), pas la fiche produit.
- Les liens et la recherche ne marchent pas sans **备案 du pid** (erreur explicite).
- Prix « groupe » (拼团) : c'est le prix réel le plus bas, mais il suppose l'achat groupé (en
  pratique quasi immédiat sur PDD).
- `sales_tip` est arrondi (« 10万+ ») : c'est un minimum, pas un compte exact.
- Titres en chinois uniquement ; la recherche doit être faite en chinois pour de bons résultats
  (traduction FR → ZH à prévoir en amont).
- Pinduoduo ne livre pas hors de Chine : pour la France, il faut un transitaire (non compris dans
  le prix).

## Conditions d'utilisation

Les données servent à **promouvoir** les produits via les liens affiliés du pid. Les CGU 多多进宝
interdisent la fraude au clic, les fausses promotions et la redistribution des données hors
promotion. Garder les liens affiliés générés plutôt que des liens nus, et afficher les prix comme
indicatifs (ils changent souvent).

## Sources

- Docs officielles (pages API) : https://jinbao.pinduoduo.com/third-party/api-detail?apiName=pdd.ddk.goods.search
- Open platform : https://open.pinduoduo.com/
- Structures de requête/réponse confirmées via le SDK Go `openpdd` :
  https://pkg.go.dev/github.com/xiangwork/openpdd/api/ddk
