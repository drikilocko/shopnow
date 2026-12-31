# Plateformes d'achat en ligne en France : accès légal et marche à suivre

Recherche du 30 décembre 2026. Audience d'après le baromètre Fevad / Médiamétrie du 3e trimestre 2026 :
Amazon 41,4 M de visiteurs uniques par mois, Leboncoin 32,1 M, E.Leclerc 20,1 M, Vinted 19,9 M, Lidl 19,4 M,
Carrefour 19,3 M, Cdiscount 15,5 M, Temu 15,3 M, AliExpress 13,4 M, SHEIN 10,1 M. Fnac, Decathlon et Darty
sont aussi dans le top 20. Booking.com et Airbnb (voyage) ne sont pas retenus, car l'app compare des produits.

Les statuts des programmes viennent des fiches Awin et de l'annuaire tiers affi.io, relevés le 30/12/2026.
Les plateformes de cashback (Plebicom, Moxielinks…) et les sous-réseaux (Sale Gains, BlueAff) ne sont pas
listés : ils ne servent pas à un comparateur. **« À vérifier »** veut dire que le réseau ne montre le flux d'un
annonceur qu'une fois qu'on est accepté dans son programme.

- Données de l'app : `comparateur/catalogue_plateformes.json` (42 plateformes)
- Code : `comparateur/plateformes.py`
- Page : **/plateformes**. Elle indique pour chaque plateforme : connectée, partielle (visible par Kelkoo ou
  Tradedoubler), à brancher, ou sans accès légal.

Règle : uniquement des accès licenciés, c'est-à-dire des flux d'affiliation, des API officielles et des vitrines
publiques prévues pour cet usage. Pas de scraping.

## 1. Par inscription : ce qu'un compte débloque

Les réseaux sont classés selon le nombre de plateformes que débloque une seule inscription.

| Inscription (gratuite) | Débloque | Flux produits | Que faire |
|---|---|---|---|
| **Awin** — https://www.awin.com/fr/editeurs | **13** : Fnac, Darty, AliExpress (flux Superdeals), SHEIN, Cdiscount, E.Leclerc, Lidl, ManoMano, Back Market, Sephora, Cultura, Etsy, Temu (liens seulement) | Fnac, Darty et AliExpress : oui. SHEIN : annoncé. Les autres : à vérifier | Créer le compte (dépôt de vérification remboursé), postuler à chaque programme, puis **Outils > Create-a-Feed**. Coller l'URL dans `comparateur/flux_urls.txt` (import `--reseau awin` automatique toutes les 24 h) |
| **Affilae** — https://affilae.com/fr/ | **7** : Decathlon, Leroy Merlin, La Redoute, Conforama, Kiabi, Nocibé, JouéClub | Les marchands déposent un flux CSV/XML/JSON chez Affilae. L'accès pour l'éditeur est à demander au programme | Postuler, demander l'URL du flux, importer avec `--reseau csv` ou `--reseau google` |
| **Kelkoo Group** — https://www.kelkoogroup.com/en/for-publishers/ | **4 et plus** : Fnac, Darty, Boulanger, peut-être Cdiscount, et des milliers d'autres marchands diffusés sur Kelkoo FR | API temps réel (source `kelkoo`) | Formulaire éditeur, puis contrat (SIRET en pratique). Mettre `KELKOO_TOKEN` dans `.env` |
| **Effinity (ex-Effiliation)** — https://www.effiliation.com | **3** : Darty, Oxybul, Vertbaudet | Flux par programme | Postuler, puis copier l'URL « Flux produits » (`--reseau effiliation`) |
| **Admitad** — https://www.admitad.com/fr/ | **3** : AliExpress, SHEIN, Temu | AliExpress : oui. Les autres : à vérifier | Plan B si Awin refuse SHEIN |
| **Kwanko** — https://www.kwanko.com/fr/editeurs | **2** : Boulanger, Carrefour | Format Google Merchant en général | Postuler, puis importer avec `--reseau google` |
| **Tradedoubler** — https://www.tradedoubler.com/fr/ | **2** : Cdiscount, Carrefour | Products API (source `tradedoubler`) | Jeton « PRODUCTS » dans `.env` |
| **CJ** — https://www.cj.com | **1** : Castorama | Product Feed (Google) | Postuler |
| **TimeOne** — https://www.timeone.io | **1** : Auchan | À vérifier | Postuler |
| **Rakuten Advertising** — https://rakutenadvertising.com/fr/ | **1** : Rakuten France | À vérifier | Postuler |
| **Programme direct Boulanger** — https://www.boulanger.com/info/corporate/afiliation.htm | Boulanger | Flux XML annoncé | Contacter le service affiliation |

