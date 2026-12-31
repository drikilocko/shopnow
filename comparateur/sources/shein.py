"""SHEIN — via un fournisseur de données sous licence (SHEIN n'a pas d'API de recherche publique).

Fournisseurs (variable SHEIN_FOURNISSEUR) :
- "searchapi" (défaut) : SearchApi.io, moteur `shein_search` — GET /api/v1/search?engine=shein_search&q=...
  Doc : https://www.searchapi.io/docs/shein-search-api
- "apify" (expérimental) : un acteur Apify SHEIN lancé sur VOTRE compte Apify
  (run-sync-get-dataset-items). Le format de sortie dépend de l'acteur choisi ;
  `convertir` reconnaît les champs SHEIN bruts (goods_id, salePrice...) les plus courants.

Voir comparateur/docs/sources/shein.md.
"""
from __future__ import annotations

import json
import os
from urllib.parse import quote

from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

URL_SEARCHAPI = "https://www.searchapi.io/api/v1/search"
URL_APIFY = "https://api.apify.com/v2/acts/{acteur}/run-sync-get-dataset-items"
ACTEUR_APIFY_DEFAUT = "scraper-engine~shein-search-products-scraper"
DOMAINE_DEFAUT = "fr.shein.com"


def _fournisseur() -> str:
    return (os.environ.get("SHEIN_FOURNISSEUR") or "searchapi").strip().lower()


def _premier(d: dict, *cles):
    """Première valeur non vide parmi plusieurs clés (gère aussi 'a.b' pour les objets imbriqués)."""
    for c in cles:
        v = d
        for morceau in c.split("."):
            v = v.get(morceau) if isinstance(v, dict) else None
        if v not in (None, "", [], {}):
            return v
    return None


def _prix(v) -> float | None:
    """Accepte 10.99, '$10.99' ou {'amount': '10.99', 'amountWithSymbol': '$10.99'}."""
    if isinstance(v, dict):
        v = _premier(v, "amount", "usdAmount", "value", "amountWithSymbol")
    f = nombre(v)
    return f if f and f > 0 else None


def _url_absolue(url: str | None, domaine: str) -> str | None:
    if not url:
        return None
    url = str(url)
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return f"https://{domaine}{url}"
    return url


def _depuis_item(item: dict, devise_defaut: str, domaine: str) -> Produit | None:
    if not isinstance(item, dict):
        return None
    pid = _premier(item, "product_id", "goods_id", "goodsId", "id", "productId")
    titre = _premier(item, "title", "goods_name", "goodsName", "name", "productName")

    # Prix en devise locale d'abord (SearchApi : extracted_price), sinon USD.
    devise = (_premier(item, "currency", "salePrice.currency") or devise_defaut or "USD")
    prix = _prix(_premier(item, "extracted_price", "salePrice", "sale_price", "price"))
    prix_barre = _prix(_premier(item, "extracted_original_price", "retailPrice", "retail_price",
                                "original_price", "originalPrice"))
    if prix is None:
        prix = _prix(_premier(item, "extracted_price_usd", "price_usd"))
        prix_barre = _prix(_premier(item, "extracted_original_price_usd", "original_price_usd")) or prix_barre
        devise = "USD"
    if not pid or not titre or prix is None:
        return None
    if prix_barre is not None and prix_barre <= prix:
        prix_barre = None

    note = nombre(_premier(item, "rating", "comment_rank_average", "commentRankAverage", "averageRating"))
    if note is not None and not (0 < note <= 5):
        note = None
    nb_avis = entier(_premier(item, "reviews", "comment_num", "commentNum", "reviewCount", "reviews_count"))
    nb_ventes = entier(_premier(item, "extracted_recent_sales", "recent_sales", "sold", "salesCount"))

    url = _url_absolue(_premier(item, "link", "url", "productUrl", "goods_url_name"), domaine)
    if not url or not url.startswith("http"):
        url = f"https://{domaine}/pdsearch/{quote(str(titre))}/"

    images = item.get("images") if isinstance(item.get("images"), list) else []
    image = _url_absolue(_premier(item, "thumbnail", "goods_img", "goodsImg", "image", "mainImage")
                         or (images[0] if images else None), domaine)

    store = item.get("store") if isinstance(item.get("store"), dict) else {}
    vendeur = _premier(store, "name", "title") or _premier(item, "store_name", "storeName", "brand") or "SHEIN"

    extra = {}
    for cle_src, cle_extra in (("discount_percentage", "remise_pct"), ("sku", "sku"),
                               ("category_id", "categorie_id"), ("bestsellers_rank", "classement")):
        if item.get(cle_src) not in (None, ""):
            extra[cle_extra] = item[cle_src]
    if store.get("id"):
        extra["boutique_id"] = store["id"]

    return Produit(
        source="shein",
        id=str(pid),
        titre=str(titre).strip(),
        prix=round(prix, 2),
        devise=str(devise).upper(),
        url=url,
        image=image,
        prix_barre=round(prix_barre, 2) if prix_barre else None,
        frais_livraison=None,          # non fourni dans les résultats de recherche
        note=round(note, 2) if note else None,
        nb_avis=nb_avis,
        nb_ventes=nb_ventes,
        vendeur=str(vendeur),
        extra=extra,
    )


