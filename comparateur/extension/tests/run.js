// Tests des parseurs (node, sans dépendance) :  node comparateur/extension/tests/run.js
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const P = require("../parseurs.js");

const lire = (f) => fs.readFileSync(path.join(__dirname, "fixtures", f), "utf8");
const tests = [];
const test = (nom, f) => tests.push([nom, f]);
const parId = (r) => Object.fromEntries(r.produits.map((p) => [p.id, p]));

test("boutique et type de page : seules recherches et fiches sont lues", () => {
  assert.equal(P.boutiqueDepuisUrl("https://www.amazon.fr/s?k=x"), "amazon");
  assert.equal(P.boutiqueDepuisUrl("https://amazon.fr.evil.com/s?k=x"), null);
  assert.equal(P.typePage("amazon", "https://www.amazon.fr/s?k=lampe"), "recherche");
  assert.equal(P.typePage("amazon", "https://www.amazon.fr/Lampe/dp/B0BBBBBBB2/ref=x"), "produit");
  for (const u of ["https://www.amazon.fr/gp/cart/view.html", "https://www.amazon.fr/gp/your-account/order-history",
    "https://www.amazon.fr/ap/signin", "https://www.amazon.fr/"]) assert.equal(P.typePage("amazon", u), null, u);
  assert.equal(P.typePage("shein", "https://fr.shein.com/pdsearch/robe/"), "recherche");
  assert.equal(P.typePage("shein", "https://fr.shein.com/Robe-p-30123456-cat-1727.html"), "produit");
  assert.equal(P.typePage("shein", "https://fr.shein.com/cart"), null);
  assert.equal(P.typePage("aliexpress", "https://fr.aliexpress.com/w/wholesale-lampe.html?SearchText=lampe"), "recherche");
  assert.equal(P.typePage("aliexpress", "https://fr.aliexpress.com/item/1005001234567890.html"), "produit");
  assert.equal(P.typePage("aliexpress", "https://fr.aliexpress.com/p/order/index.html"), null);
  assert.equal(P.typePage("temu", "https://www.temu.com/fr/search_result.html?search_key=lampe"), "recherche");
  assert.equal(P.typePage("temu", "https://www.temu.com/fr/bgt_orders.html"), null);
  assert.equal(P.typePage("alibaba", "https://www.alibaba.com/trade/search?SearchText=lamp"), "recherche");
  const r = P.analyser(lire("amazon_recherche.html"), "https://www.amazon.fr/gp/cart/view.html");
  assert.equal(r.page, null);
  assert.equal(r.produits.length, 0);
});

test("requête lue dans l'URL", () => {
  assert.equal(P.requeteDepuisUrl("https://www.amazon.fr/s?k=Lampe+LED&ref=nb"), "lampe led");
  assert.equal(P.requeteDepuisUrl("https://fr.shein.com/pdsearch/robe%20d'%C3%A9t%C3%A9/"), "robe d'été");
  assert.equal(P.requeteDepuisUrl("https://fr.aliexpress.com/w/wholesale-lampe-led.html"), "lampe led");
  assert.equal(P.requeteDepuisUrl("https://fr.aliexpress.com/w/wholesale-x.html?SearchText=lampe%20usb"), "lampe usb");
  assert.equal(P.requeteDepuisUrl("https://www.alibaba.com/trade/search?SearchText=desk+lamp"), "desk lamp");
  assert.equal(P.requeteDepuisUrl("https://www.temu.com/fr/search_result.html?search_key=lampe"), "lampe");
  assert.equal(P.requeteDepuisUrl("https://www.amazon.fr/s?k=a"), null);
  for (const b of Object.keys(P.BOUTIQUES)) {
    assert.equal(P.requeteDepuisUrl(P.urlRecherche(b, "lampe led")), "lampe led", b);
    assert.equal(P.typePage(b, P.urlRecherche(b, "lampe led")), "recherche", b);
  }
});

test("nombres français, fourchettes, ventes", () => {
  assert.equal(P.nombre("1 299,00 €"), 1299);
  assert.equal(P.nombre("19,99\u00a0€"), 19.99);
  assert.equal(P.nombre("US$1.20-1.50"), 1.2);
  assert.equal(P.nombre("US$3.10 - 4.00"), 3.1);
  assert.equal(P.nombre("1,299.50"), 1299.5);
  assert.equal(P.entier("2 k+"), 2000);
  assert.equal(P.entier("10K+ vendus"), 10000);
  assert.equal(P.entier("5 000+ vendus"), 5000);
  assert.equal(P.entier("12 345"), 12345);
  assert.equal(P.entier("Min. order: 500 pieces"), 500);
  assert.equal(P.devise("US$1.20", "EUR"), "USD");
  assert.equal(P.devise("3,49€", "USD"), "EUR");
  assert.equal(P.texte("Lampe d&#39;architecte &amp; <b>pince</b>"), "Lampe d'architecte & pince");
});

