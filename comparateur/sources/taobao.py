"""Taobao / Tmall via l'API officielle Taobao Union (淘宝联盟 / Alimama), passerelle TOP.

Méthode : taobao.tbk.dg.material.optional.upgrade (recherche par mots-clés, « 物料搜索升级版 »).
L'ancienne taobao.tbk.dg.material.optional (réponse « à plat ») est dépréciée par Alimama ;
`convertir()` comprend les deux formats, et TAOBAO_METHODE permet de basculer.
Passerelle : https://eco.taobao.com/router/rest (gw.api.taobao.com/router/rest est équivalente).
Signature : MD5 en hexadécimal majuscule de « secret + clévaleur triés + secret » (sign_method=md5),
ou HMAC-MD5 / HMAC-SHA256 avec le secret comme clé (sign_method=hmac / hmac-sha256).
Le timestamp est au format « AAAA-MM-JJ HH:MM:SS », heure de Pékin (UTC+8).
"""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

PASSERELLE = "https://eco.taobao.com/router/rest"
METHODE = "taobao.tbk.dg.material.optional.upgrade"
PEKIN = timezone(timedelta(hours=8))


def signer(secret: str, params: dict, sign_method: str = "md5") -> str:
    """Signature TOP (Taobao Open Platform). `sign` et les valeurs vides sont exclus."""
    corps = "".join(f"{k}{params[k]}" for k in sorted(params)
                    if k != "sign" and params[k] is not None and params[k] != "")
    m = sign_method.lower()
    if m == "md5":
        return hashlib.md5(f"{secret}{corps}{secret}".encode("utf-8")).hexdigest().upper()
    algo = hashlib.sha256 if m == "hmac-sha256" else hashlib.md5
    return hmac.new(secret.encode("utf-8"), corps.encode("utf-8"), algo).hexdigest().upper()


def horodatage(maintenant: datetime | None = None) -> str:
    """Timestamp TOP : heure de Pékin, 'AAAA-MM-JJ HH:MM:SS'."""
    return (maintenant or datetime.now(timezone.utc)).astimezone(PEKIN).strftime("%Y-%m-%d %H:%M:%S")


def _https(url) -> str | None:
    """Les URL Taobao sont souvent sans protocole ('//s.click.taobao.com/...')."""
    if not url:
        return None
    url = str(url).strip()
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("http://"):
        return "https://" + url[7:]
    return url


def _liste(v, cle: str) -> list:
    """Les listes TOP sont enveloppées : {"map_data": [...]} ; parfois un dict seul."""
    if isinstance(v, dict):
        v = v.get(cle, [])
    if isinstance(v, dict):
        v = [v]
    return [x for x in (v or []) if isinstance(x, dict)]


def _verifier_erreur(reponse: dict) -> None:
    e = reponse.get("error_response")
    if not e:
        return
    texte = f"{e.get('sub_msg') or ''} {e.get('msg') or ''}"
    if "无结果" in texte or "no result" in texte.lower():
        raise _AucunResultat
    raise RuntimeError(f"Taobao : {e.get('code')} {e.get('sub_code') or ''} "
                       f"{e.get('sub_msg') or e.get('msg') or ''}".strip())


class _AucunResultat(Exception):
    pass


def _articles(reponse: dict) -> list[dict]:
    if not isinstance(reponse, dict):
        return []
    try:
        _verifier_erreur(reponse)
    except _AucunResultat:
        return []
    corps = next((v for k, v in reponse.items()
                  if k.startswith("tbk_dg_material_optional") and isinstance(v, dict)), reponse)
    return _liste(corps.get("result_list"), "map_data")


def _coupon_upgrade(ppi: dict) -> float | None:
    """Somme des remises « 券 » (coupons) dans le chemin de calcul du prix final."""
    total = 0.0
    for etape in _liste(ppi.get("final_promotion_path_list"), "final_promotion_path_map_data"):
        if "券" in str(etape.get("promotion_title") or "") + str(etape.get("promotion_desc") or ""):
            total += nombre(etape.get("promotion_fee")) or 0.0
    return round(total, 2) or None


