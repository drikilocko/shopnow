# Accès gratuit et légal aux produits SHEIN, Amazon, Alibaba.com, AliExpress, Temu et Cdiscount

Recherche faite le 30 décembre 2026, à partir des pages officielles (Awin, Amazon Associates, Kelkoo Group,
Tradedoubler) et de quelques annuaires tiers (affi.io), indiqués comme tels. **Les programmes d'affiliation
changent souvent.** Tout ce qui est marqué « à vérifier » ne peut être confirmé qu'une fois connecté à
l'espace éditeur (la présence d'un flux pour un annonceur donné n'est visible qu'après acceptation).

Règle générale : il n'existe **aucune API publique gratuite et ouverte à tous** pour chercher dans le catalogue de
SHEIN, Temu ou Alibaba.com. Pour obtenir les produits gratuitement et légalement, il faut **être éditeur affilié** :
on reçoit un flux produits (fichier) ou un accès API, et on est payé à la commission ou au clic. Le scraping
(Selenium ou autre) de ces sites est interdit par leurs CGU, et techniquement bloqué (anti-bot). Il n'est pas
retenu ici.

## 1. Tableau de synthèse

| Boutique | Méthode | Gratuit ? | Vrai flux / API produits ? | Délai d'accès | Que faire |
|---|---|---|---|---|---|
| **SHEIN** | Awin, programme SHEIN FR (id 15918) | Oui (dépôt Awin de 1 €, remboursé) | **Probable** : la fiche Awin annonce « des flux de produits mis à jour ». À confirmer dans Create-a-Feed après acceptation | Compte Awin : 1 à 5 jours. Programme : 1 à 7 jours, sans garantie | S'inscrire sur Awin, postuler à SHEIN FR, puis Create-a-Feed |
| SHEIN | Admitad, FlexOffers, Indoleads, BlueAff… | Oui | Non documenté publiquement | Quelques jours | Plan B si Awin refuse |
| SHEIN | Portail affilié SHEIN (shein.com) | Oui | **Non** : liens et codes seulement, pas d'API ni de flux | — | Inutile pour les données |
| **Amazon.fr** | Creators API (Partenaires Amazon) | Oui | **Oui** (API de recherche officielle) | **Bloqué** tant qu'il n'y a pas eu de ventes : 3 ventes qualifiées en 180 jours pour l'acceptation, puis 10 ventes sur 30 jours glissants pour l'API | S'inscrire maintenant, mettre des liens de recherche affiliés, attendre les ventes |
| Amazon.fr | Kelkoo Group (API éditeurs) | Oui (Kelkoo paie au clic) | Oui, si Amazon diffuse des offres FR sur Kelkoo : **à vérifier** | Formulaire, revue, contrat : 1 à 3 semaines | Candidater à Kelkoo |
| Amazon.fr | Flux fichier pour comparateurs | — | **N'existe pas** pour un nouvel éditeur | — | — |
| **Alibaba.com** | Awin : Alibaba US (17940), APAC (17945), autre (17942) | Oui | **Probable** : « Data feeds and creative assets » sur les fiches Awin. À confirmer | 1 à 7 jours | Postuler sur Awin au programme Alibaba ouvert à la France |
| Alibaba.com | ads.alibaba.com (programme direct) | Oui | Liens, CPS ; flux annoncé par des annuaires tiers, non documenté | Environ 3 jours selon des sources tierces | Plan B |
| Alibaba.com | Open Platform (openapi.alibaba.com) | Oui si accepté | API acheteur réservée aux partenaires approuvés | Long, sur dossier d'entreprise | Plus tard |
| **AliExpress** | AliExpress Portals, API affiliée (déjà codée) | Oui | **Oui** (`aliexpress.affiliate.product.query`) | 1 à 3 jours | Créer l'app sur portals.aliexpress.com et l'Open Platform, puis renseigner les variables `ALIEXPRESS_*` |
| AliExpress | Awin, AliExpress FR (26009) | Oui | **Oui, partiel** : la fiche annonce un « flux produits spécial Superdeals » | 1 à 7 jours | Postuler, importer le flux |
| AliExpress | Admitad | Oui | Oui : rubrique « Product feeds » (XML, CSV, Google Merchant) | Quelques jours | Plan B ou complément |
| **Temu** | Awin (TEMU FR), Admitad, BlueAff, programme Temu direct | Oui | **Non** : aucune fiche ne mentionne de flux. Les programmes visent les sites de cashback, de codes promo et les influenceurs | 3 à 7 jours | Postuler pour les liens affiliés et **demander** un flux au chargé de compte. Ne pas compter dessus |
| **Cdiscount** | Awin, Cdiscount FR (6948) | Oui | Pas mentionné sur la fiche, **à vérifier** dans Create-a-Feed (Cdiscount a historiquement fourni un flux sur Awin) | 1 à 7 jours | Postuler |
| Cdiscount | Tradedoubler (programme ouvert selon affi.io) | Oui | Tradedoubler a une **Products API de recherche** gratuite pour les éditeurs ; il faut que Cdiscount y publie un flux | 1 à 7 jours | Postuler, puis tester la Products API |
| Cdiscount | Kelkoo Group | Oui | Oui si Cdiscount est diffusé sur Kelkoo FR : à vérifier | 1 à 3 semaines | Candidater à Kelkoo |
| **Multi-boutiques** | **Kelkoo Group Shopping API** | Oui, Kelkoo paie l'éditeur au clic (CPC) | **Oui** : recherche temps réel `/search/offers` et flux complets `/feeds/offers`, pays `fr` | Formulaire, revue, contrat. Le compte est créé par un chargé de compte | **Candidater dès aujourd'hui** |
| Multi-boutiques | Tradedoubler Products API | Oui | Oui : recherche par mot-clé dans les flux des programmes acceptés | 2 minutes pour le compte, puis acceptation par programme | S'inscrire |
| Multi-boutiques | Connexity (Publisher API / exports) | Inconnu, sur candidature | Oui (Catalog API, exports) | Sur candidature | Candidater en complément |
| Multi-boutiques | Idealo, LeDénicheur (PriceRunner/Klarna), Shopping24 | — | Pas d'API éditeur publique gratuite trouvée. Idealo n'a que des API marchands. PriceRunner a une API sur contrat commercial | — | Écarté |
| Multi-boutiques | Données Google Merchant / Google Shopping | — | **Non** : Google ne partage pas les flux marchands. L'API Content est réservée au marchand lui-même | — | Écarté (seuls SerpApi/SearchApi, payants au-delà du quota gratuit) |

