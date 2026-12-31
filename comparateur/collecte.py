"""Réception des produits lus par l'extension « Comparateur — compagnon » (comparateur/extension/).

L'extension tourne dans le navigateur de l'utilisateur : quand IL regarde une page de recherche ou une
fiche produit Amazon.fr, SHEIN, Alibaba, AliExpress ou Temu (et seulement pour les boutiques qu'il a
activées), elle lit les produits affichés et les envoie ici. On les range dans le cache existant
(cache.ecrire) sous les sources « <boutique>_nav » : la recherche les sert comme n'importe quel cache.

Sécurité (le serveur n'écoute que 127.0.0.1) :
- POST accepté seulement avec un en-tête Origin d'extension (chrome-extension:// ou moz-extension://)
  ET le jeton partagé X-Comparateur-Jeton (créé au premier démarrage dans donnees/jeton_extension.txt,
  affiché en pied de page du comparateur, à coller dans la fenêtre de l'extension) ;
- en-têtes CORS seulement pour les origines d'extension ;
- corps limité (1 Mo, 200 produits), textes tronqués, nombres bornés, liens et images en https sur les
  seuls domaines / CDN de la boutique (sinon : produit ignoré, ou photo retirée).

Routes : POST /api/collecte · GET /api/collecte/etat · GET /api/collecte/jeton (page locale seulement).
"""
from __future__ import annotations

import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, request

from comparateur import cache
from comparateur.modele import Produit

try:
    from comparateur.controle_images import DOMAINES_SOURCE
except ImportError:                                     # pragma: no cover
    DOMAINES_SOURCE = {}

bp = Blueprint("collecte", __name__)

FICHIER_JETON = Path(os.environ.get("COMPARATEUR_JETON_EXTENSION",
                                    Path(__file__).parent / "donnees" / "jeton_extension.txt"))
TAILLE_MAX = 1_000_000          # octets par envoi
PRODUITS_MAX = 200              # produits par envoi
PRODUITS_MAX_REQUETE = 400      # produits gardés en cache pour une (boutique, requête) après fusion
JOURS_ACTIVITE = 30

# Boutique -> domaines des pages produit (lien) ; les images doivent être sur DOMAINES_SOURCE[boutique].
DOMAINES_PAGES = {
    "amazon": ("amazon.fr",),
    "shein": ("shein.com",),
    "alibaba": ("alibaba.com",),
    "aliexpress": ("aliexpress.com", "aliexpress.us"),
    "temu": ("temu.com",),
}
_CDN_SECOURS = {   # si controle_images n'est pas importable
    "amazon": ("media-amazon.com", "images-amazon.com", "ssl-images-amazon.com"),
    "shein": ("ltwebstatic.com", "shein.com"),
    "alibaba": ("alicdn.com", "alibaba.com"),
    "aliexpress": ("alicdn.com", "aliexpress-media.com", "aliexpress.com"),
    "temu": ("kwcdn.com", "temu.com"),
}
DEVISE_DEFAUT = {"amazon": "EUR", "shein": "EUR", "alibaba": "USD", "aliexpress": "EUR", "temu": "EUR"}
DEVISES = {"EUR", "USD", "GBP", "CNY", "XAF", "XOF", "CHF", "CAD", "JPY", "HKD"}
BOUTIQUES = tuple(DOMAINES_PAGES)
_CTRL = re.compile(r"[\x00-\x1f\x7f\u200b-\u200f\u2028\u2029]")


def source_de(boutique: str) -> str:
    return f"{boutique}_nav"


def cdn_de(boutique: str) -> tuple:
    return tuple(DOMAINES_SOURCE.get(boutique) or _CDN_SECOURS.get(boutique, ()))


# --------------------------------------------------------------------------- jeton

def jeton() -> str:
    """Jeton partagé app <-> extension ; créé au premier appel (premier démarrage)."""
    f = Path(FICHIER_JETON)
    try:
        j = f.read_text(encoding="utf-8").strip()
        if len(j) >= 20:
            return j
    except OSError:
        pass
    j = secrets.token_urlsafe(24)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(j, encoding="utf-8")
    return j


@bp.record_once
def _au_demarrage(_etat):
    try:
        jeton()
    except OSError:
        pass


def origine_extension(origine: str | None) -> bool:
    return bool(origine) and re.match(r"^(chrome|moz)-extension://[A-Za-z0-9._-]{1,64}$", origine) is not None


def _jeton_valide() -> bool:
    recu = request.headers.get("X-Comparateur-Jeton", "")
    return bool(recu) and hmac.compare_digest(recu.encode(), jeton().encode())


def _page_locale() -> bool:
    """Requête venue de la page du comparateur lui-même (même origine, hôte local)."""
    hote = (request.host or "").split(":")[0].lower()
    if hote not in ("127.0.0.1", "localhost"):
        return False                                   # protège contre le DNS rebinding
    site = request.headers.get("Sec-Fetch-Site")
    if site and site not in ("same-origin", "none"):
        return False
    origine = request.headers.get("Origin")
    if origine:
        h = (urlsplit(origine).hostname or "").lower()
        return h in ("127.0.0.1", "localhost")
    return True


