"""Photo du produit lue sur la page produit de la boutique elle-même (métadonnées d'aperçu de lien).

Quand une source donne l'URL de la fiche produit mais pas de photo (ou une vignette minuscule), on
lit la fiche comme le fait un aperçu de lien WhatsApp / Slack / Facebook : uniquement les métadonnées
publiques que la boutique publie pour le partage, par ordre de priorité :
  1. JSON-LD schema.org `Product` -> `image` (chaîne, liste, ImageObject)       methode "jsonld"
  2. `<meta property="og:image">` / `og:image:secure_url`                        methode "og"
  3. `<meta name="twitter:image">`                                               methode "twitter"
  4. `<link rel="image_src">`                                                     methode "image_src"
Une photo n'est retenue QUE sur une fiche d'un seul produit : JSON-LD `Product` présent, ou
`og:type` = product / og:product. Pages catégorie / accueil (logos, bannières) : rien.

Champs posés par `completer()` sur chaque produit complété (pour controle_images.py) :
  p.image, p.extra["image_source"] = "page boutique", p.extra["image_methode"],
  p.extra["titre_page"] (JSON-LD Product.name, sinon og:title, sinon <title>),
  p.extra["url_page_finale"] (URL après redirections), p.extra["image_vignette"] (ancienne vignette).

Règles (voir docs/photos_boutique.md) :
- User-Agent honnête d'aperçu de lien, robots.txt respecté (cache 24 h par hôte), aucun cookie ;
- jamais de contournement : 403 / 429 / page de défi anti-robot -> on abandonne l'hôte pendant 1 h ;
- anti-SSRF : http/https seulement, refus des IP privées / boucle locale / lien-local (après DNS),
  redirections (au plus 3) revérifiées une par une ;
- GET, délai 3 s, 2 Mo lus au plus ; cache SQLite url -> résultat 7 jours (échec : 1 jour) ;
- `completer()` tient un budget global strict : ce qui n'a pas fini continue en arrière-plan et
  remplit le cache pour la recherche suivante, sans toucher aux produits déjà rendus.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

NOM_ROBOT = "ComparateurApercu"
USER_AGENT = f"Mozilla/5.0 (compatible; {NOM_ROBOT}/0.1; +link-preview)"
DELAI = 3.0
MAX_OCTETS = 2 * 1024 * 1024
MAX_REDIRECTIONS = 3
DUREE_OK = 7 * 86400
DUREE_ECHEC = 86400
DUREE_ROBOTS = 86400
DUREE_DISJONCTEUR = 3600
MAX_PARALLELE = 8
MAX_PAR_HOTE = 2
MAX_PAR_APPEL = 24          # URL lancées au plus par appel de completer() (le reste attend le suivant)
SOURCE = "page boutique"
ROBOTS_BLOQUE = (401, 403, 429)

CHEMIN = Path(os.environ.get("PHOTOS_DB") or
               Path(os.environ.get("COMPARATEUR_DONNEES") or Path(__file__).parent / "donnees") / "photos.db")


class Refus(Exception):
    """URL refusée avant tout appel réseau (SSRF, schéma, robots...)."""


class Blocage(Exception):
    """La boutique refuse l'accès (403, 429, page de défi) : on n'insiste pas."""


# --------------------------------------------------------------------------- cache SQLite

_verrou_db = threading.Lock()
_pretes: set = set()


@contextmanager
def _cx():
    chemin = Path(CHEMIN)
    with _verrou_db:
        if chemin not in _pretes:
            chemin.parent.mkdir(parents=True, exist_ok=True)
            cx = sqlite3.connect(chemin, timeout=10)
            cx.execute("PRAGMA journal_mode=WAL")
            cx.execute("CREATE TABLE IF NOT EXISTS photos (url TEXT PRIMARY KEY, quand REAL, infos TEXT)")
            cx.execute("CREATE TABLE IF NOT EXISTS robots (hote TEXT PRIMARY KEY, quand REAL, statut INTEGER,"
                       " contenu TEXT)")
            cx.commit()
            cx.close()
            _pretes.add(chemin)
    cx = sqlite3.connect(chemin, timeout=10)
    try:
        yield cx
        cx.commit()
    finally:
        cx.close()


_ABSENT = object()


def _cache_lire(url: str):
    """-> dict d'infos, None (échec connu, encore valable) ou _ABSENT (rien / périmé)."""
    with _cx() as cx:
        ligne = cx.execute("SELECT quand, infos FROM photos WHERE url=?", (url,)).fetchone()
    if not ligne:
        return _ABSENT
    quand, infos = ligne
    if time.time() - quand < (DUREE_OK if infos else DUREE_ECHEC):
        return json.loads(infos) if infos else None
    return _ABSENT


