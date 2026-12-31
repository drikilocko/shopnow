import unittest

from comparateur import score
from comparateur.modele import Produit

_n = 0


def P(titre="Ecouteurs Bluetooth sans fil", prix=20.0, source="aliexpress", devise="USD",
      note=4.5, nb_avis=500, livraison=0, **kw):
    global _n
    _n += 1
    kw.setdefault("delai_livraison_jours", 10)
    return Produit(source=source, id=str(_n), titre=titre, prix=prix, devise=devise, url=f"u{_n}",
                   note=note, nb_avis=nb_avis, frais_livraison=livraison, **kw)


def par_id(liste):
    return {p.id: p for p in liste}


class Api(unittest.TestCase):
    def test_tri_et_champs(self):
        res = score.noter("ecouteurs bluetooth", [P(prix=p) for p in (10, 20, 30, 40)])
        self.assertEqual(len(res), 4)
        self.assertEqual(res[0].score, 100.0)
        self.assertEqual([p.score for p in res], sorted((p.score for p in res), reverse=True))
        for p in res:
            self.assertIsNotNone(p.prix_total)
            self.assertTrue(0 <= p.qualite <= 1)
            self.assertIsInstance(p.raisons, list)
            self.assertIsInstance(p.alertes, list)
            self.assertNotIn("_brut", p.extra)
            self.assertNotIn("_effectif", p.extra)

    def test_vides_et_invalides(self):
        self.assertEqual(score.noter("x", []), [])
        res = score.noter("x", [P(prix=0), P(devise="ZZZ")])
        self.assertEqual(res, [])

    def test_note_bayesienne_signature(self):
        self.assertAlmostEqual(score.note_bayesienne(None, None), score.NOTE_A_PRIORI - 0.3)
        self.assertGreater(score.note_bayesienne(4.7, 5000), score.note_bayesienne(5.0, 3))


class Notes(unittest.TestCase):
    def test_cinq_sur_trois_avis_ne_bat_pas_47_sur_5000(self):
        a, b = P(note=5.0, nb_avis=3), P(note=4.7, nb_avis=5000)
        res = par_id(score.noter("ecouteurs bluetooth", [a, b, P(), P()]))
        self.assertGreater(res[b.id].score, res[a.id].score)
        self.assertTrue(any("note parfaite" in x for x in res[a.id].alertes))

    def test_peu_d_avis_signale(self):
        a = P(note=4.6, nb_avis=7)
        score.noter("ecouteurs bluetooth", [a, P()])
        self.assertTrue(any("peu d'avis" in x for x in a.alertes))

    def test_notes_gonflees_par_boutique(self):
        # 4,6 sur AliExpress (moyenne 4,65) vaut moins que 4,6 sur Amazon (moyenne 4,35).
        ali = P(source="aliexpress", note=4.6, nb_avis=2000)
        amz = P(source="amazon", note=4.6, nb_avis=2000)
        res = par_id(score.noter("ecouteurs bluetooth", [ali, amz]))
        self.assertGreater(res[amz.id].qualite, res[ali.id].qualite)

    def test_centre_corrige_par_les_resultats(self):
        # Une boutique inconnue qui note tout à 4,9 : son centre monte vers 4,9.
        prods = [P(source="boutiquex", note=4.9, nb_avis=300) for _ in range(10)]
        c = score.centres_observes(prods)["boutiquex"]
        self.assertGreater(c, 4.6)
        self.assertLess(c, 4.9)
        # Trop peu d'observations : on garde l'a priori.
        self.assertEqual(score.centres_observes(prods[:2])["boutiquex"], score.NOTE_REFERENCE)

    def test_ebay_note_vendeur_pas_note_produit(self):
        e = P(source="ebay", note=99.2, nb_avis=12000)
        score.noter("ecouteurs bluetooth", [e, P()])
        self.assertFalse(any("/5" in r for r in e.raisons))
        self.assertTrue(any("vendeur fiable" in r for r in e.raisons))
        self.assertTrue(0 <= e.qualite <= 1)


