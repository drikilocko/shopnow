"""AliExpress via l'API officielle AliExpress Open Platform (programme d'affiliation « Portals »).

Méthode : aliexpress.affiliate.product.query (recherche par mots-clés).
Passerelle actuelle : https://api-sg.aliexpress.com/sync (l'ancienne gw.api.taobao.com est abandonnée).
Signature : HMAC-SHA256 (clé = app secret) sur la concaténation triée « clévaleur » de tous les
paramètres (y compris `method`), en hexadécimal majuscule. MD5 (secret+params+secret) reste
accepté si ALIEXPRESS_SIGN_METHOD=md5.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time

from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

PASSERELLE = "https://api-sg.aliexpress.com/sync"
METHODE = "aliexpress.affiliate.product.query"
CLE_REPONSE = "aliexpress_affiliate_product_query_response"


def signer(secret: str, params: dict, sign_method: str = "sha256", api: str = "") -> str:
    """Signature AliExpress Open Platform.

    `api` = chemin de l'API pour les appels REST système (/auth/token/create...) ; vide pour /sync,
    où le nom de méthode voyage dans le paramètre `method`. Les valeurs vides et `sign` sont exclues.
    """
    corps = "".join(f"{k}{params[k]}" for k in sorted(params)
                    if k != "sign" and params[k] is not None and params[k] != "")
    if sign_method.lower() == "md5":
        return hashlib.md5(f"{secret}{corps}{secret}".encode("utf-8")).hexdigest().upper()
    return hmac.new(secret.encode("utf-8"), f"{api}{corps}".encode("utf-8"),
                    hashlib.sha256).hexdigest().upper()


def _note_sur_5(v) -> float | None:
    """'96.5%' (taux d'évaluations positives) -> 4.83 ; '4.7' -> 4.7."""
    if v in (None, ""):
        return None
    s = str(v).strip()
    f = nombre(s)
    if f is None:
        return None
    if s.endswith("%") or f > 5:
        f = f / 100 * 5
    return round(min(5.0, max(0.0, f)), 2)


def _premier(d: dict, *cles):
    for c in cles:
        v = d.get(c)
        if v not in (None, ""):
            return c, v
    return None, None


def _liste_produits(reponse: dict) -> list[dict]:
    """Trouve la liste des produits quelle que soit l'enveloppe (complète ou « simplify »)."""
    if not isinstance(reponse, dict):
        return []
    if "error_response" in reponse:
        e = reponse["error_response"] or {}
        raise RuntimeError(f"AliExpress : {e.get('code')} {e.get('msg') or e.get('sub_msg') or ''}".strip())
    if reponse.get("code") not in (None, "0", 0) and "message" in reponse:
        raise RuntimeError(f"AliExpress : {reponse.get('code')} {reponse.get('message')}")
    enveloppe = reponse.get(CLE_REPONSE) or reponse.get("aliexpress_affiliate_hotproduct_query_response") or reponse
    resp = enveloppe.get("resp_result", enveloppe) if isinstance(enveloppe, dict) else {}
    code = resp.get("resp_code")
    if code not in (None, 200, "200"):
        # 405 = « aucun résultat » côté AliExpress : ce n'est pas une panne
        if str(code) == "405":
            return []
        raise RuntimeError(f"AliExpress : resp_code {code} {resp.get('resp_msg', '')}")
    result = resp.get("result") or {}
    produits = result.get("products") or {}
    if isinstance(produits, dict):
        produits = produits.get("product") or []
    if isinstance(produits, dict):
        produits = [produits]
    return [p for p in produits if isinstance(p, dict)]


def convertir(reponse: dict, devise_defaut: str = "USD") -> list[Produit]:
    """Fonction pure : JSON de aliexpress.affiliate.product.query -> list[Produit]."""
    out = []
    for p in _liste_produits(reponse):
        try:
            cle_prix, brut_prix = _premier(p, "target_sale_price", "target_app_sale_price",
                                           "sale_price", "app_sale_price")
            prix = nombre(brut_prix)
            if not prix:
                continue
            devise = (p.get(f"{cle_prix}_currency") or p.get("target_sale_price_currency")
                      or p.get("sale_price_currency") or devise_defaut)
            # prix barré : même famille de devise que le prix retenu
            if cle_prix.startswith("target"):
                barre = nombre(p.get("target_original_price"))
            else:
                barre = nombre(p.get("original_price"))
            if barre is not None and barre <= prix:
                barre = None
            pid = str(p.get("product_id") or "")
            url = (p.get("promotion_link") or p.get("product_detail_url")
                   or (f"https://www.aliexpress.com/item/{pid}.html" if pid else ""))
            vendeur = p.get("shop_name") or (f"Boutique {p['shop_id']}" if p.get("shop_id") else None)
            out.append(Produit(
                source="aliexpress",
                id=pid,
                titre=str(p.get("product_title") or "").strip() or f"Produit {pid}",
                prix=prix,
                devise=str(devise).upper(),
                url=url,
                image=p.get("product_main_image_url"),
                prix_barre=barre,
                frais_livraison=None,       # non fourni par l'API d'affiliation
                note=_note_sur_5(p.get("evaluate_rate")),
                nb_avis=None,               # l'API ne donne pas le nombre d'avis
                nb_ventes=entier(p.get("lastest_volume")),
                vendeur=vendeur,
                delai_livraison_jours=entier(p.get("ship_to_days")),
                extra={k: v for k, v in {
                    "taux_avis_positifs": p.get("evaluate_rate"),
                    "remise": p.get("discount"),
                    "commission": p.get("commission_rate"),
                    "categorie": p.get("second_level_category_name") or p.get("first_level_category_name"),
                    "boutique_url": p.get("shop_url"),
                    "video": p.get("product_video_url"),
                    "lien_affilie": bool(p.get("promotion_link")),
                }.items() if v not in (None, "")},
            ))
        except Exception:  # un produit mal formé ne casse pas la recherche
            continue
    return out


class AliExpress(Source):
    nom = "aliexpress"
    libelle = "AliExpress"
    variables_env = ("ALIEXPRESS_APP_KEY", "ALIEXPRESS_APP_SECRET", "ALIEXPRESS_TRACKING_ID")
    inscription = "https://portals.aliexpress.com/ (affilié) puis https://openservice.aliexpress.com/ (app key)"

    def parametres(self, requete: str, limite: int) -> dict:
        devise = os.environ.get("ALIEXPRESS_DEVISE", "USD")
        params = {
            "app_key": os.environ["ALIEXPRESS_APP_KEY"],
            "method": METHODE,
            "sign_method": os.environ.get("ALIEXPRESS_SIGN_METHOD", "sha256").lower(),
            "timestamp": str(int(time.time() * 1000)),
            "format": "json",
            "v": "2.0",
            "keywords": requete,
            "page_no": "1",
            "page_size": str(max(1, min(50, limite))),
            "target_currency": devise,
            "target_language": os.environ.get("ALIEXPRESS_LANGUE", "FR"),
            "ship_to_country": os.environ.get("ALIEXPRESS_PAYS", "FR"),
            "tracking_id": os.environ["ALIEXPRESS_TRACKING_ID"],
            "fields": "",  # vide = tous les champs
        }
        tri = os.environ.get("ALIEXPRESS_TRI")  # ex. LAST_VOLUME_DESC, SALE_PRICE_ASC
        if tri:
            params["sort"] = tri
        params = {k: v for k, v in params.items() if v != ""}
        params["sign"] = signer(os.environ["ALIEXPRESS_APP_SECRET"], params, params["sign_method"])
        return params

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        params = self.parametres(requete, limite)
        r = self.post(PASSERELLE, data=params,
                      headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8"})
        return convertir(r.json(), params["target_currency"])[:limite]
