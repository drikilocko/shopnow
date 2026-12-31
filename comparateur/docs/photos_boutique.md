# Photos lues sur la fiche de la boutique (`photos_boutique.py`)

Exigence : chaque photo affichée vient **de la boutique qui vend le produit**. Pas de photo de banque
d'images, pas de photo d'illustration. Quand une source donne l'URL de la fiche produit mais pas de photo,
ou seulement une vignette minuscule, ce module lit la photo que la boutique publie elle-même sur cette fiche.

## Méthode

On lit la fiche comme le fait un aperçu de lien WhatsApp, Slack, Facebook ou iMessage. On prend uniquement
les **métadonnées publiques de partage** de la page, dans cet ordre :

| Priorité | Balise lue | `extra["image_methode"]` |
|---|---|---|
| 1 | JSON-LD schema.org `@type: Product` → `image` (chaîne, liste ou `ImageObject.url` / `contentUrl`, y compris dans `@graph`) | `jsonld` |
| 2 | `<meta property="og:image:secure_url">` / `og:image` | `og` |
| 3 | `<meta name="twitter:image">` | `twitter` |
| 4 | `<link rel="image_src">` | `image_src` |

Les URL relatives et `//hôte/...` sont résolues par rapport à l'URL finale de la page (et à `<base href>`
s'il existe). Les URL contenant `logo`, `favicon`, `placeholder` ou `sprite` sont écartées.
L'analyse passe par `html.parser` de la bibliothèque standard, sans dépendance externe.

**Ne pas montrer une photo qui ne correspond pas au produit.** La photo n'est retenue que sur une fiche
d'**un seul produit** : JSON-LD `Product` présent, ou `og:type` égal à `product`, `product.item` ou
`og:product`. Une page catégorie, une page d'accueil ou une redirection vers une collection (produit retiré)
ne donne aucune photo, car ce serait un logo ou une bannière. Pour que `controle_images.py` puisse vérifier,
chaque produit complété reçoit :

