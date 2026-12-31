/* Service de l'extension : seul à parler au comparateur local (http://127.0.0.1:5050).
 * - reçoit les produits lus par contenu.js et les envoie à POST /api/collecte (avec le jeton) ;
 * - « Chercher partout » (demandé par l'utilisateur depuis la page du comparateur) : ouvre en arrière-plan
 *   UN onglet de recherche par boutique activée, attend la lecture, puis le ferme. Si la boutique affiche
 *   une vérification (captcha), l'onglet reste ouvert pour l'utilisateur. Aucune autre automatisation.
 * Aucune donnée n'est envoyée ailleurs qu'au comparateur local ; aucun code distant, aucune statistique. */
"use strict";
importScripts("parseurs.js");
const P = globalThis.ComparateurParseurs;

const APP = "http://127.0.0.1:5050";
const ATTENTE_ONGLET_MS = 45000;      // au-delà, l'onglet ouvert par « Chercher partout » est refermé
const DEDOUBLONNAGE_MS = 10 * 60 * 1000;

async function reglages() {
  return chrome.storage.local.get(["boutiques", "jeton", "exclureSponsorises"]);
}
async function session() {
  const s = await chrome.storage.session.get(["onglets", "ouverts", "requetesOnglet"]);
  return { onglets: s.onglets || {}, ouverts: s.ouverts || {}, requetesOnglet: s.requetesOnglet || {} };
}
const sauver = (o) => chrome.storage.session.set(o);

async function appeler(chemin, options = {}) {
  const { jeton } = await reglages();
  const r = await fetch(APP + chemin, {
    ...options,
    headers: { "Content-Type": "application/json", "X-Comparateur-Jeton": jeton || "", ...(options.headers || {}) },
    credentials: "omit", cache: "no-store",
  });
  let corps = null;
  try { corps = await r.json(); } catch (e) { /* vide */ }
  return { statut: r.status, corps };
}

function prevenirPage(tabId, message) {
  if (tabId != null) chrome.tabs.sendMessage(tabId, message).catch(() => {});
}

async function terminerOnglet(tabId, raison, fermer) {
  const s = await session();
  const info = s.onglets[tabId];
  if (!info) return;
  delete s.onglets[tabId];
  await sauver({ onglets: s.onglets });
  if (fermer) chrome.tabs.remove(Number(tabId)).catch(() => {});
  prevenirPage(info.origine, { type: "page-fin", boutique: info.boutique, requete: info.requete, raison });
}

async function recevoirCollecte(m, tab) {
  const r = await reglages();
  if (!r.boutiques || !r.boutiques[m.boutique]) return { ok: false, erreur: "boutique non activée" };
  if (P.boutiqueDepuisUrl(m.url || tab.url || "") !== m.boutique) return { ok: false, erreur: "onglet inattendu" };
  const s = await session();
  const info = s.onglets[tab.id];
  let requete = info ? info.requete : (m.requete || null);
  if (m.requete && m.page === "recherche") s.requetesOnglet[tab.id] = m.requete;      // pour les fiches ouvertes ensuite
  if (!requete) requete = s.requetesOnglet[tab.id] || null;
  await sauver({ requetesOnglet: s.requetesOnglet });
  if (!requete) return { ok: false, erreur: "requête inconnue" };
  let rep;
  try {
    rep = await appeler("/api/collecte", {
      method: "POST",
      body: JSON.stringify({ boutique: m.boutique, page: m.page, requete, produits: (m.produits || []).slice(0, 200),
        exclure_sponsorises: !!r.exclureSponsorises }),
    });
  } catch (e) {
    await chrome.storage.local.set({ derniereErreur: "comparateur injoignable (lancez-le : python -m comparateur)" });
    return { ok: false, erreur: "comparateur injoignable" };
  }
  const ok = rep.statut === 200 && rep.corps && rep.corps.ok;
  const note = { derniereErreur: ok ? "" : (rep.corps && rep.corps.erreur) || `erreur ${rep.statut}` };
  if (ok) note[`dernier_${m.boutique}`] = { quand: Date.now(), requete, nb: rep.corps.acceptes };
  await chrome.storage.local.set(note);
  if (info) {
    prevenirPage(info.origine, { type: "page-collecte", boutique: m.boutique, requete, ok,
      nb: ok ? rep.corps.acceptes : 0, erreur: ok ? null : (rep.corps && rep.corps.erreur) });
    if (ok) setTimeout(() => terminerOnglet(tab.id, "lu", true), 1500);
  }
  return { ok, ...(rep.corps || {}) };
}

