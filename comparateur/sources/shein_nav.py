"""SHEIN — page publique de résultats https://fr.shein.com/pdsearch/<q>/, lue par le navigateur local.

Active par défaut (NAVIGATEUR_SOURCES restreint la liste, « aucune » la coupe). Règles strictes (aucune
résolution de captcha, aucun camouflage du navigateur, faible volume, arrêt + pause 30 min sur la
page de risque SHEIN) : voir comparateur/navigateur.py et docs/sources/navigateur.md.

Lecture du JSON embarqué par la page (`var gbRawData = {...}`, ou __NEXT_DATA__ / tout script qui
contient la liste de produits) plutôt que du CSS : goods_id, goods_name, salePrice / retailPrice (EUR),
goods_img (img.ltwebstatic.com), comment_num, comment_rank_average.
"""
from __future__ import annotations

import json
import re
from urllib.parse import quote

from comparateur import navigateur
from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

DOMAINE = "fr.shein.com"
URL_RECHERCHE = "https://fr.shein.com/pdsearch/{q}/"
PRET_JS = ("(typeof gbRawData !== 'undefined' && !!gbRawData) "
           "|| document.querySelectorAll('section.product-card, .product-list__item').length >= 8")
_MARQUEURS = (r"var\s+gbRawData\s*=", r"window\.gbRawData\s*=", r"window\.__NEXT_DATA__\s*=",
              r'<script[^>]+id="__NEXT_DATA__"[^>]*>')


def donnees_embarquees(page: str) -> list:
    """Objets JSON embarqués dans la page (gbRawData, __NEXT_DATA__...). Pur."""
    out = []
    dec = json.JSONDecoder()
    for motif in _MARQUEURS:
        for m in re.finditer(motif, page or ""):
            i = m.end()
            while i < len(page) and page[i] in " \t\r\n":
                i += 1
            if i < len(page) and page[i] == "{":
                try:
                    obj, _ = dec.raw_decode(page, i)
                    out.append(obj)
                except ValueError:
                    pass
    return out


def _listes_produits(obj, profondeur: int = 0):
    """Toutes les listes de dicts qui ressemblent à des produits SHEIN (goods_id + goods_name)."""
    if profondeur > 12:
        return
    if isinstance(obj, list):
        if obj and isinstance(obj[0], dict) and "goods_id" in obj[0] and "goods_name" in obj[0]:
            yield obj
            return
        for v in obj[:50]:
            yield from _listes_produits(v, profondeur + 1)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _listes_produits(v, profondeur + 1)


def _prix(v) -> float | None:
    if isinstance(v, dict):
        v = v.get("amount") if v.get("amount") not in (None, "") else v.get("amountWithSymbol")
    f = nombre(v)
    return f if f and f > 0 else None


def _https(u) -> str | None:
    if not u or not isinstance(u, str):
        return None
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("/"):
        return f"https://{DOMAINE}{u}"
    return u if u.startswith("http") else None


def _devise(objs: list) -> str:
    for o in objs:
        if isinstance(o, dict) and isinstance(o.get("currency"), str) and len(o["currency"]) == 3:
            return o["currency"].upper()
    return "EUR"


def convertir_json(objs: list) -> list[Produit]:
    """Objets embarqués (voir donnees_embarquees) -> list[Produit]. Pur."""
    devise = _devise(objs)
    out, vus = [], set()
    for o in objs:
        for liste in _listes_produits(o):
            for g in liste:
                if not isinstance(g, dict):
                    continue
                gid = str(g.get("goods_id") or "").strip()
                titre = (g.get("goods_name") or "").strip()
                if not gid or not titre or gid in vus or g.get("soldOutStatus") is True:
                    continue
                prix = _prix(g.get("salePrice")) or _prix(g.get("retailPrice"))
                if not prix:
                    continue
                vus.add(gid)
                barre = _prix(g.get("retailPrice"))
                if barre is not None and barre <= prix:
                    barre = None
                nom_url = g.get("goods_url_name")
                url = (f"https://{DOMAINE}/{nom_url}-p-{gid}.html" if nom_url
                       else _https((g.get("detail_url") or "").split("?")[0]) or f"https://{DOMAINE}/p-{gid}.html")
                note = nombre(g.get("comment_rank_average"))
                nb = entier(g.get("comment_num"))
                extra = {"domaine": DOMAINE, "lu_par": "navigateur", "goods_sn": g.get("goods_sn")}
                if g.get("cate_name"):
                    extra["categorie"] = g["cate_name"]
                if barre:
                    extra["remise_pct"] = round((1 - prix / barre) * 100)
                if nb == 1001 or str(g.get("comment_num_show") or "").endswith("+"):
                    extra["nb_avis_plus"] = True       # SHEIN affiche « 1000+ »
                out.append(Produit(
                    source="shein_nav",
                    id=gid,
                    titre=titre,
                    prix=prix,
                    devise=devise,
                    url=url,
                    image=_https(g.get("goods_img")),
                    prix_barre=barre,
                    frais_livraison=None,
                    note=note if note and 0 < note <= 5 else None,
                    nb_avis=nb if nb else None,
                    vendeur="SHEIN",
                    extra=extra,
                ))
    return out


def convertir_html(page: str) -> list[Produit]:
    """HTML d'une page de résultats / liste SHEIN -> list[Produit]. Pur, testable hors ligne."""
    return convertir_json(donnees_embarquees(page))


class SheinNav(Source):
    nom = "shein_nav"
    autorisee_en_production = False   # navigateur local : usage personnel seulement
    libelle = "SHEIN"
    variables_env = ()   # active par défaut ; NAVIGATEUR_SOURCES restreint / coupe
    inscription = ""
    cout = "gratuit"
    marches = ("fr",)
    langue = "fr"
    delai = 20

    def disponible(self) -> bool:
        return navigateur.source_active(self.nom)

    def manquantes(self) -> list[str]:
        return [] if self.disponible() else ["NAVIGATEUR_SOURCES (la liste ne contient pas cette source)"]

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        requete = (requete or "").strip()[:100]
        if not requete:
            return []
        if not navigateur.autorisee(self.nom):   # alimentée par l'extension seulement
            return navigateur.fusionner_cache(self.nom, requete, [])
        res = navigateur.charger("shein", URL_RECHERCHE.format(q=quote(requete, safe="")), PRET_JS,
                                 attente_s=8)
        return navigateur.fusionner_cache(self.nom, requete, convertir_html(res["html"])[:limite])