def convertir(donnees, domaine: str = DOMAINE_DEFAUT) -> list[Produit]:
    """Réponse JSON du fournisseur -> Produits. Fonction pure, testable hors ligne.

    Accepte la réponse SearchApi ({"organic_results": [...], "search_information": {...}})
    ou une liste d'items (jeu de données Apify).
    """
    if isinstance(donnees, list):
        items, devise = donnees, None
    elif isinstance(donnees, dict):
        items = donnees.get("organic_results") or donnees.get("products") or donnees.get("items") or []
        devise = (donnees.get("search_information") or {}).get("currency")
    else:
        return []
    out, vus = [], set()
    for item in items if isinstance(items, list) else []:
        p = _depuis_item(item, devise, domaine)
        if p and p.id not in vus:
            vus.add(p.id)
            out.append(p)
    return out


class Shein(Source):
    nom = "shein"
    libelle = "SHEIN"
    delai = 120  # le mode Apify est lent ; SearchApi répond en quelques secondes
    cout = "quota_gratuit"

    @property
    def compte_quota(self) -> str:
        return "apify" if _fournisseur() == "apify" else "searchapi"

    @property
    def quota_total(self):
        return None if _fournisseur() == "apify" else 95

    @property
    def quota_mensuel(self):
        return 80 if _fournisseur() == "apify" else None

    @property
    def variables_env(self) -> tuple:
        return ("APIFY_TOKEN",) if _fournisseur() == "apify" else ("SEARCHAPI_API_KEY",)

    @property
    def inscription(self) -> str:
        return ("https://console.apify.com/sign-up" if _fournisseur() == "apify"
                else "https://www.searchapi.io/signup")

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        requete = (requete or "").strip()
        if len(requete) < 2:
            return []
        domaine = os.environ.get("SHEIN_DOMAINE") or DOMAINE_DEFAUT
        if _fournisseur() == "apify":
            return self._apify(requete, limite, domaine)
        return self._searchapi(requete, limite, domaine)

    def _searchapi(self, requete: str, limite: int, domaine: str) -> list[Produit]:
        params = {"engine": "shein_search", "q": requete, "shein_domain": domaine}
        if os.environ.get("SHEIN_DEVISE"):
            params["currency"] = os.environ["SHEIN_DEVISE"]
        if os.environ.get("SHEIN_TRI"):  # recommended, top_rated, most_popular, price_low_to_high...
            params["sort_by"] = os.environ["SHEIN_TRI"]
        r = self.get(URL_SEARCHAPI, params=params,
                     headers={"Authorization": f"Bearer {os.environ['SEARCHAPI_API_KEY']}"})
        donnees = r.json()
        if isinstance(donnees, dict) and donnees.get("error"):
            raise RuntimeError(f"SearchApi : {donnees['error']}")
        return convertir(donnees, domaine)[:limite]

    def _apify(self, requete: str, limite: int, domaine: str) -> list[Produit]:
        acteur = (os.environ.get("SHEIN_APIFY_ACTEUR") or ACTEUR_APIFY_DEFAUT).replace("/", "~")
        modele = os.environ.get("SHEIN_APIFY_ENTREE")  # JSON avec {requete} et {limite}
        if modele:
            entree = json.loads(modele.replace("{requete}", json.dumps(requete)[1:-1])
                                .replace("{limite}", str(int(limite))))
        else:
            entree = {"keyword": requete, "keywords": [requete], "search": requete,
                      "maxItems": limite, "maxResults": limite}
        r = self.post(URL_APIFY.format(acteur=acteur), json=entree, timeout=120,
                      params={"format": "json", "clean": "true", "limit": limite},
                      headers={"Authorization": f"Bearer {os.environ['APIFY_TOKEN']}"})
        return convertir(r.json(), domaine)[:limite]