test("Amazon : page de recherche", () => {
  const r = P.analyser(lire("amazon_recherche.html"), "https://www.amazon.fr/s?k=lampe+led");
  assert.equal(r.boutique, "amazon");
  assert.equal(r.page, "recherche");
  assert.equal(r.requete, "lampe led");
  assert.equal(r.verification, false);
  const p = parId(r);
  assert.deepEqual(Object.keys(p).sort(), ["B0AAAAAAA1", "B0BBBBBBB2", "B0DDDDDDD4"]);   // sans prix : ignoré
  assert.equal(p.B0AAAAAAA1.sponsorise, true);
  assert.equal(p.B0AAAAAAA1.prix, 19.99);
  assert.equal(p.B0AAAAAAA1.note, 4.2);
  const b = p.B0BBBBBBB2;
  assert.equal(b.titre, "Lampe d'architecte LED & pince, 3 modes");
  assert.equal(b.prix, 1299);
  assert.equal(b.prix_barre, 1499);
  assert.equal(b.devise, "EUR");
  assert.equal(b.note, 4.6);
  assert.equal(b.nb_avis, 12345);
  assert.equal(b.nb_ventes, 2000);
  assert.equal(b.sponsorise, false);
  assert.equal(b.url, "https://www.amazon.fr/dp/B0BBBBBBB2");
  assert.equal(b.image, "https://m.media-amazon.com/images/I/61bbb._AC_UL320_.jpg");
  assert.equal(p.B0DDDDDDD4.image, null);      // image hors CDN Amazon : retirée
  const sans = P.analyser(lire("amazon_recherche.html"), "https://www.amazon.fr/s?k=lampe+led", { exclureSponsorises: true });
  assert.ok(!sans.produits.some((x) => x.sponsorise));
});

test("Amazon : fiche produit, requête reprise de la page précédente", () => {
  const r = P.analyser(lire("amazon_fiche.html"), "https://www.amazon.fr/Lampe/dp/B0BBBBBBB2?th=1",
    { referrer: "https://www.amazon.fr/s?k=lampe+architecte" });
  assert.equal(r.page, "produit");
  assert.equal(r.requete, "lampe architecte");
  assert.equal(r.produits.length, 1);
  const p = r.produits[0];
  assert.equal(p.id, "B0BBBBBBB2");
  assert.equal(p.titre, "Lampe d'architecte LED avec pince");
  assert.equal(p.prix, 24.9);
  assert.equal(p.prix_barre, 29.9);
  assert.equal(p.note, 4.6);
  assert.equal(p.nb_avis, 12345);
  assert.equal(p.vendeur, "LumiPro");
  assert.equal(p.image, "https://m.media-amazon.com/images/I/61bbb._AC_SL1500_.jpg");
  const r2 = P.analyser(lire("amazon_fiche.html"), "https://www.amazon.fr/dp/B0BBBBBBB2",
    { referrer: "https://www.google.com/search?q=lampe" });
  assert.equal(r2.requete, null);    // référent étranger : pas de requête inventée
});

test("Amazon : page de vérification détectée", () => {
  const r = P.analyser(lire("amazon_captcha.html"), "https://www.amazon.fr/s?k=lampe");
  assert.equal(r.produits.length, 0);
  assert.equal(r.verification, true);
  assert.equal(P.estVerification("", "https://www.amazon.fr/errors/validateCaptcha?x=1", 0), true);
  assert.equal(P.estVerification("", "https://www.amazon.fr/Robot-aspirateur-verification/dp/B0BBBBBBB2", 0), false);
  assert.equal(P.estVerification("", "https://www.temu.com/bgn_verification.html", 0), true);
});

