# Source « Real-Time Product Search » (OpenWeb Ninja)

Fichier : `comparateur/sources/produits_temps_reel.py`. Tests : `python -m unittest comparateur.tests.test_produits_temps_reel -v`.

## Ce que c'est

Une API commerciale (éditeur OpenWeb Ninja, ex-« letscrape » sur RapidAPI) qui renvoie les résultats de
**Google Shopping** sous forme de JSON. Une seule recherche couvre **des milliers de boutiques** : Amazon,
Fnac, Cdiscount, Darty, AliExpress, eBay, Walmart, boutiques de marque, etc. Chaque produit a sa note
moyenne et son nombre d'avis agrégés par Google : idéal pour le score qualité/prix.

C'est un deuxième agrégateur multi-boutiques, complémentaire de `google_shopping` (SerpApi) : si l'un est
en panne ou à court de crédits, l'autre prend le relais.

## Endpoint vérifié (spécification OpenAPI officielle, décembre 2026)

| | Direct (recommandé) | Via RapidAPI |
|---|---|---|
| URL | `https://api.openwebninja.com/realtime-product-search/v2/search` | `https://real-time-product-search.p.rapidapi.com/search-v2` |
| Auth | en-tête `x-api-key` | en-têtes `X-RapidAPI-Key` + `X-RapidAPI-Host: real-time-product-search.p.rapidapi.com` |
| Variable | `OPENWEBNINJA_API_KEY` | `RAPIDAPI_KEY` |