@bp.after_request
def _cors(rep):
    origine = request.headers.get("Origin")
    if request.path.startswith("/api/collecte") and origine_extension(origine):
        rep.headers["Access-Control-Allow-Origin"] = origine
        rep.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        rep.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Comparateur-Jeton"
        rep.headers["Access-Control-Allow-Private-Network"] = "true"
        rep.headers["Access-Control-Max-Age"] = "600"
        rep.headers["Vary"] = "Origin"
    return rep


# --------------------------------------------------------------------------- validation

def _texte(v, n: int) -> str | None:
    if v is None or isinstance(v, (dict, list, bool)):
        return None
    s = " ".join(_CTRL.sub(" ", str(v)).split())
    return s[:n] or None


def _reel(v, mini: float, maxi: float) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f) or f < mini or f > maxi:
        return None
    return round(f, 2)


def _entier(v, mini: int, maxi: int) -> int | None:
    f = _reel(v, mini, maxi)
    return None if f is None else int(f)


def _hote(u: str) -> str:
    try:
        return (urlsplit(u).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def _dans(hote: str, domaines) -> bool:
    return bool(hote) and any(hote == d or hote.endswith("." + d) for d in domaines)


def url_sure(v, domaines, n: int = 1000) -> str | None:
    """URL https sur un des domaines (ou sous-domaine), sans identifiants ; sinon None."""
    s = _texte(v, n)
    if not s:
        return None
    if s.startswith("//"):
        s = "https:" + s
    try:
        p = urlsplit(s)
    except ValueError:
        return None
    if p.scheme != "https" or p.username or p.password or (p.port not in (None, 443)):
        return None
    return s if _dans(_hote(s), domaines) else None


def valider_produit(boutique: str, d: dict, page: str = "recherche") -> dict | None:
    """Produit brut de l'extension -> dict Produit propre, ou None s'il est inutilisable."""
    if not isinstance(d, dict):
        return None
    pid = _texte(d.get("id"), 100)
    titre = _texte(d.get("titre"), 300)
    url = url_sure(d.get("url"), DOMAINES_PAGES[boutique])
    prix = _reel(d.get("prix"), 0.01, 1_000_000)
    if not (pid and titre and url and prix):
        return None
    devise = (_texte(d.get("devise"), 3) or "").upper()
    if devise not in DEVISES:
        devise = DEVISE_DEFAUT[boutique]
    barre = _reel(d.get("prix_barre"), 0.01, 1_000_000)
    if barre is not None and barre <= prix:
        barre = None
    note = _reel(d.get("note"), 0, 5) or None          # 0 = aucun avis
    extra = {"collecte": "extension", "page": page if page in ("recherche", "produit") else "recherche"}
    if d.get("sponsorise") is True:
        extra["sponsorise"] = True
    return Produit(
        source=source_de(boutique), id=pid, titre=titre, prix=prix, devise=devise, url=url,
        image=url_sure(d.get("image"), cdn_de(boutique)),
        prix_barre=barre, note=note,
        nb_avis=_entier(d.get("nb_avis"), 0, 100_000_000),
        nb_ventes=_entier(d.get("nb_ventes"), 0, 1_000_000_000),
        vendeur=_texte(d.get("vendeur"), 120),
        quantite_min=_entier(d.get("quantite_min"), 1, 1_000_000) or 1,
        frais_livraison=_reel(d.get("frais_livraison"), 0, 10_000),
        extra=extra,
    ).to_dict()


def normaliser_requete(q) -> str | None:
    s = _texte(q, 200)
    if not s:
        return None
    s = " ".join(s.lower().split())                    # = recherche._normaliser
    return s if len(s) >= 2 else None


# --------------------------------------------------------------------------- journal des collectes

def _cx():
    chemin = Path(cache.CHEMIN)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(chemin, timeout=10)
    cx.execute("CREATE TABLE IF NOT EXISTS collectes (source TEXT, requete TEXT, quand REAL, nb INTEGER,"
               " PRIMARY KEY (source, requete))")
    return cx


def _noter(source: str, requete: str, nb: int) -> None:
    cx = _cx()
    try:
        cx.execute("INSERT OR REPLACE INTO collectes VALUES (?,?,?,?)", (source, requete, time.time(), nb))
        cx.commit()
    finally:
        cx.close()


def etat(jours: float = JOURS_ACTIVITE) -> dict:
    """{source: {derniere: epoch, requetes: n, produits: n}} pour les collectes des `jours` derniers."""
    depuis = time.time() - jours * 86400
    try:
        cx = _cx()
    except sqlite3.Error:
        return {}
    try:
        lignes = cx.execute("SELECT source, MAX(quand), COUNT(*), SUM(nb) FROM collectes WHERE quand>=?"
                            " GROUP BY source", (depuis,)).fetchall()
    except sqlite3.Error:
        return {}
    finally:
        cx.close()
    return {s: {"derniere": q, "requetes": n, "produits": int(t or 0)} for s, q, n, t in lignes}


def active_recemment(source: str, jours: float = JOURS_ACTIVITE) -> bool:
    return source in etat(jours)


_COMPLETABLES = ("image", "prix_barre", "note", "nb_avis", "nb_ventes", "vendeur", "frais_livraison")


def enregistrer(boutique: str, requete: str, produits: list[dict]) -> int:
    """Fusionne avec le cache de la même (boutique, requête) ; renvoie le nombre total gardé."""
    source = source_de(boutique)
    anciens = cache.lire(source, requete) or []
    par_id = {str(p.get("id")): p for p in anciens if isinstance(p, dict)}
    for p in produits:
        ancien = par_id.get(p["id"])
        if ancien:
            # le nouvel envoi prime, mais on n'efface pas ce qu'un envoi précédent avait apporté
            # (ex. une fiche produit lue donne la note et le vendeur que la page de recherche n'a pas)
            for k in _COMPLETABLES:
                if p.get(k) is None and ancien.get(k) is not None:
                    p[k] = ancien[k]
        par_id[p["id"]] = p
    fusion = list(par_id.values())[-PRODUITS_MAX_REQUETE:]
    cache.ecrire(source, requete, fusion)
    _noter(source, requete, len(produits))
    return len(fusion)


# --------------------------------------------------------------------------- routes

@bp.route("/api/collecte", methods=["OPTIONS"])
@bp.route("/api/collecte/etat", methods=["OPTIONS"])
def preflight():
    if not origine_extension(request.headers.get("Origin")):
        return "", 403
    return "", 204


@bp.post("/api/collecte")
def recevoir():
    if not origine_extension(request.headers.get("Origin")):
        return jsonify({"erreur": "origine refusée (extension seulement)"}), 403
    if not _jeton_valide():
        return jsonify({"erreur": "jeton absent ou faux : collez le jeton du comparateur dans l'extension"}), 401
    if request.content_length is not None and request.content_length > TAILLE_MAX:
        return jsonify({"erreur": "envoi trop gros"}), 413
    brut = request.stream.read(TAILLE_MAX + 1)
    if len(brut) > TAILLE_MAX:
        return jsonify({"erreur": "envoi trop gros"}), 413
    try:
        corps = json.loads(brut.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return jsonify({"erreur": "JSON invalide"}), 400
    if not isinstance(corps, dict):
        return jsonify({"erreur": "objet JSON attendu"}), 400
    boutique = corps.get("boutique")
    if boutique not in BOUTIQUES:
        return jsonify({"erreur": "boutique inconnue"}), 400
    requete = normaliser_requete(corps.get("requete"))
    if not requete:
        return jsonify({"erreur": "requête absente ou trop courte"}), 400
    liste = corps.get("produits")
    if not isinstance(liste, list):
        return jsonify({"erreur": "liste de produits attendue"}), 400
    tronque = len(liste) > PRODUITS_MAX
    page = corps.get("page") or "recherche"
    exclure_pub = corps.get("exclure_sponsorises") is True
    propres, vus = [], set()
    for d in liste[:PRODUITS_MAX]:
        p = valider_produit(boutique, d, page)
        if not p or p["id"] in vus or (exclure_pub and p["extra"].get("sponsorise")):
            continue
        vus.add(p["id"])
        propres.append(p)
    total = enregistrer(boutique, requete, propres) if propres else len(cache.lire(source_de(boutique), requete) or [])
    return jsonify({"ok": True, "source": source_de(boutique), "requete": requete, "recus": len(liste),
                    "acceptes": len(propres), "ignores": min(len(liste), PRODUITS_MAX) - len(propres),
                    "tronque": tronque, "total_en_cache": total})


@bp.get("/api/collecte/etat")
def api_etat():
    origine = request.headers.get("Origin")
    ext = origine_extension(origine)
    if not (ext or _page_locale()):
        return jsonify({"erreur": "origine refusée"}), 403
    if ext and not _jeton_valide():
        return jsonify({"connecte": True, "jeton_valide": False})
    e = etat()
    return jsonify({"connecte": True, "jeton_valide": True,
                    "boutiques": {b: e.get(source_de(b)) for b in BOUTIQUES}})


@bp.get("/api/collecte/jeton")
def api_jeton():
    """Pour le pied de page du comparateur (même origine locale uniquement, jamais en CORS)."""
    if origine_extension(request.headers.get("Origin")) or not _page_locale():
        return jsonify({"erreur": "réservé à la page locale du comparateur"}), 403
    rep = jsonify({"jeton": jeton()})
    rep.headers["Cache-Control"] = "no-store"
    return rep
