# Source Tradedoubler (boutiques affiliées)

**Statut : codée et testée hors ligne, en attente du jeton.** Code : `comparateur/sources/tradedoubler.py`,
tests : `comparateur/tests/test_tradedoubler.py`.

## Méthode d'accès

API officielle **Tradedoubler Products API** (éditeurs, gratuite) : recherche par mot-clé dans les flux produits
des programmes qui vous ont accepté (par exemple Cdiscount).

- `GET https://api.tradedoubler.com/1.0/products.json;q=<mot-clé>;fid=<id1>,<id2>;limit=<n>?token=<jeton>`
  (paramètres « matrice » séparés par `;` ; HTTP et HTTPS sont acceptés, la source utilise HTTPS).
- `fid` est **obligatoire** ; au plus 1 000 produits par recherche.
- Doc : https://dev.tradedoubler.com/products/publisher/
- Le jeton est passé en paramètre de requête mais n'apparaît jamais dans les messages d'erreur.

Correspondance des champs : chaque **offre** (`products[].offers[]`) devient un produit.

| Tradedoubler | Produit |
|---|---|
| `name` | `titre` |
| dernier `priceHistory[].price` (`value`, `currency`) | `prix`, `devise` |
| `productUrl` | `url` (lien de suivi affilié) |
| `productImage.url` | `image` |
| `programName` | `vendeur`, `extra["boutique"]` |
| domaine de `sourceProductUrl`, sinon de la cible `url(...)` du lien de suivi | `extra["domaine"]` |
| `availability` | offres « Out of stock » écartées |
| `shippingCost` | `frais_livraison` (« Gratuit » -> 0) |
| `brand`, `identifiers.ean` | `extra["marque"]`, `extra["ean"]` |

## Obtenir l'accès (gratuit)

1. Créer un compte éditeur : https://www.tradedoubler.com/fr/ (quelques minutes). Déclarer le site du
   comparateur, type « comparateur de prix ».
2. Postuler aux programmes voulus (ex. Cdiscount) et attendre l'acceptation (1 à 7 jours).
3. **Account > Manage tokens** : créer un jeton du système **PRODUCTS** (40 caractères hexadécimaux).
4. Relever les **identifiants de flux** (feed id) des programmes acceptés, dans la rubrique flux produits
   de l'espace éditeur.

## À coller dans `comparateur/.env`

```
TRADEDOUBLER_JETON=0123456789abcdef0123456789abcdef01234567
TRADEDOUBLER_FLUX=8976,9100      # identifiants de flux, séparés par des virgules
```

Redémarrer le serveur : la source s'active quand les deux variables sont présentes.

## Photos

Les images des flux sont en général hébergées par le marchand : elles passent le contrôle grâce à
`extra["domaine"]`. Si un flux sert ses images depuis un CDN Tradedoubler, ajouter
`IMAGES_DOMAINES_TRADEDOUBLER=tradedoubler.com` dans `.env`.