- `p.image` : la photo de la boutique (l'ancienne vignette éventuelle est gardée dans `extra["image_vignette"]`) ;
- `extra["image_source"] = "page boutique"` ;
- `extra["image_methode"]` : `jsonld`, `og`, `twitter` ou `image_src` ;
- `extra["titre_page"]` : le nom du produit sur la page (JSON-LD `Product.name`, sinon `og:title`, sinon `<title>`) ;
- `extra["url_page_finale"]` : l'URL de la page après redirections.

## API

```python
from comparateur import photos_boutique
photos_boutique.completer(produits, budget_s=1.5)   # modifie les produits sans photo, rend la main à temps
photos_boutique.photo_de_page(url)                  # -> str | None
photos_boutique.infos_de_page(url, details={})      # -> {"image", "methode", "titre_page", "url_page_finale"} | None
```

- `completer` ne touche que les produits sans photo, ou dont la photo est une vignette de 160 px au plus
  d'après son URL (`_50x50`, `s-l140`, `?w=100`...). Les URL `#`, les pages de recherche et les pages
  d'accueil sont ignorées.
- Les liens Google `/url?q=<marchand>` sont de simples redirections : on va directement chez le marchand.
  Les fiches Google Shopping et les clics publicitaires (`googleadservices`, `/aclk`) sont ignorés. On ne
  clique jamais sur une publicité.
- Jusqu'à 8 pages sont lues en parallèle, 2 au plus par boutique, et 24 URL au plus par appel. Les
  boutiques sont servies à tour de rôle.
- Le **budget global est strict**. À `budget_s`, la fonction rend la main. Les lectures non terminées
  continuent en arrière-plan et remplissent le cache, donc la recherche suivante (ou la relance du
  navigateur quand `en_cours` n'est pas vide) a la photo tout de suite. Les produits déjà rendus ne sont
  jamais modifiés après coup.
- Cache SQLite `comparateur/donnees/photos.db` (ou la variable `PHOTOS_DB`) : un succès est gardé 7 jours,
  une page sans photo ou un 404 1 jour. Les blocages et les délais dépassés ne sont pas mis en cache.

## Pourquoi c'est légitime

- `og:image`, `twitter:image` et le JSON-LD `Product` sont publiés **par la boutique elle-même**, pour que
  ses produits s'affichent avec leur photo quand on partage un lien. C'est l'usage prévu de ces balises
  (protocole Open Graph, Twitter Cards, schema.org pour le référencement).
- On lit **une page publique**, celle vers laquelle on envoie de toute façon l'utilisateur, une seule fois
  par produit et par semaine grâce au cache. On ne parcourt pas le site et on ne lit aucun prix ni avis.
- La photo reste servie par la boutique ou son CDN, et l'utilisateur est redirigé vers la boutique.

## Protections

- **User-Agent honnête** : `Mozilla/5.0 (compatible; ComparateurApercu/0.1; +link-preview)`. On ne se fait
  pas passer pour un navigateur, pour Googlebot ou pour facebookexternalhit.
- **robots.txt respecté** (`urllib.robotparser`, jeton `ComparateurApercu`), avec un cache de 24 h par hôte
  en mémoire et dans SQLite. Si robots.txt répond 401, 403 ou 429, la boutique refuse les robots : tout est
  interdit et l'hôte est mis en pause 1 h. S'il est injoignable ou répond en 5xx : tout est interdit,
  nouvel essai dans 1 h. S'il répond 404 : tout est permis (convention standard).
- **Aucun contournement** : une réponse 401, 403, 429 ou 503, ou une page de défi (Cloudflare « Just a
  moment », DataDome `captcha-delivery.com`, PerimeterX, Incapsula, Akamai « Pardon our interruption »,
  Alibaba `punish` / `x5sec`) **coupe l'hôte pendant 1 h** (disjoncteur). Jamais de résolution de captcha,
  de rotation d'IP ou de faux navigateur. Les scripts Cloudflare et DataDome chargés sur des pages normales
  ne déclenchent pas le disjoncteur : seuls des marqueurs de vraie page de défi le font.
- **Anti-SSRF** : http et https seulement, ports 80, 443, 8080 et 8443, pas d'identifiants dans l'URL.
  Le nom d'hôte est résolu en DNS et refusé si l'une des adresses est privée, de boucle locale, lien-local,
  multicast, réservée ou non globale (IPv4 mappée en IPv6 comprise). **Chaque redirection** (3 au plus) est
  revérifiée.
- GET seulement, aucun cookie (pas de `HTTPCookieProcessor`), délai de 3 s, lecture limitée à 2 Mo
  (gzip et deflate décompressés avec une limite), pages HTML seulement.

## Qui bloque, qui répond (essai réel du 30/12/2026)

Mesuré depuis une connexion domestique française avec le User-Agent ci-dessus. Le temps inclut la lecture
de robots.txt, qui est ensuite en cache.

| Boutique | Résultat | Détail | Temps |
|---|---|---|---|
| LDLC (fiche PB…) | **photo** | JSON-LD, `media.ldlc.com/r1600/...` | 1,5 s |
| Electro Dépôt | **photo** | JSON-LD, `/media/catalog/product/...` | 1,3 s |
| AliExpress (item) | **photo** | `og:image` `ae-pic-a1.aliexpress-media.com`, redirection vers fr.aliexpress.com | 2,5 s |
| Fnac | bloqué | robots.txt en 403 (protection anti-robot, DataDome) | 0,6 s |
| Darty | bloqué | robots.txt en 403 (même protection que la Fnac) | 0,5 s |
| Kaufland | bloqué | robots.txt en 403, page « Vérification nécessaire » | 0,2 s |
| Conforama | bloqué | robots.txt en 403, page Cloudflare « Just a moment » | 0,3 s |
| Xiaomi FR (mi.com) | bloqué | robots.txt en 403 | 0,6 s |
| Cdiscount | bloqué | fiche en 403 | 1,3 à 2,6 s |
| Decathlon | bloqué | fiche en 403 | 1,4 s |
| eBay (item) | bloqué | fiche en 403 | 1,4 s |
| Galeries Lafayette | bloqué | fiche en 403 | 0,9 s |
| Boutiques Shopify (Allbirds, etc.) | variable | 1er essai en 200, mais redirection vers une collection (produit retiré), donc rien, comme prévu ; ensuite 429 pour les User-Agents non navigateur | 1,6 à 4 s |
| JD (item.jd.com) | rien | page rendue en JavaScript, aucune métadonnée de partage | 1,7 s |
| Boulanger (/ref/…) | rien | 400 pour ce User-Agent | 1,1 s |

Un second passage sur les mêmes URL, servi par le cache, prend 40 à 60 ms en tout.

**Conclusion** : la méthode marche sur les boutiques qui ne filtrent pas les robots (LDLC, Electro Dépôt,
AliExpress, la plupart des petites boutiques). Les grandes enseignes françaises équipées d'un anti-robot
(Fnac, Darty, Cdiscount, Decathlon, eBay) refusent. On respecte ce refus : leurs photos doivent venir de
leur API ou de leur flux d'affiliation (eBay Browse API, flux Awin ou Effiliation de Fnac-Darty, Cdiscount
et Decathlon), qui donnent déjà `image` et rendent ce module inutile pour elles.
