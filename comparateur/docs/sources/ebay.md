# Source eBay

**Statut : fonctionnelle (API officielle).** Code : `comparateur/sources/ebay.py`, tests : `comparateur/tests/test_ebay.py`.

## Méthode d'accès

API REST officielle **Buy > Browse**, méthode `GET /buy/browse/v1/item_summary/search`
([doc](https://developer.ebay.com/api-docs/buy/browse/resources/item_summary/methods/search)).

- Authentification OAuth2 **client credentials** (jeton d'application, pas de compte acheteur) :
  `POST https://api.ebay.com/identity/v1/oauth2/token` avec `Authorization: Basic base64(client_id:client_secret)`,
  `grant_type=client_credentials`, `scope=https://api.ebay.com/oauth/api_scope`.
  Le jeton dure environ 2 h (`expires_in` = 7200). Il est gardé en mémoire (protégé par un verrou), renouvelé
  60 s avant son expiration, et redemandé une fois si eBay répond 401.
- Le marketplace se choisit avec l'en-tête `X-EBAY-C-MARKETPLACE-ID` (par défaut `EBAY_FR` ; eBay prend `EBAY_US` si l'en-tête manque).
- En option, l'en-tête `X-EBAY-C-ENDUSERCTX` porte :
  - `contextualLocation=country%3DCM` (encodé URL), qui sert à estimer la livraison et les frais vers le pays de l'acheteur ;
  - `affiliateCampaignId=…` (eBay Partner Network), pour que la réponse contienne `itemAffiliateWebUrl`.
- Sandbox : `https://api.sandbox.ebay.com`, avec les clés Sandbox. Il contient peu d'annonces et des données factices.

## Variables d'environnement

| Variable | Obligatoire | Rôle |
|---|---|---|
| `EBAY_CLIENT_ID` | oui | App ID (Client ID) du keyset |
| `EBAY_CLIENT_SECRET` | oui | Cert ID (Client Secret) |
| `EBAY_SANDBOX` | non | `1` pour utiliser la sandbox |
| `EBAY_MARKETPLACE` | non | `EBAY_FR` (défaut), `EBAY_US`, `EBAY_GB`, `EBAY_DE`… |
| `EBAY_LANGUE` | non | en-tête `Accept-Language`, ex. `fr-BE`, `fr-CA` |
| `EBAY_PAYS_LIVRAISON` | non | code pays ISO de livraison (ex. `CM`), pour les frais et délais |
| `EBAY_CODE_POSTAL` | non | code postal, si le pays en utilise |
| `EBAY_EPN_CAMPAIGN_ID` | non | ID de campagne eBay Partner Network (10 chiffres), donne des liens affiliés |
| `EBAY_EPN_REFERENCE_ID` | non | sous-identifiant EPN (customid) |
| `EBAY_FILTRE` | non | paramètre `filter` brut, ex. `conditions:{NEW}` ou `price:[10..200],priceCurrency:EUR` |

## Obtenir les clés (gratuit, environ 10 minutes)

1. Créer un compte sur https://developer.ebay.com/ (bouton « Join »). Un compte eBay ordinaire suffit.
2. Attendre l'e-mail d'activation du compte développeur (de quelques minutes à 1 jour ouvré).
3. Aller dans **Application Keys** (https://developer.ebay.com/my/keys) et créer un keyset **Production**
   (et un keyset Sandbox si besoin).
4. Pour le keyset Production, eBay exige de choisir comment l'app traite les **notifications de suppression de compte**
   (Marketplace Account Deletion) : fournir une URL de notification, ou déclarer que l'app ne stocke aucune donnée
   d'utilisateur eBay (« exemption »). Le comparateur ne stocke rien : l'exemption convient.
5. Copier l'**App ID** dans `EBAY_CLIENT_ID` et le **Cert ID** dans `EBAY_CLIENT_SECRET`.
6. (Optionnel) S'inscrire à l'eBay Partner Network (https://partnernetwork.ebay.com/) pour toucher des commissions
   et mettre le Campaign ID dans `EBAY_EPN_CAMPAIGN_ID`.

## Coût et quotas

- **Gratuit.**
- Quota par défaut de la Browse API : de l'ordre de **5 000 appels par jour** par application (voir
  [API Call Limits](https://developer.ebay.com/develop/get-started/api-call-limits)). Un relèvement est possible
  après l'« Application Growth Check » d'eBay. L'appel au jeton n'est pas compté dans ce quota, et le cache du jeton évite de le redemander.
- `limit` va de 1 à 200 (50 par défaut). Au plus 10 000 résultats par recherche. `q` est tronqué à 100 caractères.

## Conditions d'utilisation (à respecter à l'affichage)

- [API License Agreement](https://developer.ebay.com/join/api-license-agreement) : les données servent à aider
  l'acheteur à trouver et acheter sur eBay. Le lien doit renvoyer **vers l'annonce eBay** (`itemWebUrl` ou
  `itemAffiliateWebUrl`), sans être réécrit ni masqué.
- Il ne faut pas garder les données plus longtemps que nécessaire. Prix et disponibilité changent : un cache de quelques heures
  au plus, et on ne revend pas les données.
- Attribuer clairement la source (« eBay »), sans laisser croire à un partenariat ou à une approbation par eBay. On n'utilise
  le logo eBay que selon les règles de marque.
- Avec l'EPN, c'est **obligatoirement** `itemAffiliateWebUrl` qui doit être utilisé pour être commissionné. Le code le prend
  en priorité quand il est présent.
- Depuis le 26 septembre 2025, certains développeurs reçoivent un identifiant immuable au lieu du `username` des vendeurs
  américains (Data Handling Compliance). Le nom de vendeur affiché peut donc être un identifiant.

## Données disponibles et correspondance

| Champ eBay | `Produit` |
|---|---|
| `itemId` | `id` |
| `title` (+ préfixe `[Occasion]`, `[Reconditionné]`, `[Pour pièces]`, `[Neuf autre]`) | `titre` |
| `price.value` / `price.currency` (sinon `currentBidPrice`) | `prix` / `devise` |
| `marketingPrice.originalPrice` (gardé seulement s'il est supérieur au prix) | `prix_barre` |
| `shippingOptions[0].shippingCost` | `frais_livraison` (None si le coût est « CALCULATED » sans montant) |
| `shippingOptions[0].maxEstimatedDeliveryDate` | `delai_livraison_jours` (jours à partir de maintenant) |
| `seller.username` | `vendeur` |
| `seller.feedbackPercentage` (chaîne `"99.2"`) / 100 | `note_vendeur` (0 à 1) |
| `image.imageUrl` (sinon `thumbnailImages[0]`) | `image` |
| `itemAffiliateWebUrl` sinon `itemWebUrl` | `url` |
| `condition`, `conditionId`, `buyingOptions`, `seller.feedbackScore`, `topRatedBuyingExperience`, `itemLocation.country`, `marketingPrice.discountPercentage` | `extra` (`etat`, `condition_id`, `occasion` booléen, `formats`, `score_feedback_vendeur`, `top_rated`, `pays_expedition`, `remise_pct`, `lien_affilie`) |

Non disponibles dans les résumés : **note produit et nombre d'avis** (`note` et `nb_avis` restent None), **nombre de ventes**.
La qualité eBay repose donc sur la fiabilité du vendeur. Le score bayésien applique ensuite la note a priori.

## Pièges connus

- Par défaut, seules les annonces « Achat immédiat » (`FIXED_PRICE`) sont renvoyées. Les enchères pures demandent
  `EBAY_FILTRE=buyingOptions:{AUCTION}`.
- Sans `EBAY_PAYS_LIVRAISON`, les frais de port sont calculés pour le pays du marketplace (France pour EBAY_FR), pas pour
  l'Afrique centrale. Avec `CM`, beaucoup d'annonces ne livrent pas : elles reviennent sans `shippingCost` ou ne reviennent pas.
- Les frais de livraison dans une autre devise que le prix sont ignorés (None) plutôt que mal additionnés.
- Les annonces d'occasion ou reconditionnées sont souvent beaucoup moins chères. Le préfixe de titre et `extra["occasion"]` servent à
  les signaler, et l'interface ou le score peut les pénaliser ou les filtrer (`EBAY_FILTRE=conditions:{NEW}`).
- `marketingPrice` n'apparaît que pour les remises vendeur. Ne jamais l'utiliser dans le score (fausses remises).
- `offset` doit valoir 0 ou un multiple de `limit`.
- La sandbox a très peu de données : tester en production avec un petit `limit`.