def _cache_ecrire(url: str, infos: dict | None) -> None:
    with _cx() as cx:
        cx.execute("INSERT OR REPLACE INTO photos VALUES (?,?,?)",
                   (url, time.time(), json.dumps(infos, ensure_ascii=False) if infos else None))


# --------------------------------------------------------------------------- disjoncteur par hôte

_disjoncteur: dict = {}          # hôte -> instant jusqu'auquel on n'y retourne pas
_verrou_dj = threading.Lock()


def _hote_coupe(hote: str) -> bool:
    with _verrou_dj:
        return _disjoncteur.get(hote, 0) > time.time()


def _couper(hote: str) -> None:
    with _verrou_dj:
        _disjoncteur[hote] = time.time() + DUREE_DISJONCTEUR


# --------------------------------------------------------------------------- anti-SSRF

def _resoudre(hote: str) -> list[str]:
    return [i[4][0] for i in socket.getaddrinfo(hote, None, proto=socket.IPPROTO_TCP)]


def _ip_interdite(ip: str) -> bool:
    a = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return (a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_reserved
            or a.is_unspecified or not a.is_global)


def verifier_url(url: str) -> None:
    """Lève Refus si l'URL ne vise pas un serveur public en http(s)."""
    try:
        s = urlsplit(url)
        port = s.port
    except ValueError as e:
        raise Refus(f"URL invalide : {e}")
    if s.scheme not in ("http", "https") or not s.hostname:
        raise Refus("schéma non http(s)")
    if s.username or s.password:
        raise Refus("identifiants dans l'URL")
    if port not in (None, 80, 443, 8080, 8443):
        raise Refus(f"port {port} refusé")
    try:
        ips = _resoudre(s.hostname)
    except (socket.gaierror, UnicodeError, OSError) as e:
        raise Refus(f"DNS : {e}")
    if not ips or any(_ip_interdite(ip) for ip in ips):
        raise Refus("adresse privée / locale refusée")


# --------------------------------------------------------------------------- HTTP

class _Redirections(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTIONS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        verifier_url(newurl)                    # chaque saut est revérifié (anti-SSRF)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_ouvreur = urllib.request.build_opener(_Redirections)   # pas de HTTPCookieProcessor : aucun cookie
_ouvreur.addheaders = []


def _telecharger(url: str, max_octets: int = MAX_OCTETS, accepter: str = "text/html,application/xhtml+xml"
                 ) -> tuple[int, str, str, bytes]:
    """GET -> (statut, url_finale, content-type, corps <= max_octets). Seul point d'accès réseau."""
    verifier_url(url)
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT, "Accept": accepter, "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.6,zh;q=0.4",
        "Accept-Encoding": "gzip, deflate"})
    try:
        rep = _ouvreur.open(req, timeout=DELAI)
    except urllib.error.HTTPError as e:
        corps = e.read(65536) if e.fp else b""
        return e.code, e.geturl() or url, e.headers.get("Content-Type", "") if e.headers else "", corps
    with rep:
        morceaux, total, fin = [], 0, time.time() + DELAI
        while total < max_octets and time.time() < fin:
            m = rep.read(min(65536, max_octets - total))
            if not m:
                break
            morceaux.append(m)
            total += len(m)
        brut = b"".join(morceaux)
        enc = (rep.headers.get("Content-Encoding") or "").lower()
        if enc in ("gzip", "deflate"):
            try:
                brut = zlib.decompressobj(zlib.MAX_WBITS | 32).decompress(brut, 4 * max_octets)
            except zlib.error:
                try:
                    brut = zlib.decompressobj(-zlib.MAX_WBITS).decompress(brut, 4 * max_octets)
                except zlib.error:
                    brut = b""
        return rep.status, rep.geturl(), rep.headers.get("Content-Type", ""), brut


