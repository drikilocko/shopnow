# Source « woocommerce » : boutiques indépendantes françaises

**Gratuit, sans clé, actif tout de suite.** Fichier : `comparateur/sources/woocommerce.py`,
liste des boutiques : `comparateur/sources/boutiques_woocommerce.json`.

## Principe

WooCommerce, l'extension e-commerce de WordPress, équipe une grande partie des petites boutiques
françaises. Depuis 2022, chaque vitrine WooCommerce expose la **Store API**. C'est une API publique, sans
authentification, conçue pour que les blocs du thème affichent le catalogue :

```
GET https://<boutique>/wp-json/wc/store/v1/products?search=<requête>&per_page=10
```

Les anciennes versions utilisent `/wp-json/wc/store/products`. La source essaie `v1`, puis cette route,
et retient pour chaque boutique celle qui a répondu.
Doc : https://developer.woocommerce.com/docs/apis/store-api/resources-endpoints/products/

Chaque produit renvoyé contient le nom, le lien `permalink`, les prix, les photos, la note et le stock.
Les photos sont **celles de la boutique**, hébergées sur son propre domaine (`/wp-content/uploads/...`).

## Correspondance des champs

| Store API | Produit |
|---|---|
| `prices.price` / `currency_minor_unit` | `prix` : `"4700"` avec 2 décimales donne 47,00. Les prix sont des **entiers en centimes**. |
| `prices.regular_price` (si > prix) | `prix_barre`, plus `extra.remise_pct` quand `on_sale` |
| `prices.price_range` | produit à variantes : prix minimum, `extra.prix_a_partir_de`, `extra.prix_max` |
| `images[0].src` (ou `thumbnail`) | `image`, URL ré-encodée (certains noms de fichiers contiennent des espaces ou U+200B) |
| `average_rating`, `review_count` | `note` (sur 5) et `nb_avis`, seulement si le produit a au moins un avis |
| `permalink` | `url` |
| `add_to_cart.url` (produits `external`) | `extra.lien_marque`, le site de la marque (cas de Marques de France) |
| nom de la boutique | `vendeur` et `extra.boutique` ; `extra.domaine` pour le contrôle des photos |
| `is_in_stock: false`, prix 0 ou absent | produit écarté |

Les frais de livraison restent inconnus (`None`) : la Store API ne les calcule qu'à partir d'un panier.

## Recherche

- Toutes les boutiques sont interrogées **en parallèle** : 3 s au plus par boutique, 4 s au total.
  Une boutique lente est ignorée pour cette recherche, sans bloquer les autres.