async function signalerVerification(m, tab) {
  const s = await session();
  const info = s.onglets[tab.id];
  if (!info || info.verification) return;
  info.verification = true;                 // l'onglet reste ouvert : à l'utilisateur de répondre
  await sauver({ onglets: s.onglets });
  prevenirPage(info.origine, { type: "page-verification", boutique: info.boutique, requete: info.requete });
}

async function chercherPartout(requete, origineTab) {
  const q = (requete || "").replace(/\s+/g, " ").trim().toLowerCase();
  if (q.length < 2) return { ok: false, erreur: "requête trop courte" };
  const r = await reglages();
  if (!r.jeton) return { ok: false, erreur: "extension non associée : collez le jeton du comparateur" };
  const actives = Object.entries(r.boutiques || {}).filter(([, v]) => v).map(([k]) => k);
  if (!actives.length) return { ok: false, erreur: "aucune boutique activée dans l'extension" };
  const s = await session();
  const maintenant = Date.now();
  for (const [k, t] of Object.entries(s.ouverts)) if (maintenant - t > DEDOUBLONNAGE_MS) delete s.ouverts[k];
  const lancees = [], deja = [];
  for (const b of actives) {
    const cle = `${b}|${q}`;
    if (s.ouverts[cle]) { deja.push(b); continue; }        // au plus un onglet par boutique et par requête
    const url = P.urlRecherche(b, q);
    if (!url) continue;
    const tab = await chrome.tabs.create({ url, active: false });
    s.ouverts[cle] = maintenant;
    s.onglets[tab.id] = { boutique: b, requete: q, origine: origineTab, debut: maintenant };
    lancees.push(b);
  }
  await sauver({ ouverts: s.ouverts, onglets: s.onglets });
  if (lancees.length) chrome.alarms.create("menage", { periodInMinutes: 0.5 });
  setTimeout(menage, ATTENTE_ONGLET_MS + 1000);
  return { ok: true, requete: q, lancees, deja };
}

async function menage() {
  const s = await session();
  const maintenant = Date.now();
  let restants = 0;
  for (const [tabId, info] of Object.entries(s.onglets)) {
    if (info.verification) continue;
    if (maintenant - info.debut > ATTENTE_ONGLET_MS) await terminerOnglet(tabId, "aucun produit lu", true);
    else restants++;
  }
  if (!restants) chrome.alarms.clear("menage");
}
chrome.alarms.onAlarm.addListener((a) => { if (a.name === "menage") menage(); });

chrome.tabs.onRemoved.addListener(async (tabId) => {
  const s = await session();
  if (s.requetesOnglet[tabId]) { delete s.requetesOnglet[tabId]; await sauver({ requetesOnglet: s.requetesOnglet }); }
  if (s.onglets[tabId]) await terminerOnglet(tabId, "onglet fermé", false);
});

async function etat() {
  try {
    const rep = await appeler("/api/collecte/etat");
    if (rep.statut !== 200 || !rep.corps) return { connecte: false, erreur: `erreur ${rep.statut}` };
    return rep.corps;
  } catch (e) {
    return { connecte: false, erreur: "comparateur injoignable" };
  }
}

chrome.runtime.onMessage.addListener((m, sender, repondre) => {
  if (!m || typeof m.type !== "string") return false;
  const depuisExtension = sender.id === chrome.runtime.id;
  if (!depuisExtension) return false;
  let travail = null;
  const tab = sender.tab;
  if (m.type === "collecte" && tab) travail = recevoirCollecte({ ...m, url: sender.url }, tab);
  else if (m.type === "verification" && tab) travail = signalerVerification(m, tab);
  else if (m.type === "chercher_partout" && tab && /^http:\/\/(127\.0\.0\.1|localhost):5050\//.test(tab.url || "")) {
    travail = chercherPartout(m.requete, tab.id);
  } else if (m.type === "etat" && !tab) travail = etat();          // fenêtre de l'extension
  if (!travail) return false;
  travail.then(repondre, (e) => repondre({ ok: false, erreur: String(e) }));
  return true;
});
