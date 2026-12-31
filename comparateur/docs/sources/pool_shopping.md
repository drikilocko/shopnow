# Sources mutualisées : SHEIN, Alibaba.com et Google Shopping multi-fournisseurs

Fichier : `comparateur/sources/pool_shopping.py`. Tests : `comparateur/tests/test_pool_shopping.py`.

## Principe

Les sites SHEIN et Alibaba.com bloquent les appels directs. Le flux Awin (la solution illimitée et durable) demande plusieurs jours de validation. En attendant, on **additionne les offres gratuites** de plusieurs fournisseurs de données sous licence. Ce sont des API JSON documentées : notre code ne fait aucun scraping et ne contourne aucune protection.

| Source | Libellé | Fournisseurs, dans l'ordre |
|---|---|---|
| `shein_pool` | SHEIN | 1. recherche SHEIN directe (SearchApi `shein_search`, acteur Apify SHEIN) ; 2. Google Shopping (SerpApi, Serper, SearchApi, ScrapingDog) avec la requête complétée par « SHEIN », dont on ne garde que les offres de la boutique SHEIN |
| `alibaba_pool` | Alibaba.com | 1. SearchApi `alibaba_search`, acteur Apify Alibaba ; 2. Google Shopping filtré sur Alibaba (dernier recours, résultats rares) |
| `google_pool` | Google Shopping (multi-fournisseurs) | SerpApi, Serper, SearchApi, ScrapingDog. Les offres couvrent SHEIN, Temu, Cdiscount, Fnac, AliExpress, Amazon, Darty… |

Fonctionnement des sources :
- **Bascule automatique.** Si un fournisseur est épuisé (HTTP 429/402 ou message « quota / credits / run out of searches »), il est mis en pause jusqu'au mois suivant. S'il est seulement en panne (réseau, 5xx, JSON inattendu), on passe au suivant sans pause. Une clé refusée (401/403) entraîne une pause d'une heure.
- **Ordre d'essai.** Dans chaque groupe, les offres **mensuelles renouvelables** passent d'abord : elles se perdent si on ne les utilise pas. Viennent ensuite les crédits uniques, du plus grand reste au plus petit.
- **Gratuité garantie.** Chaque fournisseur a son compteur dans `cache.db`. Un crédit est **réservé avant l'appel**, sous verrou, donc même des recherches simultanées ne dépassent jamais le quota. Quand tout est épuisé, la source renvoie l'erreur « quotas gratuits épuisés ce mois-ci ».
- **Compteurs partagés avec les anciennes sources.** SerpApi utilise `google_shopping`, SearchApi utilise `searchapi` et Apify utilise `apify` (ce dernier est commun avec Temu). Aucune recherche n'est comptée deux fois.
- **Données ajoutées.** Chaque produit reçoit `extra["fournisseur_donnees"]` (le fournisseur qui a répondu) et `extra["domaine"]` (`fr.shein.com`, `alibaba.com` ou le domaine du marchand).
- **Activation.** Une source est active dès qu'**une** des clés de ses fournisseurs est présente.

## Fournisseurs retenus (tarifs relevés en décembre 2026)

| Fournisseur | Offre gratuite | Renouvelée ? | Quota appliqué par l'app | Variable | Inscription | Moteurs utilisés |
|---|---|---|---|---|---|---|
| SerpApi | 250 recherches/mois (50/heure max) | **oui, chaque mois** | 240/mois | `SERPAPI_KEY` | https://serpapi.com/users/sign_up | `google_shopping` |
| Apify | 5 $ de crédit/mois, sans carte | **oui, chaque mois** | 80 lancements/mois (partagés avec Temu) | `APIFY_TOKEN` | https://console.apify.com/sign-up | acteur SHEIN (`SHEIN_APIFY_ACTEUR`), acteur Alibaba (`ALIBABA_APIFY_ACTEUR`, par défaut `memo23~alibaba-scraper`, environ 2 $ les 1 000 produits) |
| Serper.dev | 2 500 requêtes, sans carte | non (crédit unique) | 2 400 au total | `SERPER_API_KEY` | https://serper.dev/signup | `POST https://google.serper.dev/shopping` |
| SearchApi.io | 100 recherches, sans carte | non (crédit unique) | 95 au total | `SEARCHAPI_API_KEY` | https://www.searchapi.io/signup | `shein_search`, `alibaba_search`, `google_shopping` |
| ScrapingDog | 100 crédits ; Google Shopping coûte 10 crédits par requête | traité comme unique (renouvellement non garanti) | 9 au total | `SCRAPINGDOG_API_KEY` | https://api.scrapingdog.com/register | `GET https://api.scrapingdog.com/google_shopping` |

