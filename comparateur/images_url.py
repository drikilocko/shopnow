"""Photos produit : normalise les URL d'image des boutiques et choisit une taille d'affichage correcte.

- `ameliorer(url, source)` : `//x` -> `https://x`, `http:` -> `https:` sur les CDN qui servent en HTTPS,
  et remplace les suffixes de vignette minuscule (50x50, 160 px...) par ~400 px quand le CDN le permet.
- `via_proxy(url)` : `/img?u=...` pour les hôtes connus pour refuser l'affichage depuis un autre site
  (contrôle du Referer) ; renvoie l'URL inchangée sinon.
- `pour_affichage(url, source)` : les deux à la suite, c'est ce qu'appelle la recherche.

Aucune requête réseau ici : de simples réécritures de chaînes, sûres à appeler sur chaque produit.
"""
from __future__ import annotations

import os
import re
from urllib.parse import quote, urlsplit

CIBLE = 400   # largeur visée pour une carte produit (affichée ~200 px, x2 pour les écrans denses)

# CDN qui servent tous en HTTPS : on peut passer http -> https sans casser l'image.
_HTTPS_OK = ("alicdn.com", "aliexpress-media.com", "taobaocdn.com", "tbcdn.cn", "360buyimg.com",
             "pddpic.com", "yangkeduo.com", "ltwebstatic.com", "kwcdn.com", "media-amazon.com",
             "ssl-images-amazon.com", "images-amazon.com", "ebayimg.com", "gstatic.com",
             "googleusercontent.com")

# Hôtes qui contrôlent le Referer (ou n'acceptent pas l'affichage depuis un autre site) : on passe
# par /img, qui envoie le Referer de la boutique elle-même. Surchargeable par IMAGES_HOTES_PROXY.
_PROXY_DEFAUT = ("360buyimg.com", "pddpic.com", "yangkeduo.com", "kwcdn.com")