class SourcesReelles(unittest.TestCase):
    def test_aliexpress_taux_sans_nb_avis(self):
        bon = P(source="aliexpress", note=4.9, nb_avis=None, nb_ventes=3000)
        bon.extra["taux_avis_positifs"] = "98%"
        moyen = P(source="aliexpress", note=4.3, nb_avis=None, nb_ventes=3000)
        moyen.extra["taux_avis_positifs"] = "86%"
        res = par_id(score.noter("ecouteurs bluetooth", [bon, moyen]))
        self.assertGreater(res[bon.id].qualite, res[moyen.id].qualite)  # la note compte
        self.assertTrue(any("98%" in r and "estimé" in r for r in bon.raisons))
        self.assertFalse(any("aucun avis" in a for a in bon.alertes))
        # poids estimé plafonné : 98 % d'avis positifs ne vaut pas plus que 4,9 sur 5 000 vrais avis
        vrai = P(source="aliexpress", note=4.9, nb_avis=5000, nb_ventes=3000)
        b2 = P(source="aliexpress", note=4.9, nb_avis=None, nb_ventes=3000)
        b2.extra["taux_avis_positifs"] = "98%"
        res = par_id(score.noter("ecouteurs bluetooth", [vrai, b2]))
        self.assertGreater(res[vrai.id].qualite, res[b2.id].qualite)

    def test_aliexpress_sans_ventes(self):
        p = P(source="aliexpress", note=4.9, nb_avis=None, nb_ventes=None)
        p.extra["taux_avis_positifs"] = "98%"
        score.noter("ecouteurs bluetooth", [p, P()])
        self.assertTrue(any("aucun avis" in a for a in p.alertes))

    def test_ebay_occasion(self):
        neuf = P(source="ebay", note=None, nb_avis=None, note_vendeur=0.99)
        occ = P(source="ebay", note=None, nb_avis=None, note_vendeur=0.99)
        occ.extra["occasion"] = True
        res = par_id(score.noter("ecouteurs bluetooth", [neuf, occ]))
        self.assertLess(res[occ.id].score, res[neuf.id].score)
        self.assertTrue(any("occasion" in a for a in occ.alertes))

    def test_alibaba_note_fournisseur(self):
        f = P(source="alibaba", note=4.9, nb_avis=800, note_vendeur=0.97)
        f.extra["note_de"] = "fournisseur"
        produit = P(source="alibaba", note=4.9, nb_avis=800, note_vendeur=0.97)
        res = par_id(score.noter("ecouteurs bluetooth", [f, produit]))
        self.assertLess(res[f.id].qualite, res[produit.id].qualite)  # pas une note produit
        self.assertTrue(any("fournisseur noté 4.9/5" in r for r in f.raisons))
        self.assertTrue(any("seulement sur le fournisseur" in a for a in f.alertes))
        self.assertFalse(any(r.startswith("note ") for r in f.raisons))

    def test_google_boutique(self):
        g = P(source="google_shopping", vendeur="Jumia")
        g.extra["boutique"] = "Jumia"
        score.noter("ecouteurs bluetooth", [g, P()])
        self.assertIn("vendu par Jumia", g.raisons)

    def test_note_lissee_pour_tri(self):
        p = P(source="aliexpress", note=4.9, nb_avis=None, nb_ventes=3000)
        p.extra["taux_avis_positifs"] = "98%"
        score.noter("ecouteurs bluetooth", [p])
        self.assertGreater(p.extra["note_lissee"], score.note_bayesienne(None, None))