Paramètres de `/search` : `q` (obligatoire), `country` (ISO 3166-1, défaut `us`), `language` (ISO 639-1),
`page`, `limit` (1 à 120, défaut 40), `sort_by` (`BEST_MATCH`, `TOP_RATED`, `LOWEST_PRICE`, `HIGHEST_PRICE`),
`min_price`, `max_price`, `product_condition` (`ANY`/`NEW`/`USED`/`REFURBISHED`), `stores` (liste séparée par
des virgules), `free_shipping`, `free_returns`, `on_sale`.
Autres endpoints utiles plus tard : `/product-offers` (toutes les boutiques d'un produit, 10 par page),
`/product-reviews`, `/product-price-history-v2` (historique de prix : détecte les fausses remises),
`/store-reviews` (fiabilité d'une boutique), `/deals`.

Le chemin RapidAPI peut être changé avec `PRODUITS_TR_RAPIDAPI_CHEMIN` (défaut `/search-v2`) si la
fiche RapidAPI évolue.

## Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `OPENWEBNINJA_API_KEY` | clé directe (prioritaire) | — |
| `RAPIDAPI_KEY` | clé RapidAPI (utilisée si pas de clé directe) | — |
| `PRODUITS_TR_PAYS` | pays des offres | `fr` |
| `PRODUITS_TR_LANGUE` | langue | `fr` |
| `PRODUITS_TR_TRI` | tri | `BEST_MATCH` |
| `PRODUITS_TR_RAPIDAPI_CHEMIN` | chemin RapidAPI | `/search-v2` |

Une seule des deux clés suffit pour activer la source.

## Obtenir une clé

1. Direct : créer un compte sur https://app.openwebninja.com, choisir « Real-Time Product Search »,
   s'abonner au plan gratuit, copier la clé API dans `.env` → `OPENWEBNINJA_API_KEY=...`.
2. Ou RapidAPI : compte sur rapidapi.com, page de l'API « Real-Time Product Search » (fournisseur
   letscrape), « Subscribe » au plan Basic, copier `X-RapidAPI-Key` → `RAPIDAPI_KEY=...`.

## Coût

- Un plan gratuit existe (quelques dizaines à quelques centaines de requêtes par mois selon le canal ;
  **le chiffre exact n'est visible qu'une fois connecté**, non vérifié ici).
- Plans payants mensuels à paliers (ordre de grandeur : quelques dizaines à quelques centaines de dollars
  par mois pour 10 000 à 100 000+ requêtes), dépassement facturé à la requête. Gros volumes : support@openwebninja.com.
- **1 recherche utilisateur = 1 requête** (on ne fait qu'un appel `/search` page 1). Mettre en cache les
  résultats (ex. 6 à 24 h par requête + pays) pour tenir dans le plan gratuit pendant le MVP.

## Couverture pays — Cameroun et Afrique

- `country` accepte n'importe quel code ISO, mais les résultats dépendent de **Google Shopping, qui n'est
  pas ouvert au Cameroun** ni dans la plupart des pays d'Afrique francophone. Avec `country=cm`, attendez-vous
  à une réponse vide ou à des résultats génériques.
- Pays africains où Google Shopping fonctionne (à tester) : Afrique du Sud (`za`), Nigeria (`ng`),
  Kenya (`ke`), Égypte (`eg`), Maroc (`ma`).
- Stratégie MVP pour un utilisateur camerounais : chercher en `fr` (boutiques françaises qui livrent à
  l'international ou via transitaire) et/ou `us`, puis convertir en XAF et ajouter le coût d'acheminement
  (fait par le score, pas par la source).
- La devise n'est pas fournie par l'API : elle est déduite du symbole du prix (`€`, `£`, `FCFA`, `₦`...)
  puis du pays demandé (`$` + `ca` → CAD).

## Données obtenues → `Produit`

| API | Produit |
|---|---|
| `product_title` | `titre` |
| `price` (ou `offer.price`, ou 1re valeur de `typical_price_range`) | `prix` + `devise` déduite |
| `original_price` | `prix_barre` (ignoré s'il n'est pas supérieur au prix) |
| `shipping` (« Livraison gratuite », « +$5.99 delivery ») | `frais_livraison` (0, montant, ou inconnu) ; texte brut dans `extra["livraison_texte"]` |
| `product_rating` / `product_num_reviews` | `note` / `nb_avis` |
| `store_name` | `vendeur` et `extra["boutique"]` |
| `offer.store_rating` (« 4.6/5 ») | `note_vendeur` (0 à 1) |
| `offer.offer_page_url`, sinon `product_page_url` | `url` |
| `product_photos[0]` | `image` |

Les deux formats de réponse sont gérés : v2 (`data.products[]` à plat, actuel) et v1 (`data[]` avec objet `offer`).

## Conditions d'utilisation / légalité

- Fournisseur sous licence commerciale : c'est lui qui collecte, nous consommons une API payée. Pas de
  scraping de notre côté.
- Respecter les CGU OpenWeb Ninja / RapidAPI : pas de revente brute des données, pas de partage de clé.
- Afficher les prix comme « indicatifs, à vérifier chez le marchand » et renvoyer vers la boutique.
- Les images (gstatic) sont servies par Google : les afficher en lien direct, ne pas les stocker.

## Pièges connus

- En v2, `url` pointe souvent vers la page **Google Shopping** du produit et non vers la boutique (le lien
  direct n'apparaît que dans `offer.offer_page_url`, ou via `/product-offers`). Acceptable pour le MVP.
- `shipping` est un texte libre et localisé : beaucoup de valeurs restent « inconnu » (None).
- Les prix sont des textes formatés ; les fourchettes « $50 – $70 » sont ramenées à la borne basse.
- Le `product_id` est une longue chaîne composite : à passer tel quel aux autres endpoints.
- `RAPIDAPI_KEY` est la même clé pour toutes les API d'un compte RapidAPI : si elle est définie pour une
  autre source sans abonnement à celle-ci, cette source répondra 403 (erreur isolée, les autres continuent).
- Latence typique 2 à 6 s : le délai HTTP commun (12 s) suffit, mais à surveiller.

## Statut

- Code + conversion + tests hors ligne : **OK** (9 tests).
- Appel réel : **non testé** faute de clé (aucune clé dans le dépôt). Premier test à faire :
  `OPENWEBNINJA_API_KEY=... python -m comparateur`, recherche « écouteurs bluetooth », pays `fr`.