def _hote(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _dans(hote: str, domaines) -> bool:
    return any(hote == d or hote.endswith("." + d) for d in domaines)


def _hotes_proxy() -> tuple:
    env = os.environ.get("IMAGES_HOTES_PROXY")
    if env is None:
        return _PROXY_DEFAUT
    return tuple(d.strip().lower().lstrip(".") for d in env.split(",") if d.strip())


def normaliser(url) -> str | None:
    """URL absolue en https quand c'est possible ; None si inutilisable."""
    if not url or not isinstance(url, str):
        return None
    u = url.strip().replace("\\/", "/")
    if not u or u.startswith("data:"):
        return None
    if u.startswith("//"):
        u = "https:" + u
    elif not re.match(r"^https?://", u, re.I):
        # 'img.alicdn.com/...' sans protocole
        if re.match(r"^[a-z0-9.-]+\.[a-z]{2,}/", u, re.I):
            u = "https://" + u
        else:
            return None
    if u[:7].lower() == "http://" and _dans(_hote(u), _HTTPS_OK):
        u = "https://" + u[7:]
    return u


# --- Agrandissement des vignettes, CDN par CDN ------------------------------------------------

# alicdn (AliExpress, Taobao, Tmall, Alibaba, 1688) : 'photo.jpg_220x220.jpg', 'photo.jpg_50x50q90.jpg_.webp'.
# Le CDN ne redimensionne qu'à une liste de tailles : vérifié le 30/12/2026, 220, 350, 480 et 640
# marchent sur ae-pic-a1.aliexpress-media.com et img.alicdn.com, mais 400x400 renvoie l'ORIGINAL
# (1200 px, ~1 Mo) sur AliExpress. On vise donc 480x480.
ALI_TAILLE = 480
_ALI = re.compile(r"(\.(?:jpe?g|png|webp|gif))_(\d{2,4})x(\d{2,4})(q\d{2})?(\.(?:jpe?g|png|webp))", re.I)
# eBay : '/s-l140.jpg' (tailles servies : 64, 140, 225, 300, 400, 500, 960, 1600).
_EBAY = re.compile(r"/s-l(\d{2,4})\.(jpe?g|png|webp)", re.I)
# Amazon : 'XXXX._SL160_.jpg', 'XXXX._AC_US40_.jpg', 'XXXX._AC_UL320_.jpg', 'XXXX._SS40_.jpg'.
_AMZ = re.compile(r"\._[A-Z0-9_,]*?(?:SL|SS|SX|SY|US|UL|UX|UY|SR|AC_SL|AC_US|AC_UL)(\d{2,4})[A-Z0-9_,]*_\.(jpe?g|png|webp)$",
                  re.I)
# JD : '/n7/jfs/...' (n0 = original, n1 = 350 px, n2..n9 = vignettes) ou '/s200x200_jfs/...'.
_JD_N = re.compile(r"(360buyimg\.com)/n([2-9])/")
_JD_S = re.compile(r"/s(\d{2,3})x(\d{2,3})_jfs/")
# SHEIN : '..._thumbnail_220x293.jpg' (405x552 est la taille liste du site).
_SHEIN = re.compile(r"_thumbnail_(\d{2,4})x(\d{2,4})(\.(?:jpe?g|png|webp))", re.I)


def _agrandir(u: str, hote: str) -> str:
    if _dans(hote, ("alicdn.com", "aliexpress-media.com")):
        def rep(m):
            if int(m.group(2)) >= 300:
                return m.group(0)
            return f"{m.group(1)}_{ALI_TAILLE}x{ALI_TAILLE}{m.group(4) or ''}{m.group(5)}"
        return _ALI.sub(rep, u)
    if hote.endswith("ebayimg.com"):
        return _EBAY.sub(lambda m: m.group(0) if int(m.group(1)) >= CIBLE else f"/s-l500.{m.group(2)}", u)
    if _dans(hote, ("media-amazon.com", "ssl-images-amazon.com", "images-amazon.com")):
        return _AMZ.sub(lambda m: m.group(0) if int(m.group(1)) >= CIBLE else f"._AC_SL500_.{m.group(2)}", u)
    if hote.endswith("360buyimg.com"):
        u = _JD_N.sub(r"\1/n1/", u)
        return _JD_S.sub(lambda m: m.group(0) if int(m.group(1)) >= CIBLE else f"/s{CIBLE}x{CIBLE}_jfs/", u)
    if hote.endswith("ltwebstatic.com"):
        return _SHEIN.sub(lambda m: m.group(0) if int(m.group(1)) >= CIBLE else f"_thumbnail_405x552{m.group(3)}", u)
    # encrypted-tbn*.gstatic.com (Google Shopping) : URL signée, on n'y touche pas.
    return u


def ameliorer(url, source: str | None = None) -> str | None:
    """URL https absolue, vignette agrandie à ~400 px quand c'est sûr. `source` est indicatif."""
    u = normaliser(url)
    if not u:
        return None
    try:
        return _agrandir(u, _hote(u))
    except Exception:   # une réécriture ne doit jamais faire perdre la photo
        return u


def via_proxy(url) -> str | None:
    """'/img?u=...' pour les hôtes qui bloquent l'affichage direct ; sinon l'URL telle quelle.

    Les URL restées en http:// passent aussi par le proxy (sinon contenu mixte bloqué par le
    navigateur), à condition que l'hôte soit dans la liste autorisée du proxy."""
    if not url:
        return None
    hote = _hote(url)
    passer = _dans(hote, _hotes_proxy())
    if not passer and url[:7].lower() == "http://":
        from comparateur import images_proxy  # import tardif : images_url reste sans Flask
        passer = images_proxy.hote_autorise(hote)
    if not passer:
        return url
    return "/img?u=" + quote(url, safe="")


def pour_affichage(url, source: str | None = None) -> str | None:
    return via_proxy(ameliorer(url, source))