class Pertinence(unittest.TestCase):
    def test_accents_pluriels(self):
        self.assertEqual(score.pertinence("écouteurs", "Ecouteur sans fil"), 1.0)
        self.assertEqual(score.pertinence("chaussures cuir", "Chaussure en CUIR"), 1.0)

    def test_unites(self):
        self.assertEqual(score.mots("64 Go")[0], "64gb")
        self.assertEqual(score.pertinence("cle usb 128gb", "Clé USB 128 Go"), 1.0)
        self.assertLess(score.pertinence("samsung 128gb", "Samsung 1280GB"), 1.0)
        self.assertEqual(score.pertinence("powerbank 10000mah", "Powerbank 10 000 mAh 10000 mAh"), 1.0)

    def test_accessoire_detecte(self):
        self.assertTrue(score.est_accessoire("iphone 15", "Coque silicone iPhone 15"))
        self.assertTrue(score.est_accessoire("iphone 15", "Silicone Case for iPhone 15 Pro"))
        self.assertFalse(score.est_accessoire("ecouteurs", "Ecouteurs avec étui de charge pour sport"))
        self.assertFalse(score.est_accessoire("coque iphone 15", "Coque iPhone 15"))
        self.assertFalse(score.est_accessoire("iphone 15", "Apple iPhone 15 128 Go"))

    def test_accessoire_declasse(self):
        tel = [P(titre="Apple iPhone 15 128 Go", prix=p, note=4.5) for p in (700, 750, 800)]
        coque = P(titre="Coque pour iPhone 15", prix=5, note=4.8, nb_avis=20000)
        res = score.noter("iphone 15", tel + [coque])
        self.assertIsNot(res[0], coque)
        self.assertTrue(any("accessoire" in a for a in coque.alertes))

    def test_accessoires_hors_mediane(self):
        tel = [P(titre="Apple iPhone 15 128 Go", prix=p) for p in (700, 760)]
        coques = [P(titre="Coque pour iPhone 15", prix=5) for _ in range(3)]
        score.noter("iphone 15", tel + coques)
        for t in tel:
            self.assertFalse(any("plus cher" in r for r in t.raisons), t.raisons)

    def test_hors_sujet(self):
        h = P(titre="Robe d'été fleurie")
        score.noter("ecouteurs bluetooth", [h, P(), P()])
        self.assertTrue(any("hors sujet" in a for a in h.alertes))


class Devises(unittest.TestCase):
    def test_aucun_fcfa_et_euros_par_defaut(self):
        prods = [P(prix=p, livraison=None) for p in (10, 20, 30)] + [P(prix=1, quantite_min=50)]
        res = score.noter("ecouteurs bluetooth", prods)
        textes = " ".join(t for p in res for t in p.raisons + p.alertes)
        self.assertNotIn("FCFA", textes)
        self.assertIn("€", textes)
        # 20 USD -> 18,60 € (taux 0,93)
        self.assertAlmostEqual(next(p for p in res if p.prix == 20).prix_total, 18.6, places=2)

    def test_livraison_estimee_bornee_en_euros(self):
        petit, gros = P(prix=2, livraison=None), P(prix=500, livraison=None)
        score.noter("ecouteurs bluetooth", [petit, gros])
        self.assertAlmostEqual(petit.extra["livraison_estimee"], 1.5)
        self.assertAlmostEqual(gros.extra["livraison_estimee"], 9.0)

    def test_affichage_cny(self):
        from comparateur import devises
        jeton = devises.devise_courante.set("CNY")
        try:
            p = P(prix=10, devise="EUR", livraison=None)
            score.noter("ecouteurs bluetooth", [p, P(prix=12, devise="EUR")])
            self.assertAlmostEqual(p.prix_total, 10 / 0.13, places=1)
            self.assertAlmostEqual(p.extra["livraison_estimee"], 1.5 / 0.13, places=1)
            self.assertTrue(any("¥" in a for a in p.alertes))
        finally:
            devises.devise_courante.reset(jeton)

    def test_sources_chinoises(self):
        jd = P(source="jd", devise="CNY", prix=99, note=4.85, nb_avis=20000)
        jd.extra["taux_avis_positifs"] = "97%"
        tb = P(source="taobao", devise="CNY", prix=89, note=None, nb_avis=None, nb_ventes=100000)
        pdd = P(source="pinduoduo", devise="CNY", prix=79, note=None, nb_avis=None, nb_ventes=100000)
        res = score.noter("ecouteurs bluetooth", [jd, tb, pdd])
        self.assertEqual(len(res), 3)
        self.assertTrue(any("97% d'avis positifs sur 20 000 avis" in r for r in jd.raisons))
        jd2 = P(source="jd", devise="CNY", prix=99, note=None, nb_avis=5000)
        jd2.extra["taux_avis_positifs"] = 0.97
        score.noter("ecouteurs bluetooth", [jd2])
        self.assertGreater(jd2.extra["note_lissee"], 4.5)
        self.assertEqual(score.centres_observes([jd])["jd:taux"], score.CENTRES_SOURCE["jd"] + score.DECALAGE_TAUX)
        self.assertEqual(score.centres_observes([P(source="flux_awin")])["flux"], 4.35)


