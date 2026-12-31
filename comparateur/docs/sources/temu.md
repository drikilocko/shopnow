# Source Temu

Statut : **implémentée** (`comparateur/sources/temu.py`). Elle s'active dès que `APIFY_TOKEN` est défini.
Les tests hors ligne passent (`python -m unittest comparateur.tests.test_temu -v`). Elle n'a pas encore été essayée avec un vrai token.

## 1. Options étudiées

| Option | Recherche produit ? | Accès | Verdict |
|---|---|---|---|
| **Programme d'affiliation Temu** (temu.com/affiliate, réseaux Awin, Cuelinks, Admitad...) | Non. On obtient des liens de parrainage, des codes promo et des visuels. Certains réseaux évoquent des « product feeds » ou une API « sur demande », mais rien n'est documenté publiquement. | Gratuit, validation manuelle | **À faire en parallèle** : il sert à **monétiser** les clics (commission sur chaque lien), pas à chercher des produits. Une fois un compte Awin ou Admitad obtenu, on peut leur demander un flux produits. |
| **Temu Partner / Open Platform** (partner.temu.com, partner-us, partner-eu) | Non. C'est une API **vendeur** : elle gère les produits, les commandes et la logistique de **sa propre** boutique. Elle demande une app key, une app secret et un access token de boutique, avec des requêtes signées (environ 20 requêtes/s). | Réservée aux vendeurs Temu | **Inutilisable** pour un comparateur. |
| **Actors Apify** lancés sur le compte de l'utilisateur (memo23, crw, et une douzaine d'autres) | Oui, par mot-clé et par marché (us, fr, de...) : prix, prix barré, note, nombre d'avis, ventes, image, URL. | Compte Apify (5 $ de crédit gratuit par mois), paiement à l'usage | **Choisie** : une seule requête HTTP, réponse en JSON, pas de serveur à gérer. |
| Oxylabs (Temu Scraper API), Bright Data, Decodo, ScrapingBee | Oui | Payant, contrat commercial, souvent un minimum mensuel (environ 49 $ et plus) | Bonne option de **montée en charge**. Plus cher pour un MVP. |
| RapidAPI « Temu » | Fournisseurs instables, rien de vérifiable trouvé | | Écartée pour l'instant |
| Scraper maison | | | **Exclu** : Temu a un anti-bot agressif, et le contourner viole les CGU. |

## 2. Option retenue : l'API Apify « run-sync-get-dataset-items »

```
POST https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items?timeout=110&format=json&clean=true
Authorization: Bearer <APIFY_TOKEN>
Content-Type: application/json
```

Cet appel lance l'Actor, attend qu'il finisse (au plus 300 s côté Apify, 120 s côté app) et renvoie directement le tableau JSON des produits.

| Actor (`TEMU_APIFY_ACTOR`) | Entrée envoyée | Prix indicatif | Particularités |
|---|---|---|---|
| `memo23~temu-scraper` (**défaut**) | `{"searchQueries": [q], "market": "us", "maxItems": n, ...}` | environ 0,005 $ par run + 0,0015 à 0,003 $ par produit, soit **environ 0,03 à 0,06 $ pour une recherche de 20 produits** | 38 marchés. Prix décimal, `soldQuantity` déjà converti en nombre, `rating` et `reviewCount`. |
| `crw~temu-products-scraper` | `{"keyword": q, "region": "US", "max_items": n}` | environ 10 $ pour 1000 produits | Marché US uniquement. Prix en **centimes** (`price: 185` = 1,85 $). `sales_num` est du texte. |

`convertir()` reconnaît les deux formats ligne par ligne. Changer d'Actor ne demande donc aucune modification du code. Un autre Actor qui a des champs proches (`title`, `price`, `rating`...) sera en grande partie compris lui aussi.

### Correspondance des champs

