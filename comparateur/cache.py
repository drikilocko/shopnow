"""Cache disque des résultats bruts par source, et compteurs de quotas gratuits (SQLite, stdlib)."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

_DONNEES = Path(os.environ.get("COMPARATEUR_DONNEES") or Path(__file__).parent / "donnees")
CHEMIN = Path(os.environ.get("COMPARATEUR_CACHE_DB") or _DONNEES / "cache.db")
DUREE = float(os.environ.get("COMPARATEUR_CACHE_HEURES", "6")) * 3600


_verrou = threading.Lock()
_pretes: set = set()


@contextmanager
def _cx():
    """Connexion courte par opération : sûre entre fils, et suit CHEMIN même s'il change."""
    chemin = Path(CHEMIN)
    with _verrou:
        if chemin not in _pretes:
            chemin.parent.mkdir(parents=True, exist_ok=True)
            cx = sqlite3.connect(chemin, timeout=10)
            cx.execute("PRAGMA journal_mode=WAL")
            cx.execute("CREATE TABLE IF NOT EXISTS resultats (source TEXT, requete TEXT, quand REAL,"
                       " donnees TEXT, PRIMARY KEY (source, requete))")
            cx.execute("CREATE TABLE IF NOT EXISTS quotas (source TEXT, periode TEXT, nb INTEGER,"
                       " PRIMARY KEY (source, periode))")
            cx.commit()
            cx.close()
            _pretes.add(chemin)
    cx = sqlite3.connect(chemin, timeout=10)
    try:
        yield cx
        cx.commit()
    finally:
        cx.close()


def lire(source: str, requete: str, duree_s: float | None = None) -> list | None:
    duree = DUREE if duree_s is None else duree_s
    if duree <= 0:
        return None
    with _cx() as cx:
        ligne = cx.execute("SELECT quand, donnees FROM resultats WHERE source=? AND requete=?",
                           (source, requete)).fetchone()
    if ligne and time.time() - ligne[0] < duree:
        return json.loads(ligne[1])
    return None


def ecrire(source: str, requete: str, produits: list) -> None:
    with _cx() as cx:
        cx.execute("INSERT OR REPLACE INTO resultats VALUES (?,?,?,?)",
                   (source, requete, time.time(), json.dumps(produits, ensure_ascii=False)))


def _periodes() -> tuple[str, str]:
    return time.strftime("%Y-%m"), "total"


def incrementer(source: str) -> None:
    with _cx() as cx:
        for p in _periodes():
            cx.execute("INSERT INTO quotas VALUES (?,?,1) ON CONFLICT(source, periode) DO UPDATE SET nb=nb+1",
                       (source, p))


def compteur(source: str, total: bool = False) -> int:
    p = _periodes()[1 if total else 0]
    with _cx() as cx:
        ligne = cx.execute("SELECT nb FROM quotas WHERE source=? AND periode=?", (source, p)).fetchone()
    return ligne[0] if ligne else 0