test("SHEIN : JSON embarqué + cartes affichées", () => {
  const r = P.analyser(lire("shein_recherche.html"), "https://fr.shein.com/pdsearch/robe%20ete/");
  assert.equal(r.requete, "robe ete");
  const p = parId(r);
  assert.deepEqual(Object.keys(p).sort(), ["30123456", "30123457", "30999999"]);
  const a = p["30123456"];
  assert.equal(a.titre, "Robe d'été fleurie à bretelles");
  assert.equal(a.prix, 12.49);
  assert.equal(a.prix_barre, 18.99);
  assert.equal(a.note, 4.9);
  assert.equal(a.nb_avis, 1200);
  assert.equal(a.image, "https://img.ltwebstatic.com/images3_pi/2024/05/01/aa_thumbnail_405x552.jpg");
  assert.match(a.url, /^https:\/\/fr\.shein\.com\/.+-p-30123456\.html$/);
  assert.equal(p["30123457"].titre, 'Robe longue {brace} "guillemets"');   // accolades dans une chaîne
  assert.equal(p["30123457"].image, null);                                   // image hors CDN
  assert.equal(p["30123457"].prix_barre, null);                              // barré = prix : ignoré
  const c = p["30999999"];
  assert.equal(c.titre, "Short en jean taille haute");
  assert.equal(c.prix, 7.99);
  assert.equal(c.url, "https://fr.shein.com/Short-en-jean-p-30999999-cat-1912.html");
  assert.equal(c.image, "https://img.ltwebstatic.com/images3_pi/2024/06/02/bb.webp");
});

test("AliExpress : _init_data_ (clé JS non citée)", () => {
  const r = P.analyser(lire("aliexpress_recherche.html"), "https://fr.aliexpress.com/w/wholesale-lampe-led.html?SearchText=lampe+led");
  assert.equal(r.requete, "lampe led");
  assert.equal(r.produits.length, 1);
  const p = r.produits[0];
  assert.equal(p.id, "1005001234567890");
  assert.equal(p.prix, 3.45);
  assert.equal(p.prix_barre, 6.9);
  assert.equal(p.devise, "EUR");
  assert.equal(p.note, 4.7);
  assert.equal(p.nb_ventes, 5000);
  assert.equal(p.vendeur, "Lumi Store");
  assert.equal(p.image, "https://ae-pic-a1.aliexpress-media.com/kf/Sabc.jpg_350x350.jpg");
  assert.equal(p.url, "https://fr.aliexpress.com/item/1005001234567890.html");
});

test("Alibaba : liste d'offres, MOQ, lien hors domaine refusé", () => {
  const r = P.analyser(lire("alibaba_recherche.html"), "https://www.alibaba.com/trade/search?SearchText=led+lamp");
  const p = parId(r);
  assert.deepEqual(Object.keys(p).sort(), ["1600000000002", "1600123456789"]);
  const a = p["1600123456789"];
  assert.equal(a.titre, "Wholesale LED desk lamp");
  assert.equal(a.prix, 1.2);
  assert.equal(a.devise, "USD");
  assert.equal(a.quantite_min, 500);
  assert.equal(a.note, 4.8);
  assert.equal(a.vendeur, "Ningbo Light Co., Ltd.");
  assert.equal(a.sponsorise, true);
  assert.equal(a.image, "https://s.alicdn.com/@sc04/kf/Hxyz.jpg");
  assert.equal(a.url, "https://www.alibaba.com/product-detail/Wholesale-LED-desk-lamp_1600123456789.html");
  assert.equal(p["1600000000002"].prix, 3.1);
  assert.equal(p["1600000000002"].quantite_min, 2);
});

test("Temu : rawData, prix en texte puis en centimes", () => {
  const r = P.analyser(lire("temu_recherche.html"), "https://www.temu.com/fr/search_result.html?search_key=lampe+chevet");
  const p = parId(r);
  const a = p["601099512345678"];
  assert.equal(a.prix, 3.49);
  assert.equal(a.prix_barre, 8.99);
  assert.equal(a.note, 4.6);
  assert.equal(a.nb_avis, 2310);
  assert.equal(a.nb_ventes, 10000);
  assert.equal(a.url, "https://www.temu.com/fr/lampe-de-chevet-g-601099512345678.html");
  assert.equal(a.image, "https://img.kwcdn.com/product/fancy/abc.jpg");
  assert.equal(p["601099500000001"].prix, 5);
  assert.match(p["601099500000001"].url, /^https:\/\/www\.temu\.com\//);
});

test("limite de 200 produits", () => {
  let html = "<html><body>";
  for (let i = 0; i < 260; i++) {
    const asin = "B0" + String(i).padStart(8, "0");
    html += `<div data-asin="${asin}" data-component-type="s-search-result"><h2><span>Produit ${i}</span></h2>` +
      `<span class="a-price"><span class="a-offscreen">${i + 1},00 €</span></span></div>`;
  }
  const r = P.analyser(html + "</body></html>", "https://www.amazon.fr/s?k=produit");
  assert.equal(r.produits.length, 200);
});

let ok = 0;
for (const [nom, f] of tests) {
  try { f(); ok++; console.log("ok   -", nom); } catch (e) { console.log("ÉCHEC -", nom, "\n      ", e.message); }
}
console.log(`\n${ok}/${tests.length} tests réussis`);
process.exit(ok === tests.length ? 0 : 1);