| Produit | memo23 | crw |
|---|---|---|
| id | `goodsId` | `goods_id` |
| prix / devise | `price`, `currency` (ou `priceStr`) | `price_str` (ou `price`/100), `currency` |
| prix_barre | `marketPrice` (ignoré s'il est inférieur ou égal au prix) | `market_price_str` (ou `market_price`/100) |
| note (sur 5) | `rating` (0 donne None, c'est-à-dire « pas d'avis ») | `rating` |
| nb_avis | `reviewCount` | `review_count` |
| nb_ventes | `soldQuantity` ou `entier(soldText)`, par exemple « 10K+ sold » donne 10000 | `entier(sales_num / sales_tip)` |
| image | `primaryImage` ou `images[0]` | `image_url` ou `thumb_url` |
| url | `url` | `link_url` |
| vendeur | `shopName` ou `Boutique <mallId>` | `Boutique <mall_id>` |
| frais_livraison | 0 si `freeShipping` est vrai (seulement avec `includeDetails`), sinon None | None |

## 3. Mise en route (environ 5 minutes)

1. Créer un compte sur https://console.apify.com/sign-up. Le plan gratuit donne 5 $ de crédit par mois, soit une centaine de recherches.
2. Aller dans Settings, puis API & Integrations, et copier le **Personal API token**.
3. Ouvrir la page de l'Actor (https://apify.com/memo23/temu-scraper). Accepter ses conditions si on le demande, puis faire un essai depuis la console.
4. Ajouter dans le `.env` (jamais dans le code) :
   ```
   APIFY_TOKEN=apify_api_xxxxxxxx
   # optionnel
   TEMU_APIFY_ACTOR=memo23~temu-scraper   # ou crw~temu-products-scraper
   TEMU_MARCHE=us                          # fr, de, uk, ca... (memo23)
   ```
5. Relancer `python -m comparateur`. La source « Temu » apparaît.

Le même `APIFY_TOKEN` peut servir aux autres sources basées sur Apify (Shein, par exemple).

## 4. Limites et pièges

- **Lenteur** : un run Apify prend de 15 à 60 s. C'est la source la plus lente : il faut l'interroger en parallèle des autres et prévoir un cache des requêtes (24 h par exemple). Sans cache, chaque recherche coûte de l'argent.
- **Devise** : le prix est dans la devise du marché choisi. Il n'y a pas de marché Afrique centrale, et Temu ne livre pas officiellement au Cameroun ni au Gabon. Le prix affiché est donc indicatif, livraison et transitaire en sus. Les **frais de livraison sont inconnus** (None) dans les résultats de recherche.
- **Ventes arrondies** : Temu affiche « 10K+ ». On garde la borne basse.
- **Note** : `rating: 0` veut dire « pas d'avis ». La note bayésienne de `score.py` gère ce cas.
- **Prix barrés** : les remises de Temu sont souvent gonflées. C'est conforme à `score.py`, qui n'utilise jamais `prix_barre`.
- **Dépendance à un tiers** : un Actor communautaire peut casser quand Temu change son site, changer de prix ou disparaître. D'où le choix de l'Actor par variable d'environnement et la prise en charge de deux formats.
- **Free tier crw** : limité à 10 produits par run et 100 produits au total.
- Certains titres contiennent des `*` : Temu masque certains termes.

## 5. Analyse juridique et CGU (honnête)

- Les CGU de Temu **interdisent** la collecte automatisée de leur site. Utiliser Apify **ne supprime pas ce risque**, cela le **déplace** : c'est le développeur de l'Actor qui collecte, mais c'est notre app qui exploite et affiche les données. Le risque concret pour un MVP est faible : au pire, un blocage côté fournisseur ou une mise en demeure. Il n'est cependant pas nul pour un produit commercial.
- Les données collectées sont **publiques et factuelles** (prix, note, nombre de ventes). Aucune connexion à un compte et aucune donnée personnelle n'est concernée : pas de noms d'auteurs d'avis, puisqu'on ne demande pas le détail des avis. Cela limite l'exposition au RGPD.
- **Bonnes pratiques retenues** : afficher peu de données (pas de copie massive de descriptions ni d'images, l'image est liée au CDN Temu), renvoyer systématiquement vers la page Temu, ne pas se présenter comme partenaire de Temu, et mettre les résultats en cache pour limiter le volume.
- **Trajectoire propre** : (1) s'inscrire au programme d'affiliation Temu, via Awin ou Admitad, et remplacer les URL par des liens affiliés. On devient alors un apporteur d'affaires légitime. (2) Demander au réseau d'affiliation un flux produits officiel. Si on l'obtient, c'est lui qui remplace Apify. (3) Pour un volume commercial, passer par un fournisseur sous contrat (Oxylabs, Bright Data), qui assume la conformité de la collecte.

## 6. Prochaines étapes suggérées

- Ajouter un cache de recherche partagé entre les sources lentes. Cela concerne un fichier commun, à faire hors de cette source.
- Passer `includeDetails: true` en option pour connaître la livraison gratuite. Le coût par produit est alors multiplié par 2 ou 3.
- Remplacer les URL par des liens affiliés dès qu'un compte d'affiliation est validé.
