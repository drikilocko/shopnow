"""Proxy d'images produit : GET /img?u=<url>&w=<largeur>.

Pourquoi : certains CDN de boutiques refusent l'affichage depuis un autre site (contrôle du Referer),
d'autres servent encore en http:// (bloqué par le navigateur en page https). Le serveur va chercher
l'image avec les en-têtes standard d'un navigateur et le Referer de la boutique, la garde 7 jours
sur disque et la renvoie.

Sécurité (c'est une surface SSRF) :
- http/https uniquement, ports 80/443, pas d'identifiants dans l'URL ;
- l'hôte doit appartenir à une liste de CDN d'images (+ IMAGES_HOTES_SUPPLEMENTAIRES) ;
- chaque adresse DNS résolue doit être publique (ni privée, ni loopback, ni link-local, ni réservée),
  et la connexion se fait sur l'adresse vérifiée elle-même (pas de seconde résolution : pas de
  DNS rebinding) ; même contrôle à chaque redirection, 3 au plus, suivies à la main ;
- 5 Mo maximum, délai total 6 s, type image/* vérifié par l'en-tête ET par les octets magiques,
  SVG refusé ; aucun cookie ni identifiant transmis ; réponse en `nosniff` + CSP `sandbox`.

Stdlib uniquement (http.client) ; Pillow facultatif pour réduire la taille (`w`).
"""
from __future__ import annotations

import hashlib
import http.client
import ipaddress
import os
import socket
import ssl
import threading
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from flask import Blueprint, Response, request

bp = Blueprint("images_proxy", __name__)

TAILLE_MAX = 5 * 1024 * 1024
DELAI = 6.0
REDIRECTIONS_MAX = 3
DUREE_CACHE = 7 * 24 * 3600
CACHE_MAX_OCTETS = int(float(os.environ.get("IMAGES_CACHE_MO", "500")) * 1024 * 1024)
LARGEURS = (100, 200, 300, 400, 600, 800)   # `w` est arrondi à l'une d'elles (cache borné)
PIXELS_MAX = 40_000_000                     # garde-fou « bombe de décompression » pour Pillow

HOTES_AUTORISES = (
    # Alibaba, AliExpress, Taobao, Tmall, 1688
    "alicdn.com", "aliexpress-media.com", "taobaocdn.com", "tbcdn.cn",
    # JD, Pinduoduo, SHEIN, Temu
    "360buyimg.com", "pddpic.com", "yangkeduo.com", "ltwebstatic.com", "kwcdn.com",
    # Amazon, eBay
    "media-amazon.com", "ssl-images-amazon.com", "images-amazon.com", "ebayimg.com",
    # Google Shopping (vignettes)
    "encrypted-tbn0.gstatic.com", "encrypted-tbn1.gstatic.com", "encrypted-tbn2.gstatic.com",
    "encrypted-tbn3.gstatic.com", "googleusercontent.com",
)

# Referer que chaque CDN attend (celui de la page boutique où l'image s'affiche normalement).
# Premier suffixe qui correspond ; l'ordre compte (ae01.alicdn.com avant alicdn.com).
REFERERS = (
    ("aliexpress-media.com", "https://www.aliexpress.com/"),
    ("ae01.alicdn.com", "https://www.aliexpress.com/"),
    ("ae02.alicdn.com", "https://www.aliexpress.com/"),
    ("ae03.alicdn.com", "https://www.aliexpress.com/"),
    ("ae04.alicdn.com", "https://www.aliexpress.com/"),
    ("s.alicdn.com", "https://www.alibaba.com/"),
    ("sc01.alicdn.com", "https://www.alibaba.com/"),
    ("sc02.alicdn.com", "https://www.alibaba.com/"),
    ("sc04.alicdn.com", "https://www.alibaba.com/"),
    ("cbu01.alicdn.com", "https://www.1688.com/"),
    ("alicdn.com", "https://www.taobao.com/"),
    ("taobaocdn.com", "https://www.taobao.com/"),
    ("tbcdn.cn", "https://www.taobao.com/"),
    ("360buyimg.com", "https://item.jd.com/"),
    ("pddpic.com", "https://mobile.yangkeduo.com/"),
    ("yangkeduo.com", "https://mobile.yangkeduo.com/"),
    ("ltwebstatic.com", "https://fr.shein.com/"),
    ("kwcdn.com", "https://www.temu.com/"),
    ("media-amazon.com", "https://www.amazon.fr/"),
    ("ssl-images-amazon.com", "https://www.amazon.fr/"),
    ("images-amazon.com", "https://www.amazon.fr/"),
    ("ebayimg.com", "https://www.ebay.fr/"),
)

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0 Safari/537.36")