## 2. API officielles (une inscription chacune)

| Plateforme | API | Que faire | Source de l'app |
|---|---|---|---|
| Amazon | Creators API (Partenaires Amazon) | S'inscrire sur https://partenaires.amazon.fr/. L'API ouvre après 3 ventes en 180 jours, puis 10 ventes sur 30 jours | `amazon` |
| AliExpress | Affiliate API | https://portals.aliexpress.com/ puis Open Platform, variables `ALIEXPRESS_*` | `aliexpress` |
| eBay | Browse API (~5 000 appels/jour) | https://developer.ebay.com/my/keys | `ebay` |
| Etsy | Open API v3, accès commercial validé à la main | https://www.etsy.com/developers/register, déclarer l'usage « comparateur » | à coder |

## 3. Pas d'accès légal automatisé (pour l'instant)

| Plateforme | Pourquoi |
|---|---|
| **Leboncoin** | Pas d'API publique de recherche (l'API pro sert seulement à publier) ; scraping interdit et bloqué |
| **Vinted** | Pas d'API publique ni de flux ; scraping interdit |
| Temu | Affiliation (Awin, Admitad) limitée aux liens ; aucun flux annoncé. Demander un flux au chargé de compte |
| Zalando | Programme Awin FR fermé (seul Privé by Zalando est ouvert). Surveiller une réouverture ou passer par Kelkoo |
| IKEA, Maisons du Monde | Pas de programme éditeur ouvert (seulement du cashback) |
| BUT, ASOS | Programmes Awin FR fermés |
| Veepee, Showroomprivé | Ventes réservées aux membres ; pas de programme ouvert |
| Electro Dépôt | Seul le programme Belgique est ouvert |
| LDLC, H&M, Action | Aucun programme éditeur public confirmé |

Une plateforme marquée « aucun » peut quand même apparaître dans les résultats si elle est diffusée sur Kelkoo.
Dans ce cas, la page /plateformes l'affiche comme « partielle ».

## 4. Tableau complet

