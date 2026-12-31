import unittest

from comparateur import dedoublonnage, score
from comparateur.modele import Produit

_n = 0


def P(titre, prix, source, note=4.5, nb_avis=500, **kw):
    global _n
    _n += 1
    return Produit(source=source, id=str(_n), titre=titre, prix=prix, devise="USD", url=f"https://{source}/{_n}",
                   note=note, nb_avis=nb_avis, frais_livraison=0, delai_livraison_jours=10, **kw)


class Regrouper(unittest.TestCase):
    def test_meme_article_plusieurs_boutiques(self):
        a = P("Écouteurs Bluetooth 5.3 TWS sans fil réduction de bruit", 12, "aliexpress", nb_avis=5000)
        b = P("NEW 2025 Ecouteurs bluetooth 5.3 TWS sans fil - réduction de bruit", 11, "temu")
        c = P("Écouteurs TWS Bluetooth 5.3 sans fil réduction bruit Hot Sale", 14, "shein")
        autre = P("Montre connectée sport étanche", 25, "aliexpress")
        res = dedoublonnage.regrouper(score.noter("ecouteurs bluetooth", [a, b, c, autre]))
        self.assertEqual(len(res), 2)
        chef = next(p for p in res if "autres_offres" in p.extra)
        self.assertEqual(len(chef.extra["autres_offres"]), 2)
        for o in chef.extra["autres_offres"]:
            self.assertEqual(set(o), {"source", "prix_total", "url", "titre", "score", "boutique"})
            self.assertLessEqual(o["score"], chef.score)
        self.assertTrue(any("même article" in r for r in chef.raisons))

    def test_garde_le_meilleur_score_et_l_ordre(self):
        prods = [P("Gourde inox isotherme 500 ml", p, s) for p, s in ((10, "temu"), (9, "aliexpress"))]
        prods.append(P("Sac à dos ordinateur 15 pouces", 30, "shein"))
        notes = score.noter("gourde", prods)
        res = dedoublonnage.regrouper(notes)
        self.assertEqual(res[0].score, max(p.score for p in notes))
        self.assertEqual([p.score for p in res], sorted((p.score for p in res), reverse=True))

    def test_prix_trop_different(self):
        a = P("Ecouteurs bluetooth TWS sans fil", 10, "temu")
        b = P("Ecouteurs bluetooth TWS sans fil", 40, "aliexpress")
        res = dedoublonnage.regrouper(score.noter("ecouteurs", [a, b]))
        self.assertEqual(len(res), 2)

    def test_capacites_differentes(self):
        a = P("Samsung Galaxy A15 128 Go noir", 180, "aliexpress")
        b = P("Samsung Galaxy A15 256 Go noir", 200, "temu")
        c = P("Samsung Galaxy A15 128GB noir", 185, "google_shopping")
        res = dedoublonnage.regrouper(score.noter("samsung a15", [a, b, c]))
        self.assertEqual(len(res), 2)

    def test_titres_differents(self):
        a = P("Chaussures de course homme légères", 20, "shein")
        b = P("Chaussures de ville cuir femme élégantes", 22, "temu")
        res = dedoublonnage.regrouper(score.noter("chaussures", [a, b]))
        self.assertEqual(len(res), 2)

    def test_accessoire_pas_fusionne(self):
        a = P("iPhone 15 silicone", 20, "temu")
        b = P("Coque iPhone 15 silicone", 20, "shein")
        res = dedoublonnage.regrouper(score.noter("iphone 15", [a, b]))
        self.assertEqual(len(res), 2)

    def test_agregateur_affiche_la_boutique(self):
        a = P("Gourde inox isotherme 500 ml", 10, "aliexpress", note=4.9, nb_avis=5000)
        b = P("Gourde inox isotherme 500 ml", 9.5, "google_shopping", nb_avis=40, vendeur="Jumia")
        b.extra["boutique"] = "Jumia"
        res = dedoublonnage.regrouper(score.noter("gourde", [a, b]))
        self.assertEqual(len(res), 1)
        texte = " ".join(res[0].raisons)
        self.assertIn("google_shopping (Jumia)", texte)

    def test_vide(self):
        self.assertEqual(dedoublonnage.regrouper([]), [])

    def test_jaccard(self):
        self.assertEqual(dedoublonnage.jaccard(frozenset(), frozenset({"a"})), 0.0)
        self.assertAlmostEqual(dedoublonnage.jaccard(frozenset("ab"), frozenset("bc")), 1 / 3)


if __name__ == "__main__":
    unittest.main()
