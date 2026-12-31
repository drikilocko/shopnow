"""Grandes plateformes d'achat en ligne en France : accès légal, réseau d'affiliation, état de connexion.

Le catalogue (comparateur/catalogue_plateformes.json) liste, pour chaque plateforme, le réseau
d'affiliation ou l'API officielle qui permet d'obtenir ses produits légalement, et les domaines
où elle héberge ses photos (pour le contrôle des images).

    cdn_marchands()  domaine de boutique -> CDN d'images (à fusionner dans controle_images.CDN_MARCHAND)
    domaine_pour()   nom de marchand d'un flux (« Cdiscount FR ») -> domaine de la boutique
    etat()           pour chaque plateforme : connectée / partielle / à brancher / aucun accès légal

Blueprint Flask `bp` : GET /plateformes (page) et GET /api/plateformes (JSON).

Ce module n'importe ni controle_images ni les sources au chargement (pas d'import circulaire :
controle_images peut l'importer).
"""
from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from flask import Blueprint, jsonify, render_template

ICI = Path(__file__).resolve().parent
CATALOGUE = ICI / "catalogue_plateformes.json"

ACCES = ("flux", "api", "vitrine", "aucun")
STATUTS = ("connectee", "partielle", "a_brancher", "aucun_acces")
LIBELLES_STATUT = {"connectee": "connectée", "partielle": "partielle", "a_brancher": "à brancher",
                   "aucun_acces": "pas d'accès légal automatisé"}
# Sources multi-boutiques : quand elles sont actives, une plateforme qui y est diffusée peut apparaître.
MULTI_BOUTIQUES = {"kelkoo": "kelkoo", "tradedoubler": "tradedoubler"}

# Deuxièmes niveaux publics courants (même liste que controle_images, recopiée pour éviter l'import).
_SLD = {"co.uk", "com.cn", "net.cn", "org.cn", "com.au", "co.jp", "com.br", "com.hk", "com.tw",
        "co.kr", "com.sg", "com.mx", "co.za", "com.tr", "gouv.fr", "asso.fr", "com.fr", "co.in"}
# Suffixes tolérés après le nom d'une plateforme dans le nom de marchand d'un flux (« Fnac FR »).
_SUFFIXES = {"", "fr", "france", "com", "comfr", "fra", "officiel", "official"}


# --------------------------------------------------------------------------- catalogue
@lru_cache(maxsize=4)
def _charger(chemin: str) -> dict:
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def catalogue(chemin: Path | None = None) -> dict:
    """Contenu du JSON ({"reseaux": {...}, "plateformes": [...]}) ; vide si le fichier manque."""
    try:
        return _charger(str(chemin or CATALOGUE))
    except (OSError, ValueError):
        return {"reseaux": {}, "plateformes": []}


def plateformes(chemin: Path | None = None) -> list[dict]:
    return catalogue(chemin).get("plateformes", [])


def reseaux(chemin: Path | None = None) -> dict:
    return catalogue(chemin).get("reseaux", {})


# --------------------------------------------------------------------------- outils noms / domaines
def domaine(hote: str) -> str:
    """Domaine enregistrable approché : « img.shop.co.uk » -> « shop.co.uk »."""
    parties = [p for p in (hote or "").lower().strip().rstrip(".").split(".") if p]
    if len(parties) >= 3 and ".".join(parties[-2:]) in _SLD:
        return ".".join(parties[-3:])
    return ".".join(parties[-2:])


def _sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c)).lower()


def _jetons(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _sans_accents(str(s or "")).replace("&", " et "))


def _domaines_de(p: dict) -> set[str]:
    return {domaine(d) for d in [p.get("domaine", ""), *p.get("domaines", [])] if d}


