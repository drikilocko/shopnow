"""Contrôle des photos produit : une photo n'est montrée que si elle vient de la boutique qui vend.

Garantie : un utilisateur ne voit JAMAIS une photo qui ne correspond pas au produit. Dans le doute,
pas de photo (l'interface affiche alors une vignette neutre) — jamais une mauvaise.

`verifier(produits)` examine chaque produit et :
- garde la photo et pose p.extra["image_verifiee"] = "<règle qui l'a prouvée>" ;
- ou l'efface (p.image = None) et pose p.extra["image_rejetee"] = "<raison>".

Règles, dans l'ordre (détail et exemples : docs/images.md) :
  E. Démo : un produit de la source de démonstration (fictif) n'a jamais de photo.
  D. Photo lue sur la fiche boutique (extra["image_source"] == "page boutique", posée par
     photos_boutique.py) : acceptée seulement si le nom du produit sur la page (extra["titre_page"])
     ressemble fortement au titre du produit ; sans titre de page, seulement si la photo vient du
     JSON-LD `Product` d'une page dont l'URL est celle du produit ; et la photo doit être hébergée
     par la boutique de la page (même famille de domaines, voir famille_page). Refusée -> on revient à la vignette
     d'origine (extra["image_vignette"]) qui repasse par les règles B et A.
  B. Pas d'image générique : logos, bannières, sprites, icônes, « no-image », « placeholder »,
     pixels 1x1, SVG / ICO, data:, graphismes du site (Amazon /images/G/, alicdn /tps/...).
  A. Provenance : l'hôte de l'image appartient à la boutique qui vend (CDN propre à chaque source,
     domaine du lien produit, cible d'un lien d'affiliation, CDN connu du marchand) ; vignettes Google
     acceptées pour les seuls agrégateurs Google Shopping. Hôte sans rapport -> refus.
  C. Cohérence du lot : une même image (URL normalisée, suffixe de taille retiré) sur des produits
     aux titres nettement différents -> refus pour tous (photo passe-partout de la boutique, ou bogue).
     Même image sur des variantes (couleur, taille) d'un même article : acceptée.

Aucun appel réseau, aucun téléchargement d'image : de simples contrôles de chaînes (rapide).
"""
from __future__ import annotations

import os
import re
import unicodedata
from urllib.parse import parse_qs, unquote, urlsplit

from comparateur.score import mots

try:
    from comparateur.dedoublonnage import MOTS_PUB
except ImportError:                                    # pragma: no cover
    MOTS_PUB = set()

PAGE_BOUTIQUE = "page boutique"

# --------------------------------------------------------------------------- domaines par source

