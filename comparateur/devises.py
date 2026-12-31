"""Conversion des prix dans la devise d'affichage : EUR (France, par défaut) ou CNY (Chine).

Taux approximatifs exprimés en euros, remplaçables avec COMPARATEUR_TAUX, ex. "USD=0.93,CNY=0.13".
La devise d'affichage par défaut vient de COMPARATEUR_DEVISE ; une recherche peut la changer
(contexte par requête), sans effet sur les autres requêtes en cours.
"""
from __future__ import annotations

import contextvars
import os

TAUX_DATE = "2026-12"
_EN_EUR = {
    "EUR": 1.0,
    "CNY": 0.13,
    "RMB": 0.13,
    "USD": 0.93,
    "GBP": 1.17,
    "HKD": 0.12,
    "CAD": 0.67,
    "CHF": 1.06,
    "JPY": 0.0062,
    "XAF": 1 / 655.957,
    "XOF": 1 / 655.957,
}
SYMBOLES = {"EUR": "€", "CNY": "¥", "USD": "$", "GBP": "£"}

devise_courante: contextvars.ContextVar[str] = contextvars.ContextVar(
    "devise_courante", default=os.environ.get("COMPARATEUR_DEVISE", "EUR").upper())


def taux() -> dict:
    t = dict(_EN_EUR)
    for paire in os.environ.get("COMPARATEUR_TAUX", "").split(","):
        if "=" in paire:
            code, val = paire.split("=", 1)
            try:
                t[code.strip().upper()] = float(val)
            except ValueError:
                pass
    return t


def convertir(montant: float | None, de: str, vers: str | None = None) -> float | None:
    if montant is None:
        return None
    t = taux()
    a, b = t.get((de or "").upper()), t.get((vers or devise_courante.get()).upper())
    return None if a is None or b is None else montant * a / b


def vers_affichage(montant: float | None, devise: str) -> float | None:
    """Montant converti dans la devise d'affichage courante."""
    return convertir(montant, devise)


def depuis_eur(montant_eur: float) -> float:
    """Pour les seuils exprimés en euros dans le code (ex. estimation de livraison)."""
    return convertir(montant_eur, "EUR") or montant_eur


def formater(montant: float | None, devise: str | None = None) -> str:
    if montant is None:
        return "?"
    d = (devise or devise_courante.get()).upper()
    texte = f"{montant:,.2f}" if montant < 100 else f"{montant:,.0f}"
    texte = texte.replace(",", "\u202f").replace(".", ",")
    s = SYMBOLES.get(d, d)
    return f"{s}{texte}" if d in ("CNY", "USD", "GBP") else f"{texte} {s}"