## 2. Ordre recommandé (à faire aujourd'hui)

1. **Awin** (un seul compte pour SHEIN FR, AliExpress FR, Alibaba.com, Cdiscount FR, Temu FR). C'est le réseau
   qui couvre le plus de boutiques demandées, et ses flux s'importent déjà tels quels avec `comparateur.flux`.
2. **Kelkoo Group** : c'est la seule API d'offres multi-marchands, gratuite, documentée, avec recherche en temps
   réel pour la France. Elle peut combler Amazon et Cdiscount si ces marchands y sont diffusés.
3. **AliExpress Portals + Open Platform** : l'adaptateur API existe déjà. C'est l'accès le plus rapide à des
   données réelles (1 à 3 jours).
4. **Tradedoubler** : compte en 2 minutes, Products API gratuite. Postuler à Cdiscount.
5. **Partenaires Amazon** : s'inscrire tout de suite, même si l'API ne viendra qu'après les premières ventes.
   Le compteur de 180 jours démarre à l'inscription.
6. **Admitad** : plan B pour SHEIN, AliExpress et Temu si Awin refuse.

Ce qu'il faut préparer **avant** de s'inscrire (tous les réseaux le demandent) :
- une **page publique** qui présente l'app (même une page simple) : nom, description « comparateur de prix et de
  qualité pour la France », capture d'écran, mention « liens affiliés », mentions légales et contact ;
- le **type de promotion** à déclarer : « comparateur de prix / price comparison », « application mobile » ;
- une **adresse e-mail professionnelle** si possible, et l'identité réelle du titulaire (pièce d'identité,
  IBAN pour les paiements) ;
- pour Kelkoo, qui paie sur **facture** : un statut de **micro-entrepreneur** (SIRET) ou une société. Inscription
  gratuite sur autoentrepreneur.urssaf.fr.

## 3. SHEIN

