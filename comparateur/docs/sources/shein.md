# Source SHEIN

Statut : **implémentée** (`comparateur/sources/shein.py`). Elle a été testée hors ligne sur un échantillon qui suit la structure documentée par SearchApi.io. Aucun appel réel n'a encore été fait avec une clé.

## Le constat

SHEIN **n'a pas d'API publique de recherche de produits** côté acheteur.

| Piste | Ce qui existe vraiment | Utilisable pour la recherche ? |
|---|---|---|
| **SHEIN Open Platform** (open.sheincorp.com) | C'est une API réservée aux **vendeurs** : publication de produits, gestion des commandes et du stock. Des outils comme AfterShip Feed s'y connectent pour pousser *leurs* produits. | **Non.** Elle ne permet pas d'interroger le catalogue public. |
| **Programme d'affiliation SHEIN** (Awin US/UK/FR, et selon les pays Admitad, Involve Asia, CJ…) | La commission est d'environ 10 %, avec un cookie de 30 jours. On obtient des liens profonds (deeplinks) via le générateur du réseau. Un flux produits (catalogue CSV/XML) *peut* exister dans Awin si l'annonceur le publie : c'est à vérifier une fois accepté. | Pas de recherche en temps réel. Un flux, s'il existe, devrait être importé en base locale. C'est la piste **la plus propre juridiquement** et la seule qui **rapporte de l'argent**. |
| **SearchApi.io, moteur `shein_search`** | Une API REST documentée qui renvoie un JSON structuré : prix, prix barré, note, avis, ventes, images, lien. | **Oui. C'est le fournisseur choisi.** |
| **Acteurs Apify** (scraper-engine, scraplify, khadinakbar, hypebridge…) | Ce sont des acteurs communautaires, lancés sur *votre* compte Apify. Le schéma de sortie diffère d'un acteur à l'autre. | Oui, en **option expérimentale** (`SHEIN_FOURNISSEUR=apify`). |
| **Oxylabs Web Scraper API** (`source: shein_search`) | Le contenu de la page est renvoyé, mais aucun format analysé n'est documenté pour SHEIN. | Possible, mais il faudrait analyser le HTML nous-mêmes. Écartée pour le MVP. |
| **RapidAPI « SHEIN unofficial »** | Plusieurs fournisseurs anonymes existent ; leur fiabilité et leur durée de vie sont variables. | Non retenue : provenance trop opaque. |
| **Google Shopping** (agent SerpApi) | Les articles SHEIN y apparaissent déjà, avec un prix et parfois une note. | C'est un complément gratuit (déjà couvert par `google_shopping`). |

## Choix : SearchApi.io

Les raisons de ce choix :
- l'inscription prend 2 minutes, **sans carte bancaire** et avec **100 recherches gratuites** ;
- le JSON est documenté et stable, avec des champs `extracted_*` déjà numériques ;
- une seule clé peut servir à d'autres moteurs du même fournisseur (Google Shopping, Amazon…).

### Inscription
1. Créer un compte sur https://www.searchapi.io/signup.
2. Copier la clé API depuis le tableau de bord.
3. Dans `.env` : `SEARCHAPI_API_KEY=...`, puis relancer `python -m comparateur`.

### Variables d'environnement
| Variable | Rôle | Défaut |
|---|---|---|
| `SHEIN_FOURNISSEUR` | `searchapi` ou `apify` | `searchapi` |
| `SEARCHAPI_API_KEY` | Clé SearchApi (obligatoire si `searchapi`) | — |
| `SHEIN_DOMAINE` | Boutique régionale, ex. `fr.shein.com`, `us.shein.com` | `us.shein.com` |
| `SHEIN_DEVISE` | Paramètre `currency` (ex. `EUR`) | celle du domaine |
| `SHEIN_TRI` | `recommended`, `top_rated`, `most_popular`, `new_arrivals`, `price_low_to_high`, `price_high_to_low` | `recommended` |
| `APIFY_TOKEN` | Jeton Apify (obligatoire si `apify`) | — |
| `SHEIN_APIFY_ACTEUR` | Identifiant de l'acteur (`auteur~nom`) | `scraper-engine~shein-search-products-scraper` |
| `SHEIN_APIFY_ENTREE` | Entrée JSON de l'acteur, avec `{requete}` et `{limite}` | ensemble de clés courantes |

