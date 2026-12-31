# Source Alibaba.com (gros / B2B)

Fichier : `comparateur/sources/alibaba.py` · Tests : `python -m unittest comparateur.tests.test_alibaba -v`

## Statut

- Testé hors ligne (12 tests sur un échantillon qui suit la structure documentée par SearchApi.io).
- **Pas testé en direct** : il faut une clé. Le premier appel réel doit servir à vérifier la réponse
  et à mettre à jour `tests/echantillons/alibaba.json` si un champ a changé.

## Options comparées (vérifiées en décembre 2026)

| Option | Type | Accès pour une startup | Coût | Verdict |
|---|---|---|---|---|
| **Alibaba.com Open Platform** (openapi.alibaba.com) | Officiel | Réservé aux partenaires approuvés (vendeurs, ISV, programme dropshipping sur dossier). Pas de clé « acheteur / recherche » en libre-service | Gratuit si accepté | Idéal à terme, irréaliste pour un MVP |
| **1688.com** (open.1688.com) | Officiel, Chine | Compte entreprise chinois, documentation en chinois, accès sur dossier | Gratuit si accepté | Plus tard, via un agent d'achat |
| **SearchApi.io** (`engine=alibaba_search`) | Fournisseur de données sous licence, API JSON documentée | Inscription par e-mail, clé immédiate, **100 recherches gratuites sans carte** | 40 $/mois pour 10 000 recherches, 100 $/mois pour 35 000 | **Choisi** |
| Apify (acteurs « Alibaba Scraper », sur le compte Apify de l'utilisateur) | Plateforme d'acteurs tiers | Clé Apify immédiate, 5 $ de crédit offert par mois | Environ 2 $ pour 1 000 résultats selon l'acteur | Alternative. Le format JSON change d'un acteur à l'autre et les acteurs sont maintenus par des tiers |
| Anysite, OTAPI/OTCommerce, TMAPI (1688/Taobao), RapidAPI | Revendeurs de données | Variable, souvent un abonnement | Variable | Alternatives pour 1688 / Taobao (OTAPI, TMAPI) |

Pourquoi SearchApi.io : une seule clé obtenue en cinq minutes, un schéma JSON stable et documenté
qui expose **les paliers de prix, la MOQ et les signaux fournisseur**, et le fournisseur prend en
charge la collecte. La même clé sert aussi à d'autres moteurs (Google Shopping, Amazon, etc.) si
d'autres sources l'utilisent.

## Obtenir la clé, étape par étape

1. Ouvrir https://www.searchapi.io/users/sign_up et créer un compte avec un e-mail (pas de carte).
2. Dans le tableau de bord, section **API Key**, copier la clé.
3. Définir la variable d'environnement, sans jamais l'écrire dans un fichier versionné :
   - PowerShell : `$env:SEARCHAPI_API_KEY = "..."`
   - bash : `export SEARCHAPI_API_KEY=...`
4. Lancer `python -m comparateur` : la source « Alibaba.com (gros) » devient active.

Variables d'environnement :

| Variable | Obligatoire | Rôle |
|---|---|---|
| `SEARCHAPI_API_KEY` | oui | Clé SearchApi.io, envoyée dans l'en-tête `Authorization: Bearer` |
| `ALIBABA_DEVISE` | non (`USD`) | Devise demandée à l'API (39 codes, par exemple `EUR`) |
| `ALIBABA_VERIFIES_SEULEMENT` | non | `1` pour ne garder que les fournisseurs « Verified » |

## Appel utilisé

`GET https://www.searchapi.io/api/v1/search?engine=alibaba_search&q=...&num=20&currency=USD&language=en`

Autres filtres disponibles, non utilisés pour l'instant : `price_min`/`price_max`, `moq_min`/`moq_max`,
`is_ready_to_ship`, `has_trade_assurance`, `is_verified_pro_supplier`, `supplier_country`,
`category_id`, `page` (de 1 à 100).

## Correspondance avec `Produit`

| Produit | Champ SearchApi |
|---|---|
| `prix` | Prix du palier de `price_tiers` qui contient la MOQ. Sans paliers : `extracted_price_min` |
| `quantite_min` | `extracted_minimum_order` (sinon le nombre tiré de `minimum_order`) |
| `devise` | Symbole du champ `price`, sinon `search_parameters.currency` |
| `note`, `nb_avis` | `supplier.ratings.product` (ou `supplier.rating`) et `supplier.reviews`. **Ce sont des notes du fournisseur** : Alibaba ne donne pas d'avis par produit dans la recherche (`extra.note_de = "fournisseur"`) |
| `note_vendeur` (0 à 1) | Moyenne pondérée des signaux présents : note/5 (35 %), ancienneté plafonnée à 10 ans (20 %), Verified / Verified PRO (20 %), Trade Assurance (10 %), taux de réponse (10 %), Gold Supplier (5 %) |
| `vendeur` | `supplier.name` |
| `frais_livraison` | `None` : la livraison dépend du volume, de l'incoterm et de la destination |
| `nb_ventes` | `None` : pas fourni |
| `extra` | Fourchette (`prix_min`, `prix_max`), `paliers`, `unite`, `cout_moq` (prix × MOQ), certifications, `sponsorise`, pays, ancienneté, badges, taux et délai de réponse, audits, lien du fournisseur |

## Limites et pièges

- **MOQ** : un prix de 1,85 $ avec une MOQ de 1 000 pièces n'est pas comparable à un article AliExpress
  vendu à l'unité. Le score affiche déjà l'alerte « commande minimale ». L'interface devrait aussi
  afficher `extra.cout_moq`.
- **Prix indicatifs** : le prix final se négocie souvent et la livraison n'est jamais incluse.
  Prévoir le fret et les droits de douane (Cameroun et zone CEMAC).
- **Annonces sponsorisées** (`is_sponsored`) : elles sont conservées et signalées dans `extra`.
- **Note du fournisseur et non du produit** : elle compte quand même dans le score de qualité.
  C'est le meilleur signal disponible, mais il est moins précis qu'une note du produit.
- **Quota** : une recherche = un crédit. Le module garde une page de 20 à 100 résultats. Mettre en
  cache les requêtes identiques pour économiser le quota gratuit.
- Les notes fournisseur ne sont renvoyées qu'en anglais (`language=en`, forcé).

## Contraintes légales et CGU

- SearchApi.io fournit les données en tant que prestataire. Respecter ses CGU : pas de revente
  brute des données, et attribution du lien vers la fiche Alibaba (le module le fournit dans `url`).
- Les conditions d'Alibaba.com interdisent l'extraction automatisée non autorisée. Le projet ne
  scrape donc pas lui-même, ne contourne aucun captcha et ne se connecte avec aucun compte
  utilisateur. Le risque juridique résiduel est porté par le fournisseur ; à faire valider avant un
  usage commercial à grande échelle.
- Objectif à moyen terme : candidater à l'Alibaba.com Open Platform ou au programme dropshipping
  ou affiliation d'Alibaba.com une fois l'activité démontrée. Il suffira alors d'ajouter un
  fournisseur dans `alibaba.py` en gardant la même fonction `convertir`, ou une variante.