def _decoder(corps: bytes, ctype: str) -> str:
    m = re.search(r"charset=([\w-]+)", ctype or "", re.I) or re.search(rb'<meta[^>]+charset=["\']?([\w-]+)',
                                                                         corps[:4096], re.I)
    charset = m.group(1) if m else "utf-8"
    if isinstance(charset, bytes):
        charset = charset.decode("ascii", "ignore")
    try:
        return corps.decode(charset, errors="replace")
    except LookupError:
        return corps.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- robots.txt

_robots: dict = {}               # "schéma://hôte" -> (instant, RobotFileParser)
_verrou_robots = threading.Lock()


def _robots_pour(schema: str, hote_port: str) -> RobotFileParser:
    cle = f"{schema}://{hote_port}"
    with _verrou_robots:
        r = _robots.get(cle)
    if r and time.time() - r[0] < DUREE_ROBOTS:
        return r[1]
    with _cx() as cx:
        ligne = cx.execute("SELECT quand, statut, contenu FROM robots WHERE hote=?", (cle,)).fetchone()
    if ligne and time.time() - ligne[0] < DUREE_ROBOTS:
        quand, statut, contenu = ligne
    else:
        contenu = ""
        try:
            statut, _, _, corps = _telecharger(f"{cle}/robots.txt", 512 * 1024, "text/plain,*/*")
            contenu = _decoder(corps, "") if statut < 300 else ""
            quand = time.time()
        except Refus:
            raise
        except Exception:
            statut = 599        # injoignable : prudence, tout interdit
        if statut in ROBOTS_BLOQUE or statut >= 500:
            quand = time.time() - DUREE_ROBOTS + DUREE_DISJONCTEUR      # réessai dans 1 h, pas 24 h
        with _cx() as cx:
            cx.execute("INSERT OR REPLACE INTO robots VALUES (?,?,?,?)", (cle, quand, statut, contenu))
    rp = RobotFileParser()
    if statut in (401, 403) or statut >= 500:
        rp.disallow_all = True              # convention robotparser : accès refusé = tout interdit
    elif statut >= 400:
        rp.allow_all = True                 # pas de robots.txt : tout permis
    else:
        rp.parse(contenu.splitlines())
    rp.statut_http = statut
    with _verrou_robots:
        _robots[cle] = (quand, rp)
    return rp


def autorise_par_robots(url: str) -> bool:
    """False si robots.txt interdit la page. Lève Blocage si robots.txt lui-même est refusé (anti-robot)."""
    s = urlsplit(url)
    rp = _robots_pour(s.scheme, s.netloc.lower())
    if rp.statut_http in ROBOTS_BLOQUE:
        _couper((s.hostname or "").lower())
        raise Blocage(f"robots.txt refusé (HTTP {rp.statut_http}, protection anti-robot)")
    return rp.can_fetch(NOM_ROBOT, url)


# --------------------------------------------------------------------------- analyse HTML

