"""eBay : API officielle Buy > Browse, méthode item_summary/search.

Authentification OAuth2 « client credentials » (jeton d'application, scope api_scope).
Doc : https://developer.ebay.com/api-docs/buy/browse/resources/item_summary/methods/search
"""
from __future__ import annotations

import base64
import os
import threading
import time
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

SCOPE = "https://api.ebay.com/oauth/api_scope"
HOTES = {False: "https://api.ebay.com", True: "https://api.sandbox.ebay.com"}
LIMITE_MAX = 200  # maximum documenté pour `limit`

# conditionId eBay -> libellé court affiché devant le titre (None = neuf, rien à signaler)
# https://developer.ebay.com/api-docs/sell/static/metadata/condition-id-values.html
_ETATS = {
    1000: None, 1500: "Neuf autre", 1750: "Neuf avec défauts",
    2000: "Reconditionné", 2010: "Reconditionné", 2020: "Reconditionné", 2030: "Reconditionné",
    2500: "Reconditionné", 2750: "Occasion", 2990: "Occasion", 3000: "Occasion",
    3010: "Occasion", 4000: "Occasion", 5000: "Occasion", 6000: "Occasion",
    7000: "Pour pièces",
}


def _vrai(v: str | None) -> bool:
    return (v or "").strip().lower() in {"1", "true", "oui", "yes", "on"}


def _etat(item: dict) -> str | None:
    """Libellé « occasion / reconditionné » ou None si neuf (ou inconnu)."""
    cid = entier(item.get("conditionId"))
    if cid in _ETATS:
        return _ETATS[cid]
    txt = (item.get("condition") or "").lower()
    if any(m in txt for m in ("reconditionn", "refurb", "remis à neuf")):
        return "Reconditionné"
    if any(m in txt for m in ("occasion", "used", "pre-owned", "gebraucht", "usato")):
        return "Occasion"
    if any(m in txt for m in ("pièces", "parts")):
        return "Pour pièces"
    return None