**Ce qui existe vraiment.** SHEIN n'a pas d'API produits pour les affiliés. Son « Open Platform » est réservée
aux vendeurs. Le portail affilié SHEIN ne donne que des liens et des codes. La seule voie gratuite pour obtenir des
**données** est le flux Awin du programme SHEIN FR : sa fiche annonce « Des flux de produits mis à jour ». Le
nombre de produits du flux n'est pas indiqué.

| | |
|---|---|
| Programme | SHEIN FR sur Awin, id annonceur **15918** (UK 15919, US 15920) |
| Qui peut s'inscrire | Particulier majeur ou entreprise (conditions éditeur Awin AG pour un résident de l'UE) |
| Délai | Compte Awin : quelques jours. Programme : 1 à 7 jours, acceptation non garantie |
| Format du flux | Awin Create-a-Feed : CSV ou XML, gzip, colonnes Awin standard (`aw_deep_link`, `product_name`, `search_price`, `merchant_image_url`…) |
| Fraîcheur | Quotidienne en général (selon le marchand) |
| Coût | Gratuit. Awin prend un dépôt de vérification de 1 €, remboursé avec le premier paiement |
| Contraintes | Pas d'enchère sur les mots « SHEIN » ou « Sheinside ». Pas de pop-up ni de trafic incité. Pas d'URL d'affichage www.shein.com. Les comparateurs ne sont ni cités, ni interdits. Fenêtre de 30 jours (la fiche indique aussi « cookie de 1 jour » : elle se contredit) |

**Étapes**
1. Créer le compte éditeur : https://ui.awin.com/user-signup?setLocale=fr_FR. Région principale France, type
   « Comparateur de prix » et « Application mobile ». Déclarer l'URL de la page de présentation.
2. Payer le dépôt de 1 € s'il est demandé, puis attendre la validation.
3. Ouvrir https://ui.awin.com/merchant-profile/15918 et cliquer sur « Rejoindre le programme ». Dans le message,
   écrire : « Comparateur prix/qualité France, chaque produit affiché renvoie vers la fiche SHEIN via votre
   deeplink, pas de SEA sur la marque, pas de cashback. »
4. Une fois accepté : **Outils > Create-a-Feed**. Si SHEIN FR apparaît dans la liste, cocher SHEIN, format CSV,
   compression gzip, puis copier l'URL et lancer :
   `python -m comparateur.flux importer "https://productdata.awin.com/datafeed/download/apikey/<CLÉ>/language/fr/fid/<FID_SHEIN>/columns/.../format/csv/delimiter/%2C/compression/gzip/" --reseau awin`
   puis l'ajouter à `FLUX_URLS` dans `.env`.
5. **Si SHEIN n'apparaît pas dans Create-a-Feed**, c'est qu'il n'y a pas de flux pour la France. Il faut alors
   écrire au chargé de compte du programme (bouton de contact sur la fiche) pour demander un flux produits, ou
   essayer les programmes SHEIN d'Admitad, Indoleads ou FlexOffers (listés comme ouverts par affi.io).
   Le flux n'est pas publiquement confirmé : il ne faut pas promettre SHEIN aux utilisateurs avant ce point.