Pour ajuster un quota, définissez `POOL_QUOTA_<FOURNISSEUR>`, par exemple `POOL_QUOTA_SERPER=1000`. Vous pouvez aussi le relever après être passé à une offre payante. Pays et langue Google : `POOL_GL` / `POOL_HL`. À défaut, l'app reprend `SERPAPI_GL` / `SERPAPI_HL`, et sinon `fr` / `fr`.

### Fournisseurs écartés

| Fournisseur | Raison |
|---|---|
| Zenserp | 50 recherches/mois, mais Shopping n'est pas inclus dans l'offre gratuite |
| ValueSERP, SerpWow, Scale SERP, HasData | Pas d'offre gratuite récurrente documentée (seulement du paiement à l'usage ou un essai) |
| DataForSEO | Paiement à l'usage |
| Oxylabs, Bright Data | Essais limités dans le temps ; pas de JSON analysé pour SHEIN |
| RapidAPI « SHEIN / Alibaba unofficial » | Provenance opaque, durée de vie incertaine (voir `shein.md`) |

## Combien de recherches gratuites ?

- **Chaque mois, de façon récurrente : environ 320 recherches.** Ce sont les 240 de SerpApi et les 80 lancements Apify. Les 80 d'Apify sont partagés entre SHEIN, Alibaba et Temu.
- **Crédits uniques, à l'ouverture des comptes : environ 2 500 recherches de plus.** Serper en apporte 2 400, SearchApi 95 et ScrapingDog 9.
- **Les premiers mois : plus de 2 800 recherches au total.** Ensuite, le socle reste d'environ 320 par mois.
- **Le cache multiplie ces chiffres.** Une requête populaire déjà cherchée ne coûte rien. Avec un cache de 72 h, une centaine de requêtes fréquentes servent des milliers d'utilisateurs.
- **Pour un usage illimité :** les flux Awin SHEIN et Alibaba (voir `acces_shein_amazon_alibaba.md`). Dès qu'ils sont importés, les pools ne servent plus que de complément.

## Mise en place

1. Créez les comptes gratuits ci-dessus (aucune carte bancaire n'est demandée), au moins **Serper** et **SerpApi**.
2. Ajoutez les clés dans `.env` :
   ```
   SERPAPI_KEY=...
   SERPER_API_KEY=...
   SEARCHAPI_API_KEY=...
   SCRAPINGDOG_API_KEY=...
   APIFY_TOKEN=...
   ```
3. Relancez `python -m comparateur`. `/api/sources` doit montrer `shein_pool`, `alibaba_pool` et `google_pool` comme actives.
4. Les anciennes sources mono-fournisseur (`shein`, `alibaba`, `google_shopping`) sont remplacées quand le pool correspondant est actif (attribut `remplace`).
5. Pour suivre les quotas, appelez `SheinPool().etat_quotas()`, qui renvoie par exemple `{"SerpApi": "12/240 (mois)", "Serper.dev": "40/2400 (total)"}`.

## Correspondance des réponses

| Champ Produit | SerpApi | Serper | SearchApi google_shopping | ScrapingDog |
|---|---|---|---|---|
| titre | `title` | `title` | `title` | `title` |
| prix | `extracted_price` | `price` (texte) | `extracted_price` | `extracted_price` |
| prix barré | `extracted_old_price` | — | `original_price` | `old_price_extracted` |
| boutique (`vendeur`) | `source` | `source` | `seller` | `source` |
| image | `serpapi_thumbnail` / `thumbnail` | `imageUrl` | `thumbnail` | `thumbnail` |
| note / avis | `rating` / `reviews` | `rating` / `ratingCount` | `rating` / `reviews` | `rating` / `reviews` |
| lien | `link` / `product_link` | `link` | `product_link` | `product_link` |

Pour SHEIN et Alibaba en direct, l'app réutilise `shein.convertir` et `alibaba.convertir` (voir `shein.md` et `alibaba.md`). Les acteurs Apify Alibaba sont convertis au format SearchApi (`productId`, `priceMinValue`, `minOrderQuantity`, `quantityPrices`, `mainImage`, `supplierName`…). Le prix retenu est celui du palier qui contient la quantité minimale de commande.

## Photos

Images SHEIN : `ltwebstatic.com`. Images Alibaba : `alicdn.com`. Offres Google Shopping : vignettes `encrypted-tbn*.gstatic.com`. Ces hôtes doivent être déclarés pour `shein_pool`, `alibaba_pool` et `google_pool` dans `controle_images.DOMAINES_SOURCE`.
