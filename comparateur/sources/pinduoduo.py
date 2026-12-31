"""Pinduoduo via l'API officielle et gratuite 多多进宝 (Duoduo Jinbao, programme d'affiliation).

Méthode : pdd.ddk.goods.search (recherche par mots-clés).
Passerelle : https://gw-api.pinduoduo.com/api/router (POST, formulaire).
Signature : MD5(client_secret + concaténation triée « clévaleur » + client_secret), hexa MAJUSCULE.
Prix en fen (centimes de yuan) : min_group_price, min_normal_price, coupon_discount.
`goods_id` est retiré : l'identifiant est `goods_sign` (goods_id chiffré).

Lien produit : la recherche ne renvoie AUCUNE URL. Pinduoduo ne documente pas d'URL publique
construite à partir de goods_sign ; le seul lien officiel vient de
pdd.ddk.goods.promotion.url.generate. On fait donc UN seul appel groupé (goods_sign_list = tous
les résultats) avec un délai court ; s'il échoue, repli sur une URL de recherche du site mobile.
PINDUODUO_LIENS=0 supprime ce second appel (recherche plus rapide, liens de repli).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from urllib.parse import quote

from comparateur.modele import Produit
from comparateur.sources.base import Source, nombre

PASSERELLE = "https://gw-api.pinduoduo.com/api/router"
METHODE = "pdd.ddk.goods.search"
METHODE_LIEN = "pdd.ddk.goods.promotion.url.generate"
CLE_REPONSE = "goods_search_response"
CLE_REPONSE_LIEN = "goods_promotion_url_generate_response"
DELAI_LIEN = 3  # secondes : le lien affilié ne doit pas ralentir la recherche

# Évaluations boutique (DSR) données en texte, comparées à la moyenne de la catégorie
DSR = {"高": 1.0, "中": 0.7, "一般": 0.7, "平": 0.7, "低": 0.4}
TYPES_MARCHAND = {1: "particulier", 2: "entreprise", 3: "boutique officielle (旗舰店)",
                  4: "boutique de marque (专卖店)", 5: "boutique spécialisée (专营店)",
                  6: "boutique ordinaire"}


def signer(secret: str, params: dict) -> str:
    """Signature Pinduoduo Open Platform (MD5). `sign` et les valeurs vides sont exclus."""
    corps = "".join(f"{k}{params[k]}" for k in sorted(params)
                    if k != "sign" and params[k] is not None and params[k] != "")
    return hashlib.md5(f"{secret}{corps}{secret}".encode("utf-8")).hexdigest().upper()


def quantite_chinoise(v) -> int | None:
    """'10万+' -> 100000 ; '1.5万' -> 15000 ; '3亿+' -> 300000000 ; '已拼2,345件' -> 2345 ; 12 -> 12."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v).replace(",", "").replace("，", "").replace(" ", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(万|亿|千|k|w)?", s, re.IGNORECASE)
    if not m:
        return None
    mult = {"万": 10_000, "w": 10_000, "亿": 100_000_000, "千": 1000, "k": 1000}.get(
        (m.group(2) or "").lower(), 1)
    return int(round(float(m.group(1)) * mult))


def _fen(v) -> float | None:
    """Montant en fen (int ou texte) -> yuan."""
    f = nombre(v)
    return None if f is None else round(f / 100, 2)


def _note_vendeur(p: dict) -> float | None:
    """Moyenne des trois DSR texte (description, service, logistique) -> 0..1."""
    vals = [DSR[t] for t in (str(p.get(k) or "").strip() for k in ("desc_txt", "serv_txt", "lgst_txt"))
            if t in DSR]
    return round(sum(vals) / len(vals), 2) if vals else None


def _verifier_erreur(reponse: dict, nom: str = "Pinduoduo"):
    if isinstance(reponse, dict) and "error_response" in reponse:
        e = reponse["error_response"] or {}
        raise RuntimeError(f"{nom} : {e.get('error_code')} {e.get('error_msg') or ''} "
                           f"{e.get('sub_msg') or ''}".strip())


def _liste_produits(reponse) -> list[dict]:
    if not isinstance(reponse, dict):
        return []
    _verifier_erreur(reponse)
    corps = reponse.get(CLE_REPONSE) or {}
    liste = corps.get("goods_list") if isinstance(corps, dict) else None
    return [p for p in (liste or []) if isinstance(p, dict)]


def url_repli(titre: str) -> str:
    """Page de recherche du site mobile Pinduoduo (aucune URL produit n'est documentée)."""
    return f"https://mobile.yangkeduo.com/search_result.html?search_key={quote(titre[:60])}"


