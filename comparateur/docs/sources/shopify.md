# Source Boutiques Shopify (FR)

**Statut : fonctionne sans clé ni compte.** Code : `comparateur/sources/shopify.py`. Liste des boutiques :
`comparateur/sources/boutiques_shopify.json`. Tests : `comparateur/tests/test_shopify.py`.

## Principe

Des milliers de boutiques en ligne françaises tournent sur Shopify. Chaque vitrine Shopify expose la même
API publique, celle que son propre thème utilise pour la barre de recherche (**Predictive Search API**,
[doc Shopify](https://shopify.dev/docs/api/ajax/reference/predictive-search)) :

```
GET https://<boutique>[/fr-fr]/search/suggest.json?q=robe&resources[type]=product&resources[limit]=10
```

La réponse (`resources.results.products[]`) donne pour chaque produit : `title`, `price` (chaîne décimale
`"25.99"`, **pas** des centimes), `price_min` / `price_max`, `compare_at_price_min` (prix barré), `vendor`,
`type`, `tags`, `available`, `url` (relative) et `image` / `featured_image.url`, **la photo hébergée par la
boutique elle-même** sur `cdn.shopify.com`.

Attention : `/products/<handle>.js` donne les prix en **centimes** (entier `2599`). `convertir()` gère les deux
(entier = centimes, chaîne = décimal).

## Déroulement d'une recherche

1. **Choix des boutiques** : les mots de la requête donnent des catégories (`écouteurs` → `audio`,
   `lampe` → `luminaires`, `maison`, `robe` → `mode`…, table `MOTS_CATEGORIES`). Seules les boutiques de ces
   catégories sont interrogées. Requête inconnue : les premières boutiques de la liste. Au plus
   16 boutiques par recherche (`SHOPIFY_MAX_BOUTIQUES`).
2. **Appels en parallèle** (session HTTP réutilisée, keep-alive) : 3 s au plus par boutique, 4 s au total.
   Une boutique trop lente est ignorée pour cette recherche.
3. **Conversion** (`convertir`, fonction pure) :
   - produits indisponibles, sans prix ou à prix « bouche-trou » (≥ 100 000 €) écartés ;
   - filtre de pertinence : au moins un mot de la requête (4 premières lettres, sans accents) doit
     apparaître dans le titre, le type, la marque ou les tags, car la recherche prédictive de certaines
     boutiques est très floue ;
   - URL absolue sur la boutique, sans les paramètres de suivi `_pos`, `_psq`, `_psid`, `_ss`
     (`variant=` est gardé) ;
   - image en https, redimensionnée par le CDN Shopify (`&width=400`) ;
   - `vendeur` = `extra["boutique"]` = nom de la boutique, `extra["marque"]` = `vendor` ;
   - `prix_barre` = `compare_at_price_min` s'il dépasse le prix ; `extra["prix_min"/"prix_max"]` si les
     variantes ont des prix différents ;
   - `frais_livraison = None` (la vitrine ne l'expose pas), `note = None` (Shopify n'a pas d'avis natifs).
4. **Fusion** : tour de rôle entre boutiques (un produit de chaque, puis le suivant…), celles qui ont le plus
   de produits pertinents d'abord, puis coupe à `limite`.

## Pourquoi c'est légitime

- C'est une **API publique et documentée** par Shopify, conçue pour être appelée par des navigateurs
  anonymes (thèmes, applications). Pas de connexion, pas de clé, pas de contournement.
- On s'identifie honnêtement (`User-Agent: Mozilla/5.0 (compatible; Comparateur/0.1)`).
- **robots.txt respecté** : les boutiques de la liste ont été vérifiées (aucune n'interdit `/search`). Trois
  boutiques qui l'interdisent (Rouje, Jimmy Fairly, Bonton) et une autre (Tediber) ont été écartées. Pour une
  boutique ajoutée par `SHOPIFY_BOUTIQUES`, robots.txt est lu au premier usage et la boutique est ignorée si
  `/search/suggest.json` y est interdit.
- **Volume faible** : une recherche = 3 à 16 petites requêtes JSON, et l'application garde les résultats 6 h
  en cache.
- **On recule au premier signe de refus** : réponse 429, 403 ou 503, ou page HTML au lieu de JSON (page de
  contrôle anti-robot) → la boutique n'est plus appelée pendant **1 h**. Aucun contournement de captcha.
- Le lien mène à la fiche produit **chez le vendeur** : on lui amène des clients.

## Limites

- **Limite de débit par adresse IP sur toute la plateforme Shopify** (Cloudflare devant toutes les
  boutiques) : après quelques centaines de requêtes en peu de temps, **toutes** les boutiques répondent 429 en
  même temps. Dès que 3 boutiques renvoient 429 dans la même recherche, la source se met en pause 15 min
  en plus de la pause de 1 h par boutique. Le cache 6 h et le choix par catégorie servent à rester sous
  cette limite. Pendant le développement, une série de sondages (~350 requêtes en 15 min) a suffi à la
  déclencher.
- Le catalogue se limite aux boutiques de la liste (38 à ce jour) : pas de marketplace, pas de produits
  génériques à bas prix (ces boutiques vendent surtout des marques).
- 10 produits au plus par boutique et par requête (maximum de `resources[limit]`).
- Pas d'avis, pas de frais de port : le score de qualité dispose de moins d'informations que pour eBay ou
  AliExpress.
- Devise : on suppose l'EUR (vérifié par `/cart.js` pour chaque boutique de la liste). Une boutique ajoutée
  qui vend dans une autre devise doit avoir `"devise"` dans le JSON.
- Certaines boutiques européennes renvoient des titres en anglais (Serax, Umage, Rains, Liewood…).
- Premier appel plus lent (ouverture des connexions TLS), ensuite ~1 s.

## Ajouter des boutiques

**Vérifier d'abord** (une fois, à la main) :

1. `https://<domaine>/search/suggest.json?q=test&resources[type]=product` répond en JSON
   (`{"resources":{"results":{"products":[...]}}}`) : c'est bien Shopify, et la recherche prédictive est active.
2. `https://<domaine>/cart.js` contient `"currency":"EUR"`.
3. `https://<domaine>/robots.txt` n'a pas de `Disallow: /search` sous `User-agent: *`.
4. Si les titres sont dans une autre langue, essayer `/fr` ou `/fr-fr` devant `/search/suggest.json`
   (Shopify Markets) et l'indiquer dans `chemin`.

**Puis** :

- soit ajouter une entrée dans `boutiques_shopify.json` :
  `{"domaine": "www.exemple.fr", "chemin": "/fr", "nom": "Exemple", "categories": ["mode", "sacs"]}`
  (catégories possibles : clés de `MOTS_CATEGORIES` dans `shopify.py`) ;
- soit, sans toucher au code, la variable d'environnement
  `SHOPIFY_BOUTIQUES=www.exemple.fr,autre-boutique.com/fr-fr` (séparées par des virgules). Ces boutiques
  n'ont pas de catégorie : elles sont interrogées à chaque recherche.

## Variables d'environnement

| Variable | Rôle |
|---|---|
| `SHOPIFY_BOUTIQUES` | domaines supplémentaires, séparés par des virgules (`domaine[/chemin]`) |
| `SHOPIFY_MAX_BOUTIQUES` | nombre maximal de boutiques interrogées par recherche (16 par défaut) |

## Coût

**Gratuit**, sans quota contractuel (seule la limite de débit par IP de Shopify s'applique).