class Prix(unittest.TestCase):
    def test_prix_suspect_garde_mais_signale(self):
        appat = P(prix=2)
        res = score.noter("ecouteurs bluetooth", [appat] + [P(prix=p) for p in (20, 22, 25, 30)])
        self.assertIn(appat, res)
        self.assertTrue(any("anormalement bas" in a for a in appat.alertes))
        self.assertTrue(appat.extra.get("prix_suspect"))

    def test_prix_variante(self):
        v = P(prix=15)
        v.extra["prix_min_variante"] = True
        w = P(prix=15)
        res = par_id(score.noter("ecouteurs bluetooth", [v, w, P(prix=20)]))
        self.assertLess(res[v.id].score, res[w.id].score)
        self.assertTrue(any("à partir de" in a for a in v.alertes))

    def test_moq_ne_domine_pas(self):
        gros = P(source="alibaba", prix=3, quantite_min=500, note=4.8, nb_avis=3000)
        detail = [P(prix=p) for p in (18, 20, 22)]
        res = score.noter("ecouteurs bluetooth", [gros] + detail)
        self.assertIsNot(res[0], gros)
        self.assertTrue(any("commande minimale de 500" in a for a in gros.alertes))
        self.assertTrue(any("€" in a for a in gros.alertes if "minimale" in a))

    def test_moq_recherche_de_gros(self):
        gros = P(source="alibaba", prix=3, quantite_min=500, note=4.8, nb_avis=3000)
        score.noter("ecouteurs bluetooth en gros", [gros, P(prix=20)])
        self.assertFalse(any("minimale" in a for a in gros.alertes))
        self.assertTrue(any("vente en gros" in r for r in gros.raisons))

    def test_livraison_inconnue_estimee(self):
        connu, inconnu = P(prix=20, livraison=0), P(prix=20, livraison=None)
        res = par_id(score.noter("ecouteurs bluetooth", [connu, inconnu, P(prix=25)]))
        self.assertLess(res[inconnu.id].score, res[connu.id].score)
        self.assertEqual(res[inconnu.id].prix_total, res[connu.id].prix_total)
        self.assertIn("livraison_estimee", inconnu.extra)
        self.assertTrue(any("estimés" in a for a in inconnu.alertes))

    def test_delai(self):
        vite = P(delai_livraison_jours=4)
        lent = P(delai_livraison_jours=45)
        res = par_id(score.noter("ecouteurs bluetooth", [vite, lent]))
        self.assertGreater(res[vite.id].score, res[lent.id].score)
        self.assertTrue(any("rapide" in r for r in vite.raisons))
        self.assertTrue(any("lente" in a for a in lent.alertes))
        # effet modeste
        self.assertGreater(res[lent.id].score, 80)

    def test_prix_barre_ignore(self):
        a, b = P(prix=20), P(prix=20, prix_barre=200)
        res = par_id(score.noter("ecouteurs bluetooth", [a, b]))
        self.assertEqual(res[a.id].score, res[b.id].score)


if __name__ == "__main__":
    unittest.main()
