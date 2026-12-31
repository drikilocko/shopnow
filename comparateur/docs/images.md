# Photos produit : la garantie et les règles

## La garantie

1. **Chaque photo vient de la boutique qui vend le produit** : son CDN, son site, ou la vignette Google
   de cette offre précise pour les agrégateurs Google Shopping. Jamais de banque d'images.
2. **Un utilisateur ne voit jamais une photo qui ne correspond pas au produit.** Si la correspondance
   ne peut pas être établie, le produit est affiché **sans photo** (vignette neutre avec une icône du
   rayon), jamais avec une mauvaise photo.

## La chaîne (`pipeline_images.preparer`)

Appelée par `recherche.rechercher()` sur la liste finale (après score et dédoublonnage, avant
l'envoi au navigateur). Le cache des sources garde les URL d'origine.

| Étape | Module | Rôle |
|---|---|---|
| 1 | `photos_boutique.completer` | lit la fiche boutique (JSON-LD `Product`, og:image) des produits sans photo |
| 2 | `images_url.ameliorer` | URL https absolue, vignette agrandie |
| 3 | `controle_images.verifier` | garde seulement les photos prouvées (règles ci-dessous) |
| 4 | `images_url.via_proxy` | `/img?u=...` pour les CDN qui bloquent l'affichage direct |

Les étapes 1, 2 et 4 sont facultatives : si un module manque, la chaîne continue sans lui. Rien ne
lève d'exception. Si le contrôle lui-même plante, **toutes** les photos sont retirées (prudence).

Temps : seule l'étape 1 touche le réseau. Son budget est le temps qui reste sur l'`attente` de la
requête, entre 0,3 s et `COMPARATEUR_BUDGET_PHOTOS` (1,5 s par défaut). Il vaut 0 si `attente=0`,
et seul le cache sert alors. Ce qui n'a pas fini continue en arrière-plan et sert à la requête
suivante (le navigateur redemande tant que des sources travaillent). Les étapes 2 à 4 ne font que
manipuler des chaînes et prennent quelques millisecondes.

Chaque produit porte le verdict dans `extra` :
- `image_verifiee` : la règle qui a prouvé la photo (ex. « CDN de la boutique (aliexpress) ») ;
- `image_rejetee` : la raison du refus (photo retirée) ;
- `image_page_rejetee` : la photo de la fiche boutique a été refusée, mais on est revenu à la vignette
  d'origine.

L'interface affiche « Photo publiée par la boutique » au survol d'une photo vérifiée.

## Les règles (`controle_images.py`)

Elles s'appliquent dans l'ordre E, D, B, A sur chaque produit, puis C sur tout le lot.

### E. Démo
Un produit de la source `demo` (ou avec `extra["demo"]`) est fictif : **jamais de photo**.

### D. Photo lue sur la fiche boutique
Cas où `extra["image_source"] == "page boutique"`. `photos_boutique.py` pose aussi `titre_page`,
`image_methode`, `url_page_finale` et `image_vignette`. Toutes les conditions suivantes sont
exigées :
- **La page est celle d'une boutique** : pas Google ni un moteur.
- **La photo est hébergée par la boutique de la page** (`famille_page`). Une preuve de la règle A
  suffit (domaine de la page finale ou du lien, CDN connu du marchand). À défaut, le nom de domaine de
  la page doit figurer dans celui de l'image : `ldlc.com` donne `media.ldlc.com`, `electrodepot.fr`
  donne `static.electrodepot-cdn.com`. Un CDN tiers générique (cloudinary, imgix…) est refusé.
- **Le nom du produit sur la page** (`titre_page` : JSON-LD `Product.name`, sinon og:title) doit
  ressembler fortement au titre du produit. Concrètement, au moins 60 % des mots du plus court des deux
  titres se retrouvent dans l'autre, avec au moins 2 mots en commun. Les mots publicitaires et les
  couleurs ou tailles ne comptent pas. Pour le chinois, on compare des paires de caractères.
  Sans `titre_page`, la photo n'est acceptée que si elle vient du JSON-LD `Product`
  (`image_methode == "jsonld"`) d'une page dont l'URL est celle du produit.
- **La photo passe la règle B** (une page peut annoncer son logo en og:image).

Si la photo de la page est refusée, on revient à la vignette fournie par la source (`image_vignette`),
qui repasse par les règles B et A. Sans vignette, le produit reste sans photo.

### B. Pas d'image générique
Refus si l'URL est :
- `data:`, sans protocole http(s), ou en `.svg`, `.ico` ;
- une image passe-partout connue : placeholder Shopify `no-image-2048-…`,
  `woocommerce-placeholder`, `transparent-pixel` Amazon, `spaceball.gif`, `blank.gif`, `1x1`… ;
- un graphisme du site : Amazon `/images/G/`, alicdn `/tps/` et `/tfs/`, `misc.360buyimg.com` ;
- un chemin contenant un mot entier tel que `placeholder`, `logo`, `banner`, `sprite`, `icon`,
  `favicon`, `avatar`, `blank`, `default`, `loading`, `no-image`, `image-not-available`,
  `coming-soon`, `1x1`.

Le découpage se fait par mots entiers : « silicone » ne déclenche pas « icon ». Un mot qui décrit le
produit est toléré s'il figure dans son titre (« T-shirt **logo** brodé », « coque **transparent**e »).

### A. Provenance
L'hôte de l'image doit appartenir à la boutique qui vend. Une seule des preuves suivantes suffit :

1. **CDN de la source** (`DOMAINES_SOURCE`) :

| Source | Domaines acceptés |
|---|---|
| aliexpress | alicdn.com, aliexpress-media.com, aliexpress.com |
| ebay | ebayimg.com |
| amazon | media-amazon.com, images-amazon.com, ssl-images-amazon.com |
| shein | ltwebstatic.com, shein.com |
| temu | kwcdn.com, temu.com |
| taobao | alicdn.com, tbcdn.cn, taobaocdn.com, taobao.com, tmall.com |
| jd | 360buyimg.com, jd.com |
| pinduoduo | pddpic.com, yangkeduo.com, pinduoduo.com |
| alibaba | alicdn.com, alibaba.com |
| shopify | cdn.shopify.com, plus le domaine de la boutique |
| woocommerce | le domaine de la boutique, plus `i0.wp.com/<domaine-boutique>/…` (Jetpack) |
| google_shopping | encrypted-tbn0…3.gstatic.com, serpapi.com/searches/… (vignette de l'offre) |
| produits_temps_reel | encrypted-tbn0…3.gstatic.com |
| flux | CDN des réseaux : productserve.com (Awin), awin1.com, tradedoubler.com, effiliation.com, netaffiliation.com |

   Les vignettes Google ne sont acceptées **que** pour les deux agrégateurs Google Shopping.
2. **Même domaine que la fiche produit** : l'image est sur le domaine (enregistrable) du lien produit
   ou de la page finale, par exemple `cdn.maboutique.fr` pour `www.maboutique.fr`. Google, SerpApi,
   RapidAPI et les régies ne comptent pas comme des boutiques.
3. **Lien profond d'affiliation** : la cible d'un lien `…?ued=https://www.fnac.com/…` ou d'un
   `google.com/url?q=…` compte comme la boutique.
4. **CDN connu du marchand** (`CDN_MARCHAND`) : cdiscount.com donne cdscdn.com, fnac.com donne
   fnac-static.com, zalando.fr donne ztat.net, decathlon.fr donne mediadecathlon.com, et les places
   de marché ci-dessus (amazon.fr donne media-amazon.com…).
5. **Nom de la boutique dans l'hôte de l'image** (hors agrégateurs Google) : `extra["boutique"]`
   (au moins 4 lettres, nom non générique) est contenu dans le domaine de l'image. Exemple :
   « Decathlon » et contents.mediadecathlon.com.

Un hôte sans rapport (Wikimedia, Openverse, Unsplash, CDN d'une autre boutique…) est refusé.

### C. Cohérence du lot
Les URL sont normalisées : sans protocole, sans `www`, sans suffixe de taille (`_480x480`, `s-l500`,
`._AC_SL500_`, `/n1/`, `_thumbnail_405x552`, `_100x100` Shopify, `-300x300` WordPress), sans
paramètres. Les vignettes Google gardent leur requête, qui fait leur identité.

Si la même image se retrouve sur des produits aux titres nettement différents, elle est **refusée
pour tous** : c'est une photo passe-partout de la boutique, ou un bogue. Elle est acceptée entre
variantes, c'est-à-dire des titres quasi identiques une fois couleurs et tailles retirées (Jaccard
≥ 0,6 ou recouvrement ≥ 0,8).

## Option : n'afficher que les produits avec photo vérifiée

`COMPARATEUR_PHOTO_OBLIGATOIRE=1`, dans l'environnement ou `comparateur/.env`, retire de la liste
les produits sans photo vérifiée. Par défaut (`0`), ils restent listés avec la vignette neutre.

## Variables

| Variable | Défaut | Rôle |
|---|---|---|
| `COMPARATEUR_PHOTO_OBLIGATOIRE` | 0 | 1 = masquer les produits sans photo vérifiée |
| `COMPARATEUR_BUDGET_PHOTOS` | 1.5 | secondes max pour lire les fiches boutique pendant une requête |
| `IMAGES_DOMAINES_<SOURCE>` | (vide) | domaines d'images ajoutés pour une source, séparés par des virgules |

## Ajouter les domaines d'images d'une boutique

- **Sans toucher au code** : `IMAGES_DOMAINES_FLUX=images.monreseau.com,cdn.marchand.fr` (le nom de la
  source en majuscules). Un domaine couvre ses sous-domaines.
- **Nouvelle source** : ajouter une ligne à `DOMAINES_SOURCE` dans `controle_images.py`, avec la clé
  `nom` de la source et les CDN où elle héberge ses photos produit. Ne mettez que des domaines qui
  appartiennent à la boutique, jamais un CDN partagé générique (cloudfront.net, imgix.net…). Si la
  boutique sert ses images depuis son propre domaine, rien à faire : la règle « même domaine » s'en
  charge.
- **Marchand vu via un agrégateur ou un flux, dont le CDN a un autre nom** : ajouter
  `"domaine-marchand.fr": ("cdn-du-marchand.net",)` à `CDN_MARCHAND`.
- Penser aussi à `images_proxy.HOTES_AUTORISES` si ce CDN doit passer par `/img`.
- Ajouter un cas dans `tests/test_controle_images.py` (`CAS_BONS`) et lancer
  `python -m unittest discover -s comparateur/tests -t .`.