class Refus(Exception):
    """Requête refusée ou image non récupérable ; `code` est le statut HTTP renvoyé au navigateur."""

    def __init__(self, message: str, code: int = 502):
        super().__init__(message)
        self.code = code


# --- Contrôles -----------------------------------------------------------------------------

def _supplementaires() -> tuple:
    env = os.environ.get("IMAGES_HOTES_SUPPLEMENTAIRES", "")
    return tuple(d.strip().lower().lstrip(".") for d in env.split(",") if d.strip())


def hote_autorise(hote: str | None) -> bool:
    hote = (hote or "").lower().rstrip(".")
    if not hote:
        return False
    try:
        ipaddress.ip_address(hote)
        return False          # jamais d'adresse IP littérale
    except ValueError:
        pass
    return any(hote == d or hote.endswith("." + d) for d in HOTES_AUTORISES + _supplementaires())


def verifier_url(url: str):
    """(schéma, hôte, port, chemin+requête) ; lève Refus si l'URL n'est pas acceptable."""
    if not url or len(url) > 2048:
        raise Refus("URL absente ou trop longue", 400)
    try:
        p = urlsplit(url)
        port = p.port
    except ValueError:
        raise Refus("URL invalide", 400)
    if p.scheme not in ("http", "https"):
        raise Refus("schéma refusé", 400)
    if p.username is not None or p.password is not None:
        raise Refus("identifiants dans l'URL refusés", 400)
    hote = (p.hostname or "").lower().rstrip(".")
    if not hote_autorise(hote):
        raise Refus("hôte non autorisé", 403)
    defaut = 443 if p.scheme == "https" else 80
    if port not in (None, defaut):
        raise Refus("port refusé", 403)
    chemin = (p.path or "/") + (("?" + p.query) if p.query else "")
    return p.scheme, hote, defaut, chemin


def ip_publique(adresse: str) -> bool:
    try:
        ip = ipaddress.ip_address(adresse.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not (not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified)


def resoudre(hote: str, port: int) -> str:
    """Résout `hote` ; refuse si UNE des adresses n'est pas publique ; renvoie la première."""
    try:
        infos = socket.getaddrinfo(hote, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError):
        raise Refus("résolution DNS impossible", 502)
    adresses = [i[4][0] for i in infos]
    if not adresses:
        raise Refus("aucune adresse DNS", 502)
    for a in adresses:
        if not ip_publique(a):
            raise Refus("adresse non publique refusée", 403)
    return adresses[0]


def referer_pour(hote: str) -> str | None:
    for suffixe, ref in REFERERS:
        if hote == suffixe or hote.endswith("." + suffixe):
            return ref
    return None


_MAGIQUES = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"BM", "image/bmp"),
)


def type_reel(debut: bytes) -> str | None:
    """Type d'image d'après les premiers octets ; None si ce n'est pas un format raster connu."""
    for sig, t in _MAGIQUES:
        if debut.startswith(sig):
            return t
    if debut[:4] == b"RIFF" and debut[8:12] == b"WEBP":
        return "image/webp"
    if debut[4:8] == b"ftyp" and debut[8:12] in (b"avif", b"avis", b"heic", b"heix", b"mif1"):
        return "image/avif" if debut[8:12].startswith(b"avi") else "image/heic"
    if debut[:4] == b"\x00\x00\x01\x00":
        return "image/x-icon"
    return None


# --- Téléchargement ------------------------------------------------------------------------

