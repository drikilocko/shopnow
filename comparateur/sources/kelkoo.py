"""Kelkoo Group : Shopping API v2 pour éditeurs, recherche d'offres multi-boutiques en temps réel.

GET https://api.kelkoogroup.net/publisher/shopping/v2/search/offers?country=fr&query=...&pageSize=...
En-tête : Authorization: Bearer <jeton JWT fourni par Kelkoo>.
Doc : https://docs.kelkoogroup.com/for-publishers/shopping-api-search (modèle, requête, limites de débit).

Le lien montré à l'utilisateur est `goUrl` : une redirection payée au clic (CPC) par Kelkoo, à ne pas
masquer ni remplacer par l'URL du marchand (`offerUrl.landingUrl` sert seulement à connaître le domaine
de la boutique, pour le contrôle des photos).
"""
from __future__ import annotations

import os
from urllib.parse import urlsplit

import requests

from comparateur.modele import Produit
from comparateur.sources.base import DELAI_HTTP, UA, Source, nombre

API = "https://api.kelkoogroup.net/publisher/shopping/v2"
TAILLE_MAX = 99  # 1 <= pageSize < 100 (doc)

# availabilityStatus documentés : in_stock, stock_on_order, check_site, pre_order, available_on_order,
# not_in_stock, out_of_stock. Les deux derniers sont écartés.
INDISPONIBLES = {"not_in_stock", "out_of_stock"}

_SYMBOLES = {"€": "EUR", "$": "USD", "£": "GBP", "CHF": "CHF", "zł": "PLN", "kr": "SEK"}


class ErreurKelkoo(RuntimeError):
    pass


def _devise(v) -> str:
    s = str(v or "").strip()
    if not s:
        return "EUR"
    return _SYMBOLES.get(s, s.upper())


def _hote(url) -> str | None:
    if not url or not isinstance(url, str):
        return None
    try:
        h = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return None
    return h or None


def convertir(donnees: dict) -> list[Produit]:
    """Réponse JSON de /search/offers -> list[Produit]. Pur, testable hors ligne."""
    out: list[Produit] = []
    for o in (donnees or {}).get("offers") or []:
        if not isinstance(o, dict):
            continue
        statut = str(o.get("availabilityStatus") or "").strip().lower()
        if statut in INDISPONIBLES:
            continue
        prix = nombre(o.get("price"))
        url = o.get("goUrl")
        if prix is None or not url or not o.get("offerId"):
            continue

        marchand = o.get("merchant") or {}
        nom_boutique = (marchand.get("name") or "").strip() or None
        landing = (o.get("offerUrl") or {}).get("landingUrl")

        image = None
        for img in o.get("images") or []:
            if isinstance(img, dict) and (img.get("zoomUrl") or img.get("url")):
                image = img.get("zoomUrl") or img.get("url")
                break

        pb = nombre(o.get("priceWithoutRebate"))
        brand = (o.get("brand") or {}).get("name")
        code = o.get("code") or {}

        extra = {
            "boutique": nom_boutique,
            "domaine": _hote(landing),
            "lien_affilie": True,                 # goUrl = clic rémunéré Kelkoo
            "disponibilite": statut or None,
            "marque": brand,
            "ean": code.get("ean") or code.get("gtin"),
            "marchand_id": marchand.get("id"),
            "marchand_logo": marchand.get("logoUrl"),
        }
        if landing:
            extra["url_marchand"] = landing
        if o.get("rebatePercentage"):
            extra["remise_pct"] = nombre(o.get("rebatePercentage"))
        if o.get("condition"):
            extra["etat"] = o.get("condition")
        if o.get("timeToDeliver"):
            extra["delai_texte"] = o.get("timeToDeliver")

        out.append(Produit(
            source="kelkoo",
            id=str(o["offerId"]),
            titre=(o.get("title") or "").strip() or "(sans titre)",
            prix=prix,
            devise=_devise(o.get("currency")),
            url=url,
            image=image,
            prix_barre=pb if pb and pb > prix else None,
            frais_livraison=nombre(o.get("deliveryCost")),
            vendeur=nom_boutique or o.get("sellerName"),
            extra={k: v for k, v in extra.items() if v is not None},
        ))
    return out


class Kelkoo(Source):
    nom = "kelkoo"
    libelle = "Kelkoo (multi-boutiques)"
    variables_env = ("KELKOO_JETON",)
    inscription = "https://www.kelkoogroup.com/publishers/"
    cout = "gratuit"
    marches = ("fr",)
    delai = 6

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        requete = (requete or "").strip()
        if not requete:
            return []
        params = {
            "country": os.environ.get("KELKOO_PAYS", "fr"),
            "query": requete,
            "pageSize": str(max(1, min(int(limite), TAILLE_MAX))),
        }
        h = {"User-Agent": UA, "Accept": "application/json",
             "Authorization": f"Bearer {os.environ['KELKOO_JETON']}"}
        try:
            r = requests.get(f"{API}/search/offers", params=params, headers=h, timeout=DELAI_HTTP)
        except requests.RequestException as e:
            raise ErreurKelkoo(f"Kelkoo injoignable : {type(e).__name__}") from None
        if r.status_code == 429:
            raise ErreurKelkoo("Kelkoo : trop de requêtes (HTTP 429), limite de débit atteinte. "
                               "Réessayer dans quelques minutes.")
        if r.status_code in (401, 403):
            raise ErreurKelkoo(f"Kelkoo : jeton refusé (HTTP {r.status_code}). Vérifier KELKOO_JETON "
                               "dans comparateur/.env (jeton expiré ou mal copié).")
        if r.status_code >= 400:
            raise ErreurKelkoo(f"Kelkoo : erreur HTTP {r.status_code}.")
        return convertir(r.json())[:limite]