def _champs(a: dict) -> dict:
    """Ramène les deux formats (upgrade imbriqué / ancien à plat) à un dict commun."""
    if "item_basic_info" in a or "price_promotion_info" in a:
        b = a.get("item_basic_info") or {}
        ppi = a.get("price_promotion_info") or {}
        pub = a.get("publish_info") or {}
        zk = nombre(ppi.get("zk_final_price"))
        final = nombre(ppi.get("final_promotion_price"))
        coupon = _coupon_upgrade(ppi)
        if final is None and zk is not None and coupon:
            final = zk - coupon
        revenu = pub.get("income_info") or {}
        promos = [t.get("tag_name") for t in _liste(ppi.get("promotion_tag_list"), "promotion_tag_map_data")
                  if t.get("tag_name")]
        return {
            "id": a.get("item_id"), "titre": b.get("title") or b.get("short_title"),
            "image": b.get("pict_url") or b.get("white_image"), "zk": zk,
            "reserve": nombre(ppi.get("reserve_price")), "final": final, "coupon": coupon,
            "volume": b.get("volume"), "boutique": b.get("shop_title"), "user_type": b.get("user_type"),
            "ville": b.get("provcity"), "dsr": None, "port": None,
            "lien": pub.get("coupon_share_url") or pub.get("click_url"),
            "commission": revenu.get("commission_rate") or pub.get("income_rate"),
            "categorie": b.get("category_name") or b.get("level_one_category_name"),
            "marque": b.get("brand_name"), "promos": promos or None,
            "classement_tmall": (a.get("tmall_rank_info") or {}).get("tmall_rank_text"),
        }
    zk = nombre(a.get("zk_final_price"))
    coupon = nombre(a.get("coupon_amount")) or None
    final = None
    if zk is not None and coupon:
        seuil = nombre(a.get("coupon_start_fee"))
        if seuil is None or zk >= seuil:  # coupon « 满X减Y » : utilisable seulement au-dessus de X
            final = zk - coupon
        else:
            coupon = None
    taux = nombre(a.get("commission_rate"))
    return {
        "id": a.get("item_id") or a.get("num_iid"), "titre": a.get("title") or a.get("short_title"),
        "image": a.get("pict_url") or a.get("white_image"), "zk": zk,
        "reserve": nombre(a.get("reserve_price")), "final": final, "coupon": coupon,
        "volume": a.get("volume"), "boutique": a.get("shop_title") or a.get("nick"),
        "user_type": a.get("user_type"), "ville": a.get("provcity"), "dsr": a.get("shop_dsr"),
        "port": nombre(a.get("real_post_fee")),
        "lien": a.get("coupon_share_url") or a.get("url") or a.get("item_url"),
        # ancien format : 1550 = 15,5 %
        "commission": f"{taux / 100:g}%" if taux and taux > 100 else a.get("commission_rate"),
        "categorie": a.get("category_name") or a.get("level_one_category_name"),
        "marque": None, "promos": None, "classement_tmall": None,
    }


def _ventes(v) -> int | None:
    """12000 / '3500' / '1.2万' / '10万+' -> int."""
    if isinstance(v, str) and "万" in v:
        f = nombre(v.split("万")[0])
        return None if f is None else int(f * 10_000)
    return entier(v)


def _dsr(v) -> float | None:
    """shop_dsr : 48756 -> 4.8756 / 5 -> fiabilité 0-1 (≈ 0.975)."""
    f = nombre(v)
    if not f:
        return None
    while f > 5:
        f /= 10
    return round(min(1.0, f / 5), 3)