Requête envoyée : `GET https://www.searchapi.io/api/v1/search?engine=shein_search&q=...&shein_domain=...`, avec l'en-tête `Authorization: Bearer <clé>`.

### Coût (tarifs relevés en décembre 2026)
- Essai : 100 recherches gratuites.
- Developer : 40 $/mois pour 10 000 recherches (4 $ les 1 000).
- Production : 100 $/mois pour 35 000 recherches.
- Au-delà, le prix descend jusqu'à environ 1 $ les 1 000.
- Une recherche dans l'app correspond à 1 crédit (page 1 uniquement).
- Apify : environ 5 $ de crédit gratuit par mois. Les acteurs SHEIN coûtent en général 1 à 40 $ les 1 000 produits, et la réponse prend plusieurs secondes à plusieurs dizaines de secondes.

## Données récupérées (correspondance)
| Produit | SearchApi |
|---|---|
| `id` | `product_id` |
| `titre` | `title` |
| `prix` / `devise` | `extracted_price` + `search_information.currency` (repli sur `extracted_price_usd` en USD) |
| `prix_barre` | `extracted_original_price`, ignoré s'il est ≤ au prix |
| `note` (/5) | `rating` |
| `nb_avis` | `reviews` |
| `nb_ventes` | `extracted_recent_sales` (approximatif : « 2.2k+ sold ») |
| `image` | `thumbnail` ou `images[0]` |
| `url` | `link` |
| `vendeur` | « SHEIN » (seul `store.id` est fourni ; il est mis dans `extra.boutique_id`) |
| `extra` | `remise_pct`, `sku`, `categorie_id`, `classement` (meilleures ventes) |
| `frais_livraison`, `delai_livraison_jours` | **non fournis** : laissés à `None` |

## Risques juridiques et CGU (en toute franchise)
- **SearchApi et Apify ne sont pas des partenaires officiels de SHEIN.** Ils collectent les pages publiques de SHEIN. Les CGU de SHEIN interdisent l'extraction automatisée. Le risque juridique porte d'abord sur le fournisseur, qui fait la collecte, mais notre app dépend d'un service que SHEIN peut bloquer ou attaquer à tout moment.
- Nous n'affichons que des données factuelles (prix, note, lien) et nous renvoyons vers SHEIN. Nous ne republions ni les avis complets ni les photos en masse : les vignettes sont chargées depuis le CDN de SHEIN, sans copie.
- Aucune connexion à un compte SHEIN et aucun contournement de captcha de notre côté.
- **Pour la production, la cible doit être l'affiliation (Awin)** : demander l'accès et voir si un flux produits est fourni. Les liens SHEIN doivent alors passer par les deeplinks affiliés (ce qui rapporte une commission). SearchApi reste utile pour la fraîcheur des prix.
- Les réseaux d'affiliation interdisent souvent d'enchérir sur la marque « SHEIN » en publicité payante : à respecter.

## Pièges connus
- **Prix régionaux** : `us.shein.com` affiche des prix en USD pour livraison aux États-Unis. Pour l'Afrique francophone, tester `fr.shein.com` ou le domaine du pays visé. Livraison et douane ne sont pas incluses.
- **Remises permanentes** : le « prix barré » est souvent gonflé. Le score l'ignore déjà, et c'est voulu.
- **Doublons** : le même `product_id` peut revenir plusieurs fois (variantes couleur, positions sponsorisées). Ils sont dédoublonnés.
- La requête doit faire au moins 2 caractères, sans 7 chiffres consécutifs (règle SearchApi).
- Les notes SHEIN sont élevées en moyenne (4,5 à 4,9) : la note bayésienne du score limite cet effet.
- Le mode Apify dépend de l'acteur choisi : vérifier son onglet *Output* et ajuster `SHEIN_APIFY_ENTREE`.

## Tests
`python -m unittest comparateur.tests.test_shein -v` : 9 tests, hors ligne. Ils couvrent la conversion, les champs manquants, les doublons, le format brut Apify, l'appel HTTP simulé et les erreurs.
