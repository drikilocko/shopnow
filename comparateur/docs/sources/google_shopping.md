# Source : Google Shopping (via SerpApi)

Fichier : `comparateur/sources/google_shopping.py`. Tests : `python -m unittest comparateur.tests.test_google_shopping -v`.

## Ce que ça couvre

C'est l'agrégateur « une seule clé, beaucoup de boutiques ». Google Shopping liste les offres des
marchands inscrits sur Google Merchant Center. En France, on y trouve SHEIN, Temu, Amazon.fr,
AliExpress, Cdiscount, Fnac, Darty, Boulanger, Leclerc, Decathlon, Zalando, Rakuten et des milliers
de petites boutiques. **SerpApi** lance la recherche Google à notre place et renvoie le résultat en JSON.
C'est un service sous licence et payant, qui gère lui-même les proxys et les captchas.

Il n'y a pas d'Alibaba.com (B2B), et la couverture de Temu et SHEIN dépend de ce que ces marchands envoient à Google.

## Clé et configuration

1. Créer un compte : https://serpapi.com/users/sign_up (e-mail et téléphone à vérifier).
2. Copier la clé « Private API Key » depuis https://serpapi.com/manage-api-key.
3. Variables d'environnement :

| Variable | Obligatoire | Défaut | Rôle |
|---|---|---|---|
| `SERPAPI_KEY` | oui | — | clé SerpApi (ne jamais la committer) |
| `SERPAPI_GL` | non | `fr` | pays Google |
| `SERPAPI_HL` | non | `fr` | langue |
| `SERPAPI_LOCATION` | non | — | ville précise, ex. `Paris, France` |

**Cameroun** : Google Shopping n'est pas proposé au Cameroun (le pays ne fait pas partie des pays
Shopping de Google Merchant Center). Avec `gl=cm`, les résultats sont vides ou sans intérêt. On
interroge donc la **France** par défaut : les prix sont en **EUR** (parité fixe avec le XAF) et les
frais de livraison sont ceux **vers la France**, pas vers Douala ou Yaoundé. Il faut l'afficher
(transitaire ou groupage à prévoir).

## Coût (tarifs publics SerpApi, décembre 2026)

| Offre | Prix / mois | Recherches / mois | Débit / heure | Coût pour 1 000 recherches |
|---|---|---|---|---|
| Free | 0 $ | 250 | 50 | — |
| Starter | 25 $ | 1 000 | 200 | 25 $ |
| Developer | 75 $ | 5 000 | 1 000 | 15 $ |
| Production | 150 $ | 15 000 | 3 000 | 10 $ |
| Big Data | 275 $ | 30 000 | 6 000 | 9,2 $ |
| Searcher | 725 $ | 100 000 | 20 000 | 7,3 $ |