| Plateforme | Domaine | Accès | Réseau(x) | Flux | CDN images |
|---|---|---|---|---|---|
| Amazon | amazon.fr | API | — | non | media-amazon.com |
| Leboncoin | leboncoin.fr | aucun | — | non | leboncoin.fr |
| E.Leclerc | e.leclerc | flux | Awin | à vérifier | e.leclerc |
| Vinted | vinted.fr | aucun | — | non | vinted.net |
| Lidl | lidl.fr | flux | Awin | à vérifier | lidl.fr |
| Carrefour | carrefour.fr | flux | Kwanko, Tradedoubler | à vérifier | carrefour.fr |
| Cdiscount | cdiscount.com | flux | Awin, Tradedoubler, Kelkoo | à vérifier | cdscdn.com |
| Temu | temu.com | aucun | Awin, Admitad (liens) | non | kwcdn.com |
| AliExpress | aliexpress.com | API (+ flux) | Awin, Admitad | oui | alicdn.com |
| SHEIN | fr.shein.com | flux | Awin, Admitad | à vérifier | ltwebstatic.com |
| Fnac | fnac.com | flux | Awin, Kelkoo | oui | fnac-static.com |
| Darty | darty.com | flux | Awin, Effinity, Kelkoo | oui | darty.com |
| Decathlon | decathlon.fr | flux | Affilae | à vérifier | mediadecathlon.com |
| Boulanger | boulanger.com | flux | Kwanko, direct, Kelkoo | oui | boulanger.com, boulanger.scene7.com |
| Leroy Merlin | leroymerlin.fr | flux | Affilae | à vérifier | media.adeo.com |
| Castorama | castorama.fr | flux | CJ | à vérifier | castorama.fr |
| ManoMano | manomano.fr | flux | Awin | à vérifier | manomano.com |
| IKEA | ikea.com | aucun | — | non | ikea.com |
| Back Market | backmarket.fr | flux | Awin | à vérifier | backmarket.fr/.com |
| Rakuten France | fr.shopping.rakuten.com | flux | Rakuten Advertising | à vérifier | rakuten.com |
| Zalando | zalando.fr | aucun | — | non | ztat.net |
| La Redoute | laredoute.fr | flux | Affilae | à vérifier | laredoute.com |
| Veepee | veepee.fr | aucun | — | non | veepee.fr |
| Showroomprivé | showroomprive.com | aucun | — | non | showroomprive.com |
| Sephora | sephora.fr | flux | Awin | à vérifier | sephora.fr |
| Nocibé | nocibe.fr | flux | Affilae | à vérifier | nocibe.fr |
| Kiabi | kiabi.com | flux | Affilae | à vérifier | kiabi.com |
| Electro Dépôt | electrodepot.fr | aucun | — | non | electrodepot.fr |
| LDLC | ldlc.com | aucun | — | non | ldlc.com |
| Conforama | conforama.fr | flux | Affilae | à vérifier | conforama.fr |
| BUT | but.fr | aucun | — | non | but.fr |
| Maisons du Monde | maisonsdumonde.com | aucun | — | non | maisonsdumonde.com |
| Cultura | cultura.com | flux | Awin | à vérifier | cultura.com |
| JouéClub | joueclub.fr | flux | Affilae | à vérifier | joueclub.fr |
| Oxybul | oxybul.com | flux | Effinity | à vérifier | oxybul.com |
| Vertbaudet | vertbaudet.fr | flux | Effinity | à vérifier | vertbaudet.fr |
| Auchan | auchan.fr | flux | TimeOne | à vérifier | auchan.fr |
| ASOS | asos.com | aucun | — | non | asos-media.com |
| H&M | hm.com | aucun | — | non | hm.com |
| eBay | ebay.fr | API | — | non | ebayimg.com |
| Etsy | etsy.com | API | Awin | à vérifier | etsystatic.com |
| Action | action.com | aucun | — | non | action.com |

## 5. Photos des produits de flux

Le contrôle des photos (`controle_images.py`, règle A) n'accepte une image que si son hôte appartient à la
boutique qui vend. Les liens Awin des flux (`awin1.com/pclick.php?...`) ne contiennent pas l'URL du marchand. Il
faut donc poser `extra["domaine"]` sur chaque produit de flux, avec `plateformes.domaine_pour(boutique, url)`, et
fusionner `plateformes.cdn_marchands()` dans `CDN_MARCHAND`. Quand un flux révèle un nouveau domaine d'images,
l'ajouter à `cdn_images` dans le JSON. Aucun code n'est à modifier pour cela.

## 6. Mettre à jour le catalogue

Il suffit de modifier `comparateur/catalogue_plateformes.json` (statut d'un programme, nouveau réseau, CDN). La page
et le contrôle des photos le relisent au démarrage. `comparateur/tests/test_plateformes.py` vérifie que le fichier
reste cohérent : valeurs d'accès autorisées, réseaux connus, liens en https.
