# Source Amazon (cible : France, amazon.fr)

Fichier : `comparateur/sources/amazon.py`. Tests : `python -m unittest comparateur.tests.test_amazon -v`.

## Statut (décembre 2026)

| Accès | État | Coût | Utilisé par l'app |
|---|---|---|---|
| **Product Advertising API 5.0** (PA-API, signature AWS SigV4, `webservices.amazon.fr`) | **Retirée.** Fin annoncée au 30 avril / 15 mai 2026. Les appels renvoient désormais `403 AccessDeniedException` (« Product Advertising API is deprecated. Please migrate to Creators API »). | — | Non (le parseur lit encore son format PascalCase) |
| **Creators API** (successeur officiel, OAuth 2.0) | **Actuelle** | **Gratuite** | **Oui, par défaut** (`cout = "gratuit"`) |
| **Rainforest API** (Traject Data) | Disponible | **Payante** | Seulement si vous l'activez explicitement (`AMAZON_FOURNISSEUR=rainforest`, `cout = "payant"`) |

Le code ne contient aucune signature SigV4 : la Creators API s'authentifie avec un simple jeton Bearer.

## Option par défaut : Creators API (officielle, gratuite)

### Conditions d'accès : lire avant de compter dessus
- Il faut un compte **Partenaires Amazon** (https://partenaires.amazon.fr/, inscription gratuite) **définitivement accepté**. Amazon ne valide le compte qu'après des **ventes qualifiées** générées par vos liens dans les 180 jours qui suivent l'inscription. Le seuil historique était de 3 ventes ; vérifiez le chiffre actuel dans le contrat.
- Seul le **titulaire principal** du compte peut s'inscrire à l'API.
- **L'accès est coupé après 30 jours consécutifs sans vente qualifiée** (l'API répond alors 429). Il revient environ 2 jours après une nouvelle vente expédiée.
- Il faut un *Partner Tag* **du marketplace interrogé** : un tag `-21` pour amazon.fr.

**Une startup qui démarre ne peut donc pas utiliser l'API dès le premier jour.** L'API est gratuite, mais elle n'est accessible qu'après de premières ventes Amazon, puis qu'avec un flux de ventes régulier. Le chemin gratuit est le suivant :
1. Lancer l'app sans Amazon, ou avec de simples liens affiliés de recherche du type `https://www.amazon.fr/s?k=<requête>&tag=<votre-tag>` (autorisés et gratuits, mais sans données produit).
2. Obtenir les premières ventes qualifiées et l'acceptation définitive du compte.
3. Créer les identifiants Creators API : la source s'active alors toute seule.

Tant que les variables ci-dessous manquent, la source reste inactive et l'app l'affiche comme « clés manquantes ».

