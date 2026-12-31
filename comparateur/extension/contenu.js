/* Script de page (boutiques). Ne fait RIEN tant que la boutique n'est pas activée dans la fenêtre de
 * l'extension. Ensuite, sur une page de recherche ou une fiche produit seulement, lit les produits
 * affichés (texte de la page) et les passe au service de l'extension, qui les envoie au comparateur.
 * Aucun clic, aucun défilement, aucune lecture de cookies, compte, panier ou commandes. */
(() => {
  "use strict";
  const P = globalThis.ComparateurParseurs;
  if (!P || globalThis.__comparateurCompagnon) return;
  globalThis.__comparateurCompagnon = true;
  const boutique = P.boutiqueDepuisUrl(location.href);
  if (!boutique) return;

  const MAX_ENVOIS = 25, DUREE_OBSERVATION = 3 * 60 * 1000;
  let envois = 0, derniereCle = "", minuterie = null, observateur = null, reglages = null;

  function lireEtEnvoyer() {
    minuterie = null;
    if (!reglages || !reglages.actif) return;
    if (!P.typePage(boutique, location.href)) return;          // panier, compte... : jamais lus
    let r;
    try {
      r = P.analyser(document.documentElement.outerHTML, location.href,
        { referrer: document.referrer, exclureSponsorises: reglages.exclureSponsorises });
    } catch (e) { return; }
    if (r.verification) {
      chrome.runtime.sendMessage({ type: "verification", boutique }).catch(() => {});
      return;
    }
    if (!r.produits.length) return;
    const cle = location.href + "|" + r.produits.map((p) => p.id + ":" + p.prix + ":" + (p.image ? 1 : 0)).join(",");
    if (cle === derniereCle || envois >= MAX_ENVOIS) return;
    derniereCle = cle;
    envois++;
    chrome.runtime.sendMessage({
      type: "collecte", boutique, page: r.page, requete: r.requete,
      produits: r.produits.slice(0, P.MAX_PRODUITS), exclure_sponsorises: !!reglages.exclureSponsorises,
    }).catch(() => {});
  }
  function planifier(ms) {
    if (minuterie) clearTimeout(minuterie);
    minuterie = setTimeout(lireEtEnvoyer, ms);
  }

  async function demarrer() {
    const s = await chrome.storage.local.get(["boutiques", "exclureSponsorises"]);
    reglages = { actif: !!(s.boutiques && s.boutiques[boutique]), exclureSponsorises: !!s.exclureSponsorises };
    if (!reglages.actif) { if (observateur) { observateur.disconnect(); observateur = null; } return; }
    planifier(1200);
    if (!observateur) {      // nouveaux produits affichés (défilement de l'utilisateur, navigation interne)
      observateur = new MutationObserver(() => planifier(2500));
      observateur.observe(document.documentElement, { childList: true, subtree: true });
      setTimeout(() => { if (observateur) observateur.disconnect(); observateur = null; }, DUREE_OBSERVATION);
    }
  }
  chrome.storage.onChanged.addListener((ch, zone) => { if (zone === "local" && (ch.boutiques || ch.exclureSponsorises)) demarrer(); });
  demarrer();
})();