# CDN et domaines propres à chaque boutique (suffixes : « alicdn.com » couvre « ae01.alicdn.com »).
DOMAINES_SOURCE: dict[str, tuple] = {
    "aliexpress": ("alicdn.com", "aliexpress-media.com", "aliexpress.com", "aliexpress.us"),
    "ebay": ("ebayimg.com",),
    # Kelkoo redimensionne la photo du marchand pour CETTE offre (r.kelkoo.com/resize.php?...)
    "kelkoo": ("kelkoo.com", "kelkoogroup.net"),
    "tradedoubler": ("tradedoubler.com",),
    "amazon": ("media-amazon.com", "images-amazon.com", "ssl-images-amazon.com"),
    "shein": ("ltwebstatic.com", "shein.com"),
    "temu": ("kwcdn.com", "temu.com"),
    "taobao": ("alicdn.com", "tbcdn.cn", "taobaocdn.com", "taobao.com", "tmall.com"),
    "jd": ("360buyimg.com", "jd.com"),
    "pinduoduo": ("pddpic.com", "yangkeduo.com", "pinduoduo.com"),
    "alibaba": ("alicdn.com", "alibaba.com"),
    "shopify": ("cdn.shopify.com",),                   # + domaine de la boutique (règle domaine)
    "woocommerce": (),                                 # domaine de la boutique + Jetpack i0.wp.com
    # Agrégateurs Google Shopping : vignette Google de CETTE offre (ou sa copie SerpApi).
    # sources « pool » : boutique elle-même, ou vignettes Google Shopping de cette offre (repli)
    "shein_pool": ("ltwebstatic.com", "shein.com", "encrypted-tbn0.gstatic.com", "encrypted-tbn1.gstatic.com", "encrypted-tbn2.gstatic.com", "encrypted-tbn3.gstatic.com", "serpapi.com"),
    "alibaba_pool": ("alicdn.com", "alibaba.com", "encrypted-tbn0.gstatic.com", "encrypted-tbn1.gstatic.com", "encrypted-tbn2.gstatic.com", "encrypted-tbn3.gstatic.com", "serpapi.com"),
    "google_pool": ("encrypted-tbn0.gstatic.com", "encrypted-tbn1.gstatic.com", "encrypted-tbn2.gstatic.com", "encrypted-tbn3.gstatic.com", "serpapi.com"),
    "google_shopping": ("encrypted-tbn0.gstatic.com", "encrypted-tbn1.gstatic.com",
                        "encrypted-tbn2.gstatic.com", "encrypted-tbn3.gstatic.com", "serpapi.com"),
    "produits_temps_reel": ("encrypted-tbn0.gstatic.com", "encrypted-tbn1.gstatic.com",
                            "encrypted-tbn2.gstatic.com", "encrypted-tbn3.gstatic.com"),
    # Flux d'affiliation : CDN d'images des réseaux (+ domaine du marchand, règles suivantes).
    "flux": ("productserve.com", "awin1.com", "tradedoubler.com", "effiliation.com",
             "netaffiliation.com"),
}

# Domaine de boutique -> CDN d'images qui lui appartiennent (utilisé quand un agrégateur ou un flux
# renvoie vers ce marchand). Les domaines des places de marché ci-dessus y sont ajoutés.
CDN_MARCHAND: dict[str, tuple] = {
    "amazon.fr": DOMAINES_SOURCE["amazon"], "amazon.com": DOMAINES_SOURCE["amazon"],
    "amazon.de": DOMAINES_SOURCE["amazon"], "amazon.co.uk": DOMAINES_SOURCE["amazon"],
    "ebay.fr": DOMAINES_SOURCE["ebay"], "ebay.com": DOMAINES_SOURCE["ebay"],
    "aliexpress.com": DOMAINES_SOURCE["aliexpress"], "aliexpress.us": DOMAINES_SOURCE["aliexpress"],
    "shein.com": DOMAINES_SOURCE["shein"], "temu.com": DOMAINES_SOURCE["temu"],
    "taobao.com": DOMAINES_SOURCE["taobao"], "tmall.com": DOMAINES_SOURCE["taobao"],
    "jd.com": DOMAINES_SOURCE["jd"], "yangkeduo.com": DOMAINES_SOURCE["pinduoduo"],
    "alibaba.com": DOMAINES_SOURCE["alibaba"], "1688.com": ("alicdn.com",),
    "cdiscount.com": ("cdscdn.com",), "fnac.com": ("fnac-static.com",),
    "zalando.fr": ("ztat.net",), "decathlon.fr": ("mediadecathlon.com",),
}
try:  # CDN d'images des plateformes françaises (comparateur/catalogue_plateformes.json)
    from comparateur import plateformes as _plateformes
    for _dom, _cdn in _plateformes.cdn_marchands().items():
        CDN_MARCHAND[_dom] = tuple(dict.fromkeys(CDN_MARCHAND.get(_dom, ()) + tuple(_cdn)))
except Exception:  # pragma: no cover
    pass