class _Lecteur(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta: dict = {}
        self.liens: list = []
        self.jsonld: list = []
        self.base: str | None = None
        self.titre = ""
        self._dans_jsonld = False
        self._dans_titre = False
        self._tampon: list = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            cle = (a.get("property") or a.get("name") or a.get("itemprop") or "").strip().lower()
            if cle and a.get("content") and cle not in self.meta:
                self.meta[cle] = a["content"].strip()
        elif tag == "link" and "image_src" in a.get("rel", "").lower().split() and a.get("href"):
            self.liens.append(a["href"].strip())
        elif tag == "base" and a.get("href") and self.base is None:
            self.base = a["href"].strip()
        elif tag == "title" and not self.titre:
            self._dans_titre = True
        elif tag == "script" and "ld+json" in a.get("type", "").lower():
            self._dans_jsonld, self._tampon = True, []

    def handle_data(self, data):
        if self._dans_jsonld:
            self._tampon.append(data)
        elif self._dans_titre:
            self.titre += data

    def handle_endtag(self, tag):
        if tag == "script" and self._dans_jsonld:
            self._dans_jsonld = False
            self.jsonld.append("".join(self._tampon))
        elif tag == "title":
            self._dans_titre = False


def _objets(noeud):
    """Parcourt récursivement un document JSON-LD (listes, @graph, objets imbriqués)."""
    if isinstance(noeud, list):
        for n in noeud:
            yield from _objets(n)
    elif isinstance(noeud, dict):
        yield noeud
        for v in noeud.values():
            if isinstance(v, (list, dict)):
                yield from _objets(v)


def _est_produit(o: dict) -> bool:
    t = o.get("@type")
    types = t if isinstance(t, list) else [t]
    return any(isinstance(x, str) and x.split("/")[-1] in ("Product", "ProductGroup", "IndividualProduct")
               for x in types)


def _image_jsonld(img) -> str | None:
    if isinstance(img, str):
        return img.strip() or None
    if isinstance(img, list):
        for i in img:
            r = _image_jsonld(i)
            if r:
                return r
    if isinstance(img, dict):
        return _image_jsonld(img.get("url") or img.get("contentUrl") or img.get("@id"))
    return None


def _charger_json(texte: str):
    texte = texte.strip().removeprefix("<!--").removesuffix("-->").strip()
    for essai in (texte, unescape(texte), re.sub(r",\s*([}\]])", r"\1", texte)):
        try:
            return json.loads(essai, strict=False)
        except ValueError:
            continue
    return None


_MAUVAISE = re.compile(r"logo|favicon|placeholder|sprite|blank\.gif|default[-_]?(share|og|image)|/og-default",
                       re.I)


def _absolue(candidat: str | None, base: str) -> str | None:
    if not candidat or not isinstance(candidat, str):
        return None
    c = candidat.strip()
    if c.startswith("data:"):
        return None
    u = urljoin(base, c)
    if urlsplit(u).scheme not in ("http", "https") or _MAUVAISE.search(u):
        return None
    return u


def _propre(t) -> str:
    return " ".join(unescape(str(t)).split())[:300] if t else ""


def analyser_page(html: str, url_page: str) -> dict | None:
    """Fonction pure : HTML -> {"image", "methode", "titre_page", "url_page_finale"} ou None.

    None si la page n'est pas une fiche d'UN produit (ni JSON-LD Product, ni og:type produit) ou si
    elle n'annonce aucune photo exploitable.
    """
    lecteur = _Lecteur()
    try:
        lecteur.feed(html)
        lecteur.close()
    except Exception:
        pass
    base = urljoin(url_page, lecteur.base) if lecteur.base else url_page
    produits = [o for bloc in lecteur.jsonld for o in _objets(_charger_json(bloc)) if _est_produit(o)]
    og_type = lecteur.meta.get("og:type", "").strip().lower()
    if not produits and not (og_type.startswith("product") or og_type == "og:product"):
        return None
    titre = next((_propre(o.get("name")) for o in produits if isinstance(o.get("name"), str) and o["name"].strip()),
                 "") or _propre(lecteur.meta.get("og:title")) or _propre(lecteur.titre)

    def res(image, methode):
        return {"image": image, "methode": methode, "titre_page": titre, "url_page_finale": url_page}

    for o in produits:
        u = _absolue(_image_jsonld(o.get("image")), base)
        if u:
            return res(u, "jsonld")
    for cles, methode in ((("og:image:secure_url", "og:image", "og:image:url"), "og"),
                          (("twitter:image", "twitter:image:src"), "twitter")):
        for cle in cles:
            u = _absolue(lecteur.meta.get(cle), base)
            if u:
                return res(u, methode)
    for href in lecteur.liens:
        u = _absolue(href, base)
        if u:
            return res(u, "image_src")
    return None


def extraire_image(html: str, url_page: str) -> str | None:
    r = analyser_page(html, url_page)
    return r["image"] if r else None


# Marqueurs FORTS seulement : Cloudflare / DataDome injectent aussi leurs scripts sur des pages normales
# (« challenge-platform », « datadome »), qui ne doivent pas déclencher le disjoncteur.
_DEFI = re.compile(
    r"cf_chl_opt|cf-chl-widget|<title>\s*just a moment|captcha-delivery\.com|px-captcha|_incapsula_resource"
    r"|pardon our interruption|/_____tmd_____/punish|x5secdata"
    r"|<title>[^<]{0,40}(access denied|attention required|robot check|vérification nécessaire|security check)",
    re.I)


def est_page_defi(html: str) -> bool:
    return bool(_DEFI.search(html[:200_000]))


# --------------------------------------------------------------------------- tri des URL

_RECHERCHE = re.compile(r"search|/s\?|/recherche|/pdsearch/|/sch/|[?&](q|k|keyword|search_key|query)=", re.I)


def url_produit(url: str | None) -> str | None:
    """URL de fiche produit à visiter, ou None (vide, '#', page de recherche, lien Google opaque).

    Lien Google `/url?q=...` ou `?url=...` : simple redirection, on prend directement le marchand.
    Autres liens Google (fiche Google Shopping, clic publicitaire) : ignorés.
    """
    if not url or not isinstance(url, str):
        return None
    url = url.strip()
    if url.startswith("//"):
        url = "https:" + url
    try:
        s = urlsplit(url)
    except ValueError:
        return None
    if s.scheme not in ("http", "https") or not s.hostname:
        return None
    hote = s.hostname.lower()
    if re.search(r"(^|\.)google\.[a-z.]+$|googleadservices\.com$|doubleclick\.net$", hote):
        if s.path == "/url" and re.search(r"(^|\.)google\.", hote):
            qs = parse_qs(s.query)
            cible = (qs.get("url") or qs.get("q") or [None])[0]
            if cible and cible.startswith(("http://", "https://")):
                return url_produit(cible)
        return None                             # fiche Google Shopping, clic pub : pas le marchand
    if _RECHERCHE.search(s.path + ("?" + s.query if s.query else "")):
        return None
    if s.path in ("", "/") and not s.query:
        return None                             # page d'accueil : pas une fiche produit
    return url


_PETITE = re.compile(r"(?:[_\-/.](\d{2,3})x(\d{2,3})(?:[_.\-/q]|$))|(?:s-l(\d{2,3})\b)|(?:[?&](?:w|width)=(\d{1,3})\b)",
                     re.I)


def image_trop_petite(image: str | None) -> bool:
    """Vignette minuscule d'après l'URL (_50x50, s-l140, ?w=100...) : <= 160 px."""
    if not image:
        return True
    for m in _PETITE.finditer(image):
        tailles = [int(x) for x in m.groups() if x]
        if tailles and max(tailles) <= 160:
            return True
    return False


# --------------------------------------------------------------------------- une URL

_semaphores: dict = {}
_verrou_sem = threading.Lock()


def _sem(hote: str) -> threading.Semaphore:
    with _verrou_sem:
        return _semaphores.setdefault(hote, threading.Semaphore(MAX_PAR_HOTE))


def _chercher(url: str) -> dict | None:
    """-> infos ou None (échec durable). Lève Refus / Blocage / erreurs réseau."""
    hote = (urlsplit(url).hostname or "").lower()
    if _hote_coupe(hote):
        raise Blocage("hôte en pause (disjoncteur)")
    with _sem(hote):
        if _hote_coupe(hote):
            raise Blocage("hôte en pause (disjoncteur)")
        verifier_url(url)
        if not autorise_par_robots(url):
            raise Refus("robots.txt interdit cette page")
        statut, finale, ctype, corps = _telecharger(url)
    if statut in (401, 403, 429, 503):
        _couper(hote)
        raise Blocage(f"HTTP {statut}")
    if statut >= 400 or (ctype and "html" not in ctype.lower()):
        return None
    html = _decoder(corps, ctype)
    if est_page_defi(html):
        _couper(hote)
        raise Blocage("page de défi anti-robot")
    return analyser_page(html, finale or url)


def infos_de_page(url: str, details: dict | None = None) -> dict | None:
    """{"image", "methode", "titre_page", "url_page_finale"} publiés par la boutique, ou None. Avec cache.

    `details` (facultatif) reçoit {"etat": ok|vide|cache|robots|refus|blocage|erreur, "raison", "ms"}.
    """
    t0 = time.time()
    d = details if details is not None else {}
    cible = url_produit(url)
    if not cible:
        d.update(etat="refus", raison="pas une fiche produit", ms=0)
        return None
    en_cache = _cache_lire(cible)
    if en_cache is not _ABSENT:
        d.update(etat="cache", raison="", ms=int((time.time() - t0) * 1000))
        return en_cache
    garder = True
    try:
        infos = _chercher(cible)
        d.update(etat="ok" if infos else "vide", raison="" if infos else "pas de fiche produit / pas de photo")
    except Refus as e:
        infos = None
        d.update(etat="robots" if "robots" in str(e) else "refus", raison=str(e))
    except Blocage as e:
        infos, garder = None, False
        d.update(etat="blocage", raison=str(e))
    except Exception as e:                       # délai dépassé, TLS, connexion... : on réessaiera
        infos, garder = None, False
        d.update(etat="erreur", raison=f"{type(e).__name__}: {e}"[:200])
    if garder:
        _cache_ecrire(cible, infos)
    d["ms"] = int((time.time() - t0) * 1000)
    return infos


def photo_de_page(url: str, details: dict | None = None) -> str | None:
    """URL de la photo publiée par la boutique sur cette fiche produit, ou None."""
    infos = infos_de_page(url, details)
    return infos["image"] if infos else None


# --------------------------------------------------------------------------- lot de produits

_pool = ThreadPoolExecutor(max_workers=MAX_PARALLELE, thread_name_prefix="photo")
_en_vol: dict = {}
_verrou_vol = threading.Lock()


def _tache(url: str):
    try:
        return infos_de_page(url)
    finally:
        with _verrou_vol:
            _en_vol.pop(url, None)


def _lancer(url: str):
    with _verrou_vol:
        f = _en_vol.get(url)
        if f is None:
            f = _pool.submit(_tache, url)
            _en_vol[url] = f
        return f


def _appliquer(produits_url: list, infos: dict) -> None:
    for p in produits_url:
        if p.image and p.image != infos["image"]:
            p.extra["image_vignette"] = p.image
        p.image = infos["image"]
        p.extra["image_source"] = SOURCE
        p.extra["image_methode"] = infos.get("methode")
        p.extra["titre_page"] = infos.get("titre_page") or ""
        p.extra["url_page_finale"] = infos.get("url_page_finale") or p.url


def completer(produits, budget_s: float = 2.0) -> None:
    """Ajoute la photo de la fiche boutique aux produits sans photo (ou à vignette minuscule).

    Ne modifie que ces produits ; rend la main au plus tard après `budget_s` secondes.
    """
    fin = time.time() + max(0.0, budget_s)
    a_faire: dict = {}                       # url fiche -> [produits]
    for p in produits:
        if p.image and not image_trop_petite(p.image):
            continue
        u = url_produit(getattr(p, "url", None))
        if u:
            a_faire.setdefault(u, []).append(p)
    if not a_faire:
        return

    manquants = []
    for u, ps in a_faire.items():
        if time.time() >= fin:
            return
        try:
            c = _cache_lire(u)
        except sqlite3.Error:
            c = _ABSENT
        if c is _ABSENT:
            manquants.append(u)
        elif c:
            _appliquer(ps, c)

    # alternance des hôtes : un seul marchand ne monopolise pas les fils
    par_hote: dict = {}
    for u in manquants:
        h = (urlsplit(u).hostname or "").lower()
        if not _hote_coupe(h):
            par_hote.setdefault(h, []).append(u)
    ordre = []
    while par_hote and len(ordre) < MAX_PAR_APPEL:
        for h in list(par_hote):
            ordre.append(par_hote[h].pop(0))
            if not par_hote[h]:
                del par_hote[h]
            if len(ordre) >= MAX_PAR_APPEL:
                break

    futurs = {_lancer(u): u for u in ordre}
    reste = fin - time.time()
    if not futurs or reste <= 0:
        return
    faits, _ = wait(futurs, timeout=reste)
    for f in faits:
        try:
            infos = f.result()
        except Exception:
            continue
        if infos and infos.get("image"):
            _appliquer(a_faire[futurs[f]], infos)
