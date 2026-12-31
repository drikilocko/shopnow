"""Temu, via un « Actor » Apify lancé sur le compte Apify de l'utilisateur.

Temu n'offre aucune API publique de recherche produit (l'Open Platform est réservée aux
vendeurs pour gérer LEUR boutique ; le programme d'affiliation ne fournit que des liens).
On passe donc par un fournisseur de données tiers : l'API Apify « run-sync-get-dataset-items »,
qui lance l'Actor, attend la fin et renvoie directement la liste des produits.

Actors pris en charge (variable TEMU_APIFY_ACTOR) :
  - memo23~temu-scraper          (défaut, ~1,5 $/1000 produits, champs camelCase normalisés)
  - crw~temu-products-scraper    (~10 $/1000, champs snake_case, prix en centimes)
Le format est détecté produit par produit : n'importe lequel des deux fonctionne.
Voir comparateur/docs/sources/temu.md.
"""
from __future__ import annotations

import os

from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

API_APIFY = "https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"
ACTOR_DEFAUT = "memo23~temu-scraper"
DELAI_ACTOR = 120  # secondes : un run Apify prend typiquement 15 à 60 s


def _premier(d: dict, *cles):
    for c in cles:
        v = d.get(c)
        if v not in (None, "", [], {}):
            return v
    return None


def _devise(item: dict) -> str:
    dv = _premier(item, "currency")
    if isinstance(dv, str) and len(dv.strip()) == 3:
        return dv.strip().upper()
    s = str(_premier(item, "priceStr", "price_str") or "")
    for sym, code in (("€", "EUR"), ("£", "GBP"), ("¥", "JPY"), ("$", "USD")):
        if sym in s:
            return code
    for mot in s.replace(",", " ").split():
        if len(mot) == 3 and mot.isalpha() and mot.isupper():
            return mot
    return "USD"


def _url(item: dict, gid: str) -> str:
    u = _premier(item, "url", "link_url", "linkUrl")
    if isinstance(u, str) and u:
        return u if u.startswith("http") else "https://www.temu.com" + ("" if u.startswith("/") else "/") + u
    return f"https://www.temu.com/goods.html?goods_id={gid}" if gid else "https://www.temu.com"


def _produit(item: dict) -> Produit | None:
    if not isinstance(item, dict) or item.get("rowType", "product") != "product":
        return None
    gid = str(_premier(item, "goodsId", "goods_id", "id") or "")
    titre = _premier(item, "title", "goods_name", "name")
    if not titre:
        return None

    centimes = "price_str" in item or "goods_id" in item  # format crw : prix entiers en centimes
    if centimes:
        prix = nombre(item.get("price_str")) or (nombre(item.get("price")) or 0) / 100 or None
        barre = nombre(item.get("market_price_str")) or (nombre(item.get("market_price")) or 0) / 100 or None
    else:
        prix = nombre(item.get("price")) if item.get("price") is not None else nombre(item.get("priceStr"))
        barre = nombre(_premier(item, "marketPrice", "originalPrice"))
    if not prix or prix <= 0:
        return None
    if barre is not None and barre <= prix:
        barre = None

    note = nombre(item.get("rating"))
    nb_avis = entier(_premier(item, "reviewCount", "review_count", "reviews"))
    if not note:  # 0 = aucun avis chez Temu
        note = None
    elif note > 5:
        note = None

    ventes = _premier(item, "soldQuantity", "sales_num", "soldText", "sales_tip")
    image = _premier(item, "primaryImage", "image_url", "thumb_url")
    if not image and isinstance(item.get("images"), list) and item["images"]:
        image = item["images"][0]

    livraison = None
    if item.get("freeShipping") is True:
        livraison = 0.0

    extra = {k: v for k, v in {
        "vendeur_url": _premier(item, "sellerUrl", "mall_link"),
        "ventes_texte": _premier(item, "soldText", "sales_tip"),
        "remise": _premier(item, "discountText", "reduction_pct"),
        "marche": item.get("market"),
    }.items() if v not in (None, "", 0)}

    return Produit(
        source="temu",
        id=gid or str(abs(hash(titre))),
        titre=str(titre).strip(),
        prix=round(prix, 2),
        devise=_devise(item),
        url=_url(item, gid),
        image=image if isinstance(image, str) else None,
        prix_barre=round(barre, 2) if barre else None,
        frais_livraison=livraison,
        note=round(note, 2) if note else None,
        nb_avis=nb_avis,
        nb_ventes=entier(ventes),
        vendeur=_premier(item, "shopName", "mall_name") or (
            f"Boutique {_premier(item, 'mallId', 'mall_id')}" if _premier(item, "mallId", "mall_id") else None),
        extra=extra,
    )


def convertir(donnees) -> list[Produit]:
    """Réponse Apify (liste d'items du dataset, ou dict {"items": [...]}) -> Produits."""
    if isinstance(donnees, dict):
        donnees = donnees.get("items") or donnees.get("data") or []
    if not isinstance(donnees, list):
        return []
    out, vus = [], set()
    for item in donnees:
        p = _produit(item)
        if p and p.id not in vus:
            vus.add(p.id)
            out.append(p)
    return out


class Temu(Source):
    nom = "temu"
    libelle = "Temu"
    delai = DELAI_ACTOR
    variables_env = ("APIFY_TOKEN",)
    cout = "quota_gratuit"
    quota_mensuel = 80   # crédit Apify gratuit de 5 $/mois, partagé ; ~0,05 $ par recherche
    compte_quota = "apify"
    inscription = "https://console.apify.com/sign-up (puis Settings > API & Integrations > token)"

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        actor = (os.environ.get("TEMU_APIFY_ACTOR") or ACTOR_DEFAUT).strip().replace("/", "~")
        marche = (os.environ.get("TEMU_MARCHE") or "fr").strip().lower()
        n = max(10, min(int(limite), 100))
        if actor.startswith("crw~"):
            entree = {"keyword": requete[:100], "region": marche.upper(), "sort": "relevance", "max_items": n}
        else:
            entree = {"searchQueries": [requete], "market": marche, "sort": "relevance",
                      "maxItems": n, "maxItemsPerSearch": n, "excludeEmptyFields": True}
        r = self.post(
            API_APIFY.format(actor=actor),
            params={"timeout": DELAI_ACTOR - 10, "format": "json", "clean": "true"},
            headers={"Authorization": f"Bearer {os.environ['APIFY_TOKEN']}"},
            json=entree,
            timeout=DELAI_ACTOR,
        )
        return convertir(r.json())[:limite]
