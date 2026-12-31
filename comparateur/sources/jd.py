"""JD.com (京东) via l'API officielle JD Union (京东联盟) — programme d'affiliation gratuit.

Méthode : jd.union.open.goods.query (recherche par mot-clé, paramètre métier `goodsReqDTO`).
Passerelle : https://api.jd.com/routerjson (paramètres système + `360buy_param_json`).
Signature : MD5(secret + concaténation triée « clévaleur » + secret), hexadécimal majuscule.
Horodatage : "AAAA-MM-JJ HH:MM:SS" à l'heure de Pékin (GMT+8), v=1.0.
La réponse contient `queryResult`, une CHAÎNE JSON à décoder une seconde fois.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

PASSERELLE = "https://api.jd.com/routerjson"
METHODE = "jd.union.open.goods.query"
# JD écrit « responce » (sic) ; on accepte aussi l'orthographe correcte au cas où.
CLES_REPONSE = ("jd_union_open_goods_query_responce", "jd_union_open_goods_query_response",
                "jd_union_open_goods_jingfen_query_responce", "jd_union_open_goods_jingfen_query_response")
TZ_PEKIN = timezone(timedelta(hours=8))
TAILLE_MAX = 30  # pageSize maximal de goods.query


def signer(secret: str, params: dict) -> str:
    """Signature JOS / JD Union : MD5(secret + k1v1k2v2... triés + secret) en majuscules.

    `sign` et les valeurs vides sont exclus.
    """
    corps = "".join(f"{k}{params[k]}" for k in sorted(params)
                    if k != "sign" and params[k] is not None and params[k] != "")
    return hashlib.md5(f"{secret}{corps}{secret}".encode("utf-8")).hexdigest().upper()


def horodatage(maintenant: datetime | None = None) -> str:
    """Heure de Pékin au format attendu par la passerelle."""
    m = (maintenant or datetime.now(timezone.utc)).astimezone(TZ_PEKIN)
    return m.strftime("%Y-%m-%d %H:%M:%S")


def note_depuis_taux(taux) -> float | None:
    """goodCommentsShare (taux d'avis positifs en %, ex. 98 ou 98.5) -> note sur 5.

    Conversion linéaire : note = taux / 100 * 5 (98 % -> 4,9). Une valeur ≤ 1 est lue comme
    une fraction (0,98 -> 98 %). Un taux positif surestime un peu une moyenne d'étoiles.
    """
    f = nombre(taux)
    if f is None or f < 0:
        return None
    if f <= 1:
        f *= 100
    return round(min(5.0, f / 100 * 5), 2)


def fiabilite_vendeur(owner, shop_level) -> float | None:
    """0..1. Vente directe JD (owner "g", 自营) = 0,95 ; sinon note de boutique ramenée sur 1."""
    if str(owner or "").lower() == "g":
        return 0.95
    f = nombre(shop_level)
    if not f:
        return None
    echelle = 5 if f <= 5 else (10 if f <= 10 else 100)
    return round(min(1.0, f / echelle), 2)


def _url(u) -> str | None:
    if not u:
        return None
    u = str(u).strip()
    if u.startswith("//"):
        return "https:" + u
    if not u.startswith("http"):
        return "https://" + u
    return u


def _premiere_image(info) -> str | None:
    if not isinstance(info, dict):
        return None
    liste = info.get("imageList") or []
    if isinstance(liste, dict):
        liste = [liste]
    for im in liste:
        if isinstance(im, dict) and im.get("url"):
            return _url(im["url"])
    return _url(info.get("whiteImage"))


def _meilleur_coupon(info) -> dict | None:
    if not isinstance(info, dict):
        return None
    liste = info.get("couponList") or []
    if isinstance(liste, dict):
        liste = [liste]
    liste = [c for c in liste if isinstance(c, dict)]
    if not liste:
        return None
    best = [c for c in liste if str(c.get("isBest")) == "1"]
    return (best or liste)[0]


def _donnees(reponse) -> list[dict]:
    """Ouvre l'enveloppe JOS, décode la chaîne `queryResult` et renvoie la liste `data`."""
    if not isinstance(reponse, dict):
        return []
    if "error_response" in reponse:
        e = reponse["error_response"] or {}
        raise RuntimeError(f"JD : {e.get('code')} {e.get('zh_desc') or e.get('en_desc') or e.get('msg') or ''}".strip())
    enveloppe = next((reponse[c] for c in CLES_REPONSE if c in reponse), reponse)
    if not isinstance(enveloppe, dict):
        return []
    if str(enveloppe.get("code", "0")) not in ("0", ""):
        raise RuntimeError(f"JD : passerelle code {enveloppe.get('code')}")
    res = enveloppe.get("queryResult", enveloppe.get("result", enveloppe))
    if isinstance(res, str):
        try:
            res = json.loads(res)
        except ValueError:
            raise RuntimeError("JD : queryResult illisible")
    if not isinstance(res, dict):
        return []
    code = res.get("code")
    if code not in (None, 200, "200"):
        raise RuntimeError(f"JD : {code} {res.get('message', '')}".strip())
    data = res.get("data") or []
    if isinstance(data, dict):
        data = [data]
    return [p for p in data if isinstance(p, dict)]


def convertir(reponse: dict) -> list[Produit]:
    """Fonction pure : JSON de jd.union.open.goods.query -> list[Produit] (prix en CNY)."""
    out = []
    for p in _donnees(reponse):
        try:
            pi = p.get("priceInfo") or {}
            prix_jd = nombre(pi.get("price"))
            candidats = [v for v in (nombre(pi.get("lowestCouponPrice")), nombre(pi.get("lowestPrice")),
                                     prix_jd) if v]
            if not candidats:
                continue
            prix = min(candidats)  # meilleur prix réellement payable (coupon / promo compris)
            barre = prix_jd if prix_jd and prix_jd > prix else None
            sku = str(p.get("skuId") or "")
            url = _url(p.get("materialUrl")) or (f"https://item.jd.com/{sku}.html" if sku else "")
            shop = p.get("shopInfo") or {}
            owner = p.get("owner")
            coupon = _meilleur_coupon(p.get("couponInfo"))
            nb_avis = entier(p.get("comments") if p.get("comments") is not None else p.get("commentCount"))
            cat = p.get("categoryInfo") or {}
            out.append(Produit(
                source="jd",
                id=sku,
                titre=str(p.get("skuName") or "").strip() or f"Produit {sku}",
                prix=prix,
                devise="CNY",
                url=url,
                image=_premiere_image(p.get("imageInfo")),
                prix_barre=barre,
                frais_livraison=None,       # non fourni ; et JD ne livre en général qu'en Chine
                note=note_depuis_taux(p.get("goodCommentsShare")),
                nb_avis=nb_avis,
                nb_ventes=entier(p.get("inOrderCount30Days")),
                vendeur=shop.get("shopName") or (f"Boutique {shop['shopId']}" if shop.get("shopId") else None),
                note_vendeur=fiabilite_vendeur(owner, shop.get("shopLevel")),
                delai_livraison_jours=None,
                extra={k: v for k, v in {
                    "autogere_jd": str(owner or "").lower() == "g" or None,
                    "taux_avis_positifs": p.get("goodCommentsShare"),
                    "prix_jd": prix_jd,
                    "type_prix_bas": pi.get("lowestPriceType"),  # 1 normal, 2 拼购, 3 秒杀
                    "coupon_remise": coupon.get("discount") if coupon else None,
                    "coupon_seuil": coupon.get("quota") if coupon else None,
                    "coupon_lien": _url(coupon.get("link")) if coupon else None,
                    "commission": (p.get("commissionInfo") or {}).get("commissionShare"),
                    "categorie": cat.get("cid3Name") or cat.get("cid2Name") or cat.get("cid1Name"),
                    "marque": p.get("brandName"),
                    "niveau_boutique": shop.get("shopLevel"),
                }.items() if v not in (None, "")},
            ))
        except Exception:  # un produit mal formé ne casse pas la recherche
            continue
    return out


class JD(Source):
    nom = "jd"
    langue = "zh"
    libelle = "JD.com"
    variables_env = ("JD_APP_KEY", "JD_APP_SECRET")
    inscription = "https://union.jd.com/ (compte affilié) puis https://union.jd.com/manager/webMng (clés API)"
    delai = 8
    cout = "gratuit"
    marches = ("cn", "fr")

    def parametres(self, requete: str, limite: int, maintenant: datetime | None = None) -> dict:
        req = {
            "keyword": requete,
            "pageIndex": 1,
            "pageSize": max(1, min(TAILLE_MAX, limite)),
        }
        tri = os.environ.get("JD_TRI")  # ex. inOrderCount30Days, comments, goodComments, price
        if tri:
            req["sortName"], req["sort"] = tri, os.environ.get("JD_ORDRE", "desc")
        if os.environ.get("JD_AUTOGERE_SEUL") == "1":
            req["owner"] = "g"
        params = {
            "app_key": os.environ["JD_APP_KEY"],
            "method": METHODE,
            "timestamp": horodatage(maintenant),
            "format": "json",
            "v": "1.0",
            "sign_method": "md5",
            "360buy_param_json": json.dumps({"goodsReqDTO": req}, ensure_ascii=False, separators=(",", ":")),
        }
        params["sign"] = signer(os.environ["JD_APP_SECRET"], params)
        return params

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        params = self.parametres(requete, limite)
        r = self.post(PASSERELLE, data=params, timeout=self.delai,
                      headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8"})
        return convertir(r.json())[:limite]