# Sources dont la photo est par nature celle d'un agrégateur : la règle « même domaine que le lien »
# ne vaut pas pour les hôtes ci-dessous (moteurs, redirections publicitaires).
HOTES_NON_BOUTIQUE = ("google.com", "google.fr", "googleadservices.com", "doubleclick.net",
                      "gstatic.com", "googleusercontent.com", "serpapi.com", "bing.com", "rapidapi.com",
                      "openwebninja.com")

# Noms de boutique trop vagues pour la règle « nom de la boutique dans l'hôte de l'image ».
_NOMS_VAGUES = {"shop", "store", "boutique", "market", "officiel", "official", "image", "images",
                "media", "static", "photo", "cloud", "online", "magasin", "vente"}

# Deuxièmes niveaux « publics » courants (pour le domaine enregistrable sans dépendance).
_SLD = {"co.uk", "com.cn", "net.cn", "org.cn", "com.au", "co.jp", "com.br", "com.hk", "com.tw",
        "co.kr", "com.sg", "com.mx", "co.za", "com.tr", "gouv.fr", "asso.fr", "com.fr", "co.in"}


def _domaines_env(source: str) -> tuple:
    """IMAGES_DOMAINES_<SOURCE>=dom1,dom2 ajoute des domaines sans toucher au code."""
    v = os.environ.get(f"IMAGES_DOMAINES_{source.upper()}", "")
    return tuple(d.strip().lower().lstrip(".") for d in v.split(",") if d.strip())


def domaines_de(source: str) -> tuple:
    return DOMAINES_SOURCE.get(source, ()) + _domaines_env(source or "")


# --------------------------------------------------------------------------- outils URL

