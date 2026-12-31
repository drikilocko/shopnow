"""OpenWeb Ninja « Real-Time Product Search » : offres Google Shopping de milliers de boutiques.

Deux accès possibles (une seule clé suffit) :
- direct      : https://api.openwebninja.com/realtime-product-search/v2/search, en-tête x-api-key
- via RapidAPI: https://real-time-product-search.p.rapidapi.com/search-v2,
                en-têtes X-RapidAPI-Key / X-RapidAPI-Host

`convertir()` lit les deux formes de réponse :
- v2 (actuelle) : data.products[] « à plat » (price, store_name, shipping... sur le produit) ;
- v1 (ancienne) : data[] avec un objet `offer` imbriqué (offer.price, offer.offer_page_url...).
Les prix arrivent en texte formaté (« $114.99 », « 114,99 € ») : la devise est déduite du symbole,
sinon du pays demandé.
"""
from __future__ import annotations

import os
import re

from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

URL_DIRECTE = "https://api.openwebninja.com/realtime-product-search/v2/search"
HOTE_RAPIDAPI = "real-time-product-search.p.rapidapi.com"

# Symbole / code présent dans le texte du prix -> ISO 4217. Ordre : du plus spécifique au plus court.
_SYMBOLES = [
    ("FCFA", "XAF"), ("XAF", "XAF"), ("XOF", "XOF"), ("CFA", "XAF"),
    ("US$", "USD"), ("CA$", "CAD"), ("C$", "CAD"), ("A$", "AUD"), ("AU$", "AUD"), ("NZ$", "NZD"),
    ("HK$", "HKD"), ("S$", "SGD"), ("R$", "BRL"), ("MX$", "MXN"),
    ("GH₵", "GHS"), ("GHS", "GHS"), ("KSh", "KES"), ("KES", "KES"), ("₦", "NGN"), ("NGN", "NGN"),
    ("MAD", "MAD"), ("DH", "MAD"), ("ZAR", "ZAR"), ("EGP", "EGP"), ("E£", "EGP"),
    ("CHF", "CHF"), ("zł", "PLN"), ("kr", "SEK"), ("₹", "INR"), ("¥", "JPY"), ("₩", "KRW"),
    ("€", "EUR"), ("EUR", "EUR"), ("£", "GBP"), ("GBP", "GBP"), ("USD", "USD"), ("$", None),
]

# Devise par défaut du pays demandé (sert aussi à lever l'ambiguïté du « $ »)
_DEVISE_PAYS = {
    "us": "USD", "ca": "CAD", "au": "AUD", "nz": "NZD", "gb": "GBP", "uk": "GBP", "ch": "CHF",
    "fr": "EUR", "de": "EUR", "es": "EUR", "it": "EUR", "be": "EUR", "nl": "EUR", "ie": "EUR",
    "pt": "EUR", "at": "EUR", "lu": "EUR", "fi": "EUR", "gr": "EUR",
    "cm": "XAF", "ga": "XAF", "cg": "XAF", "td": "XAF", "cf": "XAF", "gq": "XAF",
    "sn": "XOF", "ci": "XOF", "bj": "XOF", "tg": "XOF", "ml": "XOF", "bf": "XOF", "ne": "XOF",
    "ng": "NGN", "gh": "GHS", "ke": "KES", "za": "ZAR", "ma": "MAD", "eg": "EGP",
    "in": "INR", "jp": "JPY", "kr": "KRW", "br": "BRL", "mx": "MXN", "sg": "SGD", "hk": "HKD",
    "se": "SEK", "pl": "PLN",
}

_GRATUIT = ("free", "gratuit", "offert", "kostenlos", "gratis")


def devise_du_prix(texte, pays: str = "fr") -> str:
    defaut = _DEVISE_PAYS.get((pays or "").lower(), "USD")
    if not isinstance(texte, str):
        return defaut
    for symbole, code in _SYMBOLES:
        if symbole in texte:
            if code is None:  # « $ » seul : dollar du pays si c'en est un, sinon USD
                return defaut if defaut in ("USD", "CAD", "AUD", "NZD", "SGD", "HKD", "MXN") else "USD"
            return code
    return defaut


def _premier_nombre(v) -> float | None:
    """'4.6/5' -> 4.6 ; '4,5 sur 5' -> 4.5 (nombre() collerait les chiffres)."""
    if isinstance(v, (int, float)):
        return float(v)
    if not isinstance(v, str):
        return None
    m = re.search(r"\d+(?:[.,]\d+)?", v)
    return float(m.group().replace(",", ".")) if m else None


def _prix(v) -> float | None:
    """Prix texte -> float ; ignore les chiffres d'un code devise éventuel et les fourchettes."""
    if v is None or isinstance(v, (int, float)):
        return nombre(v)
    s = str(v).split("–")[0].split(" - ")[0]  # « $50 – $70 » -> $50
    p = nombre(s)
    return p if p and p > 0 else None