Sources : [annonce Awin](https://www.awin.com/gb/news-and-events/awin-news/shein-affiliate-programme-now-live-awin),
[fiche SHEIN FR](https://ui.awin.com/merchant-profile/15918), [FAQ affilié SHEIN](https://m.shein.com/eur/ark/6424),
[liste des réseaux (tiers)](https://affi.io/m/shein),
[Create-a-Feed](https://help.awin.com/developers/docs/downloading-feeds-using-create-a-feed).

## 4. Amazon.fr

**Ce qui existe vraiment.**
- **Creators API** (elle remplace PA-API 5, retirée en 2026) : gratuite et officielle. Elle renvoie titre, prix,
  images et lien affilié via `SearchItems` et `GetItems`. **Conditions** : un compte Partenaires **définitivement
  accepté**, ce qui demande au moins 3 ventes qualifiées dans les 180 premiers jours, les achats personnels ne
  comptant pas. La documentation de la Creators API exige ensuite « au moins 10 ventes qualifiées sur les
  30 derniers jours ». Seul le titulaire principal du compte peut s'inscrire.
- **Aucun flux fichier gratuit** n'est fourni aux éditeurs ou aux comparateurs. La politique mentionne des
  « Data Feeds », mais seulement sur accord spécial.
- **Kelkoo** cite Amazon parmi ses marchands. Il faut vérifier sur `/feeds/merchants?country=fr` qu'Amazon y
  diffuse bien des offres françaises.

**Règles à respecter pour un comparateur** (politique du programme) : le prix vient obligatoirement de l'API. Il
faut afficher la date et l'heure à côté du prix, avec la mention « susceptible de changer », si le
rafraîchissement est moins fréquent qu'une fois par heure. Le cache est limité à 24 h (les images ne se stockent
pas : on garde seulement leur URL, au plus 24 h). Chaque élément doit renvoyer vers la page Amazon. L'API doit
servir principalement à générer des ventes sur Amazon. Pour une app mobile, il faut un accord exprès, ou une app
publiée et gratuite sur Google Play ou l'App Store, qui n'affiche pas les pages Amazon dans une WebView.
L'entraînement d'IA sur ces données est interdit.

**Étapes**
1. S'inscrire sur https://partenaires.amazon.fr/ et déclarer la page de l'app. Le tag se termine par `-21`.
2. En attendant l'API, afficher un bouton « Voir sur Amazon » avec un lien de recherche affilié
   `https://www.amazon.fr/s?k=<requête>&tag=<tag-21>`. C'est autorisé, sans données produit.
3. Après les 3 ventes et l'acceptation définitive : **Outils > Creators API > Create Application**, puis renseigner
   `AMAZON_CREDENTIAL_ID`, `AMAZON_CREDENTIAL_SECRET`, `AMAZON_CREDENTIAL_VERSION` (3.2 pour l'Europe),
   `AMAZON_PARTNER_TAG` et `AMAZON_MARKETPLACE=www.amazon.fr` (voir `docs/sources/amazon.md`).
4. En parallèle, Kelkoo (section 9).

Sources : [Creators API, introduction](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/introduction),
[inscription Creators API](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/onboarding/register-for-creators-api),
[examen de la candidature (3 ventes en 180 jours)](https://affiliate-program.amazon.com/help/node/topic/G8TW5AE9XL2VX9VM),
[politiques du programme](https://affiliate-program.amazon.com/help/operating/policies).

## 5. Alibaba.com (B2B)

**Ce qui existe vraiment.** Alibaba.com a plusieurs programmes sur Awin : Alibaba US (17940) et Alibaba APAC
(17945), plus un autre (17942). Leurs fiches annoncent « Data feeds and creative assets ». La commission va de
2,59 à 6,91 % sous 5 000 $ de commande, avec un forfait de 86 à 345 $ au-delà. L'attribution dure 60 jours. La
France n'est pas dans la liste des pays exclus (Chine continentale, Inde, Russie, Nigeria, Ukraine…).
L'**Open Platform** (API acheteur) reste réservée aux partenaires approuvés sur dossier d'entreprise.

| | |
|---|---|
| Qui | Particulier ou entreprise (compte Awin) |
| Flux | Annoncé, format Awin, **contenu à vérifier** : sur un catalogue B2B, c'est souvent une sélection |
| Contraintes | Pas de pop-up ni de détournement de cookie, pas d'enchère sur la marque, pas de produits interdits. Seules les commandes « Trade Completed », payées sous 180 jours, sont commissionnées |

**Étapes**
1. Avec le compte Awin de la section 3, postuler à https://ui.awin.com/merchant-profile/17945 (APAC, global) et
   à https://ui.awin.com/merchant-profile/17940 (US). Le programme accepté dépend de la région de l'éditeur.
2. Create-a-Feed, puis importer le flux comme pour SHEIN (`--reseau awin`).
3. Plan B : le programme direct sur https://ads.alibaba.com (CPS, liens profonds). Le flux y est mentionné par
   des annuaires tiers seulement.
4. En attendant, la source `alibaba` actuelle (SearchApi) reste limitée à son quota gratuit.

Sources : [fiche Awin APAC](https://ui.awin.com/merchant-profile/17945?setLocale=en_US),
[fiche Awin US](https://ui.awin.com/merchant-profile/17940?setLocale=en_GB),
[annonce Awin](https://awin.com/gb/news-and-events/awin-news/alibaba-affiliate-program).

## 6. AliExpress

**Ce qui existe vraiment.** Trois voies gratuites, cumulables :
1. **API affiliée AliExpress** (`aliexpress.affiliate.product.query`), déjà codée dans `sources/aliexpress.py`.
   Recherche par mot-clé, avec pays de livraison, devise et langue. C'est la voie la plus rapide vers des données
   réelles.
2. **Awin AliExpress FR (26009)** : la fiche annonce un « flux produits spécial Superdeals », ce n'est donc pas le
   catalogue entier. Commission de 2,6 à 8 % selon la catégorie, attribution de 30 jours. Les promotions affichées
   doivent venir de l'équipe affiliation AliExpress FR.
3. **Admitad** : rubrique « Product feeds » du programme (XML, CSV ou Google Merchant), plus une sélection
   « Hot Products » téléchargeable entière, avec un SubID ajouté aux liens.

**Étapes**
1. Créer le compte affilié sur https://portals.aliexpress.com, puis l'application (App Key, App Secret) sur
   l'Open Platform AliExpress, et récupérer le *tracking ID*.
2. Renseigner dans `.env` : `ALIEXPRESS_APP_KEY`, `ALIEXPRESS_APP_SECRET`, `ALIEXPRESS_TRACKING_ID`,
   `ALIEXPRESS_PAYS=FR`, `ALIEXPRESS_DEVISE=EUR`, `ALIEXPRESS_LANGUE=FR`.
3. En complément, postuler à https://ui.awin.com/merchant-profile/26009 et importer le flux Superdeals avec
   `comparateur.flux`.
4. Vérifier qu'un produit est commissionné avec https://portals.aliexpress.com/linkchecker.htm (certaines
   boutiques ne rapportent rien).

Sources : [fiche Awin AliExpress FR](https://ui.awin.com/merchant-profile/26009),
[flux Admitad Hot Products](https://admitad.useresponse.com/knowledge-base/article/hot-products-in-aliexpress-programs_6),
[blog Admitad sur les flux XML AliExpress](https://blog.admitad.com/us/aliexpress-meets-publishers-in-admitad-office/).

## 7. Temu

**Ce qui existe vraiment.** Temu a des programmes sur Awin (TEMU FR, UK 118231, SE 118247…), Admitad, BlueAff et
Kwanko (fermé), plus son programme direct (temu.com/fr/affiliate_recruit.html), qui fonctionne comme un
parrainage. **Aucune fiche ne mentionne de flux produits.** Les programmes Awin visent « cashback, codes promo,
influenceurs, éditoriaux ». Il faut promouvoir « uniquement les offres fournies par Temu », sans enchère sur la
marque. L'attribution dure 1 jour sur UK et SE. L'**Open Platform** de Temu est réservée aux vendeurs.

**Conclusion honnête :** il n'y a pas aujourd'hui de moyen gratuit, documenté et légal d'obtenir le catalogue Temu.
On peut seulement :
1. postuler à TEMU FR sur Awin (fiche https://ui.awin.com/merchant-profile/118249, à confirmer dans l'annuaire Awin)
   et **demander par écrit** un flux produits au chargé de compte. Une réponse écrite positive est la seule
   garantie ;
2. en attendant, afficher un lien de recherche affilié Temu (« Chercher sur Temu ») sans prix, plutôt que de faux
   résultats.

Sources : [fiche Awin TEMU UK](https://ui.awin.com/merchant-profile/118231),
[fiche Awin TEMU SE](https://ui.awin.com/merchant-profile/118247),
[programme Temu FR](https://www.temu.com/fr/affiliate_recruit.html), [annuaire (tiers)](https://affi.io/m/temu-fr).

## 8. Cdiscount

**Ce qui existe vraiment.** Cdiscount FR sur Awin (6948) : commission jusqu'à 8 % selon les paliers, attribution
de 7 jours. Il faut n'utiliser que les liens de l'interface (générateur de deeplinks, sans « # »). Google Shopping
et l'enchère sur la marque sont interdits, ainsi que les automates qui simulent un humain. La fiche parle des
comparateurs comme d'éditeurs normaux. **Le flux n'est pas mentionné** : il faut vérifier dans Create-a-Feed après
acceptation. Cdiscount est aussi ouvert chez **Tradedoubler** et chez Plebicom (selon affi.io).

**Étapes**
1. Awin : postuler à https://ui.awin.com/merchant-profile/6948, puis Create-a-Feed et
   `python -m comparateur.flux importer "<url>" --reseau awin`.
2. Tradedoubler : créer un compte éditeur (https://www.tradedoubler.com/fr/), postuler à Cdiscount, puis
   **Account > Manage tokens**, jeton du système « PRODUCTS ». Recherche directe :
   `GET http://api.tradedoubler.com/1.0/products.json;q=<mot-clé>;fid=<id_flux>?token=<jeton>`
   (paramètres `q`, `fid` obligatoire, `minPrice`, `maxPrice`, `brand`, `ean`, `pageSize`, au plus 1 000 produits
   par recherche). La réponse contient le nom, le prix, l'URL produit, l'image, la disponibilité, la marque et le
   nom du programme. Si l'interface fournit une URL de téléchargement du flux complet, elle s'importe avec
   `--reseau tradedoubler`.
3. Kelkoo (section 9), si Cdiscount y est diffusé.

Sources : [fiche Awin Cdiscount FR](https://ui.awin.com/merchant-profile/6948),
[Tradedoubler Products API](https://dev.tradedoubler.com/products/publisher), [annuaire (tiers)](https://affi.io/m/cdiscount).

## 9. API d'offres multi-marchands pour éditeurs : Kelkoo Group (la piste la plus sérieuse)

**Ce que c'est.** Kelkoo Group est un réseau de comparaison qui revend des clics à plus de 10 000 marchands, sur
29 à 39 pays selon les pages, dont la France. Un éditeur (notre app) reçoit les offres par API et est **payé au
clic** (CPC dynamique). L'éditeur ne paie rien : c'est gratuit, et même rémunérateur. Amazon fait partie des
clients cités par Kelkoo. Les exemples de la documentation montrent des marchands FR comme Fnac, Darty et
Boulanger. La présence de Cdiscount, Amazon FR et AliExpress est **à vérifier** avec `/feeds/merchants?country=fr`.

| | |
|---|---|
| Inscription | Formulaire « Sign up as Publisher » sur https://www.kelkoogroup.com/en/for-publishers/, puis revue par l'équipe et contrat. **Le compte (l'application) est créé par un chargé de compte** : ce n'est pas du libre-service immédiat |
| Qui | Un éditeur avec un site ou une app et un trafic réel. Paiement sur facture mensuelle, donc il faut en pratique un SIRET (micro-entreprise) ou une société. Aucun seuil de trafic minimum publié |
| Coût | Gratuit pour l'éditeur |
| Contraintes | Ne pas masquer l'URL de redirection kelkoogroup.net. Pas d'iframe. Pas de diffusion sur Google ou Bing Shopping. Pas de pop-up. Pas de trafic automatisé (DataDome). Le pays de l'utilisateur doit correspondre à celui du marchand (trafic hors France rejeté). Le jeton ne doit jamais aller dans le JavaScript client : il faut un appel côté serveur. Respecter `forbiddenTrafficTypes` pour chaque marchand |

**Détails techniques (pour commander un adaptateur)**
- Base : `https://api.kelkoogroup.net/publisher/shopping/v2`
- Authentification : `Authorization: Bearer <JWT>`. Le jeton se génère dans le Publisher Center
  (publisher.kelkoo.com, **Settings > API credentials**).
- Recherche temps réel : `GET /search/offers?country=fr&query=aspirateur%20sans%20fil&pageSize=20`
  (`pageSize` de 1 à 99, `page` avec page × pageSize ≤ 500). Options : `sortBy=price&sortDirection=asc`,
  `fieldsAlias=minimal|all`, `additionalFields=...`, `filterBy=merchantId:...`, `facets=merchantId,price`,
  `topOffers=1..499`, `publisherSubId`, `publisherClickId`, `originReferer`. Le débit est limité (réponse 429 au-delà).
- Réponse JSON : `{"offers":[{ "offerId", "title", "price", "currency", "images":[{"url","zoomUrl"}], "goUrl",
  "offerUrl":{"landingUrl"}, "merchant":{"id","name","logoUrl","websiteId"}, "deliveryCost",
  "availabilityStatus", "brand":{"id","name"}, "code":{"ean","sku","mpn","gtin"} }], "meta":{…}}`.
  Le lien à afficher est **`goUrl`**, le lien rémunéré.
- Flux complets : `GET /feeds/offers?country=fr` (option `&merchantId=…`, `&categoryId=…` ou
  `&part=1&numberOfParts=8`), avec l'en-tête **`Accept-Encoding: gzip` obligatoire** (sinon erreur 406). Le
  résultat est en JSON gzip, avec le même modèle que la recherche. À télécharger au moins 1 fois par jour et au
  plus 5 fois. Liste des marchands : `GET /feeds/merchants?country=fr&format=json|xml|csv` (champs `id`, `name`,
  `url`, `logoUrl`, `deliveryCountries`, `forbiddenTrafficTypes`, `merchantEstimatedCpc`…).
- `comparateur.flux` ne sait **pas** encore lire ce flux : il faut l'en-tête Bearer et le format JSON. Il faut un
  petit adaptateur, ou une source temps réel `kelkoo`.

**Étapes**
1. Préparer la page publique de l'app et le SIRET.
2. Remplir le formulaire éditeur Kelkoo. Indiquer : comparateur prix/qualité, France, app mobile et web,
   intégration par API côté serveur, trafic estimé.
3. Une fois le compte ouvert : Publisher Center > Settings > API credentials > créer le jeton, à mettre dans
   `.env` sous `KELKOO_TOKEN=...` (variable à créer avec l'adaptateur).

Sources : [Kelkoo pour les éditeurs](https://www.kelkoogroup.com/en/for-publishers/),
[documentation](https://docs.kelkoogroup.com/for-publishers),
[requête de recherche](https://docs.kelkoogroup.com/for-publishers/shopping-api-search/search-offers/offer-search-request),
[modèle d'offre](https://docs.kelkoogroup.com/for-publishers/shopping-api-search/search-offers/offer-search-model),
[authentification JWT](https://docs.kelkoogroup.com/for-publishers/quick-starts/how-to-use-jwt-authentication-in-a-shopping-api-or-reporting-api-request),
[exemples de flux](https://docs.kelkoogroup.com/for-publishers/guides/feeds/feeds-code-samples),
[flux marchands](https://docs.kelkoogroup.com/for-publishers/shopping-api-feeds/feeds-merchants),
[règles de trafic](https://docs.kelkoogroup.com/for-publishers/quick-starts/traffic-guidelines),
[Publisher Center](https://docs.kelkoogroup.com/for-publishers/publisher-center).

### Autres « API d'offres » étudiées
- **Tradedoubler Products API** : gratuite pour les éditeurs. Elle couvre uniquement les programmes acceptés
  (voir section 8).
- **Connexity** (Publisher API, Catalog API, exports « Product Key Feed » avec ID éditeur et clé) : l'accès se fait
  sur candidature, sans tarif publié. Le service est orienté vers les CSS Google et Microsoft Shopping. À tenter en
  complément : https://pubresources.connexity.com/hc/en-us/sections/360005023258-API-HTTP-Data-Feeds
- **Shopping24 (s24)** : il existe une API de recherche produits (https://developer.s24.com/api/search/), mais
  surtout pour le marché allemand, avec des partenaires sous contrat.
- **Idealo** : uniquement des API marchands (PWS 2.0), pas d'API éditeur. **PriceRunner / LeDénicheur (Klarna)** :
  API sur contrat commercial (https://www.pricerunner.com/register/api), pas gratuite a priori.
- **Google** : ne partage pas les données Merchant Center.

## 10. Règles communes d'affichage (tous programmes)

- N'utiliser que le lien affilié fourni (`aw_deep_link`, `goUrl`, deeplink du réseau), sans le modifier ni le
  masquer.
- Afficher « Prix indicatif, mis à jour le … », et rafraîchir au moins une fois par jour (Amazon : 24 h au plus).
- Mentionner « liens affiliés » dans l'app (loi n° 2023-451) et expliquer le classement (article L111-7 du Code de
  la consommation).
- Utiliser l'**image du flux ou de l'API** (`merchant_image_url`, `images[0].url`, image Creators API) : c'est la
  photo de la boutique elle-même. Elle correspond donc toujours au produit, ce qui règle le problème des photos
  d'illustration.
- Pas de scraping, pas de clics automatisés, pas d'enchère sur les marques, pas de Google Shopping avec ces offres.