### Inscription
1. S'inscrire sur https://partenaires.amazon.fr/ et déclarer le site ou l'app qui affichera les liens.
2. Générer les ventes qualifiées pour obtenir l'acceptation définitive.
3. Dans Associates Central, aller dans **Outils → Creators API → Create Application**. Une boutique peut avoir 2 applications au maximum.
4. Cliquer sur **Add New Credential**, puis copier immédiatement le *Credential ID*, le *Secret* (il n'est affiché qu'une fois) et la *Version* (`3.2` pour l'Europe). Chaque application accepte 2 identifiants au maximum.

### Variables d'environnement
| Variable | Obligatoire | Exemple / défaut |
|---|---|---|
| `AMAZON_CREDENTIAL_ID` | oui | — |
| `AMAZON_CREDENTIAL_SECRET` | oui | — |
| `AMAZON_PARTNER_TAG` | oui | `monsite-21` |
| `AMAZON_MARKETPLACE` | non | `www.amazon.fr` (accepte aussi `amazon.de`, `amazon.com`…) |
| `AMAZON_CREDENTIAL_VERSION` | non | Déduite du marketplace : NA `3.1`, EU `3.2`, FE `3.3`. Les anciens identifiants `2.x` (Cognito) sont aussi pris en charge. |
| `AMAZON_FOURNISSEUR` | non | `creators` (défaut, gratuit) ; `rainforest` (payant, à activer explicitement) |

### Fonctionnement technique
1. **Jeton.** L'app envoie `POST https://api.amazon.co.uk/auth/o2/token` (Europe, v3.2) avec un corps JSON contenant `grant_type=client_credentials`, `client_id`, `client_secret` et `scope=creatorsapi::default`. Le jeton vaut 3600 s ; il est gardé en cache et renouvelé 60 s avant expiration.
   - Avec des identifiants v2.x, le jeton vient de Cognito (`creatorsapi.auth.<région>.amazoncognito.com/oauth2/token`), envoyé en formulaire avec `scope=creatorsapi/default`. L'en-tête devient alors `Authorization: Bearer <jeton>, Version 2.x`.
2. **Recherche.** L'app envoie `POST https://creatorsapi.amazon/catalog/v1/searchItems`.
   - En-têtes : `Authorization: Bearer <jeton>`, `Content-Type: application/json` et `x-marketplace: www.amazon.fr`.
   - Corps : `keywords`, `searchIndex=All`, `itemCount` (10 au maximum), `itemPage` (de 1 à 10), `partnerTag`, `marketplace`, `condition=New` et `resources`.
3. **Pagination.** Pour `limite=20`, l'app demande 2 pages de 10 résultats, espacées d'une seconde (le quota initial est de 1 requête par seconde).

### Données disponibles (OffersV2)
| Champ `Produit` | Source Creators API |
|---|---|
| `prix`, `devise` | `offersV2.listings[].price.money.amount/currency`. L'offre *Buy Box* est prise en priorité, sinon la première offre neuve. |
| `prix_barre` | `price.savingBasis.money.amount`. Le type (`LIST_PRICE`, `WAS_PRICE`…) est rangé dans `extra.type_prix_barre`. Le score n'utilise pas ce champ. |
| `url` | `detailPageURL`, qui contient déjà le tag affilié. |
| `image` | `images.primary.large`, ou `medium` à défaut. |
| `vendeur` | `merchantInfo.name` |
| `quantite_min` | `availability.minOrderQuantity` |
| `extra` | `asin`, `marque`, `remise_pct`, `disponibilite`, `offre_speciale` (badge de vente flash), `etat`, `classement_ventes` (`browseNodeInfo.websiteSalesRank`) |
| **`note`, `nb_avis`** | **Non disponibles.** La Creators API n'expose pas les avis clients. Ces champs restent à `None`. |
| **`frais_livraison`, délai** | **Non disponibles.** OffersV2 marque `DeliveryInfo` comme « Not Available » (Prime, port gratuit, frais). Ces champs restent à `None`. |

Avec la Creators API, le score qualité d'Amazon s'appuie donc sur l'*a priori* du score, avec les alertes « aucun avis client » et « frais de livraison inconnus ». L'app reste honnête sur ces points mais classe moins finement Amazon que les sources qui fournissent des avis. Le `classement_ventes` reste disponible dans `extra` comme indicateur de popularité.

### Limites et quotas
- Pendant les 30 premiers jours : **1 requête par seconde et 8 640 requêtes par jour**.
- Ensuite, le quota dépend du chiffre d'affaires expédié via l'API sur les 30 derniers jours : 1 requête par jour pour chaque 0,05 $, et 1 requête par seconde pour chaque 4 320 $, avec un plafond de 10 requêtes par seconde. Au-delà, l'API répond 429.
- Une recherche renvoie 10 résultats par page, sur 10 pages au maximum.

### Conditions d'utilisation (contrat Partenaires et licence Creators API)
- Les données servent uniquement à **renvoyer du trafic vers Amazon** par les liens affiliés. Revendre les données ou les utiliser à d'autres fins est interdit.
- Les prix doivent être **à jour**. La règle historique est de les rafraîchir en moins de 24 h et d'afficher l'heure de mise à jour (« prix au JJ/MM HH:MM, sujet à modification »).
- La mention suivante est obligatoire : « En tant que Partenaire Amazon, je réalise un bénéfice sur les achats remplissant les conditions requises. »
- Il est interdit de scraper amazon.fr en plus de l'API.

## Option payante (désactivée par défaut) : Rainforest API

Ce fournisseur n'est **jamais** utilisé sans `AMAZON_FOURNISSEUR=rainforest`. Il est contraire à l'exigence « tout gratuit » et n'est gardé que comme solution de secours documentée.
- **Coût.** L'essai offre 100 requêtes gratuites, puis les forfaits commencent à 15 $/mois pour 500 requêtes et à 59 $/mois pour 10 000 requêtes. Une recherche consomme 1 crédit.
- **Variables.** `RAINFOREST_API_KEY` est obligatoire. `AMAZON_PARTNER_TAG` est optionnel : il transforme les liens en `https://www.amazon.fr/dp/<ASIN>?tag=...`.
- **Requête.** `GET https://api.rainforestapi.com/request?type=search&amazon_domain=amazon.fr&search_term=…`
- **Données fournies, en plus de la Creators API.** `rating` et `ratings_total`, `recent_sales` (par exemple « 1K+ achetés », converti en `nb_ventes`), la livraison (`delivery`), ainsi que `is_prime` et `sponsored`.
- **Risque juridique.** Rainforest collecte lui-même des pages publiques d'Amazon, sans contrat avec Amazon. Le risque est porté par le fournisseur, et cet accès n'est pas une licence Amazon.

## Autres fournisseurs (non implémentés, tous payants)
- **Keepa** : API officielle à partir d'environ 49 €/mois. Elle fournit l'historique des prix, la note et le nombre d'avis par ASIN, ce qui est idéal pour démasquer les fausses promotions.
- **Canopy API** : environ 100 requêtes gratuites par mois, puis paiement à l'usage. Elle est de même nature que Rainforest.
- **Oxylabs, Bright Data, SerpApi (moteur « amazon »)** : services de scraping payants.

## Pièges
- **Les prix sont ceux d'amazon.fr, pour une livraison en France.** Pour un acheteur en Chine, il faut utiliser un autre marketplace ou une autre source : Amazon a fermé sa place de marché domestique en Chine en 2019.
- **Le prix barré n'est pas fiable.** `WAS_PRICE` et `LIST_PRICE` ne sont pas des engagements de prix, c'est pourquoi le score ignore `prix_barre`.
- **Le tag doit correspondre au marketplace.** Un tag `-21` (France) ne fonctionne pas sur amazon.com.
- **La version de l'identifiant détermine le point d'émission du jeton et le scope.** Les identifiants 2.x utilisent `creatorsapi/default`, les 3.x `creatorsapi::default`.
- **Les noms de paramètres et de ressources sont en lowerCamelCase** (`itemInfo.title`). Les noms PascalCase de PA-API 5 sont rejetés.
- **Une réponse 429 a deux causes possibles** : un dépassement de quota, ou un **accès suspendu faute de ventes**.

## Sources consultées
- Retrait de PA-API 5 : https://affiliate-program.amazon.com/creatorsapi/docs/en-us/paapiv5-deprecation
- Migration : https://affiliate-program.amazon.com/creatorsapi/docs/en-us/migrating-to-creatorsapi-from-paapi
- SearchItems : https://affiliate-program.amazon.com/creatorsapi/docs/en-us/api-reference/operations/search-items
- OffersV2 : https://affiliate-program.amazon.com/creatorsapi/docs/en-us/api-reference/resources/offersV2
- Jetons par région : https://affiliate-program.amazon.com/creatorsapi/docs/en-us/get-started/using-curl
- Quotas : https://affiliate-program.amazon.com/creatorsapi/docs/en-us/concepts/api-rates
- Inscription : https://affiliate-program.amazon.com/creatorsapi/docs/en-us/onboarding/register-for-creators-api
- Rainforest : https://docs.trajectdata.com/rainforestapi/product-data-api/results/search