def _hotes(url: str | None) -> set[str]:
    """Hôte d'une URL et des URL qu'elle encode (liens d'affiliation : ued=, url=, ...)."""
    if not url or not isinstance(url, str):
        return set()
    hotes = set()
    try:
        s = urlsplit(url)
        if s.hostname:
            hotes.add(s.hostname.lower())
        for valeurs in parse_qs(s.query).values():
            for v in valeurs:
                v = unquote(v)
                if v.startswith(("http://", "https://")):
                    h = urlsplit(v).hostname
                    if h:
                        hotes.add(h.lower())
    except ValueError:
        pass
    return hotes


def nom_correspond(p: dict, boutique: str) -> bool:
    """« Cdiscount FR », « E.Leclerc », « Back Market » -> vrai pour la plateforme correspondante.
    Les alias courts ne valent que comme mot entier (« BUT » ne capte pas « Butagaz »)."""
    jb = _jetons(boutique)
    if not jb:
        return False
    colle = "".join(jb)
    for alias in [p.get("nom", ""), *p.get("alias", [])]:
        ja = _jetons(alias)
        if not ja:
            continue
        n = len(ja)
        if any(jb[i:i + n] == ja for i in range(len(jb) - n + 1)):
            return True
        a = "".join(ja)
        if len(a) >= 4 and colle.startswith(a) and colle[len(a):] in _SUFFIXES:
            return True
    return False


def correspond(p: dict, boutique: str | None = None, url: str | None = None) -> bool:
    if boutique and nom_correspond(p, boutique):
        return True
    doms = _domaines_de(p)
    return any(domaine(h) in doms for h in _hotes(url))


def trouver(boutique: str | None = None, url: str | None = None) -> dict | None:
    """Plateforme du catalogue qui correspond au nom de marchand ou à l'URL, ou None."""
    for p in plateformes():
        if correspond(p, boutique, url):
            return p
    return None


def domaine_pour(boutique: str | None, url: str | None = None) -> str | None:
    """Domaine de la boutique (à poser dans extra["domaine"] des produits de flux), ou None."""
    p = trouver(boutique, url)
    return p.get("domaine") if p else None


def cdn_marchands(chemin: Path | None = None) -> dict[str, tuple]:
    """Domaine enregistrable de chaque boutique -> domaines d'images qui lui appartiennent."""
    out: dict[str, tuple] = {}
    for p in plateformes(chemin):
        cdn = tuple(d.strip().lower().lstrip(".") for d in p.get("cdn_images", []) if d and d.strip())
        for dom in sorted(_domaines_de(p)):
            out[dom] = tuple(dict.fromkeys(out.get(dom, ()) + cdn + (dom,)))
    return out


# --------------------------------------------------------------------------- état de connexion
_verrou = threading.Lock()
_cache_flux: dict = {"cle": None, "t": 0.0, "lignes": []}
TTL_FLUX = 60  # secondes


def _marchands_flux() -> list[tuple[str, int, str]]:
    """(boutique, nb produits, une URL) pour chaque marchand importé dans flux.db ; [] sans base.
    Mis en cache tant que la base (et son WAL) ne change pas, 60 s au plus."""
    from comparateur import flux
    chemin = flux.chemin_db()
    if not chemin.exists():
        return []
    wal = Path(str(chemin) + "-wal")
    cle = (str(chemin), chemin.stat().st_mtime_ns, wal.stat().st_mtime_ns if wal.exists() else 0)
    with _verrou:
        if _cache_flux["cle"] == cle and time.time() - _cache_flux["t"] < TTL_FLUX:
            return _cache_flux["lignes"]
    try:
        con = flux.connecter(chemin, lecture_seule=True)
        try:
            lignes = [(b or "", int(n), u or "") for b, n, u in con.execute(
                "SELECT boutique, count(*), min(url) FROM produits GROUP BY boutique")]
        finally:
            con.close()
    except Exception:
        lignes = []
    with _verrou:
        _cache_flux.update(cle=cle, t=time.time(), lignes=lignes)
    return lignes


def _sources_actives() -> set[str]:
    try:
        from comparateur import sources
        return {s.nom for s in sources.toutes() if not s.demo and _dispo(s)}
    except Exception:
        return set()