def _jours_avant(date_iso: str | None, maintenant: datetime) -> int | None:
    if not date_iso:
        return None
    try:
        d = datetime.fromisoformat(date_iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    jours = (d - maintenant).total_seconds() / 86400
    return max(0, round(jours)) if jours > -1 else None


def convertir(donnees: dict, maintenant: datetime | None = None) -> list[Produit]:
    """Réponse JSON de item_summary/search -> list[Produit]. Pur, testable hors ligne."""
    maintenant = maintenant or datetime.now(timezone.utc)
    out: list[Produit] = []
    for it in (donnees or {}).get("itemSummaries") or []:
        if not isinstance(it, dict):
            continue
        prix_obj = it.get("price") or it.get("currentBidPrice") or {}
        prix = nombre(prix_obj.get("value"))
        url = it.get("itemAffiliateWebUrl") or it.get("itemWebUrl")
        if prix is None or not url or not it.get("itemId"):
            continue
        devise = prix_obj.get("currency") or "USD"

        prix_barre = None
        orig = (it.get("marketingPrice") or {}).get("originalPrice") or {}
        if orig.get("currency", devise) == devise:
            pb = nombre(orig.get("value"))
            prix_barre = pb if pb and pb > prix else None

        frais = delai = None
        options = it.get("shippingOptions") or []
        if options and isinstance(options[0], dict):
            opt = options[0]
            cout = opt.get("shippingCost") or {}
            if cout.get("value") is not None and cout.get("currency", devise) == devise:
                frais = nombre(cout.get("value"))
            elif opt.get("shippingCostType") == "FREE":
                frais = 0.0
            delai = _jours_avant(opt.get("maxEstimatedDeliveryDate") or opt.get("minEstimatedDeliveryDate"), maintenant)

        vendeur = it.get("seller") or {}
        pct = nombre(vendeur.get("feedbackPercentage"))
        note_vendeur = round(pct / 100, 4) if pct is not None and 0 <= pct <= 100 else None

        etat = _etat(it)
        titre = (it.get("title") or "").strip() or "(sans titre)"
        if etat:
            titre = f"[{etat}] {titre}"

        extra = {
            "etat": it.get("condition"),
            "condition_id": it.get("conditionId"),
            "occasion": etat is not None and etat not in ("Neuf autre", "Neuf avec défauts"),
            "formats": it.get("buyingOptions") or [],
            "score_feedback_vendeur": entier(vendeur.get("feedbackScore")),
            "top_rated": bool(it.get("topRatedBuyingExperience")),
        }
        loc = it.get("itemLocation") or {}
        if loc.get("country"):
            extra["pays_expedition"] = loc["country"]
        remise = (it.get("marketingPrice") or {}).get("discountPercentage")
        if remise:
            extra["remise_pct"] = nombre(remise)
        if it.get("itemAffiliateWebUrl"):
            extra["lien_affilie"] = True

        out.append(Produit(
            source="ebay",
            id=str(it["itemId"]),
            titre=titre,
            prix=prix,
            devise=devise,
            url=url,
            image=(it.get("image") or {}).get("imageUrl")
                  or ((it.get("thumbnailImages") or [{}])[0] or {}).get("imageUrl"),
            prix_barre=prix_barre,
            frais_livraison=frais,
            note=None,          # les résumés eBay ne portent pas de note produit
            nb_avis=None,
            nb_ventes=None,
            vendeur=vendeur.get("username"),
            note_vendeur=note_vendeur,
            delai_livraison_jours=delai,
            extra=extra,
        ))
    return out


class Ebay(Source):
    nom = "ebay"
    libelle = "eBay"
    variables_env = ("EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET")
    inscription = "https://developer.ebay.com/my/keys"

    def __init__(self) -> None:
        self._verrou = threading.Lock()
        self._jeton: str | None = None
        self._expire = 0.0
        self._cle_jeton: tuple | None = None

    # --- configuration (lue à chaque appel : les variables peuvent changer à chaud)
    @property
    def sandbox(self) -> bool:
        return _vrai(os.environ.get("EBAY_SANDBOX"))

    @property
    def hote(self) -> str:
        return HOTES[self.sandbox]

    def _entetes_contexte(self) -> dict:
        h = {"X-EBAY-C-MARKETPLACE-ID": os.environ.get("EBAY_MARKETPLACE", "EBAY_FR")}
        if os.environ.get("EBAY_LANGUE"):
            h["Accept-Language"] = os.environ["EBAY_LANGUE"]
        ctx = []
        camp = os.environ.get("EBAY_EPN_CAMPAIGN_ID")
        if camp:
            ctx.append(f"affiliateCampaignId={camp}")
            if os.environ.get("EBAY_EPN_REFERENCE_ID"):
                ctx.append(f"affiliateReferenceId={os.environ['EBAY_EPN_REFERENCE_ID']}")
        pays = os.environ.get("EBAY_PAYS_LIVRAISON")
        if pays:
            loc = f"country={pays.upper()}"
            if os.environ.get("EBAY_CODE_POSTAL"):
                loc += f",zip={os.environ['EBAY_CODE_POSTAL']}"
            ctx.append("contextualLocation=" + quote(loc, safe=""))
        if ctx:
            h["X-EBAY-C-ENDUSERCTX"] = ",".join(ctx)
        return h

    # --- OAuth2 client credentials, jeton mis en cache jusqu'à expiration
    def jeton(self) -> str:
        cid, secret = os.environ["EBAY_CLIENT_ID"], os.environ["EBAY_CLIENT_SECRET"]
        cle = (cid, self.sandbox)
        with self._verrou:
            if self._jeton and self._cle_jeton == cle and time.time() < self._expire - 60:
                return self._jeton
            basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
            r = self.post(
                f"{self.hote}/identity/v1/oauth2/token",
                headers={"Authorization": f"Basic {basic}",
                         "Content-Type": "application/x-www-form-urlencoded"},
                data={"grant_type": "client_credentials", "scope": SCOPE},
            )
            d = r.json()
            self._jeton = d["access_token"]
            self._expire = time.time() + int(d.get("expires_in", 7200))
            self._cle_jeton = cle
            return self._jeton

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        requete = (requete or "").strip()[:100]  # q est tronqué à 100 caractères par eBay
        if not requete:
            return []
        params = {"q": requete, "limit": str(max(1, min(int(limite), LIMITE_MAX)))}
        if os.environ.get("EBAY_FILTRE"):           # ex. "conditions:{NEW}"
            params["filter"] = os.environ["EBAY_FILTRE"]
        url = f"{self.hote}/buy/browse/v1/item_summary/search"
        try:
            r = self.get(url, params=params, headers=self._entetes_auth())
        except requests.HTTPError as e:
            if e.response is None or e.response.status_code != 401:
                raise
            with self._verrou:          # jeton révoqué / expiré côté eBay : un seul nouvel essai
                self._jeton = None
            r = self.get(url, params=params, headers=self._entetes_auth())
        return convertir(r.json())[:limite]

    def _entetes_auth(self) -> dict:
        return {"Authorization": f"Bearer {self.jeton()}", **self._entetes_contexte()}