def _hote(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def dans(hote: str, domaines) -> bool:
    return bool(hote) and any(hote == d or hote.endswith("." + d) for d in domaines)


def domaine(hote: str) -> str:
    """Domaine enregistrable approché : « img.shop.co.uk » -> « shop.co.uk »."""
    parties = [p for p in (hote or "").lower().split(".") if p]
    if len(parties) >= 3 and ".".join(parties[-2:]) in _SLD:
        return ".".join(parties[-3:])
    return ".".join(parties[-2:])


def url_reelle(url) -> str | None:
    """URL absolue http(s) de l'image (décode un /img?u=... déjà proxifié) ; None si inutilisable."""
    if not url or not isinstance(url, str):
        return None
    u = url.strip()
    if u.startswith("/img?"):
        cible = parse_qs(urlsplit(u).query).get("u")
        u = cible[0] if cible else ""
    if u.startswith("//"):
        u = "https:" + u
    if not re.match(r"^https?://[^/\s]+", u, re.I):
        return None
    return u


def _hotes_boutique(p) -> set:
    """Hôtes de la boutique qui vend : lien produit, sa cible (affiliation, /url?q=), page finale."""
    hotes = set()
    for u in (p.url, (p.extra or {}).get("url_page_finale")):
        if not u or not isinstance(u, str):
            continue
        h = _hote(u)
        if h:
            hotes.add(h)
        try:
            qs = parse_qs(urlsplit(u).query)
        except ValueError:
            continue
        for valeurs in qs.values():
            for v in valeurs:
                v = unquote(v)
                if v.startswith(("http://", "https://")):
                    hc = _hote(v)
                    if hc:
                        hotes.add(hc)
    dom = (p.extra or {}).get("domaine")              # sources vitrine (Shopify, WooCommerce)
    if isinstance(dom, str) and dom.strip():
        hotes.add(dom.strip().lower().split("/")[0])
    return {h for h in hotes if not dans(h, HOTES_NON_BOUTIQUE) and not re.search(r"(^|\.)google\.", h)}


def _alnum(t: str) -> str:
    t = unicodedata.normalize("NFKD", (t or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"\.(com|fr|net|cn|eu|de|co\.uk)\b", "", t)
    return re.sub(r"[^a-z0-9]", "", t)


# --------------------------------------------------------------------------- similarité de titres

# Mots de variante (couleur, taille) ignorés : deux variantes d'un article partagent leur photo.
MOTS_VARIANTE = {
    "noir", "black", "blanc", "white", "rouge", "red", "bleu", "blue", "vert", "green", "jaune",
    "yellow", "rose", "pink", "gris", "grey", "gray", "violet", "purple", "orange", "marron",
    "brown", "beige", "argent", "silver", "or", "gold", "dore", "kaki", "khaki", "bordeaux",
    "marine", "navy", "multicolore", "taille", "size", "couleur", "color", "colour", "xs", "s",
    "m", "l", "xl", "xxl", "xxxl", "2xl", "3xl", "4xl", "5xl",
}
_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]+")


def jetons(titre: str) -> frozenset:
    """Jetons comparables : mots normalisés (score.mots) + bigrammes de caractères chinois."""
    j = {m for m in mots(titre or "") if m not in MOTS_PUB and m not in MOTS_VARIANTE}
    for bloc in _CJK.findall(titre or ""):
        if len(bloc) == 1:
            j.add(bloc)
        j.update(bloc[i:i + 2] for i in range(len(bloc) - 1))
    return frozenset(j)


def similarite(a: str, b: str) -> tuple[float, float, int]:
    """(Jaccard, recouvrement |A∩B|/min, nb de jetons communs) entre deux titres."""
    ja, jb = jetons(a), jetons(b)
    if not ja or not jb:
        return 0.0, 0.0, 0
    commun = len(ja & jb)
    return commun / len(ja | jb), commun / min(len(ja), len(jb)), commun


SEUIL_PAGE = 0.6            # règle D : recouvrement minimal titre de page / titre produit
SEUIL_VARIANTE_JACCARD = 0.6  # règle C : au-dessus, ce sont des variantes d'un même article
SEUIL_VARIANTE_RECOUVREMENT = 0.8


def titres_concordent(titre_page: str, titre: str) -> bool:
    """Règle D : le nom sur la page est celui du produit (forte similarité)."""
    _, rec, commun = similarite(titre_page, titre)
    besoin = min(2, len(jetons(titre)), len(jetons(titre_page)))
    return rec >= SEUIL_PAGE and commun >= max(1, besoin)


def variantes(a: str, b: str) -> bool:
    """Règle C : titres quasi identiques (même article, autre couleur / taille)."""
    jac, rec, _ = similarite(a, b)
    return jac >= SEUIL_VARIANTE_JACCARD or rec >= SEUIL_VARIANTE_RECOUVREMENT


# --------------------------------------------------------------------------- règle B : générique

_MOTS_GENERIQUES = {
    "placeholder", "placeholders", "logo", "logos", "banner", "banners", "banniere", "sprite",
    "sprites", "icon", "icons", "icone", "favicon", "avatar", "spacer", "blank", "pixel",
    "transparent", "loading", "loader", "lazyload", "lazy", "dummy", "default", "noimage", "nophoto",
    "noimg", "nopic", "noproduct", "spaceball", "empty", "vide", "watermark",
}
# Ceux qui peuvent légitimement décrire le produit (« t-shirt logo brodé », « coque transparente ») :
# ignorés si le titre du produit contient le mot.
_EXEMPTABLES = {"logo", "logos", "banner", "banners", "banniere", "icon", "icons", "icone", "avatar",
                "blank", "transparent", "pixel", "sprite", "sprites", "empty", "default", "vide"}
_EXPRESSIONS = re.compile(
    r"\bno (image|img|photo|picture|pic|product)s?\b|\bimage (not|non) (available|disponible)\b"
    r"|\bnot available\b|\bnon disponible\b|\bcoming soon\b|\bimage coming\b|\bpas d image\b"
    r"|\bsans image\b|\b[01]x[01]\b|\b1px\b|\bgrey gif\b|\bgray gif\b")
# Empreintes connues d'images passe-partout.
_EMPREINTES = ("no-image-2048-5e88c1b20e087fb7bbe9a3771824e743", "woocommerce-placeholder",
               "transparent-pixel", "x-locale/common", "no-img-sm", "no_image_available",
               "/spaceball.gif", "/s.gif", "/blank.gif", "/pixel.gif", "/1x1.")
_EXTENSIONS_INTERDITES = (".svg", ".svgz", ".ico", ".cur")


def image_generique(url: str, titre: str = "", source: str = "") -> str | None:
    """Raison si l'URL ressemble à une image passe-partout (logo, placeholder...), sinon None."""
    if not url:
        return "pas d'URL"
    if url.strip().lower().startswith("data:"):
        return "image intégrée data: (non vérifiable)"
    u = url_reelle(url)
    if not u:
        return "URL d'image inutilisable"
    s = urlsplit(u)
    hote = (s.hostname or "").lower()
    chemin = unquote(s.path or "").lower()
    if chemin.endswith(_EXTENSIONS_INTERDITES):
        return "format vectoriel / icône (svg, ico)"
    for e in _EMPREINTES:
        if e in chemin:
            return f"image passe-partout connue ({e.strip('/')})"
    # Graphismes du site, jamais des photos de produit
    if dans(hote, DOMAINES_SOURCE["amazon"]) and "/images/g/" in chemin and "/images/i/" not in chemin:
        return "graphisme du site Amazon (/images/G/)"
    if dans(hote, ("alicdn.com",)) and re.search(r"^/(tps|tfs)/", chemin):
        return "graphisme du site (alicdn /tps/)"
    if hote.startswith("misc.") and dans(hote, ("360buyimg.com",)):
        return "graphisme du site JD (misc.360buyimg.com)"
    mots_titre = set(mots(titre or ""))
    segs = [t for t in re.split(r"[^a-z0-9]+", chemin) if t]
    if _EXPRESSIONS.search(" ".join(segs)):
        return "image « pas de photo » / pixel"
    for t in segs:
        if t in _MOTS_GENERIQUES:
            if t in _EXEMPTABLES and any(m.startswith(t.rstrip("s")) for m in mots_titre):
                continue
            return f"image générique (« {t} » dans l'URL)"
    return None


# --------------------------------------------------------------------------- règle A : provenance

def _wpcom_de_la_boutique(u: str, hotes_boutique: set) -> bool:
    """Jetpack Photon : i0.wp.com/<domaine-boutique>/wp-content/... -> image de la boutique."""
    s = urlsplit(u)
    if not re.match(r"^i\d\.wp\.com$", (s.hostname or "").lower()):
        return False
    origine = (s.path or "").lstrip("/").split("/", 1)[0].lower()
    return any(domaine(origine) == domaine(h) for h in hotes_boutique)


def provenance(p, url: str) -> str | None:
    """Règle prouvant que l'image vient de la boutique qui vend, ou None."""
    u = url_reelle(url)
    if not u:
        return None
    h = _hote(u)
    if not h:
        return None
    src = (p.source or "").lower()
    if dans(h, domaines_de(src)):
        if h.endswith("serpapi.com") and "/searches/" not in urlsplit(u).path:
            return None
        return f"CDN de la boutique ({src})"
    boutique = _hotes_boutique(p)
    dom_img = domaine(h)
    for hb in boutique:
        if domaine(hb) == dom_img:
            return "même domaine que la fiche produit"
        if dans(h, CDN_MARCHAND.get(domaine(hb), ())):
            return f"CDN connu du marchand ({domaine(hb)})"
    if _wpcom_de_la_boutique(u, boutique):
        return "CDN WordPress de la boutique (i0.wp.com)"
    nom = _alnum(str((p.extra or {}).get("boutique") or ""))
    if len(nom) >= 4 and nom not in _NOMS_VAGUES and src not in ("google_shopping", "produits_temps_reel", "google_pool") \
            and nom in dom_img.replace("-", "").replace(".", ""):
        return f"nom de la boutique dans l'hôte de l'image ({nom})"
    return None


# --------------------------------------------------------------------------- règle C : normalisation

_TAILLES = (
    (re.compile(r"(\.(?:jpe?g|png|webp|gif))_\d{1,4}x\d{1,4}(?:q\d{1,3})?(?:\.(?:jpe?g|png|webp))?(?:_\.webp)?$"),
     r"\1"),                                                                  # alicdn
    (re.compile(r"/s-l\d{2,4}\.(jpe?g|png|webp)$"), r"/s-l.\1"),             # eBay
    (re.compile(r"\._[a-z0-9_,]+_\.(jpe?g|png|webp)$"), r".\1"),             # Amazon
    (re.compile(r"/n\d/(?:s\d+x\d+_)?jfs/"), "/jfs/"),                        # JD
    (re.compile(r"/s\d+x\d+_jfs/"), "/jfs/"),
    (re.compile(r"_thumbnail_\d+x\d+"), ""),                                   # SHEIN
    (re.compile(r"_(?:\d+x\d*|\d*x\d+|pico|icon|thumb|small|compact|medium|large|grande|original|master)"
                r"(?:@\dx)?(?=\.[a-z]+$)"), ""),                               # Shopify
    (re.compile(r"-\d{2,4}x\d{2,4}(?=\.[a-z]+$)"), ""),                       # WordPress
)


def cle_image(url: str) -> str:
    """Identité d'une image : sans protocole, sans www, sans suffixe de taille, sans paramètres
    (sauf vignettes Google / SerpApi dont l'identité est dans la requête)."""
    u = url_reelle(url) or (url or "")
    try:
        s = urlsplit(u)
    except ValueError:
        return u
    h = (s.hostname or "").lower().removeprefix("www.")
    chemin = (s.path or "").lower()
    if dans(h, ("gstatic.com", "googleusercontent.com", "serpapi.com")):
        return f"{h}{chemin}?{s.query}"
    for motif, rep in _TAILLES:
        chemin = motif.sub(rep, chemin)
    h = re.sub(r"^(?:ae\d\d|img\d*|i\d|cbu\d\d|sc\d\d)\.", "", h)     # miroirs d'un même CDN
    return h + chemin


# --------------------------------------------------------------------------- règle D : page boutique

def _meme_page(a: str, b: str) -> bool:
    def n(u):
        try:
            s = urlsplit(u.strip())
        except (ValueError, AttributeError):
            return ""
        return (s.hostname or "").lower().removeprefix("www.") + (s.path or "").rstrip("/")
    return bool(a and b) and n(a) == n(b) and n(a) != ""


def famille_page(p, url: str) -> str | None:
    """L'image d'une fiche boutique est-elle hébergée par cette boutique ? (règle A appliquée à la page)

    Preuves : règle A (domaine de la page / du lien, CDN connu du marchand ou de la source), ou nom de
    domaine de la page (>= 4 lettres) contenu dans le domaine de l'image : ldlc.com -> media.ldlc.com,
    electrodepot.fr -> static.electrodepot-cdn.com. Un CDN tiers générique (cloudinary, imgix...) ne
    prouve rien : refus."""
    regle = provenance(p, url)
    if regle:
        return regle
    page = p.extra.get("url_page_finale") or p.url or ""
    etiquette = domaine(_hote(page)).split(".")[0].replace("-", "")
    dom_img = domaine(_hote(url_reelle(url) or "")).replace("-", "").replace(".", "")
    if len(etiquette) >= 4 and etiquette not in _NOMS_VAGUES and etiquette in dom_img:
        return f"CDN de la boutique de la fiche ({etiquette})"
    return None


def _controle_page(p) -> tuple[bool, str]:
    """Règle D. -> (acceptée, règle ou raison)."""
    ex = p.extra
    page = ex.get("url_page_finale") or ex.get("url_page") or p.url or ""
    hp = _hote(page)
    if not hp or dans(hp, HOTES_NON_BOUTIQUE) or re.search(r"(^|\.)google\.", hp):
        return False, "photo de page : la page n'est pas celle d'une boutique"
    url = url_reelle(p.image) or p.image
    famille = famille_page(p, url)
    if not famille:
        return False, f"photo de page hébergée hors de la boutique ({_hote(url_reelle(url) or '') or '?'})"
    titre_page = (ex.get("titre_page") or ex.get("titre_produit_page") or "").strip()
    if titre_page:
        if titres_concordent(titre_page, p.titre):
            return True, f"page boutique : nom du produit identique sur la fiche ; {famille}"
        return False, f"photo de page : la fiche parle d'un autre produit (« {titre_page[:60]} »)"
    methode = (ex.get("image_methode") or "").lower()
    if methode == "jsonld" and _meme_page(page, p.url):
        return True, f"page boutique : JSON-LD Product de la fiche du produit ; {famille}"
    return False, "photo de page : nom du produit sur la page inconnu"


def _rejeter(p, raison: str) -> None:
    p.image = None
    p.extra.pop("image_verifiee", None)
    p.extra["image_rejetee"] = raison


def _est_demo(p) -> bool:
    if (p.source or "").lower() == "demo" or p.extra.get("demo"):
        return True
    return False


def _controle_simple(p, url: str) -> tuple[bool, str]:
    """Règles B puis A sur une URL d'image fournie par la source."""
    raison = image_generique(url, p.titre, p.source)
    if raison:
        return False, raison
    regle = provenance(p, url)
    if not regle:
        return False, f"hôte de l'image sans rapport avec la boutique ({_hote(url_reelle(url) or '') or '?'})"
    return True, regle


def verifier_un(p) -> None:
    """Règles E, D, B, A sur un produit (la règle C porte sur le lot : voir verifier)."""
    if not isinstance(p.extra, dict):
        p.extra = dict(p.extra or {})
    p.extra.pop("image_verifiee", None)
    if _est_demo(p):
        if p.image:
            _rejeter(p, "produit de démonstration : jamais de photo")
        else:
            p.image = None
        return
    if not p.image:
        p.image = None
        return
    url = url_reelle(p.image) or p.image
    if p.extra.get("image_source") == PAGE_BOUTIQUE:
        ok, msg = _controle_page(p)
        if ok:
            generique = image_generique(url, p.titre, p.source)
            if not generique:
                p.image, p.extra["image_verifiee"] = url, msg
                return
            msg = f"photo de page : {generique}"
        # Repli : la vignette d'origine de la source, contrôlée comme les autres.
        p.extra["image_page_rejetee"] = msg
        vignette = p.extra.get("image_vignette")
        if not vignette:
            _rejeter(p, msg)
            return
        p.extra["image_source"] = "source"
        url = url_reelle(vignette) or vignette
    ok, msg = _controle_simple(p, url)
    if ok:
        p.image, p.extra["image_verifiee"] = url, msg
    else:
        _rejeter(p, msg)


def verifier(produits) -> None:
    """Applique toutes les règles ; modifie les produits sur place. Ne lève jamais d'exception
    pour un produit : en cas d'erreur inattendue, la photo de ce produit est retirée."""
    for p in produits:
        try:
            verifier_un(p)
        except Exception as e:                            # prudence : pas de photo plutôt qu'une fausse
            try:
                _rejeter(p, f"contrôle impossible ({type(e).__name__})")
            except Exception:
                p.image = None

    # Règle C : même image, articles différents -> photo passe-partout, refusée pour tous.
    groupes: dict = {}
    for p in produits:
        if p.image:
            groupes.setdefault(cle_image(p.image), []).append(p)
    for groupe in groupes.values():
        if len(groupe) < 2:
            continue
        differents = any(not variantes(a.titre, b.titre)
                         for i, a in enumerate(groupe) for b in groupe[i + 1:])
        if differents:
            for p in groupe:
                _rejeter(p, f"même photo sur {len(groupe)} produits différents (photo passe-partout)")