def convertir(reponse: dict) -> list[Produit]:
    """Fonction pure : JSON de taobao.tbk.dg.material.optional(.upgrade) -> list[Produit] (CNY)."""
    out = []
    for a in _articles(reponse):
        try:
            c = _champs(a)
            prix_affiche = c["zk"] if c["zk"] is not None else c["reserve"]
            prix = c["final"] if c["final"] and c["final"] > 0 else prix_affiche
            if not prix or prix <= 0:
                continue
            prix = round(prix, 2)
            barre = max((v for v in (c["reserve"], prix_affiche) if v), default=None)
            if barre is not None and barre <= prix:
                barre = None
            pid = str(c["id"] or "")
            tmall = str(c["user_type"]) == "1"
            url = _https(c["lien"])
            if not url and pid:
                url = (f"https://{'detail.tmall.com' if tmall else 'item.taobao.com'}/item.htm?id={pid}"
                       if pid.isdigit() else f"https://uland.taobao.com/item/edetail?id={pid}")
            if not url:
                continue
            out.append(Produit(
                source="taobao",
                id=pid,
                titre=str(c["titre"] or "").strip() or f"Produit {pid}",
                prix=prix,
                devise="CNY",
                url=url,
                image=_https(c["image"]),
                prix_barre=barre,
                frais_livraison=c["port"],          # en Chine seulement ; souvent absent (None)
                note=None,                          # l'API d'affiliation ne donne pas de note produit
                nb_avis=None,
                nb_ventes=_ventes(c["volume"]),      # ventes des 30 derniers jours
                vendeur=c["boutique"],
                # sans DSR (format upgrade), une boutique Tmall (marques, entreprises vérifiées) vaut 0,9
                note_vendeur=_dsr(c["dsr"]) if c["dsr"] else (0.9 if tmall else None),
                delai_livraison_jours=None,
                extra={k: v for k, v in {
                    "tmall": tmall,
                    "type_boutique": "Tmall" if tmall else "Taobao",
                    "prix_avant_coupon": prix_affiche if c["coupon"] or (c["final"] and prix_affiche
                                                                          and c["final"] < prix_affiche) else None,
                    "coupon": c["coupon"],
                    "prix_apres_coupon": prix if c["coupon"] else None,
                    "ville": c["ville"],
                    "dsr_boutique": c["dsr"],
                    "commission": c["commission"],
                    "categorie": c["categorie"],
                    "marque": c["marque"],
                    "promotions": c["promos"],
                    "classement_tmall": c["classement_tmall"],
                    "livraison": "Chine continentale uniquement : transitaire (集运) nécessaire vers la France",
                    "lien_affilie": "s.click.taobao.com" in (url or "") or "uland.taobao.com/coupon" in (url or ""),
                }.items() if v not in (None, "", [])},
            ))
        except Exception:  # un article mal formé ne casse pas la recherche
            continue
    return out


class Taobao(Source):
    nom = "taobao"
    langue = "zh"
    libelle = "Taobao / Tmall"
    variables_env = ("TAOBAO_APP_KEY", "TAOBAO_APP_SECRET", "TAOBAO_ADZONE_ID")
    inscription = "https://pub.alimama.com/ (compte Taobao Union) puis https://open.taobao.com/ (app key)"
    delai = 8
    cout = "gratuit"
    marches = ("cn", "fr")

    def parametres(self, requete: str, limite: int, maintenant: datetime | None = None) -> dict:
        params = {
            "method": os.environ.get("TAOBAO_METHODE", METHODE),
            "app_key": os.environ["TAOBAO_APP_KEY"],
            "sign_method": os.environ.get("TAOBAO_SIGN_METHOD", "md5").lower(),
            "timestamp": horodatage(maintenant),
            "format": "json",
            "v": "2.0",
            "adzone_id": os.environ["TAOBAO_ADZONE_ID"],
            "q": requete,
            "page_no": "1",
            "page_size": str(max(1, min(100, limite))),
            "sort": os.environ.get("TAOBAO_TRI", ""),           # ex. total_sales_des, price_asc
            "material_id": os.environ.get("TAOBAO_MATERIAL_ID", ""),
            "is_tmall": "true" if os.environ.get("TAOBAO_TMALL_SEUL") == "1" else "",
            "has_coupon": "true" if os.environ.get("TAOBAO_AVEC_COUPON") == "1" else "",
        }
        params = {k: v for k, v in params.items() if v != ""}
        params["sign"] = signer(os.environ["TAOBAO_APP_SECRET"], params, params["sign_method"])
        return params

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        params = self.parametres(requete, limite)
        r = self.post(PASSERELLE, data=params, timeout=self.delai,
                      headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8"})
        return convertir(r.json())[:limite]
