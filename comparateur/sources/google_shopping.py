"""Google Shopping via SerpApi (engine=google_shopping) : une seule clé, des dizaines de boutiques.

Les résultats mélangent SHEIN, Temu, Amazon, AliExpress, Cdiscount, Fnac, Darty, Leclerc...
Le nom de la boutique (champ `source` de SerpApi) va dans `Produit.vendeur` et `extra["boutique"]`.

Google Shopping n'existe pas pour le Cameroun : on interroge la France par défaut
(SERPAPI_GL=fr, SERPAPI_HL=fr), donc les prix sont en EUR et la livraison est celle vers la France.
Doc : https://serpapi.com/google-shopping-api
"""
from __future__ import annotations

import hashlib
import os
import re

from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

URL_API = "https://serpapi.com/search.json"

# Devise par défaut selon le pays Google (gl), quand le symbole du prix ne suffit pas.
DEVISE_PAR_PAYS = {
    "fr": "EUR", "be": "EUR", "de": "EUR", "es": "EUR", "it": "EUR", "nl": "EUR", "pt": "EUR",
    "ie": "EUR", "at": "EUR", "fi": "EUR", "lu": "EUR", "gr": "EUR",
    "us": "USD", "uk": "GBP", "gb": "GBP", "ca": "CAD", "ch": "CHF", "ma": "MAD",
    "ng": "NGN", "za": "ZAR", "ke": "KES", "eg": "EGP", "in": "INR", "jp": "JPY", "au": "AUD",
}

# Ordre important : les symboles composés avant "$".
_SYMBOLES = [
    ("FCFA", "XAF"), ("XAF", "XAF"), ("CFA", "XOF"), ("CA$", "CAD"), ("C$", "CAD"),
    ("A$", "AUD"), ("US$", "USD"), ("CHF", "CHF"), ("MAD", "MAD"), ("₦", "NGN"),
    ("€", "EUR"), ("EUR", "EUR"), ("£", "GBP"), ("¥", "JPY"), ("₹", "INR"), ("$", "USD"),
]

_MONTANT = re.compile(r"\d+(?:[ \u00a0\u202f.,]\d{3})*(?:[.,]\d{1,2})?")
_MOTS_GRATUIT = ("free", "gratuit", "offert", "gratis", "kostenlos")
_MOTS_LIVRAISON = ("deliver", "livraison", "shipping", "port", "envoi", "expédition", "expedition")


def devise_du_texte(texte, defaut: str) -> str:
    """'12,99 €' -> EUR ; '$5.00' -> USD ; texte sans symbole -> defaut."""
    if not texte:
        return defaut
    t = str(texte)
    for symbole, code in _SYMBOLES:
        if symbole in t:
            # "$" seul est ambigu (CAD, AUD...) : on garde le défaut s'il est un dollar.
            if symbole == "$" and defaut in ("CAD", "AUD"):
                return defaut
            return code
    return defaut


def frais_livraison(texte, prix: float | None = None) -> float | None:
    """Traduit le champ `delivery` de Google Shopping en frais (même devise que le prix).

    'Free delivery' / 'Livraison gratuite' -> 0.0
    '+€3.99 delivery' / '+3,99 € de frais de livraison' -> 3.99
    'Livraison gratuite dès 25 €' -> 0.0 si prix >= 25, sinon None (seuil non atteint, frais inconnus)
    'Delivery by Fri' / None / '' -> None (inconnu)
    """
    if not texte:
        return None
    t = str(texte).lower()
    montants = [nombre(m) for m in _MONTANT.findall(t)]
    montants = [m for m in montants if m is not None]
    if any(g in t for g in _MOTS_GRATUIT):
        seuil = re.search(r"(?:dès|des|à partir de|from|over|above|au-delà de|plus de)\s*\D{0,3}(\d[\d.,\s]*)", t)
        if seuil:
            s = nombre(seuil.group(1))
            if s is not None:
                return 0.0 if (prix is not None and prix >= s) else None
        return 0.0
    if not any(m in t for m in _MOTS_LIVRAISON):
        return None
    # Un montant explicite, précédé d'un "+" ou suivi de "delivery"/"livraison" : ce sont des frais.
    if montants and (("+" in t) or any(sym in t for sym in "€$£¥") or "eur" in t):
        return montants[0]
    return None


