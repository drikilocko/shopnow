"use strict";
const P = globalThis.ComparateurParseurs;
const APP = "http://127.0.0.1:5050";
const NOMS = { amazon: "Amazon.fr", shein: "SHEIN", alibaba: "Alibaba.com", aliexpress: "AliExpress", temu: "Temu" };
const $ = (s) => document.querySelector(s);

function depuis(ms) {
  const m = Math.round((Date.now() - ms) / 60000);
  return m < 1 ? "à l'instant" : m < 60 ? `il y a ${m} min` : m < 2880 ? `il y a ${Math.round(m / 60)} h` : `il y a ${Math.round(m / 1440)} j`;
}

async function afficherBoutiques() {
  const s = await chrome.storage.local.get(null);
  const boites = $("#boutiques");
  boites.textContent = "";
  for (const [b, nom] of Object.entries(NOMS)) {
    const l = document.createElement("label");
    const c = document.createElement("input");
    c.type = "checkbox";
    c.checked = !!(s.boutiques && s.boutiques[b]);
    c.addEventListener("change", async () => {
      const t = (await chrome.storage.local.get("boutiques")).boutiques || {};
      t[b] = c.checked;
      await chrome.storage.local.set({ boutiques: t });
    });
    const d = s[`dernier_${b}`];
    const petit = document.createElement("small");
    petit.textContent = d ? `${d.nb} produits ${depuis(d.quand)}` : "";
    l.append(c, document.createTextNode(nom), petit);
    boites.append(l);
  }
  $("#exclureSponsorises").checked = !!s.exclureSponsorises;
  $("#jeton").value = s.jeton || "";
}

async function afficherEtat() {
  const e = $("#etat");
  const rep = await chrome.runtime.sendMessage({ type: "etat" }).catch(() => null);
  const { derniereErreur } = await chrome.storage.local.get("derniereErreur");
  if (!rep || !rep.connecte) {
    e.className = "etat ko";
    e.textContent = "Comparateur non lancé (python -m comparateur), ou injoignable.";
  } else if (!rep.jeton_valide) {
    e.className = "etat ko";
    e.textContent = "Connecté, mais jeton absent ou faux : collez le jeton du bas de la page du comparateur.";
  } else {
    e.className = "etat ok";
    e.textContent = "Connecté au comparateur local." + (derniereErreur ? ` Dernière erreur : ${derniereErreur}` : "");
  }
}

async function boutonComparer() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const q = tab && tab.url ? P.requeteDepuisUrl(tab.url) : null;
  const b = $("#comparer");
  if (!q) { b.hidden = true; return; }
  b.hidden = false;
  b.textContent = `Comparer : ${q}`;
  b.onclick = () => chrome.tabs.create({ url: `${APP}/?q=${encodeURIComponent(q)}` });
}

$("#exclureSponsorises").addEventListener("change", (ev) => chrome.storage.local.set({ exclureSponsorises: ev.target.checked }));
$("#enregistrer").addEventListener("click", async () => {
  const j = $("#jeton").value.trim();
  await chrome.storage.local.set({ jeton: /^[\w-]{20,100}$/.test(j) ? j : "" });
  afficherEtat();
});
afficherBoutiques();
afficherEtat();
boutonComparer();
