"""Point d'entrée WSGI de production.

    waitress-serve --listen=0.0.0.0:$PORT comparateur.wsgi:app

Valide la configuration (refus sans COMPARATEUR_SECRET en production), configure le journal et lance
le rafraîchissement quotidien des flux (un seul processus, voir app._flux_automatiques).
"""
from comparateur.app import app, demarrer

demarrer()

__all__ = ["app"]
