# Source Kelkoo (multi-boutiques)

**Statut : codée et testée hors ligne, en attente du jeton.** Code : `comparateur/sources/kelkoo.py`,
tests : `comparateur/tests/test_kelkoo.py`.

## Méthode d'accès

API officielle **Kelkoo Group Shopping API v2** pour éditeurs (gratuite : c'est Kelkoo qui paie l'éditeur au clic).

- `GET https://api.kelkoogroup.net/publisher/shopping/v2/search/offers?country=fr&query=<mots>&pageSize=<1..99>`
- En-tête `Authorization: Bearer <jeton JWT>`.
- Doc : https://docs.kelkoogroup.com/for-publishers/shopping-api-search (requête, modèle d'offre, limites).
- Limite de débit : appliquée par application, réponse **HTTP 429** en cas d'abus. La source lève alors une
  erreur claire (« trop de requêtes ») ; 401/403 = jeton refusé ou expiré.

Correspondance des champs :

| Kelkoo | Produit |
|---|---|
| `goUrl` | `url` : **lien payé Kelkoo, c'est lui qu'on montre** (ne pas le masquer ni le remplacer) |
| `merchant.name` | `vendeur`, `extra["boutique"]` |
| domaine de `offerUrl.landingUrl` | `extra["domaine"]` (contrôle des photos) |
| `images[0].zoomUrl` sinon `url` | `image` |
| `price`, `priceWithoutRebate`, `currency` | `prix`, `prix_barre`, `devise` (« € » -> EUR) |
| `deliveryCost` | `frais_livraison` |
| `availabilityStatus` | offres `out_of_stock` / `not_in_stock` écartées |
| `brand.name`, `code.ean` | `extra["marque"]`, `extra["ean"]` |

## Obtenir l'accès (gratuit, 1 à 3 semaines)

1. Avoir une page publique qui présente le comparateur (nom, description, mention « liens affiliés »,
   mentions légales, contact) et, idéalement, un SIRET (micro-entreprise) : Kelkoo paie sur facture.
2. Remplir le formulaire éditeur : https://www.kelkoogroup.com/publishers/ (type : comparateur de prix,
   pays : France).
3. Un chargé de compte crée le compte éditeur et envoie le contrat. Une fois signé, se connecter à l'espace
   éditeur et copier le **jeton (JWT) de la Shopping API**.

## À coller dans `comparateur/.env`

```
KELKOO_JETON=eyJhbGciOi...   # jeton JWT de la Shopping API, sans « Bearer »
# KELKOO_PAYS=fr             # facultatif, fr par défaut
```

Redémarrer le serveur : la source s'active dès que `KELKOO_JETON` est présent.

## Photos

Les images Kelkoo sont servies par le redimensionneur de Kelkoo (`r.kelkoo.com/resize.php?...`), pas par le
marchand. Tant que `kelkoo.com` n'est pas reconnu comme CDN de la source par `controle_images.py`, ces photos sont
refusées (vignette neutre) ; ajouter en attendant dans `.env` : `IMAGES_DOMAINES_KELKOO=kelkoo.com,kelkoogroup.net`.