def _id(item: dict) -> str:
    for cle in ("product_id", "immersive_product_page_token", "prds"):
        if item.get(cle):
            return str(item[cle])[:120]
    brut = f"{item.get('title')}|{item.get('source')}|{item.get('price')}"
    return "gs-" + hashlib.md5(brut.encode()).hexdigest()[:12]


def _items(data: dict) -> list[dict]:
    """Rassemble les produits quelle que soit la mise en page renvoyée par SerpApi."""
    out: list[dict] = []
    for cle in ("shopping_results", "inline_shopping_results"):
        out.extend(x for x in data.get(cle) or [] if isinstance(x, dict))
    # Ancienne / autre mise en page : résultats regroupés par catégorie.
    for groupe in data.get("categorized_shopping_results") or []:
        if isinstance(groupe, dict):
            out.extend(x for x in groupe.get("shopping_results") or [] if isinstance(x, dict))
    return out


def convertir(data: dict, devise_defaut: str = "EUR") -> list[Produit]:
    """JSON SerpApi google_shopping -> liste de Produit. Pur, testable hors ligne."""
    produits: list[Produit] = []
    vus: set[str] = set()
    for item in _items(data or {}):
        titre = (item.get("title") or "").strip()
        prix = nombre(item.get("extracted_price"))
        if prix is None:
            prix = nombre(item.get("price"))
        if not titre or prix is None or prix <= 0:
            continue
        pid = _id(item)
        if pid in vus:
            continue
        vus.add(pid)

        devise = devise_du_texte(item.get("price"), devise_defaut)
        barre = nombre(item.get("extracted_old_price"))
        if barre is None:
            barre = nombre(item.get("old_price"))
        if barre is not None and barre <= prix:
            barre = None
        note = nombre(item.get("rating"))
        if note is not None and not (0 < note <= 5):
            note = None
        boutique = (item.get("source") or "").strip() or None

        extra = {"boutique": boutique} if boutique else {}
        for cle_src, cle_dst in (("snippet", "description"), ("extensions", "extensions"),
                                 ("tag", "tag"), ("delivery", "livraison_texte"),
                                 ("multiple_sources", "plusieurs_vendeurs"),
                                 ("product_link", "lien_google"),
                                 ("serpapi_immersive_product_api", "api_details")):
            if item.get(cle_src) not in (None, "", []):
                extra[cle_dst] = item[cle_src]
        if item.get("second_hand_condition"):
            extra["etat"] = item["second_hand_condition"]

        produits.append(Produit(
            source="google_shopping",
            id=pid,
            titre=titre,
            prix=prix,
            devise=devise,
            # `link` mène directement à la boutique (quand présent) ; sinon la fiche Google.
            url=item.get("link") or item.get("product_link") or "",
            image=item.get("serpapi_thumbnail") or item.get("thumbnail"),
            prix_barre=barre,
            frais_livraison=frais_livraison(item.get("delivery"), prix),
            note=note,
            nb_avis=entier(item.get("reviews")),
            vendeur=boutique,
            extra=extra,
        ))
    return produits


class GoogleShopping(Source):
    nom = "google_shopping"
    libelle = "Google Shopping"
    delai = 30
    variables_env = ("SERPAPI_KEY",)
    cout = "quota_gratuit"
    quota_mensuel = 240  # offre gratuite SerpApi : 250 recherches/mois
    inscription = "https://serpapi.com/users/sign_up"

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        gl = os.environ.get("SERPAPI_GL", "fr").lower()
        hl = os.environ.get("SERPAPI_HL", "fr").lower()
        params = {
            "engine": "google_shopping",
            "q": requete,
            "gl": gl,
            "hl": hl,
            "api_key": os.environ["SERPAPI_KEY"],
        }
        if os.environ.get("SERPAPI_LOCATION"):
            params["location"] = os.environ["SERPAPI_LOCATION"]
        data = self.get(URL_API, params=params, timeout=30).json()
        if data.get("error"):
            # "Google hasn't returned any results for this query." n'est pas une panne.
            if "hasn't returned any results" in data["error"]:
                return []
            raise RuntimeError(f"SerpApi : {data['error']}")
        return convertir(data, DEVISE_PAR_PAYS.get(gl, "EUR"))[:limite]