def _dispo(s) -> bool:
    try:
        return bool(s.disponible())
    except Exception:
        return False


def _a_faire(p: dict, res: dict) -> str:
    acces = p.get("acces_legal")
    if acces == "aucun":
        return p.get("notes", "") or "Aucun accès légal automatisé connu."
    if acces == "api" and p.get("api_officielle"):
        texte = f"Demander l'accès : {p['api_officielle']}."
        if p.get("inscription"):
            texte += f" Inscription : {p['inscription']}"
        return texte
    etapes = []
    for cle in p.get("reseaux", []):
        r = res.get(cle, {})
        if cle == "direct":
            etapes.append(f"programme direct ({p.get('inscription') or 'contacter le marchand'})")
        elif r:
            etapes.append(f"{r.get('libelle', cle)} ({r.get('inscription', '')}) : {r.get('flux', '')}")
    if not etapes:
        return p.get("notes", "")
    return (f"Créer un compte éditeur gratuit, postuler au programme {p.get('nom')}, puis récupérer "
            "le flux : " + " ; ou ".join(etapes))


def etat(marchands: list[tuple[str, int, str]] | None = None,
         actives: set[str] | None = None) -> list[dict]:
    """Une ligne par plateforme : statut, réseaux, produits importés, action à mener."""
    marchands = _marchands_flux() if marchands is None else marchands
    actives = _sources_actives() if actives is None else set(actives)
    res = reseaux()
    out = []
    for p in plateformes():
        nb = 0
        noms_flux = []
        for boutique, n, url in marchands:
            if correspond(p, boutique, url):
                nb += n
                noms_flux.append(boutique)
        src = [s for s in p.get("sources", []) if s in actives]
        multi = [s for s, cle in MULTI_BOUTIQUES.items() if s in actives and cle in p.get("reseaux", [])]
        if src or nb:
            statut = "connectee"
            morceaux = []
            if src:
                morceaux.append("source " + ", ".join(src) + " active")
            if nb:
                morceaux.append(f"{nb} produits importés ({', '.join(noms_flux[:3])})")
            detail = " ; ".join(morceaux)
        elif p.get("acces_legal") == "aucun":
            statut, detail = "aucun_acces", "pas d'accès légal automatisé"
        elif multi:
            statut, detail = "partielle", "peut apparaître via " + ", ".join(multi) + " (multi-boutiques)"
        else:
            libs = [res.get(c, {}).get("libelle", c) for c in p.get("reseaux", [])]
            statut = "a_brancher"
            detail = "à brancher (" + (", ".join(libs) if libs else "API officielle") + ")"
        out.append({
            "nom": p.get("nom"), "domaine": p.get("domaine"), "categories": p.get("categories", []),
            "acces_legal": p.get("acces_legal"), "flux_produits": p.get("flux_produits"),
            "api_officielle": p.get("api_officielle"),
            "reseaux": [{"cle": c, "libelle": res.get(c, {}).get("libelle", c),
                         "inscription": res.get(c, {}).get("inscription", "")} for c in p.get("reseaux", [])],
            "statut": statut, "statut_libelle": LIBELLES_STATUT[statut], "detail": detail,
            "produits": nb, "sources_actives": src + multi,
            "inscription": p.get("inscription", ""), "a_faire": "" if statut == "connectee" else _a_faire(p, res),
            "notes": p.get("notes", ""),
        })
    return out


def resume(lignes: list[dict]) -> dict:
    return {s: sum(1 for l in lignes if l["statut"] == s) for s in STATUTS}


# --------------------------------------------------------------------------- Flask
bp = Blueprint("plateformes", __name__)


@bp.get("/plateformes")
def page():
    return render_template("plateformes.html")


@bp.get("/api/plateformes")
def api():
    lignes = etat()
    return jsonify({"maj": catalogue().get("maj"), "resume": resume(lignes), "plateformes": lignes,
                    "reseaux": reseaux()})