def convertir(reponse: dict, liens: dict | None = None) -> list[Produit]:
    """Fonction pure : JSON de pdd.ddk.goods.search -> list[Produit] (prix en CNY).

    `liens` : {goods_sign: url} issus de pdd.ddk.goods.promotion.url.generate (facultatif).
    """
    liens = liens or {}
    out = []
    for p in _liste_produits(reponse):
        try:
            groupe = _fen(p.get("min_group_price"))
            normal = _fen(p.get("min_normal_price"))
            base = groupe or normal
            if not base:
                continue
            # coupon applicable si le seuil de commande est atteint par le prix de groupe
            coupon = _fen(p.get("coupon_discount")) or 0.0
            seuil = _fen(p.get("coupon_min_order_amount")) or 0.0
            if not p.get("has_coupon", coupon > 0) or coupon >= base or seuil > base:
                coupon = 0.0
            prix = round(base - coupon, 2)
            barre = normal if normal and normal > prix else None
            sign = str(p.get("goods_sign") or "")
            titre = str(p.get("goods_name") or "").strip() or f"Produit {sign[:12]}"
            mt = p.get("merchant_type")
            out.append(Produit(
                source="pinduoduo",
                id=sign,
                titre=titre,
                prix=prix,
                devise="CNY",
                url=liens.get(sign) or url_repli(titre),
                image=p.get("goods_thumbnail_url") or p.get("goods_image_url"),
                prix_barre=barre,
                frais_livraison=None,      # non fourni (souvent 包邮 en Chine, jamais vers la France)
                note=None,                 # l'API ne donne pas de note produit
                nb_avis=None,
                nb_ventes=quantite_chinoise(p.get("sales_tip")),
                vendeur=p.get("mall_name") or None,
                note_vendeur=_note_vendeur(p),
                extra={k: v for k, v in {
                    "prix_groupe": groupe,
                    "prix_seul": normal,
                    "coupon": coupon or None,
                    "ventes_texte": p.get("sales_tip"),
                    "dsr": "/".join(str(p.get(k) or "?") for k in ("desc_txt", "serv_txt", "lgst_txt"))
                           if any(p.get(k) for k in ("desc_txt", "serv_txt", "lgst_txt")) else None,
                    "type_marchand": TYPES_MARCHAND.get(mt, mt),
                    "marque": p.get("brand_name"),
                    "categorie": p.get("category_name") or p.get("opt_name"),
                    "tags": p.get("unified_tags") or None,
                    "commission_pour_mille": p.get("promotion_rate"),
                    "lien_affilie": sign in liens,
                }.items() if v not in (None, "")},
            ))
        except Exception:  # un produit mal formé ne casse pas la recherche
            continue
    return out


def extraire_liens(reponse: dict, signs: list[str]) -> dict:
    """Réponse de promotion.url.generate -> {goods_sign: url}. L'ordre suit goods_sign_list."""
    _verifier_erreur(reponse, "Pinduoduo (lien)")
    corps = (reponse or {}).get(CLE_REPONSE_LIEN) or {}
    liste = corps.get("goods_promotion_url_list") or []
    out = {}
    for i, u in enumerate(liste):
        if not isinstance(u, dict):
            continue
        url = u.get("mobile_short_url") or u.get("short_url") or u.get("mobile_url") or u.get("url")
        sign = u.get("goods_sign") or (signs[i] if i < len(signs) else None)
        if url and sign:
            out[sign] = url
    return out


class Pinduoduo(Source):
    nom = "pinduoduo"
    langue = "zh"
    libelle = "Pinduoduo"
    variables_env = ("PINDUODUO_CLIENT_ID", "PINDUODUO_CLIENT_SECRET", "PINDUODUO_PID")
    inscription = "https://jinbao.pinduoduo.com/ (compte 多多进宝 + pid) puis https://open.pinduoduo.com/ (client_id)"
    delai = 8
    cout = "gratuit"
    marches = ("cn", "fr")

    def _commun(self, methode: str) -> dict:
        return {
            "type": methode,
            "client_id": os.environ["PINDUODUO_CLIENT_ID"],
            "timestamp": str(int(time.time())),
            "data_type": "JSON",
            "pid": os.environ["PINDUODUO_PID"],
            # obligatoire pour un pid « 备案 » : identifiant opaque de l'utilisateur final
            "custom_parameters": json.dumps({"uid": os.environ.get("PINDUODUO_UID", "comparateur")},
                                            separators=(",", ":")),
        }

    def _signe(self, params: dict) -> dict:
        params = {k: v for k, v in params.items() if v not in (None, "")}
        params["sign"] = signer(os.environ["PINDUODUO_CLIENT_SECRET"], params)
        return params

    def parametres(self, requete: str, limite: int) -> dict:
        params = self._commun(METHODE)
        params.update({
            "keyword": requete,
            "page": "1",
            "page_size": str(max(10, min(100, limite))),  # minimum accepté : 10
            "sort_type": os.environ.get("PINDUODUO_TRI", "0"),  # 0 = pertinence, 6 = ventes desc.
        })
        return self._signe(params)

    def parametres_liens(self, signs: list[str], search_id: str | None) -> dict:
        params = self._commun(METHODE_LIEN)
        params.update({
            "goods_sign_list": json.dumps(signs, separators=(",", ":")),
            "search_id": search_id or "",
            "generate_short_url": "true",
        })
        return self._signe(params)

    def _liens(self, signs: list[str], search_id: str | None) -> dict:
        if not signs or os.environ.get("PINDUODUO_LIENS", "1") == "0":
            return {}
        try:
            r = self.post(PASSERELLE, data=self.parametres_liens(signs, search_id), timeout=DELAI_LIEN)
            return extraire_liens(r.json(), signs)
        except Exception:  # le lien affilié est un bonus : repli silencieux
            return {}

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        r = self.post(PASSERELLE, data=self.parametres(requete, limite), timeout=5)
        reponse = r.json()
        brut = _liste_produits(reponse)[:limite]
        signs = [str(p["goods_sign"]) for p in brut if p.get("goods_sign")]
        search_id = (reponse.get(CLE_REPONSE) or {}).get("search_id")
        liens = self._liens(signs, search_id)
        return convertir(reponse, liens)[:limite]