Seules les recherches réussies sont décomptées. Les erreurs et les réponses en cache (même requête
dans l'heure) sont gratuites. **Une recherche utilisateur = 1 crédit** (environ 40 produits).
Pour le MVP, l'offre gratuite suffit aux démos. Il faut ajouter un cache local des requêtes avant toute ouverture au public.

## Données obtenues (champ SerpApi → `Produit`)

| SerpApi (`shopping_results[]`) | Produit |
|---|---|
| `title` | `titre` |
| `extracted_price` (sinon `price` analysé) | `prix` |
| symbole de `price`, sinon pays `gl` | `devise` |
| `extracted_old_price` / `old_price` | `prix_barre` (ignoré par le score) |
| `delivery` (« Livraison gratuite », « +3,99 € de frais de livraison », « Free delivery over $35 ») | `frais_livraison` (0 = gratuit, None = inconnu) |
| `rating`, `reviews` | `note`, `nb_avis` |
| `source` (nom de la boutique) | `vendeur` et `extra["boutique"]` |
| `serpapi_thumbnail` / `thumbnail` | `image` |
| `link` (direct boutique, si présent) sinon `product_link` (fiche Google) | `url` |
| `product_id` (sinon `immersive_product_page_token`, sinon hash) | `id` |
| `snippet`, `extensions`, `tag`, `multiple_sources`, `second_hand_condition` | `extra` |

Les mises en page lues sont `shopping_results` (actuelle), `inline_shopping_results` et
`categorized_shopping_results` (anciennes ou variantes). Les doublons sont retirés par `product_id`.

## Limites et pièges

- **Mise en page 2025** : Google a refait Shopping. La page 1 renvoie environ 40 produits, `start` (pagination)
  est ignoré et `num` ne change plus rien. Les liens vont souvent vers une fiche Google (`product_link`)
  et non vers la boutique. L'URL marchand directe demande un appel supplémentaire
  `engine=google_immersive_product` (`extra["api_details"]`), qui coûte **1 crédit de plus**. Le MVP ne le fait pas.
- Le champ `delivery` est du texte libre, dans la langue `hl`. Le parseur gère FR et EN, les seuils
  (« gratuite dès 25 € » vaut 0 seulement si le prix atteint le seuil, sinon c'est inconnu) et « Delivery by Fri » (inconnu).
- Pas de nombre de ventes ni de note vendeur. Les avis sont souvent ceux du produit, agrégés sur
  plusieurs marchands, pas ceux de la boutique.
- `multiple_sources: true` signifie que le prix affiché est le moins cher parmi plusieurs marchands, et `source` peut être l'un d'eux.
- Les prix sont ceux du marché français, TVA incluse. Ils ne reflètent ni les droits de douane ni le fret vers le Cameroun.
- Débit limité (50/h en gratuit) et environ 2 à 5 s par requête : timeout fixé à 30 s.

## Conditions d'utilisation

SerpApi est un service commercial légal. Il assume le « Legal US Shield » pour la collecte des
SERP publiques, et l'usage commercial est autorisé dans ses CGU. Il ne faut pas revendre les données brutes
comme un service SERP concurrent. Les marques et images restent la propriété des marchands : on
affiche une vignette avec un lien vers la boutique, sans republier de catalogue. Il faut citer « résultats Google Shopping ».

## Fournisseurs concurrents (même besoin, ordres de grandeur, à vérifier avant engagement)

| Fournisseur | Produit | Gratuit | Prix indicatif / 1 000 recherches | Remarque |
|---|---|---|---|---|
| **SerpApi** (choisi) | Google Shopping API | 250/mois | 25 $ → ~7 $ selon volume | JSON le plus propre, doc et sandbox |
| **ScrapingDog** | Google Shopping API | ~1 000 crédits à l'essai | ~1 à 3 $ (abonnement dès ~40 $/mois, plusieurs crédits par appel) | beaucoup moins cher, champs proches |
| **SearchApi.io** | engine `google_shopping` | 100 recherches | ~4 $ (offre 40 $/10 000) | API presque identique à SerpApi, migration facile |
| **DataForSEO** | Merchant API – Google Shopping | crédit d'essai ~1 $ | ~1 à 2 $ en file standard (paiement à l'usage, minimum 50 $) | asynchrone (task_post puis task_get), donc moins adapté au temps réel |
| **Oxylabs** | Web Scraper API (google_shopping) | essai 7 jours | ~1 à 1,5 $ (dès ~49 $/mois) | entreprise, résultats parsés |
| **Bright Data** | SERP API | essai | ~1,5 $ (paiement à l'usage) | entreprise, très fiable, onboarding KYC |

Pour réduire les coûts une fois le volume là, SearchApi.io est la piste la plus simple (même schéma JSON) :
il suffirait d'un second fichier source qui réutilise `convertir()`.

## Statut

- Fonctionnel hors ligne : `convertir()` est testé sur un échantillon réaliste (14 tests OK).
- Appel réel : prêt, il ne manque que `SERPAPI_KEY`. Sans clé, la source est automatiquement inactive.
- À faire : cache des requêtes, résolution optionnelle du lien marchand via `google_immersive_product`.