- Une seule `requests.Session` est utilisée, avec un contexte TLS partagé. Sous Windows, requests
  rechargeait le magasin de certificats (0,35 s de CPU) à chaque nouvelle connexion. Pour 30 boutiques en
  parallèle, cela dépassait 4 s à la première recherche, qui ne renvoyait alors rien. Le certificat reste
  vérifié (CERT_REQUIRED et nom d'hôte).
- **Filtre de pertinence** : la recherche WooCommerce porte aussi sur les descriptions. Par exemple,
  « robe » trouvait des dragées « robe ivoire ». Un produit n'est gardé que si chaque mot de la requête
  (3 lettres ou plus, pluriel retiré, sans accents) commence un mot de son titre ou de ses catégories.
- **Fusion en tourniquet** : on prend le 1er produit de chaque boutique, puis le 2e, et ainsi de suite.
  Une grosse boutique ne monopolise donc pas la limite.
- **Politesse** : un User-Agent honnête (`Comparateur/0.1`), au plus 1 requête par boutique et par
  recherche, et un cache applicatif de 6 h. Une boutique qui répond 403, 429 ou 503, ou qui renvoie autre
  chose que du JSON (page anti-robot), est **mise en pause 1 h**. Aucun contournement de captcha ou de
  protection.
- Si aucune boutique ne répond à temps, la source lève une erreur au lieu de renvoyer 0 résultat. Ce
  vide n'est donc pas mis en cache 6 h.

## Boutiques

Il y a 29 boutiques **vérifiées en direct le 2026-12-30**. Pour chacune, la Store API répond en JSON,
les prix sont en EUR, la boutique est française et son robots.txt n'interdit pas `/wp-json/`. Les
rayons couverts : mode, chaussures, sacs, maison et luminaires, déco, tech, beauté, sport, bricolage,
enfants, animaux et épicerie fine (café, fromage, confiserie).
La plus utile est **Marques de France** (marques-de-france.fr), un guide d'achat du made in France qui
compte des milliers de fiches : coques iPhone, robes, lampes, sacs…

Ajouter des boutiques sans toucher au code :

```
WOOCOMMERCE_BOUTIQUES="maboutique.fr,autre-boutique.com|Nom affiché"
```

Pour savoir si une boutique est compatible, ouvrez
`https://<domaine>/wp-json/wc/store/v1/products?per_page=1`. Une liste JSON doit s'afficher.

Les candidats ont été trouvés avec les classements publics de storeleads.app (boutiques WooCommerce
par ville et région de France), puis vérifiés un par un. Ont été exclus : les sites sans produits
physiques (blogs, magazines, restaurants), les sites en USD, les sites dont le robots.txt interdit
l'API (ondilo.com) et les sites trop lents, à plus de 5 s (sevenlie.com).

## Mesures en direct (2026-12-30, les 29 boutiques, première recherche du processus)

| Requête | Produits | Avec photo | Boutiques | Durée |
|---|---|---|---|---|
| coque iphone | 10 | 10 | 1 (Marques de France) | 3,4 s |
| robe | 13 | 13 | 3 | 3,4 s |
| lampe | 21 | 21 | 4 | 3,3 s |
| écouteurs | 0 | – | 0 | 3,3 s |
| sac | 40 (limite) | 38 | 12 | 3,2 s |

Une fois les connexions ouvertes, 28 à 29 boutiques sur 29 répondent en moins de 4 s (médiane 0,8 s).
Dans l'application complète (`recherche.rechercher`), toutes les photos WooCommerce sont acceptées par
le contrôle d'images (`image_verifiee` : « même domaine que la fiche produit ») et aucune n'est rejetée.

## Limites

- **Couverture limitée à la liste** : seules les boutiques listées sont interrogées. Aucun annuaire
  public gratuit et sans clé ne permet de chercher dans « tout WooCommerce ».
- **Tech grand public faible** : aucun écouteur dans la liste actuelle. Les petites boutiques
  françaises de high-tech trouvées utilisent d'autres plateformes (Shopify, PrestaShop, solutions maison).
- Les prix sont TTC, au prix vitrine, **sans livraison**.
- La note n'est présente que si la boutique a activé les avis WooCommerce.
- Une boutique peut quitter WooCommerce ou bloquer l'API. Elle disparaît alors des résultats (pause
  1 h après un refus) sans casser la recherche.

## PrestaShop : étudié, non intégré

PrestaShop 1.7 et 8 renvoient bien du JSON public depuis le front-office. C'est la requête qu'envoie
la barre de recherche :
`GET /index.php?controller=search&s=<requête>&ajax=1&resultsPerPage=10`, qui renvoie
`{"products": [{name, price_amount, url, cover.bySize.home_default.url, ...}]}`.
Elle a fonctionné en direct sur kubii.com, domadoo.fr, huilerie-beaujolaise.fr, cuisineaddict.com et
jardinetsaisons.fr.

Elle n'est **pas intégrée** pour trois raisons :

1. Le **robots.txt par défaut de PrestaShop interdit cette URL** (`Disallow: /*controller=search`,
   `/*fr/recherche`). C'est le cas sur kubii.com, cuisineaddict.com et jardinetsaisons.fr. Seules 2
   boutiques testées sur 5 l'autorisent, sous le minimum de 5 fixé.
2. Beaucoup de boutiques PrestaShop remplacent cette recherche par un module tiers (Doofinder,
   Algolia, recherche maison) qui renvoie un autre format. C'est le cas d'audiophonics.fr, gotronic.fr
   et pharma-gdd.com.
3. PrestaShop 1.6, encore répandu, ne renvoie en AJAX que des noms, sans prix ni photo.

Pour la réactiver un jour, il faudrait vérifier le robots.txt de chaque boutique au moment de
l'exécution et n'interroger que celles qui autorisent `controller=search`.