class _HTTPSVersIP(http.client.HTTPSConnection):
    """Connexion TLS vers une IP déjà vérifiée, avec SNI et vérification du certificat sur l'hôte."""

    def __init__(self, hote, ip, port, timeout):
        super().__init__(hote, port, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip

    def connect(self):
        brut = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(brut, server_hostname=self.host)


class _HTTPVersIP(http.client.HTTPConnection):
    def __init__(self, hote, ip, port, timeout):
        super().__init__(hote, port, timeout=timeout)
        self._ip = ip

    def connect(self):
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


def _ouvrir(schema: str, hote: str, ip: str, port: int, chemin: str, entetes: dict, delai: float):
    """Envoie la requête GET et renvoie (connexion, réponse). Point d'injection des tests."""
    classe = _HTTPSVersIP if schema == "https" else _HTTPVersIP
    cx = classe(hote, ip, port, delai)
    cx.request("GET", chemin, headers=entetes)
    return cx, cx.getresponse()


def _entetes(hote: str) -> dict:
    e = {
        "User-Agent": USER_AGENT,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8,zh-CN;q=0.6",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    ref = referer_pour(hote)
    if ref:
        e["Referer"] = ref
    return e   # jamais de Cookie ni d'Authorization


def telecharger(url: str) -> tuple[bytes, str]:
    """(octets, type MIME) de l'image ; lève Refus. Suit au plus 3 redirections, revérifiées."""
    fin = time.monotonic() + DELAI
    for _ in range(REDIRECTIONS_MAX + 1):
        schema, hote, port, chemin = verifier_url(url)
        ip = resoudre(hote, port)
        reste = fin - time.monotonic()
        if reste <= 0:
            raise Refus("délai dépassé", 504)
        cx = None
        try:
            cx, rep = _ouvrir(schema, hote, ip, port, chemin, _entetes(hote), reste)
            if rep.status in (301, 302, 303, 307, 308):
                cible = rep.getheader("Location")
                if not cible:
                    raise Refus("redirection sans destination", 502)
                url = urljoin(url, cible)
                continue
            if rep.status != 200:
                raise Refus(f"la boutique a répondu {rep.status}", 404 if rep.status in (403, 404, 410) else 502)
            ct = (rep.getheader("Content-Type") or "").split(";")[0].strip().lower()
            if not ct.startswith("image/"):
                raise Refus("ce n'est pas une image", 415)
            if "svg" in ct:
                raise Refus("SVG refusé", 415)
            longueur = rep.getheader("Content-Length")
            if longueur and longueur.isdigit() and int(longueur) > TAILLE_MAX:
                raise Refus("image trop lourde", 413)
            morceaux, total = [], 0
            while True:
                if time.monotonic() > fin:
                    raise Refus("délai dépassé", 504)
                bloc = rep.read(64 * 1024)
                if not bloc:
                    break
                total += len(bloc)
                if total > TAILLE_MAX:
                    raise Refus("image trop lourde", 413)
                morceaux.append(bloc)
            donnees = b"".join(morceaux)
            reel = type_reel(donnees[:32])
            if not reel:
                raise Refus("contenu non reconnu comme image", 415)
            return donnees, reel
        except Refus:
            raise
        except (socket.timeout, TimeoutError):
            raise Refus("délai dépassé", 504)
        except (OSError, http.client.HTTPException, ssl.SSLError) as e:
            raise Refus(f"connexion impossible ({type(e).__name__})", 502)
        finally:
            if cx is not None:
                cx.close()
    raise Refus("trop de redirections", 502)


# --- Redimensionnement facultatif (Pillow) -------------------------------------------------

try:
    import PIL  # noqa: F401
    from PIL import Image
    PILLOW = True
except Exception:   # Pillow absent : on sert l'image telle quelle
    PILLOW = False


def redimensionner(donnees: bytes, ct: str, largeur: int) -> tuple[bytes, str]:
    if not PILLOW or not largeur or ct not in ("image/jpeg", "image/png", "image/webp"):
        return donnees, ct
    import io
    try:
        im = Image.open(io.BytesIO(donnees))   # paresseux : seules les dimensions sont lues
        if im.width * im.height > PIXELS_MAX or im.width <= largeur:
            return donnees, ct
        if im.format == "JPEG":
            im.draft("RGB", (largeur, largeur * 4))
        im.thumbnail((largeur, largeur * 4))
        sortie = io.BytesIO()
        if ct == "image/jpeg":
            im.convert("RGB").save(sortie, "JPEG", quality=82, optimize=True, progressive=True)
        elif ct == "image/webp":
            im.save(sortie, "WEBP", quality=80)
        else:
            im.save(sortie, "PNG", optimize=True)
        petit = sortie.getvalue()
        return (petit, ct) if len(petit) < len(donnees) else (donnees, ct)
    except Exception:
        return donnees, ct


# --- Cache disque --------------------------------------------------------------------------

def dossier_cache() -> Path:
    return Path(os.environ.get("IMAGES_CACHE_DIR") or
                Path(os.environ.get("COMPARATEUR_DONNEES") or Path(__file__).parent / "donnees") / "images_cache")


_verrou = threading.Lock()
_taille_connue: dict = {}       # dossier -> octets estimés (None = à recompter)
_echecs: dict = {}              # cle -> (instant, code, message) : évite de marteler un CDN qui refuse
DUREE_ECHEC = 300


def cle(url: str, largeur: int) -> str:
    return hashlib.sha256(f"{url}|{largeur}".encode("utf-8")).hexdigest()


def lire_cache(k: str) -> tuple[bytes, str] | None:
    f = dossier_cache() / k[:2] / k
    try:
        if time.time() - f.stat().st_mtime > DUREE_CACHE:
            return None
        brut = f.read_bytes()
    except OSError:
        return None
    ct, sep, donnees = brut.partition(b"\n")
    if not sep or not ct.startswith(b"image/"):
        return None
    return donnees, ct.decode("ascii")


def _fichiers(d: Path):
    for sous in d.iterdir() if d.exists() else ():
        if sous.is_dir():
            for f in sous.iterdir():
                if f.is_file():
                    yield f


def _evincer(d: Path) -> int:
    """Supprime les plus anciens jusqu'à 90 % du plafond ; renvoie la taille restante."""
    infos = []
    for f in _fichiers(d):
        try:
            s = f.stat()
            infos.append((s.st_mtime, s.st_size, f))
        except OSError:
            pass
    total = sum(i[1] for i in infos)
    if total <= CACHE_MAX_OCTETS:
        return total
    for mtime, taille, f in sorted(infos, key=lambda i: i[0]):
        if total <= CACHE_MAX_OCTETS * 0.9:
            break
        try:
            f.unlink()
            total -= taille
        except OSError:
            pass
    return total


def ecrire_cache(k: str, donnees: bytes, ct: str) -> None:
    d = dossier_cache()
    f = d / k[:2] / k
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp%d" % threading.get_ident())
        tmp.write_bytes(ct.encode("ascii") + b"\n" + donnees)
        os.replace(tmp, f)
    except OSError:
        return
    with _verrou:
        actuelle = _taille_connue.get(str(d))
        if actuelle is None:
            actuelle = _evincer(d)
        else:
            actuelle += len(donnees) + len(ct) + 1
            if actuelle > CACHE_MAX_OCTETS:
                actuelle = _evincer(d)
        _taille_connue[str(d)] = actuelle


def _largeur(brute) -> int:
    try:
        w = int(brute)
    except (TypeError, ValueError):
        return 0
    if w <= 0:
        return 0
    return next((l for l in LARGEURS if l >= w), LARGEURS[-1])


def obtenir(url: str, largeur: int = 0) -> tuple[bytes, str]:
    """Image depuis le cache, sinon depuis la boutique (puis mise en cache). Lève Refus."""
    verifier_url(url)                      # refuse avant même de regarder le cache
    k = cle(url, largeur)
    trouve = lire_cache(k)
    if trouve:
        return trouve
    echec = _echecs.get(k)
    if echec and time.time() - echec[0] < DUREE_ECHEC:
        raise Refus(echec[2], echec[1])
    try:
        donnees, ct = telecharger(url)
    except Refus as e:
        if e.code not in (400, 403):
            if len(_echecs) > 5000:
                _echecs.clear()
            _echecs[k] = (time.time(), e.code, str(e))
        raise
    donnees, ct = redimensionner(donnees, ct, largeur)
    ecrire_cache(k, donnees, ct)
    return donnees, ct


@bp.get("/img")
def img():
    url = (request.args.get("u") or "").strip()
    try:
        donnees, ct = obtenir(url, _largeur(request.args.get("w")))
    except Refus as e:
        r = Response(str(e), status=e.code, mimetype="text/plain")
        r.headers["Cache-Control"] = "public, max-age=300"
        r.headers["X-Content-Type-Options"] = "nosniff"
        return r
    r = Response(donnees, mimetype=ct)
    r.headers["Cache-Control"] = f"public, max-age={DUREE_CACHE}"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    r.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    return r