def _livraison(texte) -> float | None:
    """'Free delivery by Tue' -> 0 ; '+$5.99 delivery' -> 5.99 ; 'Livraison : 4,90 €' -> 4.9 ; sinon None."""
    if texte is None:
        return None
    if isinstance(texte, (int, float)):
        return float(texte)
    t = str(texte).lower()
    if any(g in t for g in _GRATUIT):
        return 0.0
    m = re.search(r"(\d+(?:[.,]\d{1,2})?)\s*(?:€|\$|£)|(?:€|\$|£)\s*(\d+(?:[.,]\d{1,2})?)", t)
    if m:
        return float((m.group(1) or m.group(2)).replace(",", "."))
    return None


def _note_vendeur(v) -> float | None:
    n = _premier_nombre(v)
    if n is None:
        return None
    if n > 5:  # pourcentage
        n = n / 20
    return round(max(0.0, min(n / 5, 1.0)), 3)


def _liste_produits(json_dict) -> list:
    if not isinstance(json_dict, dict):
        return []
    data = json_dict.get("data")
    if isinstance(data, list):              # v1
        return data
    if isinstance(data, dict):              # v2
        return data.get("products") or []
    return json_dict.get("products") or []


def convertir(json_dict, pays: str = "fr", source: str = "produits_temps_reel") -> list[Produit]:
    """Réponse JSON de /search (v1 ou v2) -> liste de Produit. Ignore les entrées sans titre ni prix."""
    out = []
    for p in _liste_produits(json_dict):
        if not isinstance(p, dict):
            continue
        offre = p.get("offer") if isinstance(p.get("offer"), dict) else {}

        def champ(nom, _p=p, _o=offre):
            v = _o.get(nom)
            return v if v not in (None, "") else _p.get(nom)

        titre = (p.get("product_title") or offre.get("offer_title") or "").strip()
        prix_txt = champ("price")
        if prix_txt is None:
            fourchette = p.get("typical_price_range") or []
            prix_txt = fourchette[0] if fourchette else None
        prix = _prix(prix_txt)
        if not titre or prix is None:
            continue

        devise = (champ("currency") or "").upper() or devise_du_prix(prix_txt, pays)
        photos = p.get("product_photos") or []
        image = photos[0] if photos and isinstance(photos[0], str) else (p.get("thumbnail") or None)
        url = champ("offer_page_url") or p.get("product_page_url") or p.get("product_offers_page_url") or ""
        boutique = champ("store_name")
        livraison_txt = champ("shipping")
        prix_barre = _prix(champ("original_price"))
        if prix_barre is not None and prix_barre <= prix:
            prix_barre = None

        extra = {"boutique": boutique} if boutique else {}
        for cle_src, cle in (("shipping", "livraison_texte"), ("discount_percent", "remise"),
                             ("percent_off", "remise"), ("offer_badge", "badge"),
                             ("product_condition", "etat"), ("has_multiple_offers", "plusieurs_offres"),
                             ("product_page_url", "page_google_shopping")):
            v = champ(cle_src)
            if v not in (None, "", []) and cle not in extra:
                extra[cle] = v
        if p.get("typical_price_range"):
            extra["fourchette_prix"] = p["typical_price_range"]

        out.append(Produit(
            source=source,
            id=str(p.get("product_id") or offre.get("offer_id") or url or titre),
            titre=titre,
            prix=prix,
            devise=devise,
            url=url,
            image=image,
            prix_barre=prix_barre,
            frais_livraison=_livraison(livraison_txt),
            note=_premier_nombre(p.get("product_rating")),
            nb_avis=entier(p.get("product_num_reviews")),
            vendeur=boutique,
            note_vendeur=_note_vendeur(champ("store_rating")),
            extra=extra,
        ))
    return out


class ProduitsTempsReel(Source):
    nom = "produits_temps_reel"
    libelle = "Real-Time Product Search"
    # Une seule des deux clés suffit (voir disponible()).
    variables_env = ("OPENWEBNINJA_API_KEY", "RAPIDAPI_KEY")
    cout = "quota_gratuit"
    quota_mensuel = 90   # offre gratuite (quota exact non confirmé : prudent)
    inscription = "https://app.openwebninja.com (ou https://rapidapi.com/letscrape-6bRBa3QguO5/api/real-time-product-search)"

    def disponible(self) -> bool:
        return any(os.environ.get(v) for v in self.variables_env)

    def manquantes(self) -> list[str]:
        return [] if self.disponible() else ["OPENWEBNINJA_API_KEY (ou RAPIDAPI_KEY)"]

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        pays = os.environ.get("PRODUITS_TR_PAYS", "fr").lower()
        params = {
            "q": requete,
            "country": pays,
            "language": os.environ.get("PRODUITS_TR_LANGUE", "fr").lower(),
            "limit": max(1, min(int(limite), 120)),
            "sort_by": os.environ.get("PRODUITS_TR_TRI", "BEST_MATCH"),
            "page": 1,
        }
        cle = os.environ.get("OPENWEBNINJA_API_KEY")
        if cle:
            r = self.get(URL_DIRECTE, params=params, headers={"x-api-key": cle})
        else:
            chemin = os.environ.get("PRODUITS_TR_RAPIDAPI_CHEMIN", "/search-v2")
            r = self.get(f"https://{HOTE_RAPIDAPI}{chemin}", params=params, headers={
                "X-RapidAPI-Key": os.environ["RAPIDAPI_KEY"],
                "X-RapidAPI-Host": HOTE_RAPIDAPI,
            })
        return convertir(r.json(), pays=pays, source=self.nom)[:limite]
