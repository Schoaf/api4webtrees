#!/usr/bin/env python3
"""Tests fuer api4webtrees gegen ein echtes webtrees (siehe umgebung.py). Aufruf: python3 tests/test_api.py

Kern ist der Leck-Test: Die Testdaten tragen Markierungswoerter in allem, was eine Rolle NICHT sehen darf (lebende
Person, vertrauliche Person, Ereignis mit RESN privacy, privater Baum). Jede Rolle ruft jede Leseroute auf - kein
Markierungswort darf in irgendeiner Antwort stehen. So faellt ein Leck auf, egal ueber welches Feld es kaeme.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
import sys
import time
import unittest

import manifest
import umgebung

U = None

# Was welche Rolle nicht sehen darf (webtrees: lebende Personen fuer Gaeste verborgen, RESN privacy fuer Mitglieder
# sichtbar, RESN confidential nur fuer Verwalter, privater Baum nur mit Rolle darin).
LEBEND = "Markerlebend"        # Lebhart /Markerlebend/, geboren 1990, auch sein Geburtsort Markerlebendort
BERUF = "Markerberuf"          # OCCU mit 2 RESN privacy bei Theodor (I1)
KONFIDENZ = "Markerkonfidenz"  # Daten von Konrad (I5, 1 RESN confidential): Notiz und Geburtsort
# Den NAMEN einer privaten Person zeigt webtrees selbst angemeldeten Mitgliedern (Baumeinstellung SHOW_LIVING_NAMES,
# Voreinstellung "Mitglieder") - nur die Daten bleiben verborgen. Gaeste sehen auch den Namen nicht.
NAME_PRIVAT = "Markername"
GEHEIMBAUM = "Markerbaum"      # einzige Person im privaten Baum "geheim"
# DNA-Treffer bei Anna (I2) als gewoehnliche Fakten (1 FACT, 2 TYPE DNA Match) mit Segmenttabelle in der Notiz. Die API
# filtert sie nicht selbst - den Schutz setzt, wer schreibt, ueber RESN am Eintrag. Markierung ist die Startposition.
SEGMENT_PRIVAT = "31096348"    # 2 RESN privacy: nur fuer Mitglieder
SEGMENT_KONFIDENZ = "58054331"  # 2 RESN confidential: nur fuer Verwalter

VERBOTEN = {
    None: [LEBEND, BERUF, KONFIDENZ, NAME_PRIVAT, GEHEIMBAUM, SEGMENT_PRIVAT, SEGMENT_KONFIDENZ],
    "mitglied": [KONFIDENZ, GEHEIMBAUM, SEGMENT_KONFIDENZ],
    "bearbeiter": [KONFIDENZ, GEHEIMBAUM, SEGMENT_KONFIDENZ],
}


def setUpModule():
    global U
    U = umgebung.Umgebung().aufbauen()


def tearDownModule():
    if U:
        U.abbauen()


def leseaufrufe(baum="testbaum"):
    """Alle Leserouten mit allen Personen und Familien des Testbaums."""
    personen = ["I1", "I2", "I3", "I4", "I5"]
    aufrufe = [("Info", None, {})]
    for q in ["", LEBEND, KONFIDENZ, NAME_PRIVAT, BERUF, GEHEIMBAUM, "Offen"]:
        aufrufe.append(("Individuals", baum, {"q": q}))
        aufrufe.append(("Individuals", baum, {"q": q, "scope": "all"}))
    aufrufe.append(("Individuals", baum, {"surnames": 1}))
    aufrufe += [("Individuals", baum, {"parents": 1}), ("Individuals", baum, {"surname": "Offen", "parents": 1})]
    alles = "individuals,families,sources,repositories,notes,locations"
    for q in ["", LEBEND, KONFIDENZ, NAME_PRIVAT, BERUF, GEHEIMBAUM, "Offen", "Offenbach", "Kirchenbuch"]:
        aufrufe.append(("Search", baum, {"q": q}))
        aufrufe.append(("Search", baum, {"q": q, "in": alles}))
    aufrufe.append(("Search", baum, {"mode": "fields"}))
    for name in ["Offen", LEBEND, NAME_PRIVAT, GEHEIMBAUM]:
        aufrufe.append(("Search", baum, {"mode": "phonetic", "lastname": name}))
        aufrufe.append(("Search", baum, {"mode": "phonetic", "lastname": name, "soundex": "DaitchM"}))
        aufrufe.append(("Search", baum, {"mode": "advanced", "fields[INDI:NAME:SURN]": name, "modifiers[INDI:NAME:SURN]": "CONTAINS"}))
    for ort in ["Offenbach", "Markerlebendort", "Markerkonfidenzort"]:
        aufrufe.append(("Search", baum, {"mode": "phonetic", "place": ort}))
        aufrufe.append(("Search", baum, {"mode": "advanced", "fields[INDI:BIRT:PLAC]": ort}))
    aufrufe.append(("Search", baum, {"mode": "advanced", "fields[INDI:OCCU]": BERUF}))
    aufrufe.append(("Search", baum, {"mode": "advanced", "fields[INDI:BIRT:DATE]": "1990", "modifiers[INDI:BIRT:DATE]": "2"}))
    aufrufe += [("Submitters", baum, {}), ("Stories", baum, {}), ("Reports", baum, {}), ("Home", baum, {}), ("Faq", baum, {})]
    aufrufe += [("Stories", baum, {"xref": x}) for x in personen]
    aufrufe.append(("Families", baum, {}))
    for name in ["Offen", "Markerlebend", "Markername", ""]:
        aufrufe.append(("Families", baum, {"surname": name}))
    for name in ["Offen", "Markerlebend", "Markername", ""]:
        aufrufe.append(("Individuals", baum, {"surname": name}))
    for x in personen:
        aufrufe += [
            ("Individual", baum, {"xref": x}),
            ("Pedigree", baum, {"xref": x, "generations": 5, "siblings": 1}),
            ("Descendants", baum, {"xref": x, "generations": 5}),
            ("Relationship", baum, {"xref1": "I1", "xref2": x}),
            ("Relationship", baum, {"xref1": x, "xref2": "I2"}),
        ]
    for f in ["F1", "F2"]:
        aufrufe.append(("Family", baum, {"xref": f}))
    for x in personen + ["F1", "F2", "S1", "S2", "R1", "N1"]:
        aufrufe.append(("Gedcom", baum, {"xref": x}))
    aufrufe.append(("Sources", baum, {}))
    aufrufe.append(("Repositories", baum, {}))
    aufrufe.append(("Repository", baum, {"xref": "R1"}))
    aufrufe.append(("Notes", baum, {}))
    aufrufe.append(("Note", baum, {"xref": "N1"}))
    for q in ["S1", "S2"]:
        aufrufe.append(("Source", baum, {"xref": q}))
    aufrufe += [
        ("Export", baum, {"page": 1}),
        ("MediaList", baum, {}),
        ("MediaList", baum, {"q": "bild"}),
        ("MediaList", baum, {"q": LEBEND}),
        ("Bookmarks", baum, {}),
        ("Anniversaries", baum, {"days": 60}),
        ("Calendar", baum, {"view": "month", "year": 2026, "month": 3}),
        ("Calendar", baum, {"view": "month", "year": 2026, "month": 4}),
        ("Calendar", baum, {"view": "day", "year": 2026, "month": 4, "day": 12}),
        ("Calendar", baum, {"view": "year", "year": 1800}),
        ("Calendar", baum, {"view": "year", "year": 1835}),
        ("Calendar", baum, {"view": "year", "year": 1990}),
        ("Statistics", baum, {}),
        ("Statistics", baum, {"part": "individuals"}),
        ("Statistics", baum, {"part": "families"}),
        ("Statistics", baum, {"part": "other"}),
        ("Pending", baum, {}),
        ("Tags", baum, {"type": "INDI"}),
        ("Tags", baum, {"type": "FAM"}),
        ("Tags", baum, {"type": "INDI", "all": 1}),
        ("Tags", baum, {"type": "FAM", "all": 1}),
        ("Places", baum, {"q": ""}),
        ("Places", baum, {"q": "Marker"}),
        ("Places", baum, {"list": 1}),
        ("Merges", baum, {}),
        ("Tasks", baum, {}),
        ("Messages", baum, {}),
        ("Tasks", baum, {"open": 1}),
        ("Changes", baum, {"limit": 20}),
        ("Changes", baum, {"xref": "I1"}),
    ]
    for ort in ["Offenbach", "Bieber, Offenbach", "Markerlebendort", "Markerkonfidenzort", "Gibtesnicht"]:
        aufrufe.append(("Place", baum, {"name": ort}))
    return aufrufe


def api_modul_turned_crop(crop, breite, hoehe, vierteldrehungen):
    """WriteActions::turnedCrop() ueber php -r - die Rechnung des Moduls selbst, ohne Server."""
    code = (
        f"require '{umgebung.MODUL}/src/WriteActions.php'; "
        "final class T { use \\Api4Webtrees\\WriteActions; } "
        f"echo json_encode(T::turnedCrop(json_decode('{json.dumps(crop)}', true), {breite}, {hoehe}, {vierteldrehungen}));")
    return json.loads(subprocess.run(["php", "-r", code], capture_output=True, text=True, check=True).stdout)


class Lecktest(unittest.TestCase):
    def pruefen(self, benutzer):
        s = U.sitzung(benutzer)
        verboten = VERBOTEN[benutzer]
        for baum in ("testbaum", "geheim"):
            for aktion, b, params in leseaufrufe(baum):
                a = s.get(aktion, b, **params)
                self.assertLess(a.status, 500, f"{benutzer or 'Gast'}: {aktion} {b} {params} -> {a}")
                # Jede Antwort muss zum Manifest passen (docs/openapi.json, neu erzeugen: tests/manifest.py).
                if a.json is not None and a.json.get("ok") is not False:
                    abweichung = manifest.pruefen(a.json, manifest.schema_fuer("get", aktion))
                    self.assertEqual([], abweichung[:5], f"Manifest veraltet? {aktion} {params} (tests/manifest.py)")
                # Die Suche nennt das Suchwort in der Antwort - das ist kein Leck.
                text = a.text.replace(json.dumps(params.get("q", "")), '""')
                # Place nennt den erfragten Namen nicht, wenn es den Ort nicht zu sehen gibt (not-found).
                for wort in verboten:
                    # Ortsnamen schuetzt webtrees nicht (Ortsliste, Ortsvorschlaege: SearchService::searchPlaces) -
                    # die Route Places nutzt dieselbe Funktion, nur fuer Bearbeiter. Kein Leck des Moduls.
                    if aktion == "Places" and "q" in params and wort == KONFIDENZ:
                        continue
                    # Ebenso die haeufigsten Orte der Statistik: der Kern zaehlt dort den ganzen Baum und zeigt die
                    # Namen jedem, der das Diagramm sieht (test_statistik_sonstiges vergleicht mit seiner Seite).
                    if aktion == "Statistics" and params.get("part") == "other" and wort in (KONFIDENZ, LEBEND):
                        continue
                    self.assertNotIn(wort, text, f"LECK fuer {benutzer or 'Gast'}: {aktion} {b} {params} zeigt {wort}")

    def test_gast(self):
        self.pruefen(None)

    def test_mitglied(self):
        self.pruefen("mitglied")

    def test_bearbeiter(self):
        self.pruefen("bearbeiter")

    def test_verwalter_sieht_alles(self):
        """Gegenprobe: Die Markierungen stehen wirklich in den Daten - sonst waere der Lecktest wertlos."""
        s = U.sitzung("verwalter")
        self.assertIn(LEBEND, s.get("Individual", "testbaum", xref="I3").text)
        self.assertIn(KONFIDENZ, s.get("Individual", "testbaum", xref="I5").text)
        self.assertIn(BERUF, s.get("Individual", "testbaum", xref="I1").text)
        m = U.sitzung("mitglied")
        self.assertIn(LEBEND, m.get("Individual", "testbaum", xref="I3").text)
        self.assertIn(BERUF, m.get("Individual", "testbaum", xref="I1").text)
        # DNA-Treffer: beide Segmenttabellen fuer den Verwalter, die mit RESN privacy auch fuer das Mitglied -
        # die API liefert, was webtrees zeigt, und laesst nichts von sich aus weg.
        anna = s.get("Individual", "testbaum", xref="I2").text
        self.assertIn(SEGMENT_PRIVAT, anna)
        self.assertIn(SEGMENT_KONFIDENZ, anna)
        self.assertIn(SEGMENT_PRIVAT, m.get("Individual", "testbaum", xref="I2").text)

    def test_geheimer_baum_fuer_gast_unsichtbar(self):
        info = U.sitzung().info()
        self.assertEqual(["testbaum"], [t["name"] for t in info["trees"]])


class Paten(unittest.TestCase):
    """Stufe 19: Paten und Trauzeugen lesen (docs/spec-paten-quellen.md, Abschnitt 1, 3, 5, 6)."""

    def fakt(self, benutzer, xref, tag, art="Individual"):
        fakten = U.sitzung(benutzer).get(art, "testbaum", xref=xref).json["facts"]
        return next(f for f in fakten if f["tag"] == tag)

    def test_verlinkte_paten_mit_notiz_und_quelle(self):
        taufe = self.fakt("verwalter", "I1", "CHR")
        paten = {a["xref"]: a for a in taufe["associates"]}
        self.assertEqual(["I2", "I3", "I5", "I4"], list(paten), "drei 2 _ASSO, dann der 1 ASSO der Person (level1)")
        anna = paten["I2"]
        self.assertEqual(("Anna Offen", "F", "godparent", "godparent", False, False), (anna["name"], anna["sex"], anna["rela"], anna["role"], anna["private"], anna["level1"]))
        self.assertIn(anna["label"], ("Patin", "Godmother"), "Beschriftung nach dem Geschlecht der verknuepften Person")
        self.assertEqual(["Schwester der Mutter"], anna["notes"])
        self.assertEqual(("S1", "Taufen 1800, Nr. 4"), (anna["sources"][0]["xref"], anna["sources"][0]["page"]))
        # Gross-/Kleinschreibung und aeltere Werte: Godparent, godfather -> role godparent, rela bleibt roh
        self.assertEqual(("Godparent", "godparent"), (paten["I3"]["rela"], paten["I3"]["role"]))
        self.assertEqual(("godfather", "godparent"), (paten["I5"]["rela"], paten["I5"]["role"]))
        self.assertIn(paten["I5"]["label"], ("Pate", "Godfather"))
        # 1 ASSO an der Person: in der Taufe mit level1, der Fakt ASSO bleibt daneben stehen (aeltere Clients)
        self.assertEqual(("Godfather", "godparent", True), (paten["I4"]["rela"], paten["I4"]["role"], paten["I4"]["level1"]))
        asso = self.fakt("verwalter", "I1", "ASSO")
        self.assertEqual(["I4"], [a["xref"] for a in asso["associates"]])
        self.assertTrue(asso["associates"][0]["level1"])
        # Taufen-Datum und -Ort bleiben wie bisher
        self.assertEqual(1800, taufe["date"]["year"])

    def test_asso_ohne_taufe_bleibt_eigener_fakt(self):
        asso = self.fakt("verwalter", "I2", "ASSO")
        a = asso["associates"][0]
        self.assertEqual(("I1", "friend", "other", True), (a["xref"], a["rela"], a["role"], a["level1"]))
        self.assertIn(a["label"], ("Freund", "Friend"))

    def test_freie_paten_neu_und_alt(self):
        taufe = self.fakt("verwalter", "I1", "CHR")
        self.assertEqual(["associates", "note"], taufe["noteKinds"])
        self.assertEqual(2, len(taufe["notes"]), "die Patennotiz bleibt in notes")
        self.assertEqual([("godparent", "Friedrich Plate", "Anbauer zu Celle", "Friedrich Plate, Anbauer zu Celle"),
                          ("godparent", "Marie Offen", "Witwe", "Marie Offen, Witwe")],
                         [(p["role"], p["name"], p["detail"], p["text"]) for p in taufe["freeAssociates"]])
        heirat = self.fakt("verwalter", "F1", "MARR", "Family")
        self.assertEqual([("witness", "Fritz Krause", "Schneider", "Fritz Krause, Schneider"), ("witness", None, None, "Hans Müller, Bauer, Offenbach")],
                         [(p["role"], p["name"], p["detail"], p["text"]) for p in heirat["freeAssociates"]],
                         "erst _WITN, dann die Notiz; alte Form ohne ';': nicht raten")

    def test_godp_zeilen(self):
        # GEDCOM-L: "2 _GODP <Text>" unter CHR/BAPM, je Zeile eine Person (Name bis zum ersten Komma); mit ";" eine Liste
        taufe = self.fakt("verwalter", "I4", "CHR")
        self.assertEqual([], taufe["notes"])
        self.assertEqual([("godparent", "Hans Meier", "Bauer"), ("godparent", "Grete Meier", "Witwe"), ("godparent", "Peter Schulz und Paul Schulz", None)],
                         [(p["role"], p["name"], p["detail"]) for p in taufe["freeAssociates"]])
        self.assertEqual("Peter Schulz und Paul Schulz", taufe["freeAssociates"][2]["text"])

    def test_heiratsart_und_trauzeuge(self):
        heirat = self.fakt("verwalter", "F1", "MARR", "Family")
        self.assertEqual("CIVIL", heirat["type"], "type wie bisher: webtrees' kanonische Form (Fact::attribute)")
        self.assertIn(heirat["typeLabel"], ("Standesamtliche Heirat", "Civil marriage"))
        zeuge = heirat["associates"][0]
        self.assertEqual(("I4", "witness", "witness"), (zeuge["xref"], zeuge["rela"], zeuge["role"]))
        self.assertIn(zeuge["label"], ("Zeuge", "Witness"))
        self.assertIsNone(self.fakt("verwalter", "I1", "BIRT")["typeLabel"])

    def test_cont_und_conc(self):
        # Beim Import fuegt webtrees CONC schon zusammen ...
        heirat = self.fakt("verwalter", "F1", "MARR", "Family")
        self.assertIn("Trauung in der Stadtkirche\nzweite Zeile", heirat["notes"])
        # ... eine ausstehende Aenderung mit CONC liest die API selbst richtig (Bearbeiter sehen ihre eigenen)
        s = U.sitzung("bearbeiter")
        a = s.post("Fact", "testbaum", {"gedcom": "1 EVEN\n2 TYPE Conctest\n2 NOTE Erste Zei\n3 CONC le\n3 CONT zweite Zeile"}, xref="I4")
        self.assertEqual(True, a.json["ok"], a)
        even = next(f for f in s.get("Individual", "testbaum", xref="I4").json["facts"] if f.get("type") == "Conctest")
        self.assertEqual(["Erste Zeile\nzweite Zeile"], even["notes"])
        self.assertEqual("Conctest", even["typeLabel"])
        # Notiz an der Person mit Fortsetzung direkt unter der ersten Zeile: der Text steht im Wert, keine Angabe "INDI:NOTE:CONT"
        a = s.post("Fact", "testbaum", {"gedcom": "1 NOTE Notiz Contdirekt\n2 CONT zweite Zeile"}, xref="I4")
        self.assertEqual(True, a.json["ok"], a)
        notiz = next(f for f in s.get("Individual", "testbaum", xref="I4").json["facts"] if f["tag"] == "NOTE" and "Contdirekt" in (f.get("value") or ""))
        self.assertEqual([], [d for d in notiz["details"] if d["tag"] in ("CONT", "CONC")], notiz["details"])

    def test_rela_anderer_programme(self):
        """RELA mit Leerzeichen, Bindestrich oder Grossbuchstaben ("CIVIL-REGISTRAR") bekommt die Beschriftung von webtrees."""
        s = U.sitzung("admin")
        a = s.post("Fact", "testbaum", {"gedcom": "1 EVEN\n2 TYPE Relatest\n2 _ASSO @I1@\n3 RELA CIVIL-REGISTRAR\n2 _ASSO @I4@\n3 RELA Registry officer"}, xref="I3")
        self.assertEqual(True, a.json["ok"], a)
        even = next(f for f in s.get("Individual", "testbaum", xref="I3").json["facts"] if f.get("type") == "Relatest")
        self.assertEqual(["CIVIL-REGISTRAR", "Registry officer"], [x["rela"] for x in even["associates"]], "der Rohwert bleibt")
        self.assertEqual(["other", "other"], [x["role"] for x in even["associates"]])
        self.assertNotEqual("CIVIL-REGISTRAR", even["associates"][0]["label"])
        self.assertIn(even["associates"][0]["label"], ("Civil registrar", "Standesbeamter (Trauung)", "Standesbeamtin (Trauung)"), even["associates"][0])
        self.assertEqual(True, s.post("DeleteFact", "testbaum", {"factId": even["id"]}, xref="I3").json["ok"])

    def test_gegenrichtung(self):
        wo = U.sitzung("verwalter").get("Individual", "testbaum", xref="I1").json["associatedIn"]
        self.assertEqual([("I5", "INDI", "CHR", "godparent", False), ("I3", "INDI", "CHR", "godparent", False), ("I2", "INDI", "ASSO", "other", True)],
                         [(e["record"], e["recordType"], e["tag"], e["role"], e["level1"]) for e in wo], "nach Datum, ohne Datum zuletzt")
        self.assertEqual(("godmother", 1990), (wo[1]["rela"], wo[1]["date"]["year"]))
        self.assertIn(wo[0]["label2"], ("Pate", "Godfather"), "godparent: Beschriftung nach dem Geschlecht des Paten selbst")
        self.assertIn(wo[1]["label2"], ("Patin", "Godmother"), "godmother: webtrees kennt den Wert, er bleibt wie er ist")
        # Karl: Pate ueber 1 ASSO (-> die Taufe von I1) und Trauzeuge der Eltern (Familie)
        wo = U.sitzung("verwalter").get("Individual", "testbaum", xref="I4").json["associatedIn"]
        self.assertEqual([("I1", "INDI", "CHR", True, 1800), ("F1", "FAM", "MARR", False, 1828)],
                         [(e["record"], e["recordType"], e["tag"], e["level1"], e["date"]["year"]) for e in wo])
        self.assertEqual([(None, None), ("I1", "I2")], [(e["husband"], e["wife"]) for e in wo], "Partner der Familie zum Oeffnen")
        self.assertIn("Theodor", wo[0]["name"])
        self.assertIn("Anna", wo[1]["name"])

    def test_datenschutz_paten(self):
        # Gast: lebender und vertraulicher Pate ganz weg (webtrees zeigt Gaesten nicht einmal den Namen -
        # SHOW_LIVING_NAMES steht auf "Mitglieder"); Gegenrichtung ohne verborgene Datensaetze
        taufe = self.fakt(None, "I1", "CHR")
        self.assertEqual(["I2", "I4"], [a["xref"] for a in taufe["associates"]])
        self.assertEqual([False, False], [a["private"] for a in taufe["associates"]])
        wo = U.sitzung().get("Individual", "testbaum", xref="I1").json["associatedIn"]
        self.assertEqual(["I2"], [e["record"] for e in wo])
        # Mitglied: sieht Lebende, den Vertraulichen nur als Verweis ohne Namen
        taufe = self.fakt("mitglied", "I1", "CHR")
        paten = {a["xref"]: a for a in taufe["associates"]}
        self.assertEqual(["I2", "I3", "I5", "I4"], list(paten))
        self.assertEqual("Lebhart Markerlebend", paten["I3"]["name"])
        self.assertEqual((None, None, True), (paten["I5"]["name"], paten["I5"]["sex"], paten["I5"]["private"]))
        wo = U.sitzung("mitglied").get("Individual", "testbaum", xref="I1").json["associatedIn"]
        self.assertEqual(["I3", "I2"], [e["record"] for e in wo])


class Orte(unittest.TestCase):
    """Stufe 21: Ortsliste und ein Ort (PlaceActions)."""

    def test_ortsliste(self):
        orte = {o["name"]: o for o in U.sitzung("verwalter").get("Places", "testbaum", list=1).json["places"]}
        self.assertEqual(["Bieber, Gelnhausen", "Bieber, Offenbach", "Hof Nr. 1, Offenbach", "Hof Nr. 2, Offenbach", "Markerkonfidenzort", "Markerlebendort", "Offenbach"], sorted(orte))
        off = orte["Offenbach"]
        self.assertEqual((3, 2, 0, "L1", "OFFACHJO40BC", "location", None), (off["events"], off["individuals"], off["families"], off["location"], off["gov"], off["coordSource"], off["type"]))
        self.assertAlmostEqual(50.1, off["lat"])
        self.assertIsNone(orte["Bieber, Offenbach"]["location"], "Blattname Bieber hat keinen _LOC")
        self.assertEqual("L2", orte["Markerkonfidenzort"]["location"], "Blattname eindeutig: _LOC gefunden")
        # Stufe 27: Hof mit Bewohner ueber 3 _LOC, Hof ohne Ereignis nur ueber die _LOC-Hierarchie
        self.assertEqual((1, 1, "L3", "Hof", 50.11), tuple(orte["Hof Nr. 1, Offenbach"][k] for k in ("events", "individuals", "location", "type", "lat")))
        self.assertEqual((0, 0, "L4", "farm", None), tuple(orte["Hof Nr. 2, Offenbach"][k] for k in ("events", "individuals", "location", "type", "lat")))
        gast = [o["name"] for o in U.sitzung().get("Places", "testbaum", list=1).json["places"]]
        self.assertEqual(["Bieber, Offenbach", "Hof Nr. 1, Offenbach", "Hof Nr. 2, Offenbach", "Offenbach"], gast, "Orte verborgener Personen fehlen (F2 hat ein lebendes Kind)")

    def test_ort_samt_unterorten(self):
        """Place.eventsBelow, eventCountsBelow, children[].eventsBelow (Stufe 64): die Zahlen des Orts samt allen Ebenen darunter."""
        for rolle in ("verwalter", "mitglied", None):
            s = U.sitzung(rolle)
            orte = [o["name"] for o in s.get("Places", "testbaum", list=1).json.get("places", [])]
            self.assertTrue(orte or rolle is None, rolle)
            for name in orte:
                o = s.get("Place", "testbaum", name=name).json
                unten = o["eventCountsBelow"]
                self.assertEqual(o["eventsBelow"], sum(unten.values()), (rolle, name))
                self.assertEqual(o["eventsBelow"], o["events"] + sum(c["eventsBelow"] for c in o["children"]), (rolle, name, o["children"]))
                self.assertTrue(all(unten[k] >= o["eventCounts"][k] for k in unten), (rolle, name))
                if not o["children"]:
                    self.assertEqual(o["eventCounts"], unten, (rolle, name))
        s = U.sitzung("verwalter")
        o = s.get("Place", "testbaum", name="Offenbach").json
        b = s.get("Place", "testbaum", name="Bieber, Offenbach").json
        kinder = {c["name"]: c["eventsBelow"] for c in o["children"]}
        self.assertEqual(b["eventsBelow"], kinder["Bieber, Offenbach"])
        self.assertGreater(b["eventsBelow"], 0)
        # jeder Unterort traegt dieselbe Zahl wie seine eigene Seite - auch einer nur aus _LOC, an dem nichts steht
        for name, zahl in kinder.items():
            self.assertEqual(s.get("Place", "testbaum", name=name).json["eventsBelow"], zahl, name)
        self.assertIn(0, kinder.values(), kinder)
        self.assertGreater(o["eventsBelow"], o["events"])
        # eine oberste Ebene, an der selbst nichts steht: die Summe kommt von unten
        oben = next((x for x in (s.get("Place", "testbaum", name=n).json for n in {p["parent"] for p in (s.get("Place", "testbaum", name=m).json
                     for m in [q["name"] for q in s.get("Places", "testbaum", list=1).json["places"]]) if p.get("parent")}) if x.get("ok") is not False and x["events"] == 0), None)
        if oben is not None:
            self.assertGreater(oben["eventsBelow"], 0, oben["name"])

    def test_ein_ort(self):
        o = U.sitzung("verwalter").get("Place", "testbaum", name="offenbach").json
        self.assertEqual(("Offenbach", ["Offenbach"], None, 3), (o["name"], o["levels"], o["parent"], o["events"]))
        self.assertEqual([("Bieber, Offenbach", None, None, None), ("Hof Nr. 1, Offenbach", "L3", "Hof", "24"), ("Hof Nr. 2, Offenbach", "L4", "farm", "24")],
                         [(c["name"], c["location"], c["type"], c["govType"]) for c in o["children"]], "Unterorte aus Ortstabelle und _LOC-Hierarchie, Art mit GOV-Typnummer")
        self.assertEqual({"birth": 1, "marriage": 0, "death": 0, "other": 2}, o["eventCounts"], "Geburt I1; Taufe I1 und Wohnort I2")
        self.assertEqual(["I2", "I1"], [p["xref"] for p in o["individuals"]], "nach Namen: Anna vor Theodor")
        self.assertEqual(["BIRT", "CHR"], [f["tag"] for f in o["individuals"][1]["facts"]])
        self.assertEqual(1800, o["individuals"][1]["facts"][0]["date"]["year"])
        loc = o["location"]
        self.assertEqual(("L1", "Offenbach", "OFFACHJO40BC", ["Stadt am Main"]), (loc["xref"], loc["name"], loc["gov"], loc["notes"]))
        self.assertEqual([(None, "https://de.wikipedia.org/wiki/Offenbach_am_Main"), ("S1", "Ortsbeschreibung")], [(q["xref"], q["page"] or q["title"]) for q in loc["sources"]])
        self.assertEqual(("63065", "Hessen", None), (loc["postalCode"], loc["region"], loc["country"]))
        self.assertAlmostEqual(8.766667, loc["lng"], places=5)
        b = U.sitzung("verwalter").get("Place", "testbaum", name="Bieber, Offenbach").json
        self.assertEqual(("Offenbach", ["I4"], None), (b["parent"], [p["xref"] for p in b["individuals"]], b["location"]))

    def test_hof(self):
        """Stufe 27: _LOC-Hierarchie (1 _LOC), Art (TYPE) und Ereignisse am Ort (EVEN) - Hoefe fuer Ortsfamilienbuecher."""
        h = U.sitzung("verwalter").get("Place", "testbaum", name="Hof Nr. 1, Offenbach").json
        self.assertEqual(("Offenbach", 1, ["I4"], "L3"), (h["parent"], h["events"], [p["xref"] for p in h["individuals"]], h["location"]["xref"]))
        loc = h["location"]
        # zwei Arten (GEDCOM-L: 1 TYPE mehrfach mit Datum): die letzte gilt, dazu die GOV-Typnummer aus 2 _GOVTYPE (24 = Hof)
        self.assertEqual(("Hof", "24"), (loc["type"], loc["govType"]))
        self.assertEqual([("L1", "Offenbach", "Offenbach", "POLI", 1800)], [(p["xref"], p["name"], p["fullName"], p["type"], p["date"]["year"]) for p in loc["parents"]])
        self.assertEqual(1, len(loc["events"]))
        e = loc["events"][0]
        self.assertEqual(("Brand", 1734, ["Scheune abgebrannt"], [("S1", "Ortschronik S. 12")]), (e["type"], e["date"]["year"], e["notes"], [(q["xref"], q["page"]) for q in e["sources"]]))
        self.assertAlmostEqual(50.11, h["lat"])
        # Hof ohne Ereignis: nur ueber die Hierarchie, Ereignisse 0, kein not-found
        h2 = U.sitzung().get("Place", "testbaum", name="hof nr. 2, offenbach").json
        self.assertEqual(("Hof Nr. 2, Offenbach", 0, [], "L4", "farm", "24", []), (h2["name"], h2["events"], h2["individuals"], h2["location"]["xref"], h2["location"]["type"], h2["location"]["govType"], h2["location"]["events"]))
        liste = {o["name"]: o for o in U.sitzung("verwalter").get("Places", "testbaum", list=1).json["places"]}
        self.assertEqual([("Hof", "24"), ("farm", "24"), (None, None)], [(liste[n]["type"], liste[n]["govType"]) for n in ("Hof Nr. 1, Offenbach", "Hof Nr. 2, Offenbach", "Bieber, Offenbach")])
        self.assertEqual([], h2["children"])

    def test_unbekannt_und_verborgen(self):
        self.assertEqual("not-found", U.sitzung().get("Place", "testbaum", name="Markerlebendort").json["error"])
        self.assertEqual("not-found", U.sitzung("bearbeiter").get("Place", "testbaum", name="Markerkonfidenzort").json["error"])
        self.assertEqual("not-found", U.sitzung("verwalter").get("Place", "testbaum", name="Gibtesnicht").json["error"])
        self.assertEqual("name-missing", U.sitzung("verwalter").get("Place", "testbaum").json["error"])

    def test_zz_ortsdaten_schreiben(self):
        """Stufe 22: POST Place - zuletzt, weil es den Testbaum aendert."""
        s = U.sitzung("admin")
        # vorhandener _LOC: nur die GOV-Kennung aendern, Notiz/Quelle/Koordinaten bleiben
        a = s.post("Place", "testbaum", {"name": "Offenbach", "gov": "OFFACHJO40BD"})
        self.assertEqual((True, "L1", 0), (a.json["ok"], a.json["xref"], a.json["linked"]), a)
        loc = s.get("Place", "testbaum", name="Offenbach").json["location"]
        self.assertEqual(("OFFACHJO40BD", ["Stadt am Main"], 2, 50.1), (loc["gov"], loc["notes"], len(loc["sources"]), loc["lat"]))
        # Art aendern: Unterzeilen der juengsten Art (2 _GOVTYPE, 2 SOUR) und die aeltere Art mit Datum bleiben (1.18.1)
        a = s.post("Place", "testbaum", {"name": "Hof Nr. 1, Offenbach", "type": "Bauernhof"})
        self.assertEqual((True, "L3"), (a.json["ok"], a.json["xref"]), a)
        g = umgebung.sql("SELECT o_gedcom FROM wt_other WHERE o_id = 'L3'")[0][0]
        self.assertIn("\n1 TYPE Mühle\n2 DATE TO 1799\n1 TYPE Bauernhof\n2 _GOVTYPE 24\n2 SOUR @S1@\n3 PAGE Ortschronik S. 3", g)
        self.assertEqual(1, g.count("1 TYPE Bauernhof"))
        loc = s.get("Place", "testbaum", name="Hof Nr. 1, Offenbach").json["location"]
        self.assertEqual(("Bauernhof", "24"), (loc["type"], loc["govType"]))
        # leer entfernt alle Arten; dann neu setzen ohne Unterzeilen
        s.post("Place", "testbaum", {"name": "Hof Nr. 1, Offenbach", "type": ""})
        self.assertNotIn("1 TYPE", umgebung.sql("SELECT o_gedcom FROM wt_other WHERE o_id = 'L3'")[0][0])
        s.post("Place", "testbaum", {"name": "Hof Nr. 1, Offenbach", "type": "Hof"})
        loc = s.get("Place", "testbaum", name="Hof Nr. 1, Offenbach").json["location"]
        self.assertEqual(("Hof", None), (loc["type"], loc["govType"]))
        # Koordinaten und Notiz ersetzen, auch in die Geografischen Daten (Admin)
        a = s.post("Place", "testbaum", {"name": "Offenbach", "lat": 50.104444, "lng": -8.766, "note": "Stadt am Main\nzweite Zeile", "mapData": True})
        self.assertEqual((True, True), (a.json["ok"], a.json["mapData"]), a)
        loc = s.get("Place", "testbaum", name="Offenbach").json["location"]
        self.assertEqual((50.104444, -8.766, ["Stadt am Main\nzweite Zeile"]), (loc["lat"], loc["lng"], loc["notes"]))
        self.assertIn("2 LONG W8.766", umgebung.sql("SELECT o_gedcom FROM wt_other WHERE o_id = 'L1'")[0][0])
        self.assertEqual([(50.104444, -8.766)], [(float(a), float(b)) for a, b in umgebung.sql("SELECT latitude, longitude FROM wt_place_location WHERE place = 'Offenbach'")])
        # Medien am _LOC: hochladen (Route Media mit der Kennung des _LOC), dann ueber die Liste loesen
        rumpf, art = manifest.multipart({"title": "Ortsansicht", "link": "true"}, ("ansicht.png", manifest.PNG, "image/png"))
        req = urllib.request.Request(s.url("/module/_api4webtrees_/Media/testbaum", xref="L1"), data=rumpf, method="POST")
        req.add_header("Content-Type", art); req.add_header("X-CSRF-TOKEN", s.csrf)
        m = s._senden(req).json
        self.assertEqual(True, m["ok"], m)
        self.assertEqual(["Ortsansicht"], [x["title"] for x in s.get("Place", "testbaum", name="Offenbach").json["location"]["media"]])
        orts_medium = s.get("Place", "testbaum", name="Offenbach").json["location"]["media"][0]
        self.assertEqual(("photo", "png"), (orts_medium["type"], orts_medium["format"].lower()))
        self.assertTrue(any("1" in i for i in orts_medium["info"]), orts_medium["info"])
        # Titel und Art aendern (Route MediaObject)
        self.assertEqual(True, s.post("MediaObject", "testbaum", {"title": "Ortsansicht 1926", "type": "card"}, xref=m["media"]).json["ok"])
        orts_medium = s.get("Place", "testbaum", name="Offenbach").json["location"]["media"][0]
        self.assertEqual(("Ortsansicht 1926", "card"), (orts_medium["title"], orts_medium["type"]))
        self.assertEqual("invalid-type", s.post("MediaObject", "testbaum", {"type": "foto"}, xref=m["media"]).json["error"])
        self.assertEqual("not-editable", U.sitzung("mitglied").post("MediaObject", "testbaum", {"title": "x"}, xref=m["media"]).json["error"])
        self.assertEqual(True, s.post("Place", "testbaum", {"name": "Offenbach", "media": []}).json["ok"])
        self.assertEqual([], s.get("Place", "testbaum", name="Offenbach").json["location"]["media"])
        self.assertEqual(True, s.post("Place", "testbaum", {"name": "Offenbach", "media": [m["media"]]}).json["ok"])
        self.assertEqual(1, len(s.get("Place", "testbaum", name="Offenbach").json["location"]["media"]))
        # allgemeiner Quellenverweis am _LOC (Route Citation ohne factId)
        a = s.post("Citation", "testbaum", {"source": "S1", "page": "Ortschronik S. 3"}, xref="L1")
        self.assertEqual(True, a.json["ok"], a)
        self.assertIn(("S1", "Ortschronik S. 3"), [(q["xref"], q["page"]) for q in s.get("Place", "testbaum", name="Offenbach").json["location"]["sources"]])
        # Kurzname als "2 ABBR" unter dem NAME, auch in der Ortsliste
        self.assertEqual(True, s.post("Place", "testbaum", {"name": "Offenbach", "shortName": "Offb."}).json["ok"])
        self.assertEqual("Offb.", s.get("Place", "testbaum", name="Offenbach").json["location"]["shortName"])
        self.assertIn("1 NAME Offenbach\n2 ABBR Offb.", umgebung.sql("SELECT o_gedcom FROM wt_other WHERE o_id = 'L1'")[0][0])
        self.assertEqual("Offb.", next(o for o in s.get("Places", "testbaum", list=1).json["places"] if o["name"] == "Offenbach")["shortName"])
        s.post("Place", "testbaum", {"name": "Offenbach", "shortName": ""})
        self.assertIsNone(s.get("Place", "testbaum", name="Offenbach").json["location"]["shortName"])
        # Postleitzahl (vorhandene Schreibweise POST bleibt), Region, Land
        self.assertEqual(True, s.post("Place", "testbaum", {"name": "Offenbach", "postalCode": "63067", "country": "Deutschland"}).json["ok"])
        loc = s.get("Place", "testbaum", name="Offenbach").json["location"]
        self.assertEqual(("63067", "Hessen", "Deutschland"), (loc["postalCode"], loc["region"], loc["country"]))
        ged = umgebung.sql("SELECT o_gedcom FROM wt_other WHERE o_id = 'L1'")[0][0]
        self.assertIn("1 POST 63067", ged); self.assertIn("1 _CTRY Deutschland", ged); self.assertNotIn("_POST", ged)
        # Amtliche Kennung (Stufe 53): neu mit Art, zweite Art daneben, Wert aendern, eine Art entfernen
        self.assertEqual(True, s.post("Place", "testbaum", {"name": "Offenbach", "adminId": "06413000", "adminIdType": "AGS"}).json["ok"])
        s.post("Place", "testbaum", {"name": "Offenbach", "adminId": "75056", "adminIdType": "INSEE"})
        self.assertEqual([{"value": "06413000", "date": None, "type": "AGS"}, {"value": "75056", "date": None, "type": "INSEE"}],
                         s.get("Place", "testbaum", name="Offenbach").json["location"]["adminIds"])
        s.post("Place", "testbaum", {"name": "Offenbach", "adminId": "06413001", "adminIdType": "ags"})
        ged = umgebung.sql("SELECT o_gedcom FROM wt_other WHERE o_id = 'L1'")[0][0]
        self.assertIn("1 _AIDN 06413001\n2 TYPE AGS", ged); self.assertIn("1 _AIDN 75056\n2 TYPE INSEE", ged); self.assertNotIn("06413000", ged)
        s.post("Place", "testbaum", {"name": "Offenbach", "adminId": "", "adminIdType": "INSEE"})
        self.assertEqual([{"value": "06413001", "date": None, "type": "AGS"}], s.get("Place", "testbaum", name="Offenbach").json["location"]["adminIds"])
        self.assertEqual("invalid-value", s.post("Place", "testbaum", {"name": "Offenbach", "adminId": "@I1@", "adminIdType": "AGS"}).json["error"])
        # Weitere Namen (Stufe 53): der erste Name bleibt, die uebrigen werden ersetzt; Unterzeilen bleiben bei gleichem Wert
        s.post("Place", "testbaum", {"name": "Offenbach", "otherNames": [{"value": "Ovenbach", "date": "TO 1400"}, {"value": "Offenbach am Main", "date": "FROM 1900", "lang": "de"}]})
        namen = s.get("Place", "testbaum", name="Offenbach").json["location"]["names"]
        self.assertEqual(["Offenbach", "Ovenbach", "Offenbach am Main"], [n["value"] for n in namen])
        self.assertEqual([None, "TO 1400", "FROM 1900"], [n["date"] for n in namen])
        self.assertEqual("de", namen[2]["lang"])
        umgebung.sql("UPDATE wt_other SET o_gedcom = REPLACE(o_gedcom, '2 DATE TO 1400', '2 DATE TO 1400' || char(10) || '2 SOUR Urkundenbuch') WHERE o_id = 'L1'")
        s.post("Place", "testbaum", {"name": "Offenbach", "otherNames": [{"value": "Ovenbach", "date": "TO 1414"}]})
        ged = umgebung.sql("SELECT o_gedcom FROM wt_other WHERE o_id = 'L1'")[0][0]
        self.assertIn("1 NAME Ovenbach\n2 DATE TO 1414\n2 SOUR Urkundenbuch", ged); self.assertNotIn("NAME Offenbach am Main", ged); self.assertNotIn("TO 1400", ged)
        self.assertEqual("invalid-value", s.post("Place", "testbaum", {"name": "Offenbach", "otherNames": [{"value": "@I1@"}]}).json["error"])
        s.post("Place", "testbaum", {"name": "Offenbach", "otherNames": []})
        self.assertEqual(["Offenbach"], [n["value"] for n in s.get("Place", "testbaum", name="Offenbach").json["location"]["names"]])
        # Koordinaten entfernen
        s.post("Place", "testbaum", {"name": "Offenbach", "lat": None, "lng": None})
        self.assertIsNone(s.get("Place", "testbaum", name="Offenbach").json["location"]["lat"])
        # neuer _LOC; Blattname "Bieber" gibt es zweimal -> Verweis an die Ereignisse
        a = s.post("Place", "testbaum", {"name": "Bieber, Offenbach", "gov": "BIEBERJO40BC"})
        self.assertEqual((True, 1), (a.json["ok"], a.json["linked"]), a)
        neu = a.json["xref"]
        self.assertIn("3 _LOC @" + neu + "@", umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = 'I4'")[0][0])
        o = s.get("Place", "testbaum", name="Bieber, Offenbach").json
        self.assertEqual((neu, "Bieber", "BIEBERJO40BC"), (o["location"]["xref"], o["location"]["name"], o["location"]["gov"]))
        self.assertIsNone(s.get("Place", "testbaum", name="Bieber, Gelnhausen").json["location"], "der andere Bieber bekommt ihn nicht")
        # Bearbeiter ohne Sofortfreigabe: ausstehender _LOC, zweites Speichern trifft denselben
        b = U.sitzung("bearbeiter")
        a = b.post("Place", "testbaum", {"name": "Bieber, Gelnhausen", "note": "Dorf im Kinzigtal"})
        self.assertEqual((True, True), (a.json["ok"], a.json["pending"]), a)
        a2 = b.post("Place", "testbaum", {"name": "Bieber, Gelnhausen", "gov": "BIEBERJO40AA"})
        self.assertEqual(a.json["xref"], a2.json["xref"], "kein zweiter _LOC vor der Freigabe")
        # Stufe 27: Art und uebergeordneter Ort; neuer Hof ohne Ereignis nur mit parent
        self.assertEqual(True, s.post("Place", "testbaum", {"name": "Hof Nr. 2, Offenbach", "type": "Haus", "note": "Altenteil"}).json["ok"])
        self.assertEqual("1 TYPE Haus", [z for z in umgebung.sql("SELECT o_gedcom FROM wt_other WHERE o_id = 'L4'")[0][0].split("\n") if z.startswith("1 TYPE")][0])
        self.assertEqual(("Haus", ["Altenteil"]), tuple(s.get("Place", "testbaum", name="Hof Nr. 2, Offenbach").json["location"][k] for k in ("type", "notes")))
        neu = s.post("Place", "testbaum", {"name": "Hof Nr. 3, Offenbach", "type": "Hof", "parent": "L1"})
        self.assertEqual((True, 201), (neu.json["ok"], neu.status), neu)
        h3 = s.get("Place", "testbaum", name="Hof Nr. 3, Offenbach").json
        self.assertEqual(("Hof", ["L1"], 0), (h3["location"]["type"], [p["xref"] for p in h3["location"]["parents"]], h3["events"]))
        self.assertIn("Hof Nr. 3, Offenbach", [c["name"] for c in s.get("Place", "testbaum", name="Offenbach").json["children"]])
        self.assertEqual("not-found", s.post("Place", "testbaum", {"name": "Hof Nr. 4, Offenbach", "type": "Hof"}).json["error"], "ohne parent kein Ort ohne Ereignis")
        self.assertEqual("invalid-parent", s.post("Place", "testbaum", {"name": "Hof Nr. 3, Offenbach", "parent": "L99"}).json["error"])
        self.assertEqual("invalid-parent", s.post("Place", "testbaum", {"name": "Hof Nr. 3, Offenbach", "parent": neu.json["xref"]}).json["error"], "nicht sein eigener Oberort")
        s.post("Place", "testbaum", {"name": "Hof Nr. 3, Offenbach", "parent": None})
        self.assertNotIn("1 _LOC", umgebung.sql("SELECT o_gedcom FROM wt_other WHERE o_id = ?", neu.json["xref"])[0][0])
        # Fehler und Rechte
        self.assertEqual("not-editable", U.sitzung("mitglied").post("Place", "testbaum", {"name": "Offenbach", "gov": "X"}).json["error"])
        self.assertEqual("invalid-coordinates", s.post("Place", "testbaum", {"name": "Offenbach", "lat": 95, "lng": 1}).json["error"])
        self.assertEqual("invalid-coordinates", s.post("Place", "testbaum", {"name": "Offenbach", "lat": 50}).json["error"])
        self.assertEqual("invalid-gov", s.post("Place", "testbaum", {"name": "Offenbach", "gov": "a b"}).json["error"])
        self.assertEqual("not-found", b.post("Place", "testbaum", {"name": "Markerkonfidenzort", "gov": "X"}).json["error"])

    def test_zz_stufe32_verweise_art_oberort(self):
        """Stufe 32: Verweis 3 _LOC beim Schreiben, linkEvents, unlinked, govType, nur der aktuelle Oberort aendert sich."""
        s = U.sitzung("admin")
        ged = lambda t, x: umgebung.sql(f"SELECT {t[0]}_gedcom FROM wt_{t} WHERE {t[0]}_id = ?", x)[0][0]  # noqa: E731
        # 1. Neue Person mit Geburt am Hof: den Verweis tragen schon andere Ereignisse dort (I4: 3 _LOC @L3@)
        p = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Verweis", "surname": "Probe", "sex": "M", "birthPlace": "Hof Nr. 1, Offenbach"}).json["xref"]
        self.assertIn("2 PLAC Hof Nr. 1, Offenbach\n3 _LOC @L3@", ged("individuals", p))
        # Hof ohne Bewohner: gefunden ueber den Namen entlang der _LOC-Hierarchie (L4 "Hof Nr. 2" unter L1 "Offenbach")
        s.post("Fact", "testbaum", {"tag": "RESI", "place": "Hof Nr. 2, Offenbach"}, xref=p)
        self.assertIn("2 PLAC Hof Nr. 2, Offenbach\n3 _LOC @L4@", ged("individuals", p))
        # unbekannter Ort: kein Verweis; geaenderter Ort: der alte Verweis faellt weg, der neue kommt
        s.post("Fact", "testbaum", {"tag": "OCCU", "value": "Bauer", "place": "Gibtsnicht, Offenbach"}, xref=p)
        self.assertIn("2 PLAC Gibtsnicht, Offenbach\n", ged("individuals", p) + "\n")
        self.assertNotIn("Gibtsnicht, Offenbach\n3 _LOC", ged("individuals", p))
        resi = next(f["id"] for f in s.get("Individual", "testbaum", xref=p).json["facts"] if f["tag"] == "RESI")
        s.post("Fact", "testbaum", {"factId": resi, "tag": "RESI", "place": "Hof Nr. 1, Offenbach"}, xref=p)
        g = ged("individuals", p)
        self.assertNotIn("_LOC @L4@", g)
        self.assertEqual(2, g.count("3 _LOC @L3@"))
        # 2. unlinked: Offenbach hat 3 Ereignisse, eines mit Verweis; linkEvents verknuepft den Rest, der _LOC bleibt unveraendert
        liste = {o["name"]: o for o in s.get("Places", "testbaum", list=1).json["places"]}
        self.assertEqual((3, 2), (liste["Offenbach"]["events"], liste["Offenbach"]["unlinked"]))
        self.assertEqual(0, liste["Hof Nr. 1, Offenbach"]["unlinked"])
        vorher = ged("other", "L1")
        a = s.post("Place", "testbaum", {"name": "Offenbach", "linkEvents": True}).json
        self.assertEqual((True, 2), (a["ok"], a["linked"]), a)
        self.assertEqual(vorher, ged("other", "L1"))
        self.assertEqual(0, s.get("Place", "testbaum", name="Offenbach").json["unlinked"])
        # 3. govType setzt und entfernt 2 _GOVTYPE der juengsten Art; ohne govType bleibt sie
        self.assertEqual(True, s.post("Place", "testbaum", {"name": "Hof Nr. 2, Offenbach", "type": "Mühle", "govType": "87"}).json["ok"])
        self.assertIn("1 TYPE Mühle\n2 _GOVTYPE 87", ged("other", "L4"))
        self.assertEqual(("Mühle", "87"), tuple(s.get("Place", "testbaum", name="Hof Nr. 2, Offenbach").json["location"][k] for k in ("type", "govType")))
        s.post("Place", "testbaum", {"name": "Hof Nr. 2, Offenbach", "govType": None})
        self.assertNotIn("_GOVTYPE", ged("other", "L4"))
        self.assertIn("1 TYPE Mühle", ged("other", "L4"))
        self.assertEqual("invalid-gov-type", s.post("Place", "testbaum", {"name": "Hof Nr. 2, Offenbach", "govType": "Hof"}).json["error"])
        s.post("Place", "testbaum", {"name": "Hof Nr. 2, Offenbach", "type": "Haus", "govType": "24"})
        self.assertIn("1 TYPE Haus\n2 _GOVTYPE 24", ged("other", "L4"))
        # 4. Oberort: nur der aktuelle politische Zeiger aendert sich, fruehere und kirchliche bleiben
        alt = ged("other", "L3")
        umgebung.sql("UPDATE wt_other SET o_gedcom = ? WHERE o_id = 'L3'", alt + "\n1 _LOC @L4@\n2 TYPE POLI\n2 DATE FROM 1700 TO 1799\n1 _LOC @L4@\n2 TYPE RELI")
        self.assertEqual(True, s.post("Place", "testbaum", {"name": "Hof Nr. 1, Offenbach", "parent": "L4"}).json["ok"])
        g = ged("other", "L3")
        self.assertIn("1 _LOC @L4@\n2 TYPE POLI\n2 DATE FROM 1800", g, "aktueller Zeiger: neue Kennung, Unterzeilen bleiben")
        self.assertIn("1 _LOC @L4@\n2 TYPE POLI\n2 DATE FROM 1700 TO 1799", g)
        self.assertIn("1 _LOC @L4@\n2 TYPE RELI", g)
        self.assertNotIn("_LOC @L1@", g)
        s.post("Place", "testbaum", {"name": "Hof Nr. 1, Offenbach", "parent": None})
        g = ged("other", "L3")
        self.assertEqual((2, 0), (g.count("1 _LOC @L4@"), g.count("2 DATE FROM 1800")), "leer loest nur den aktuellen")
        s.post("Place", "testbaum", {"name": "Hof Nr. 1, Offenbach", "parent": "L1"})
        self.assertIn("1 _LOC @L1@\n2 TYPE POLI", ged("other", "L3"), "neuer Zeiger bekommt 2 TYPE POLI")
        umgebung.sql("UPDATE wt_other SET o_gedcom = ? WHERE o_id = 'L3'", alt)
        # aufraeumen: die Probeperson weg, damit die folgenden Tests die alten Zahlen sehen
        self.assertEqual(True, s.post("DeleteRecord", "testbaum", {}, xref=p).json["ok"])

    def test_zzz_umbenennen_und_zusammenfuehren(self):
        """Stufe 23: POST PlaceRename - nach dem Schreibtest, weil es den Testbaum aendert."""
        s = U.sitzung("admin")
        # Vorschau: Offenbach -> Offenbach am Main, mit dem Ort darunter; aendert nichts
        v = s.post("PlaceRename", "testbaum", {"from": "Offenbach", "to": "Offenbach am Main", "preview": True}).json
        self.assertEqual((True, False, 3, 5, 2, 0, "L1"), (v["preview"], v["merge"], v["records"], v["events"], v["subPlaces"], v["skipped"], v["location"]["from"]), v)
        self.assertEqual(True, s.get("Place", "testbaum", name="Offenbach").json.get("ok", True))
        # Ausfuehren
        a = s.post("PlaceRename", "testbaum", {"from": "Offenbach", "to": "Offenbach am Main"}).json
        self.assertEqual((True, False, 5), (a["ok"], a["preview"], a["events"]), a)
        self.assertEqual("not-found", s.get("Place", "testbaum", name="Offenbach").json["error"])
        o = s.get("Place", "testbaum", name="Offenbach am Main").json
        self.assertEqual(("L1", "Offenbach am Main", 3), (o["location"]["xref"], o["location"]["name"], o["events"]))
        self.assertEqual(["Bieber, Offenbach am Main", "Hof Nr. 1, Offenbach am Main", "Hof Nr. 2, Offenbach am Main"], [c["name"] for c in o["children"]], "Hoefe wandern ueber die _LOC-Hierarchie mit")
        ged = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = 'I1'")[0][0]
        self.assertEqual(2, ged.count("2 PLAC Offenbach am Main\n3 _LOC @L1@"), "Geburt und Taufe zeigen auf den _LOC")
        # Hin und zurueck: der alte Name steht noch in der Ortstabelle von webtrees, ist aber kein Zusammenfuehren
        self.assertEqual(False, s.post("PlaceRename", "testbaum", {"from": "Offenbach am Main", "to": "Offenbach", "preview": True}).json["merge"])
        # Bearbeiter: das gesperrte Ereignis (RESI von I2) bleibt
        v = U.sitzung("bearbeiter").post("PlaceRename", "testbaum", {"from": "Offenbach am Main", "to": "Offenbach a. M.", "preview": True}).json
        self.assertEqual((4, 1), (v["events"], v["skipped"]), v)
        # Zusammenfuehren: Bieber unter Offenbach am Main -> Bieber, Gelnhausen (beide mit _LOC, GOV weicht ab)
        von = s.get("Place", "testbaum", name="Bieber, Offenbach am Main").json["location"]["xref"]
        nach = s.get("Place", "testbaum", name="Bieber, Gelnhausen").json["location"]["xref"]
        v = s.post("PlaceRename", "testbaum", {"from": "Bieber, Offenbach am Main", "to": "Bieber, Gelnhausen", "preview": True}).json
        self.assertEqual((True, von, nach, ["gov"]), (v["merge"], v["location"]["from"], v["location"]["to"], v["location"]["conflicts"]), v)
        a = s.post("PlaceRename", "testbaum", {"from": "Bieber, Offenbach am Main", "to": "Bieber, Gelnhausen"}).json
        self.assertEqual(True, a["ok"], a)
        b = s.get("Place", "testbaum", name="Bieber, Gelnhausen").json
        self.assertEqual((nach, ["I4"], ["F2"]), (b["location"]["xref"], [p["xref"] for p in b["individuals"]], [f["xref"] for f in b["families"]]))
        self.assertIn("Dorf im Kinzigtal", b["location"]["notes"], "Notiz des Ziels bleibt")
        self.assertEqual([], umgebung.sql("SELECT o_id FROM wt_other WHERE o_id = ?", von), "der alte _LOC ist weg")
        self.assertIn("3 _LOC @" + nach + "@", umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = 'I4'")[0][0])
        # Fehler und Rechte
        self.assertEqual("not-editable", U.sitzung("mitglied").post("PlaceRename", "testbaum", {"from": "Offenbach am Main", "to": "X"}).json["error"])
        self.assertEqual("not-found", U.sitzung("bearbeiter").post("PlaceRename", "testbaum", {"from": "Markerkonfidenzort", "to": "X"}).json["error"])
        self.assertEqual("name-missing", s.post("PlaceRename", "testbaum", {"from": "Offenbach am Main", "to": " , "}).json["error"])

class Spitznamen(unittest.TestCase):
    """1.18.2: Spitzname im Namen behaelt die Anfuehrungszeichen, "2 NICK" kommt hinter die Vornamen."""

    def test_spitznamen(self):
        g = U.sitzung()
        name = lambda x: g.get("Individual", "testbaum", xref=x).json["person"]["name"]
        self.assertEqual('Johannes "Jan" de Vries', name("I20"))
        self.assertEqual('Pieter "Piet" Bakker', name("I21"))
        self.assertEqual('… "Klaas" Smit', name("I22"), "ohne Vornamen hinter den Auslassungspunkten")
        treffer = g.get("Individuals", "testbaum", q="Bakker").json["data"]
        self.assertEqual(['Pieter "Piet" Bakker'], [p["name"] for p in treffer])

    def test_suche_nach_spitzname(self):
        """Suche findet den Spitznamen auch, wenn er nur als 2 NICK unter dem Namen steht (App-Issue #24)."""
        g = U.sitzung()
        namen = lambda q: [p["name"] for p in g.get("Individuals", "testbaum", q=q).json["data"]]
        self.assertEqual(['Pieter "Piet" Bakker'], namen("Piet"), "nur als NICK")
        self.assertEqual(['… "Klaas" Smit'], namen("Klaas"), "NICK ohne Vornamen")
        self.assertEqual(['Pieter "Piet" Bakker'], namen("Piet Bakker"), "Spitzname und Familienname gemischt")
        self.assertEqual(['Johannes "Jan" de Vries'], namen("Jan"), "Spitzname im Namen selbst")
        self.assertEqual([], namen("Pieter Klaas"), "Woerter zweier Personen treffen nicht")

class StufeDreissig(unittest.TestCase):
    """Stufe 30: Merkliste in den Favoriten, Forschungsaufgaben (_TODO), Reihenfolge, Aenderungsverlauf."""

    def test_merkliste_in_favoriten(self):
        m = U.sitzung("mitglied")
        uid = umgebung.sql("SELECT user_id FROM wt_user WHERE user_name = 'mitglied'")[0][0]
        gid = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        umgebung.sql("DELETE FROM wt_favorite WHERE gedcom_id = ? AND user_id = ?", gid, uid)
        # Alte Einstellung (bis Stufe 29) wird einmalig uebernommen
        umgebung.sql("INSERT OR REPLACE INTO wt_user_gedcom_setting (user_id, gedcom_id, setting_name, setting_value) VALUES (?, ?, 'api4webtrees_bookmarks', 'I1,I2')", uid, gid)
        b = m.get("Bookmarks", "testbaum").json
        self.assertEqual(["I1", "I2"], [p["xref"] for p in b["data"]], b)
        self.assertEqual("", umgebung.sql("SELECT setting_value FROM wt_user_gedcom_setting WHERE user_id = ? AND gedcom_id = ? AND setting_name = 'api4webtrees_bookmarks'", uid, gid)[0][0], "Einstellung geleert")
        self.assertEqual(2, umgebung.sql("SELECT COUNT(*) FROM wt_favorite WHERE gedcom_id = ? AND user_id = ? AND favorite_type = 'INDI'", gid, uid)[0][0])
        # Hinzufuegen mit Notiz, Entfernen
        b = m.post("Bookmarks", "testbaum", {"xref": "I4", "add": True, "note": "Taufe pruefen"}).json
        self.assertEqual(("I4", "Taufe pruefen"), (b["data"][-1]["xref"], b["data"][-1]["note"]))
        b = m.post("Bookmarks", "testbaum", {"xref": "I1", "add": False}).json
        self.assertEqual(["I2", "I4"], [p["xref"] for p in b["data"]])
        # Favoriten des Stammbaums: nur Verwalter
        self.assertEqual("not-manager", m.post("Bookmarks", "testbaum", {"xref": "I1", "add": True, "forTree": True}).json["error"])
        v = U.sitzung("verwalter")
        b = v.post("Bookmarks", "testbaum", {"xref": "I1", "add": True, "forTree": True, "note": "Stammvater"}).json
        self.assertEqual([("I1", "Stammvater")], [(p["xref"], p["note"]) for p in b["treeFavorites"]])
        self.assertEqual(["I1"], [p["xref"] for p in m.get("Bookmarks", "testbaum").json["treeFavorites"]], "Mitglied sieht die Stammbaum-Favoriten")
        v.post("Bookmarks", "testbaum", {"xref": "I1", "add": False, "forTree": True})
        self.assertEqual("not-logged-in", U.sitzung().get("Bookmarks", "testbaum").json["error"])

    def test_aufgaben(self):
        s = U.sitzung("admin")
        a = s.post("Task", "testbaum", {"text": "Taufe in Offenbach suchen", "note": "Kirchenbuch\nzweite Zeile"}, xref="I4").json
        self.assertEqual((True, False), (a["ok"], a["pending"]), a)
        t = s.get("Tasks", "testbaum").json
        meine = [x for x in t["tasks"] if x["record"] == "I4"]
        self.assertEqual(1, len(meine), t)
        self.assertEqual(("Taufe in Offenbach suchen", "admin", "Kirchenbuch\nzweite Zeile", a["factId"]), (meine[0]["text"], meine[0]["user"], meine[0]["note"], meine[0]["factId"]))
        self.assertIsNotNone(meine[0]["date"], "ohne Datum wird heute eingetragen")
        self.assertEqual(1, len(s.get("Individual", "testbaum", xref="I4").json["tasks"]), "auch in der Personenantwort")
        self.assertEqual(0, len([f for f in s.get("Individual", "testbaum", xref="I4").json["facts"] if f["tag"] == "_TODO"]), "nicht in den Ereignissen")
        # Aendern mit Wiedervorlage in der Zukunft: faellt aus ?open=1 heraus
        b = s.post("Task", "testbaum", {"factId": a["factId"], "text": "Taufe suchen", "date": "1 JAN 2099"}, xref="I4").json
        self.assertEqual(True, b["ok"], b)
        self.assertEqual([], [x for x in s.get("Tasks", "testbaum", open=1).json["tasks"] if x["record"] == "I4"])
        self.assertEqual(["Taufe suchen"], [x["text"] for x in s.get("Tasks", "testbaum").json["tasks"] if x["record"] == "I4"])
        # Fehler, dann erledigt = geloescht
        self.assertEqual("text-missing", s.post("Task", "testbaum", {"text": "  "}, xref="I4").json["error"])
        self.assertEqual("not-editable", U.sitzung("mitglied").post("Task", "testbaum", {"text": "x"}, xref="I4").json["error"])
        self.assertEqual(True, s.post("DeleteFact", "testbaum", {"factId": b["factId"]}, xref="I4").json["ok"])
        self.assertEqual([], [x for x in s.get("Tasks", "testbaum").json["tasks"] if x["record"] == "I4"])
        # Bearbeiter ohne Sofortfreigabe: ausstehend
        e = U.sitzung("bearbeiter").post("Task", "testbaum", {"text": "Wartet"}, xref="I4").json
        try:
            self.assertEqual(True, e["pending"], e)
        finally:
            s.post("Reject", "testbaum", {}, xref="I4")

    def test_verwandtschaft_umwege(self):
        """recursion (Stufe 54): ohne Angabe wie bisher, begrenzt durch die Einstellung des Baums."""
        s = U.sitzung("admin")
        ohne = s.get("Relationship", "testbaum", xref1="I3", xref2="I5").json
        self.assertEqual((0, 99, False), (ohne["recursion"], ohne["maxRecursion"], ohne["more"]), ohne)
        self.assertEqual(1, len(ohne["paths"]))
        mit = s.get("Relationship", "testbaum", xref1="I3", xref2="I5", recursion=99).json
        self.assertEqual((99, 99), (mit["recursion"], mit["maxRecursion"]))
        # Der Testbaum hat keine zweite Verbindung: auch mit Umwegen bleibt es bei dem einen Weg.
        self.assertEqual(ohne["paths"], mit["paths"])
        self.assertEqual(0, s.get("Relationship", "testbaum", xref1="I3", xref2="I5", recursion="x").json["recursion"], "keine Zahl: wie ohne Angabe")
        self.assertEqual(0, s.get("Relationship", "testbaum", xref1="I3", xref2="I5", recursion=-3).json["recursion"])
        umgebung.wt("tree-setting", "testbaum", "RELATIONSHIP_RECURSION", "1")
        try:
            r = s.get("Relationship", "testbaum", xref1="I3", xref2="I5", recursion=99).json
            self.assertEqual((1, 1), (r["recursion"], r["maxRecursion"]), "die Einstellung des Baums begrenzt")
        finally:
            umgebung.wt("tree-setting", "testbaum", "RELATIONSHIP_RECURSION", "99")

    def test_familienliste(self):
        """Families (Stufe 56): alle Familien oder die eines Familiennamens, mit Partnern, Heirat und Kinderzahl."""
        s = U.sitzung("admin")
        alle = s.get("Families", "testbaum").json
        self.assertEqual((1, None), (alle["page"], alle["nextPage"]))
        nach = {f["xref"]: f for f in alle["data"]}
        self.assertTrue({"F1", "F2"} <= set(nach), list(nach))
        f1 = nach["F1"]
        self.assertEqual(("I1", "I2", 1828, 2), (f1["husband"]["xref"], f1["wife"]["xref"], f1["marriage"]["date"]["year"], f1["childrenCount"]))
        self.assertTrue(f1["marriage"]["date"]["jd"] > 0 and f1["husband"]["birth"]["date"]["jd"] > 0, "fuer das Alter bei der Heirat")
        self.assertEqual(("I4", None), (nach["F2"]["husband"]["xref"], nach["F2"]["wife"]))
        offen = [f["xref"] for f in s.get("Families", "testbaum", surname="Offen").json["data"]]
        self.assertTrue({"F1", "F2"} <= set(offen), offen)
        self.assertEqual([], s.get("Families", "testbaum", surname="Gibtesnicht").json["data"])
        self.assertEqual([], s.get("Families", "testbaum", page=99).json["data"])
        # I3 (Markerlebend) ist Kind in F2, nicht Partner: unter seinem Namen steht keine Familie
        self.assertNotIn("F2", [f["xref"] for f in s.get("Families", "testbaum", surname="Markerlebend").json["data"]])
        # Besucher: hoechstens, was der Admin sieht, und das vertrauliche Kind I5 zaehlt nicht mit
        gast = {f["xref"]: f for f in U.sitzung().get("Families", "testbaum").json["data"]}
        self.assertTrue(set(gast) <= set(nach))
        if "F1" in gast:
            self.assertEqual(1, gast["F1"]["childrenCount"], "I5 ist vertraulich")

    def test_statistik(self):
        """Statistics (Stufe 59): die Zahlen des Diagramms Statistik, gezaehlt wie im Kern."""
        s = U.sitzung("admin")
        st = s.get("Statistics", "testbaum").json
        p = st["individuals"]
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        zahl = lambda sql: umgebung.sql(sql, baum)[0][0]  # noqa: E731
        self.assertEqual(zahl("SELECT COUNT(*) FROM wt_individuals WHERE i_file = ?"), p["total"])
        self.assertEqual(p["total"], p["males"] + p["females"] + p["unknown"])
        self.assertEqual(p["total"], p["living"] + p["deceased"])
        self.assertEqual(zahl("SELECT COUNT(*) FROM wt_individuals WHERE i_file = ? AND i_sex = 'M'"), p["males"])
        self.assertTrue(p["males"] >= 3 and p["living"] >= 1 and p["deceased"] >= 3, p)
        f = st["families"]
        self.assertEqual(zahl("SELECT COUNT(*) FROM wt_families WHERE f_file = ?"), f["total"])
        self.assertTrue(0 <= f["withoutChildren"] <= f["total"] and f["averageChildren"] > 0, f)
        e = st["events"]
        self.assertTrue(e["births"] >= 5 and e["deaths"] >= 3 and e["marriages"] >= 2, e)
        jh = {x["century"]: x for x in e["birthsByCentury"]}
        self.assertTrue({18, 19, 20} <= set(jh), jh)  # I1 1800, I4 1830, I3 1990
        self.assertTrue(all(x["label"] and x["count"] > 0 for x in e["birthsByCentury"]), e["birthsByCentury"])
        self.assertTrue(sum(x["count"] for x in e["birthsByCentury"]) <= e["births"])
        self.assertEqual(sorted(jh), [x["century"] for x in e["birthsByCentury"]], "aufsteigend")
        r = st["records"]
        self.assertEqual(r["total"], p["total"] + f["total"] + r["sources"] + r["notes"] + r["repositories"] + r["media"])
        self.assertEqual(zahl("SELECT COUNT(*) FROM wt_sources WHERE s_file = ?"), r["sources"])
        # Besucher: dieselben Zahlen wie der Admin - gezaehlt wird wie im Kern der ganze Baum
        self.assertEqual(st, U.sitzung().get("Statistics", "testbaum").json)
        # Diagramm abgeschaltet: keine Zahlen
        umgebung.sql("INSERT INTO wt_module (module_name, status) VALUES ('statistics_chart', 'disabled') "
                     "ON CONFLICT (module_name) DO UPDATE SET status = 'disabled'")
        try:
            self.assertEqual("chart-disabled", U.sitzung("admin").get("Statistics", "testbaum").json["error"])
        finally:
            umgebung.sql("UPDATE wt_module SET status = 'enabled' WHERE module_name = 'statistics_chart'")
        self.assertEqual(st, U.sitzung("admin").get("Statistics", "testbaum").json)

    def _kernseite(self, s, teil):
        """Der Reiter der Statistik-Seite des Kerns als Text (ohne HTML), fuer den Vergleich."""
        import html
        import re
        a = s._senden(urllib.request.Request(s.url(f"/module/statistics_chart/{teil}/testbaum")))
        self.assertEqual(200, a.status, a)
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", a.text)))

    def test_statistik_personen(self):
        """Statistics?part=individuals (Stufe 61): Lebensalter, Aelteste, Vornamen - wie der Reiter Personen des Kerns."""
        s = U.sitzung("admin")
        st = s.get("Statistics", "testbaum", part="individuals").json
        self.assertEqual("individuals", st["part"])
        kern = self._kernseite(s, "Individuals")
        leben = st["lifespan"]
        self.assertTrue(leben["average"]["all"]["days"] > 0 and leben["average"]["males"]["days"] > 0, leben)
        self.assertEqual(leben["average"]["all"]["years"], int(leben["average"]["all"]["days"] / 365.25))
        for teil in ("all", "males", "females"):
            self.assertIn(leben["average"][teil]["age"], kern, teil)
        self.assertTrue(leben["byCentury"] and all(x["label"] and x["century"] for x in leben["byCentury"]), leben)
        self.assertEqual(sorted(x["century"] for x in leben["byCentury"]), [x["century"] for x in leben["byCentury"]])
        for geschlecht, buchstabe in (("males", "M"), ("females", "F")):
            liste = st["oldest"][geschlecht]
            self.assertTrue(liste, geschlecht)
            self.assertEqual(sorted((x["days"] for x in liste), reverse=True), [x["days"] for x in liste])
            self.assertTrue(all(x["person"]["sex"] == buchstabe for x in liste), liste)
            for x in liste:
                self.assertIn(x["age"], kern)
                self.assertIn(x["person"]["name"], kern)
        self.assertIn("I1", [x["person"]["xref"] for x in st["oldest"]["males"]], "Theodor 1800-1870")
        # die aeltesten Lebenden: wie im Kern erst ab Mitglied
        lebend = st["oldestLiving"]
        self.assertIn("I3", [x["person"]["xref"] for x in lebend["males"]], "Lebhart, geboren 1990")
        self.assertTrue(all(x["days"] > 0 and x["age"] for x in lebend["males"]), lebend)
        gast = U.sitzung().get("Statistics", "testbaum", part="individuals").json
        self.assertIsNone(gast["oldestLiving"])
        self.assertEqual(st["lifespan"], gast["lifespan"])
        self.assertEqual(st["names"], gast["names"])
        # Namen
        n = st["names"]
        self.assertTrue(n["surnames"] >= 3 and n["givenNames"] >= 5, n)
        alle = n["commonGiven"]["all"]
        self.assertTrue(0 < len(alle) <= 10 and all(x["name"] and x["count"] >= 1 for x in alle), alle)
        self.assertEqual(sorted((x["count"] for x in alle), reverse=True), [x["count"] for x in alle])
        self.assertIn("Anna", [x["name"] for x in n["commonGiven"]["females"]])
        self.assertNotIn("Anna", [x["name"] for x in n["commonGiven"]["males"]])
        # erstes und letztes Ereignis
        e = st["events"]
        self.assertEqual(("BIRT", "DEAT"), (e["firstBirth"]["tag"], e["lastDeath"]["tag"]))
        self.assertTrue(e["firstBirth"]["year"] <= 1800 <= e["lastBirth"]["year"], e)
        self.assertTrue(e["firstBirth"]["date"] and e["firstBirth"]["label"], e)
        self.assertIsNotNone(e["firstBirth"]["person"])
        self.assertIsNone(e["firstBirth"]["family"])
        self.assertEqual("I3", e["lastBirth"]["person"]["xref"], "Lebhart, geboren 1990")
        # der Besucher sieht den Lebenden nicht: Jahr ja (wie im Kern), Person nein
        self.assertEqual(e["lastBirth"]["year"], gast["events"]["lastBirth"]["year"])
        self.assertIsNone(gast["events"]["lastBirth"]["person"])

    def test_statistik_familien(self):
        """Statistics?part=families (Stufe 61): Heiratsalter, Alter der Eltern, Kinder - wie der Reiter Familien des Kerns."""
        s = U.sitzung("admin")
        st = s.get("Statistics", "testbaum", part="families").json
        kern = self._kernseite(s, "Families")
        e = st["events"]
        self.assertEqual("MARR", e["firstMarriage"]["tag"])
        self.assertTrue(e["firstMarriage"]["year"] <= 1828 and e["lastMarriage"]["year"] >= 1855, e)
        self.assertIsNotNone(e["firstMarriage"]["family"])
        self.assertIsNone(e["firstMarriage"]["person"])
        self.assertIsInstance(e["divorcesByCentury"], list)
        h = st["marriageAge"]
        for schluessel, buchstabe in (("youngestMale", "M"), ("oldestMale", "M"), ("youngestFemale", "F"), ("oldestFemale", "F")):
            x = h[schluessel]
            self.assertTrue(x["days"] > 0 and x["years"] == int(x["days"] / 365.25), x)
            self.assertEqual(buchstabe, x["person"]["sex"], schluessel)
            self.assertIn(x["person"]["xref"], (x["family"]["husband"] or {}).get("xref", "") + " " + (x["family"]["wife"] or {}).get("xref", ""))
            self.assertIn(x["age"], kern, schluessel)       # das Alter, wie es der Kern auf der Seite nennt
            self.assertIn(x["family"]["name"], kern, schluessel)
        self.assertTrue(h["youngestMale"]["days"] <= h["oldestMale"]["days"], h)
        self.assertTrue(h["byCentury"] and all(x["label"] and x["males"] >= 0 for x in h["byCentury"]), h)
        k = st["children"]
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        self.assertEqual(umgebung.sql("SELECT COUNT(*) FROM wt_families WHERE f_file = ?", baum)[0][0],
                         sum(x["families"] for x in k["distribution"]))
        self.assertEqual(sorted(x["children"] for x in k["distribution"]), [x["children"] for x in k["distribution"]])
        self.assertTrue(k["byCentury"] and all(x["label"] for x in k["byCentury"]), k)
        self.assertTrue(k["largestFamilies"], k)
        self.assertEqual(sorted((x["children"] for x in k["largestFamilies"]), reverse=True), [x["children"] for x in k["largestFamilies"]])
        self.assertTrue(all(x["family"]["xref"] for x in k["largestFamilies"]))
        self.assertNotIn("parentAge", st)
        self.assertNotIn("siblingGaps", k)
        # Besucher: F2 hat ein lebendes Kind - was der Besucher nicht sehen darf, wird nicht genannt
        gast = U.sitzung().get("Statistics", "testbaum", part="families").json
        self.assertEqual(st["marriageAge"]["byCentury"], gast["marriageAge"]["byCentury"])
        self.assertEqual(st["children"]["distribution"], gast["children"]["distribution"])

    def test_statistik_sonstiges(self):
        """Statistics?part=other (Stufe 61): Ereignisse, Medien, Quellen, Orte - wie der Reiter Sonstiges des Kerns."""
        s = U.sitzung("admin")
        st = s.get("Statistics", "testbaum", part="other").json
        kern = self._kernseite(s, "Other")
        e = st["events"]
        self.assertTrue(e["total"] >= 10, e)
        self.assertTrue(e["first"]["year"] <= 1800 and e["last"]["year"] >= 1990, e)
        self.assertTrue(e["first"]["label"] and e["first"]["tag"], e)
        self.assertIn(e["first"]["label"], kern)
        self.assertIsInstance(st["mediaByType"], list)
        self.assertTrue(all(x["label"] and x["count"] > 0 for x in st["mediaByType"]), st["mediaByType"])
        q = st["withSources"]
        self.assertTrue(q["individuals"] >= 1 and q["families"] >= 0, q)
        o = st["places"]
        self.assertTrue(o["births"] and o["countries"], o)
        for liste in o.values():
            self.assertTrue(len(liste) <= 10)
            self.assertEqual(sorted((x["count"] for x in liste), reverse=True), [x["count"] for x in liste])
            for x in liste:
                self.assertTrue(x["name"] and x["short"] and x["count"] > 0, x)
                self.assertIn(x["short"], kern)
        # Besucher: dieselben Zahlen und Orte wie auf der Seite des Kerns, die ebenfalls den ganzen Baum zaehlt
        g = U.sitzung()
        gast = g.get("Statistics", "testbaum", part="other").json
        self.assertEqual(st["places"], gast["places"])
        kern_gast = self._kernseite(g, "Other")
        for liste in gast["places"].values():
            for x in liste:
                self.assertIn(x["short"], kern_gast)
        # unbekannter Teil
        self.assertEqual("invalid-value", s.get("Statistics", "testbaum", part="alles").json["error"])

    def test_koordinaten_am_ereignis_in_der_kurzform(self):
        """Stufe 61: steht 3 MAP am Geburtsereignis, traegt auch die Kurzform diese Koordinaten (Karte der Vorfahren)."""
        s = U.sitzung("admin")
        a = s.post("Fact", "testbaum", {"gedcom": "1 BIRT\n2 DATE 1850\n2 PLAC Kartendorf\n3 MAP\n4 LATI N12.5\n4 LONG E34.25"}, xref="I21")
        self.assertEqual(True, a.json["ok"], a)
        try:
            ort = s.get("Pedigree", "testbaum", xref="I21", generations=1).json["ancestors"][0]["person"]["birth"]["place"]
            self.assertEqual(("Kartendorf", 12.5, 34.25), (ort["name"], ort["lat"], ort["lng"]))
        finally:
            fakt = next(f for f in s.get("Individual", "testbaum", xref="I21").json["facts"] if f["tag"] == "BIRT")
            self.assertEqual(True, s.post("DeleteFact", "testbaum", {"factId": fakt["id"]}, xref="I21").json["ok"])

    def test_ort_mit_komma_am_ende(self):
        """Ein Ort, der in der Datei mit Komma endet ("Kommaheim, Offenbach,", so schreiben ihn manche Programme): webtrees
        legt ihn ohne das Komma ab, Place findet ihn unter diesem Namen mit seinem Ereignis (vorher not-found)."""
        s = U.sitzung("admin")
        a = s.post("Fact", "testbaum", {"gedcom": "1 DEAT\n2 DATE 1901\n2 PLAC , Kommaheim, Offenbach,"}, xref="I21")
        self.assertEqual(True, a.json["ok"], a)
        try:
            fakt = next(f for f in s.get("Individual", "testbaum", xref="I21").json["facts"] if f["tag"] == "DEAT")
            self.assertEqual("Kommaheim, Offenbach", fakt["place"]["name"])
            o = s.get("Place", "testbaum", name="Kommaheim, Offenbach")
            self.assertEqual(True, o.json.get("ok", True), o.json)
            self.assertEqual(1, o.json["events"], o.json)
        finally:
            fakt = next(f for f in s.get("Individual", "testbaum", xref="I21").json["facts"] if f["tag"] == "DEAT")
            self.assertEqual(True, s.post("DeleteFact", "testbaum", {"factId": fakt["id"]}, xref="I21").json["ok"])

    def test_suche_allgemein(self):
        """Search (Stufe 61), allgemeine Suche: Personen und Familien, auf Wunsch Quellen, Archive, Notizen, Orte."""
        s = U.sitzung("admin")
        a = s.get("Search", "testbaum", q="Offen").json
        self.assertEqual(("general", "Offen", ["individuals", "families"]), (a["mode"], a["query"], a["in"]))
        self.assertTrue({"I1", "I2", "I4"} <= {p["xref"] for p in a["individuals"]}, a["individuals"])
        self.assertIn("F1", [f["xref"] for f in a["families"]])
        f1 = next(f for f in a["families"] if f["xref"] == "F1")
        self.assertEqual(({"xref": "I1", "name": "Theodor Offen"}, "I2"), (f1["husband"], f1["wife"]["xref"]), "Partner nur mit Kennung und Name")
        self.assertEqual({"individuals": False, "families": False}, a["more"])
        self.assertNotIn("sources", a)
        q = s.get("Search", "testbaum", q="Kirchenbuch", **{"in": "sources,repositories,notes,locations"}).json
        self.assertEqual(["S1"], [x["xref"] for x in q["sources"]])
        self.assertEqual("Kirchenbuch Offenbach", q["sources"][0]["title"])
        self.assertNotIn("individuals", q)
        # Worte in Anfuehrungszeichen bleiben zusammen
        self.assertEqual(["S1"], [x["xref"] for x in s.get("Search", "testbaum", q='"Kirchenbuch Offenbach"', **{"in": "sources"}).json["sources"]])
        self.assertEqual([], s.get("Search", "testbaum", q='"Offenbach Kirchenbuch"', **{"in": "sources"}).json["sources"])
        # Orts-Datensaetze (_LOC)
        orte = s.get("Search", "testbaum", q="Offenbach", **{"in": "locations"}).json["locations"]
        self.assertTrue(orte and all(o["xref"].startswith("L") and o["name"] for o in orte), orte)
        # ohne Suchwort: leer; unbekannte Art: Fehler
        leer = s.get("Search", "testbaum", q="").json
        self.assertEqual(([], []), (leer["individuals"], leer["families"]))
        self.assertEqual("invalid-value", s.get("Search", "testbaum", q="Offen", **{"in": "alles"}).json["error"])
        self.assertEqual("invalid-value", s.get("Search", "testbaum", mode="genau").json["error"])
        # Besucher: die vertrauliche Quelle S2 und der Lebende I3 werden nicht gefunden
        g = U.sitzung()
        self.assertEqual([], g.get("Search", "testbaum", q=KONFIDENZ, **{"in": "individuals,families,sources,notes"}).json["sources"])
        # S1 traegt das Wort im vertraulichen Abschnitt DATA (Stufe 68), S2 im Titel
        self.assertEqual(["S1", "S2"], [x["xref"] for x in s.get("Search", "testbaum", q=KONFIDENZ, **{"in": "sources"}).json["sources"]])
        self.assertEqual([], g.get("Search", "testbaum", q=LEBEND).json["individuals"])
        self.assertEqual(["I3"], [p["xref"] for p in s.get("Search", "testbaum", q=LEBEND).json["individuals"]])
        # ... und stehen fuer Besucher im Suchprotokoll des Kerns
        self.assertTrue(umgebung.sql("SELECT COUNT(*) FROM wt_log WHERE log_type = 'search' AND log_message LIKE ?", "General: " + LEBEND + "%")[0][0] >= 1)

    def test_suche_phonetisch(self):
        """Search?mode=phonetic (Stufe 61): Vorname, Familienname, Ort nach Russell oder Daitch-Mokotoff."""
        s = U.sitzung("admin")
        a = s.get("Search", "testbaum", mode="phonetic", lastname="Ofen").json
        self.assertEqual(("phonetic", "Russell"), (a["mode"], a["soundex"]))
        self.assertTrue({"I1", "I2", "I4"} <= {p["xref"] for p in a["individuals"]}, a)
        self.assertEqual((len(a["individuals"]), False), (a["total"], a["more"]))
        self.assertEqual(sorted(p["sortName"] for p in a["individuals"]), [p["sortName"] for p in a["individuals"]])
        d = s.get("Search", "testbaum", mode="phonetic", lastname="Ofen", firstname="Theodor", soundex="DaitchM").json
        self.assertEqual(["I1"], [p["xref"] for p in d["individuals"]])
        self.assertEqual([], s.get("Search", "testbaum", mode="phonetic", lastname="Zzyzx").json["individuals"])
        self.assertEqual([], s.get("Search", "testbaum", mode="phonetic").json["individuals"])
        self.assertEqual("invalid-value", s.get("Search", "testbaum", mode="phonetic", lastname="Ofen", soundex="Koeln").json["error"])
        # Besucher: der Lebende fehlt
        # (ueber den Ort: der Namensindex des Testbaums kennt den Lebenden nicht, er wurde ohne Anmeldung eingespielt)
        self.assertIn("I3", [p["xref"] for p in s.get("Search", "testbaum", mode="phonetic", place="Markerlebendort").json["individuals"]])
        self.assertEqual([], U.sitzung().get("Search", "testbaum", mode="phonetic", place="Markerlebendort").json["individuals"])

    def test_suche_erweitert(self):
        """Search?mode=advanced (Stufe 61): Felder und Zusaetze wie die Seite des Kerns; mode=fields nennt die Felder."""
        s = U.sitzung("admin")
        suche = lambda sitzung=s, **p: sitzung.get("Search", "testbaum", mode="advanced", **p).json  # noqa: E731
        xrefs = lambda antwort: [p["xref"] for p in antwort["individuals"]]  # noqa: E731
        self.assertTrue({"I1", "I2", "I4"} <= set(xrefs(suche(**{"fields[INDI:NAME:SURN]": "Offen"}))))
        self.assertEqual([], xrefs(suche(**{"fields[INDI:NAME:SURN]": "Off"})), "ohne Zusatz: genau")
        self.assertTrue({"I1", "I2", "I4"} <= set(xrefs(suche(**{"fields[INDI:NAME:SURN]": "Off", "modifiers[INDI:NAME:SURN]": "BEGINS"}))))
        self.assertEqual(["I1"], xrefs(suche(**{"fields[INDI:NAME:SURN]": "Offen", "fields[INDI:NAME:GIVN]": "Theo", "modifiers[INDI:NAME:GIVN]": "BEGINS"})))
        # Datum: genau oder mit Jahren davor und danach (I1 geboren 1 MAR 1800)
        self.assertNotIn("I1", xrefs(suche(**{"fields[INDI:BIRT:DATE]": "1802"})))
        self.assertIn("I1", xrefs(suche(**{"fields[INDI:BIRT:DATE]": "1802", "modifiers[INDI:BIRT:DATE]": "2"})))
        # Ort: der Name, nicht die Nummer der Ortstabelle
        geburtsort = s.get("Individual", "testbaum", xref="I1").json["person"]["birth"]["place"]["name"]
        am_ort = suche(**{"fields[INDI:BIRT:PLAC]": geburtsort})
        self.assertIn("I1", xrefs(am_ort), geburtsort)
        self.assertEqual(am_ort["total"], len(am_ort["individuals"]))
        self.assertEqual([], xrefs(suche(**{"fields[INDI:BIRT:PLAC]": "Gibtesnicht"})))
        # Vater
        self.assertTrue({"I4", "I5"} <= set(xrefs(suche(**{"fields[FATHER:NAME:GIVN]": "Theodor"}))))
        # leer und falsch
        self.assertEqual([], xrefs(suche()))
        self.assertEqual("invalid-value", suche(**{"fields[INDI:GIBTESNICHT]": "x"})["error"])
        self.assertEqual("invalid-value", suche(**{"fields[INDI:NAME:SURN]": "Offen", "modifiers[INDI:NAME:SURN]": "UNGEFAEHR"})["error"])
        self.assertEqual("invalid-value", suche(**{"fields[INDI:BIRT:DATE]": "1800", "modifiers[INDI:BIRT:DATE]": "3"})["error"])
        # Besucher: der Lebende fehlt, der Beruf mit Sperrvermerk findet niemanden
        gast = U.sitzung()
        self.assertEqual(["I3"], xrefs(suche(**{"fields[INDI:BIRT:DATE]": "1990", "modifiers[INDI:BIRT:DATE]": "1"})))
        self.assertEqual([], xrefs(suche(gast, **{"fields[INDI:BIRT:DATE]": "1990", "modifiers[INDI:BIRT:DATE]": "1"})))
        self.assertEqual(["I1"], xrefs(suche(**{"fields[INDI:OCCU]": BERUF})))
        self.assertEqual([], xrefs(suche(gast, **{"fields[INDI:OCCU]": BERUF})))
        # die Felder fuer das Formular
        f = s.get("Search", "testbaum", mode="fields").json
        felder = {x["name"]: x for x in f["fields"]}
        self.assertEqual((True, "name"), (felder["INDI:NAME:SURN"]["default"], felder["INDI:NAME:SURN"]["kind"]))
        self.assertEqual((False, "text"), (felder["INDI:OCCU"]["default"], felder["INDI:OCCU"]["kind"]))
        self.assertEqual(("date", "place"), (felder["INDI:BIRT:DATE"]["kind"], felder["FAM:MARR:PLAC"]["kind"]))
        self.assertTrue(len(felder) > 60 and all(x["label"] for x in f["fields"]), len(felder))
        self.assertEqual(["EXACT", "BEGINS", "CONTAINS", "SDX"], [x["value"] for x in f["nameModifiers"]])
        self.assertEqual(["0", "1", "2", "5", "10", "20"], [x["value"] for x in f["dateModifiers"]])

    def test_einsender(self):
        """Submitters und Submitter (Stufe 61): die Liste Einsender des Kerns und der einzelne Datensatz."""
        s = U.sitzung("admin")
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        self.assertEqual({"total": 0, "submitters": []}, s.get("Submitters", "testbaum").json)
        ged = ("0 @X1@ SUBM\n1 NAME Zacharias Einsender\n1 ADDR Hauptstr. 1\n2 CONT 63065 Offenbach\n1 PHON 069 123\n"
               "1 EMAIL z@example.org\n1 WWW https://example.org\n1 NOTE Hat den Baum 1999 eingesandt")
        umgebung.sql("INSERT INTO wt_other (o_id, o_file, o_type, o_gedcom) VALUES ('X1', ?, 'SUBM', ?)", baum, ged)
        umgebung.sql("INSERT INTO wt_other (o_id, o_file, o_type, o_gedcom) VALUES ('X2', ?, 'SUBM', ?)", baum, "0 @X2@ SUBM\n1 NAME Anton Erster")
        umgebung.sql("INSERT INTO wt_link (l_file, l_from, l_type, l_to) VALUES (?, 'I1', 'SUBM', 'X1'), (?, 'I3', 'SUBM', 'X1'), (?, 'F1', 'SUBM', 'X1')", baum, baum, baum)
        try:
            liste = s.get("Submitters", "testbaum").json
            self.assertEqual((2, ["X2", "X1"]), (liste["total"], [x["xref"] for x in liste["submitters"]]), "nach Namen sortiert")
            self.assertEqual(("Zacharias Einsender", "Hauptstr. 1\n63065 Offenbach"), (liste["submitters"][1]["name"], liste["submitters"][1]["address"]))
            x = s.get("Submitter", "testbaum", xref="X1").json
            self.assertEqual(("Zacharias Einsender", "069 123", "z@example.org", "https://example.org", ["Hat den Baum 1999 eingesandt"]),
                             (x["name"], x["phone"], x["email"], x["www"], x["notes"]))
            self.assertEqual(["I1", "I3"], sorted(p["xref"] for p in x["individuals"]))
            self.assertEqual((["F1"], 0, 0), ([f["xref"] for f in x["families"]], x["moreIndividuals"], x["moreFamilies"]))
            # Einsender haelt webtrees von Haus aus vertraulich (Datenschutz des Baums, SUBM): nur Verwalter sehen sie
            for benutzer in (None, "mitglied"):
                self.assertEqual("private", U.sitzung(benutzer).get("Submitter", "testbaum", xref="X1").json["error"])
                self.assertEqual(0, U.sitzung(benutzer).get("Submitters", "testbaum").json["total"])
            self.assertEqual(2, U.sitzung("verwalter").get("Submitters", "testbaum").json["total"])
            self.assertEqual("not-found", s.get("Submitter", "testbaum", xref="X99").json["error"])
        finally:
            umgebung.sql("DELETE FROM wt_link WHERE l_file = ? AND l_to = 'X1'", baum)
            umgebung.sql("DELETE FROM wt_other WHERE o_file = ? AND o_id IN ('X1', 'X2')", baum)

    def test_geschichten(self):
        """Stories (Stufe 61): die Texte des Moduls Geschichten, als Liste und je Person, nach Freigabe des Moduls."""
        s = U.sitzung("admin")
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        # das Modul ist in webtrees von Haus aus fuer niemanden freigegeben
        self.assertEqual("stories-disabled", s.get("Stories", "testbaum").json["error"])
        self.assertEqual("stories-disabled", s.get("Stories", "testbaum", xref="I1").json["error"])
        for komponente in ("Fisharebest\\Webtrees\\Module\\ModuleTabInterface", "Fisharebest\\Webtrees\\Module\\ModuleMenuInterface"):
            umgebung.sql("INSERT INTO wt_module_privacy (module_name, gedcom_id, interface, access_level) VALUES ('stories', ?, ?, 2)", baum, komponente)
        self.assertEqual({"total": 0, "stories": []}, s.get("Stories", "testbaum").json)
        nummern = []
        for xref, titel, text, sprachen in (("I1", "Theodors Reise", "<p>Er ging 1820 nach <b>Bieber</b>.</p>", ""),
                                            ("I1", "Only English", "<p>English text</p>", "en-GB,en-US"),
                                            ("I3", "Lebharts Geschichte", "<p>Markerlebend-Geschichte</p>", "de")):
            umgebung.sql("INSERT INTO wt_block (gedcom_id, xref, block_order, module_name) VALUES (?, ?, 0, 'stories')", baum, xref)
            nr = umgebung.sql("SELECT MAX(block_id) FROM wt_block")[0][0]
            nummern.append(nr)
            for name, wert in (("title", titel), ("story_body", text), ("languages", sprachen)):
                umgebung.sql("INSERT INTO wt_block_setting (block_id, setting_name, setting_value) VALUES (?, ?, ?)", nr, name, wert)
        try:
            liste = s.get("Stories", "testbaum").json
            self.assertEqual([("Theodors Reise", "I1"), ("Lebharts Geschichte", "I3")], [(g["title"], g["person"]["xref"]) for g in liste["stories"]],
                             "die englische Geschichte gehoert nicht zur Sprache der Anfrage")
            self.assertNotIn("body", liste["stories"][0])
            self.assertNotIn("person", s.get("Stories", "testbaum", xref="I1").json["stories"][0])
            eine = s.get("Stories", "testbaum", xref="I1").json
            self.assertEqual((1, "Theodors Reise", "<p>Er ging 1820 nach <b>Bieber</b>.</p>", []),
                             (eine["total"], eine["stories"][0]["title"], eine["stories"][0]["body"], eine["stories"][0]["languages"]))
            self.assertEqual(nummern[0], eine["stories"][0]["id"])
            self.assertEqual([], s.get("Stories", "testbaum", xref="I2").json["stories"])
            # Besucher: die Geschichte des Lebenden bleibt verborgen
            g = U.sitzung()
            self.assertEqual(["Theodors Reise"], [x["title"] for x in g.get("Stories", "testbaum").json["stories"]])
            self.assertEqual(["Theodors Reise"], [x["title"] for x in g.get("Stories", "testbaum", xref="I1").json["stories"]])
            self.assertEqual("private", g.get("Stories", "testbaum", xref="I3").json["error"])
        finally:
            umgebung.sql("DELETE FROM wt_module_privacy WHERE module_name = 'stories' AND gedcom_id = ?", baum)
            for nr in nummern:
                umgebung.sql("DELETE FROM wt_block_setting WHERE block_id = ?", nr)
                umgebung.sql("DELETE FROM wt_block WHERE block_id = ?", nr)

    def test_historische_ereignisse(self):
        """Individual.historicEvents (Stufe 61): was die Module Historische Ereignisse in den Lebenslauf mischen."""
        s = U.sitzung("admin")
        self.assertEqual([], s.get("Individual", "testbaum", xref="I1").json["historicEvents"])
        umgebung.sql("INSERT INTO wt_module (module_name, status) VALUES ('austrian-history', 'enabled') "
                     "ON CONFLICT (module_name) DO UPDATE SET status = 'enabled'")
        try:
            e = s.get("Individual", "testbaum", xref="I1").json["historicEvents"]   # Theodor, 1800-1870
            self.assertTrue(e, "Kaisertum 1804, Wiener Kongress 1814, Revolution 1848")
            jahre = [x["date"]["year"] for x in e]
            self.assertEqual(sorted(jahre), jahre)
            self.assertTrue(all(1800 <= j <= 1870 for j in jahre), jahre)
            kongress = next(x for x in e if x["date"]["year"] == 1814)
            self.assertEqual(("EVEN", "Beginn des Wiener Kongresses", "Österreichische Geschichte"), (kongress["tag"], kongress["value"], kongress["type"]))
            self.assertTrue(kongress["label"] and kongress["source"], kongress)
            # eine Person, die der Besucher nicht sehen darf, bekommt auch keine historischen Ereignisse
            self.assertNotIn("historicEvents", U.sitzung().get("Individual", "testbaum", xref="I3").json)
        finally:
            umgebung.sql("UPDATE wt_module SET status = 'disabled' WHERE module_name = 'austrian-history'")

    def test_berichte(self):
        """Reports (Stufe 61): die freigegebenen Berichte mit ihren Eingaben, wie die Seite Bericht einrichten."""
        s = U.sitzung("admin")
        a = s.get("Reports", "testbaum").json
        berichte = {b["name"]: b for b in a["reports"]}
        self.assertEqual(a["total"], len(a["reports"]))
        self.assertEqual((["PDF", "HTML"], ["view", "download"]), (a["formats"], a["destinations"]))
        self.assertTrue({"ahnentafel_report", "pedigree_report", "family_group_report", "individual_report"} <= set(berichte), sorted(berichte))
        self.assertEqual("Änderungen", a["reports"][0]["title"], "nach Titel sortiert, mit den Sprachregeln von webtrees")
        ahnen = berichte["ahnentafel_report"]
        self.assertTrue(ahnen["title"] and ahnen["description"] and "report-run" in ahnen["runUrl"] and "ahnentafel_report" in ahnen["runUrl"], ahnen)
        eingaben = {e["name"]: e for e in ahnen["inputs"]}
        self.assertEqual(("INDI", "text"), (eingaben["pid"]["lookup"], eingaben["pid"]["type"]))
        self.assertTrue(all(e["name"] and e["label"] for e in ahnen["inputs"]), ahnen["inputs"])
        auswahl = [e for e in ahnen["inputs"] if e["type"] == "select"]
        self.assertTrue(auswahl and all(e["options"] and all(o["value"] != "" and o["label"] for o in e["options"]) for e in auswahl), auswahl)
        self.assertTrue(any(e["type"] == "checkbox" for b in a["reports"] for e in b["inputs"]))
        # die Eingaben stehen so auf der Seite des Kerns
        seite = s._senden(urllib.request.Request(s.url("/tree/testbaum/report/ahnentafel_report"))).text
        for e in ahnen["inputs"]:
            self.assertIn(f'vars[{e["name"]}]', seite)
        # der Kern erzeugt den Bericht aus genau diesen Eingaben
        werte = {f'vars[{e["name"]}]': "I1" if e["lookup"] == "INDI" else (e["default"] or (e["options"][0]["value"] if e["options"] else "")) for e in ahnen["inputs"]}
        lauf = s._senden(urllib.request.Request(s.url("/tree/testbaum/report-run/ahnentafel_report", format="HTML", destination="view", **werte)))
        self.assertEqual(200, lauf.status, lauf)
        self.assertIn("Theodor", lauf.text)
        # Besucher: der Aenderungsbericht ist in webtrees Mitgliedern vorbehalten
        gast = {b["name"] for b in U.sitzung().get("Reports", "testbaum").json["reports"]}
        self.assertTrue(gast < set(berichte) and "change_report" not in gast and "change_report" in berichte, gast)
        # ein abgeschalteter Bericht fehlt
        umgebung.sql("UPDATE wt_module SET status = 'disabled' WHERE module_name = 'cemetery_report'")
        try:
            self.assertNotIn("cemetery_report", [b["name"] for b in s.get("Reports", "testbaum").json["reports"]])
        finally:
            umgebung.sql("UPDATE wt_module SET status = 'enabled' WHERE module_name = 'cemetery_report'")

    def test_eltern_in_der_personenliste(self):
        """Individuals?parents=1 (Stufe 61): Vater und Mutter je Person - fuer Zweige eines Namens im Client."""
        s = U.sitzung("admin")
        ohne = s.get("Individuals", "testbaum", surname="Offen").json["data"]
        self.assertNotIn("fatherXref", ohne[0])
        mit = {p["xref"]: p for p in s.get("Individuals", "testbaum", surname="Offen", parents=1).json["data"]}
        self.assertEqual(("I1", "I2"), (mit["I4"]["fatherXref"], mit["I4"]["motherXref"]))
        self.assertEqual((None, None), (mit["I1"]["fatherXref"], mit["I1"]["motherXref"]), "ohne Elternfamilie")
        # I3 ist Kind von I4 in F2 (ohne Mutter); der Besucher sieht den Lebenden gar nicht
        alle = {p["xref"]: p for p in s.get("Individuals", "testbaum", parents=1).json["data"]}
        self.assertEqual(("I4", None), (alle["I3"]["fatherXref"], alle["I3"]["motherXref"]))
        self.assertNotIn("I3", [p["xref"] for p in U.sitzung().get("Individuals", "testbaum", parents=1).json["data"]])

    def test_startseite(self):
        """Home (Stufe 61): Neuigkeiten und HTML-Bloecke der Startseite des Baums, wie webtrees sie dem Benutzer zeigt."""
        s = U.sitzung("admin")
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        vorher = s.get("Home", "testbaum").json
        self.assertEqual([], vorher["news"], "der Block Neuigkeiten steht von Haus aus auf der Startseite, ohne Eintrag")
        # Seine eigenen Bloecke legt der Kern dem Baum an, wenn die Startseite zum ersten Mal geoeffnet wird.
        self.assertEqual(200, s._senden(urllib.request.Request(s.url("/tree/testbaum"))).status)
        self.assertEqual(vorher, s.get("Home", "testbaum").json, "mit den Vorgaben dieselbe Antwort wie danach")
        umgebung.sql("INSERT INTO wt_news (gedcom_id, subject, body, updated) VALUES (?, 'Alt', '<p>alter Text</p>', '2025-01-02 03:04:05')", baum)
        umgebung.sql("INSERT INTO wt_news (gedcom_id, subject, body, updated) VALUES (?, 'Neu', '<p>neuer <b>Text</b></p>', '2026-06-07 08:09:10')", baum)
        nummern = []
        for ort, reihe, titel, html, sprachen in (("main", 90, "Willkommen", "<p>Der Baum hat #totalIndividuals# Personen.</p>", ""),
                                                  ("side", 91, "Welcome", "<p>English only</p>", "en-GB,en-US")):
            umgebung.sql("INSERT INTO wt_block (gedcom_id, location, block_order, module_name) VALUES (?, ?, ?, 'html')", baum, ort, reihe)
            nr = umgebung.sql("SELECT MAX(block_id) FROM wt_block")[0][0]
            nummern.append(nr)
            for name, wert in (("title", titel), ("html", html), ("languages", sprachen)):
                umgebung.sql("INSERT INTO wt_block_setting (block_id, setting_name, setting_value) VALUES (?, ?, ?)", nr, name, wert)
        try:
            a = s.get("Home", "testbaum").json
            self.assertEqual([("Neu", "<p>neuer <b>Text</b></p>"), ("Alt", "<p>alter Text</p>")], [(n["subject"], n["body"]) for n in a["news"]], "neueste zuerst")
            self.assertTrue(a["news"][0]["updated"].startswith("2026-06-07T08:09:10"), a["news"][0])
            eigene = [b for b in a["htmlBlocks"] if b["id"] in nummern]
            self.assertEqual([("Willkommen", "main")], [(b["title"], b["location"]) for b in eigene], "der englische Block gehoert nicht zur Sprache")
            anzahl = umgebung.sql("SELECT COUNT(*) FROM wt_individuals WHERE i_file = ?", baum)[0][0]
            self.assertEqual(f"<p>Der Baum hat {anzahl} Personen.</p>", eigene[0]["html"], "eingebettete Zahl vom Kern eingesetzt")
            # der Besucher sieht dieselbe Startseite
            gast = U.sitzung().get("Home", "testbaum").json
            self.assertEqual((a["news"], [b["title"] for b in a["htmlBlocks"]]), (gast["news"], [b["title"] for b in gast["htmlBlocks"]]))
            # Block Neuigkeiten von der Startseite genommen: news ist null
            block = umgebung.sql("SELECT block_id, location, block_order FROM wt_block WHERE gedcom_id = ? AND module_name = 'gedcom_news'", baum)
            umgebung.sql("DELETE FROM wt_block WHERE gedcom_id = ? AND module_name = 'gedcom_news'", baum)
            try:
                self.assertIsNone(s.get("Home", "testbaum").json["news"])
            finally:
                for nr, ort, reihe in block:
                    umgebung.sql("INSERT INTO wt_block (block_id, gedcom_id, location, block_order, module_name) VALUES (?, ?, ?, ?, 'gedcom_news')", nr, baum, ort, reihe)
        finally:
            umgebung.sql("DELETE FROM wt_news WHERE gedcom_id = ? AND subject IN ('Alt', 'Neu')", baum)
            for nr in nummern:
                umgebung.sql("DELETE FROM wt_block_setting WHERE block_id = ?", nr)
                umgebung.sql("DELETE FROM wt_block WHERE block_id = ?", nr)

    def test_familie_bearbeitbar(self):
        """Family.canEdit (Stufe 62): wie bei Individual - ob der Benutzer die Familie bearbeiten darf."""
        self.assertIs(True, U.sitzung("admin").get("Family", "testbaum", xref="F1").json["canEdit"])
        # F1 ist im Testbaum nur fuer Verwalter sichtbar - fuer die anderen Rollen eine Familie aus ihrer eigenen Liste
        gesehen = {}
        for rolle, erwartet in (("verwalter", True), ("bearbeiter", True), ("mitglied", False), (None, False)):
            s = U.sitzung(rolle)
            liste = [f["xref"] for f in s.get("Families", "testbaum").json["data"]]
            gesehen[rolle] = liste
            for xref in liste[:1]:
                self.assertIs(erwartet, s.get("Family", "testbaum", xref=xref).json["canEdit"], (rolle, xref))
        self.assertTrue(gesehen["verwalter"] and gesehen["bearbeiter"] and gesehen["mitglied"], gesehen)

    def test_letzte_aenderungen(self):
        """Home.recentChanges (Stufe 62): der Block Letzte Aenderungen der Startseite mit seinen Einstellungen."""
        s = U.sitzung("admin")
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        self.assertEqual(200, s._senden(urllib.request.Request(s.url("/tree/testbaum"))).status)
        self.assertIsNone(s.get("Home", "testbaum").json["recentChanges"], "der Block steht von Haus aus nicht auf der Startseite")
        umgebung.sql("INSERT INTO wt_block (gedcom_id, location, block_order, module_name) VALUES (?, 'side', 95, 'recent_changes')", baum)
        nr = umgebung.sql("SELECT MAX(block_id) FROM wt_block")[0][0]
        nutzer = umgebung.sql("SELECT user_id FROM wt_user WHERE user_name = 'admin'")[0][0]
        i1 = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_file = ? AND i_id = 'I1'", baum)[0][0]
        i3 = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_file = ? AND i_id = 'I3'", baum)[0][0]
        i4 = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_file = ? AND i_id = 'I4'", baum)[0][0]
        for xref, text, zeit in (("I1", i1, "datetime('now', '-2 days')"), ("I1", i1, "datetime('now', '-1 days')"),
                                 ("I3", i3, "datetime('now', '-3 hours')"), ("F1", "", "datetime('now', '-1 hours')"),
                                 ("I4", i4, "datetime('now', '-20 days')")):
            umgebung.sql(f"INSERT INTO wt_change (change_time, status, gedcom_id, xref, old_gedcom, new_gedcom, user_id) VALUES ({zeit}, 'accepted', ?, ?, 'ALT-TEST', ?, ?)", baum, xref, text, nutzer)
        try:
            r = s.get("Home", "testbaum").json["recentChanges"]
            # andere Tests hinterlassen eigene Zeilen im Aenderungsprotokoll - geprueft wird an den eigenen
            self.assertEqual((7, len(r["records"]), False), (r["days"], r["total"], r["more"]))
            kennungen = [e["xref"] for e in r["records"]]
            self.assertEqual((1, 1), (kennungen.count("I1"), kennungen.count("I3")), "je Datensatz einmal")
            self.assertLess(kennungen.index("I3"), kennungen.index("I1"), "neueste zuerst")
            zeiten = [e["time"] for e in r["records"]]
            self.assertEqual(sorted(zeiten, reverse=True), zeiten)
            vorher = r["total"]
            e = r["records"][kennungen.index("I1")]
            self.assertEqual(("INDI", "Theodor Offen", "admin"), (e["type"], e["name"], e["user"]))
            self.assertRegex(e["time"], r"^\d{4}-\d\d-\d\dT")
            # der Besucher sieht den Lebenden nicht
            gast = [e["xref"] for e in U.sitzung().get("Home", "testbaum").json["recentChanges"]["records"]]
            self.assertIn("I1", gast)
            self.assertNotIn("I3", gast)
            # Einstellungen des Blocks: 30 Tage, nach Namen, ohne Benutzer und Datum
            for name, wert in (("days", "30"), ("sortStyle", "name"), ("show_user", "0"), ("show_date", "0")):
                umgebung.sql("INSERT INTO wt_block_setting (block_id, setting_name, setting_value) VALUES (?, ?, ?)", nr, name, wert)
            r = s.get("Home", "testbaum").json["recentChanges"]
            self.assertEqual(30, r["days"])
            self.assertIn("I4", [e["xref"] for e in r["records"]], "dazu die 20 Tage alte Aenderung an I4")
            self.assertGreaterEqual(r["total"], vorher)
            self.assertEqual(len(set(e["xref"] for e in r["records"])), len(r["records"]), "je Datensatz einmal")
            namen = [e["name"] for e in r["records"]]
            self.assertLess(namen.index("Theodor Offen"), len(namen))
            self.assertEqual({(None, None)}, {(e["time"], e["user"]) for e in r["records"]})
            # Quelle Stammbaum: die CHAN-Angaben der Personen und Familien
            umgebung.sql("INSERT INTO wt_block_setting (block_id, setting_name, setting_value) VALUES (?, 'source', 'genealogy')", nr)
            r = s.get("Home", "testbaum").json["recentChanges"]
            self.assertEqual(r["total"], len(r["records"]))
            self.assertTrue(all(e["type"] in ("INDI", "FAM") for e in r["records"]), r)
        finally:
            umgebung.sql("DELETE FROM wt_change WHERE old_gedcom = 'ALT-TEST'")
            umgebung.sql("DELETE FROM wt_block_setting WHERE block_id = ?", nr)
            umgebung.sql("DELETE FROM wt_block WHERE block_id = ?", nr)

    def test_faq(self):
        """Faq (Stufe 62): die Eintraege der Seite FAQ in ihrer Reihenfolge, nach Sprache und Freigabe des Moduls."""
        s = U.sitzung("admin")
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        # ein echter anderer Baum: MariaDB prueft den Fremdschluessel auf wt_gedcom, SQLite nicht
        fremd = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'geheim'")[0][0]
        self.assertEqual({"total": 0, "faqs": []}, s.get("Faq", "testbaum").json)
        nummern = []
        for wo, reihe, kopf, text, sprachen in ((None, 2, "Zweite Frage", "<p>fuer alle Baeume</p>", ""), (baum, 1, "Erste Frage", "<p>nur <b>dieser</b> Baum</p>", ""),
                                                (baum, 3, "English", "<p>English only</p>", "en-GB,en-US"), (fremd, 0, "Fremd", "<p>anderer Baum</p>", "")):
            umgebung.sql("INSERT INTO wt_block (gedcom_id, block_order, module_name) VALUES (?, ?, 'faq')", wo, reihe)
            nr = umgebung.sql("SELECT MAX(block_id) FROM wt_block")[0][0]
            nummern.append(nr)
            for name, wert in (("header", kopf), ("faqbody", text), ("languages", sprachen)):
                umgebung.sql("INSERT INTO wt_block_setting (block_id, setting_name, setting_value) VALUES (?, ?, ?)", nr, name, wert)
        try:
            a = s.get("Faq", "testbaum").json
            self.assertEqual([("Erste Frage", "<p>nur <b>dieser</b> Baum</p>"), ("Zweite Frage", "<p>fuer alle Baeume</p>")], [(f["header"], f["body"]) for f in a["faqs"]])
            self.assertEqual((2, nummern[1]), (a["total"], a["faqs"][0]["id"]))
            self.assertEqual(a, U.sitzung().get("Faq", "testbaum").json, "der Besucher sieht dieselbe Seite")
            # Menue des Moduls nur noch fuer Verwalter freigegeben
            umgebung.sql("INSERT INTO wt_module_privacy (module_name, gedcom_id, interface, access_level) VALUES ('faq', ?, 'Fisharebest\\Webtrees\\Module\\ModuleMenuInterface', 0)", baum)
            try:
                self.assertEqual("faq-disabled", U.sitzung().get("Faq", "testbaum").json["error"])
                self.assertEqual(2, s.get("Faq", "testbaum").json["total"])
            finally:
                umgebung.sql("DELETE FROM wt_module_privacy WHERE module_name = 'faq'")
        finally:
            for nr in nummern:
                umgebung.sql("DELETE FROM wt_block_setting WHERE block_id = ?", nr)
                umgebung.sql("DELETE FROM wt_block WHERE block_id = ?", nr)

    def test_name_ohne_leerzeichen_vor_dem_familiennamen(self):
        """Heredis schreibt "Benoit Joseph/PRUVOST/": die Ausgabe ergaenzt das Leerzeichen, die Daten bleiben."""
        s = U.sitzung("admin")
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        namen = {"H1": "Benoit Joseph/PRUVOST/", "H2": "泽东/毛/", "H3": "Marie /Dupont/", "H4": "/SANSPRENOM/"}
        for xref, name in namen.items():
            umgebung.sql("INSERT INTO wt_individuals (i_id, i_file, i_rin, i_sex, i_gedcom) VALUES (?, ?, ?, 'U', ?)",
                         xref, baum, xref, f"0 @{xref}@ INDI\n1 NAME {name}\n1 DEAT Y")
        try:
            name = lambda x: s.get("Individual", "testbaum", xref=x).json["person"]["name"]  # noqa: E731
            self.assertEqual("Benoit Joseph PRUVOST", name("H1"))
            self.assertEqual("泽东毛", name("H2"), "Schriften ohne Leerzeichen zwischen den Namensteilen bleiben")
            self.assertEqual("Marie Dupont", name("H3"), "kein doppeltes Leerzeichen")
            self.assertIn("SANSPRENOM", name("H4"))
            self.assertNotIn("  ", name("H4"))
            self.assertIn("1 NAME Benoit Joseph/PRUVOST/", umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = 'H1' AND i_file = ?", baum)[0][0])
        finally:
            umgebung.sql("DELETE FROM wt_individuals WHERE i_file = ? AND i_id IN ('H1', 'H2', 'H3', 'H4')", baum)

    def test_ort_nur_aus_ziffern(self):
        """Ein Ort, dessen Name nur aus Ziffern besteht (Heredis: "62513"), darf keine Ortsroute abbrechen lassen."""
        s = U.sitzung("admin")
        f1 = s.post("Fact", "testbaum", {"tag": "RESI", "place": "62513"}, xref="I4")
        f2 = s.post("Fact", "testbaum", {"tag": "RESI", "place": "12, 62513"}, xref="I4")
        self.assertEqual((True, True), (f1.json["ok"], f2.json["ok"]), (f1, f2))
        try:
            for params in ({"q": ""}, {"q": "625"}, {"list": 1}, {"q": "12"}):
                a = s.get("Places", "testbaum", **params)
                self.assertTrue(a.status < 500 and a.json is not None and a.json.get("ok") is not False, (params, a))
            liste = s.get("Places", "testbaum", list=1).text
            self.assertIn("62513", liste)
            for name in ("62513", "12, 62513"):
                a = s.get("Place", "testbaum", name=name)
                self.assertTrue(a.status < 500 and a.json is not None and a.json.get("ok") is not False, (name, a))
                self.assertEqual(name, a.json["name"])
                self.assertIn("I4", [x["xref"] for x in a.json["individuals"]])
            # Ortsdaten schreiben, umbenennen (Vorschau) und Besucher
            a = s.post("Place", "testbaum", {"name": "62513", "note": "Postleitzahl als Ort"})
            self.assertTrue(a.status < 500 and a.json is not None and a.json.get("ok") is True, a)
            a = s.post("PlaceRename", "testbaum", {"from": "62513", "to": "Pas-de-Calais", "preview": True})
            self.assertTrue(a.status < 500 and a.json is not None, a)
            a = U.sitzung().get("Places", "testbaum", list=1)
            self.assertTrue(a.status < 500, a)
        finally:
            for f in [x for x in s.get("Individual", "testbaum", xref="I4").json["facts"] if x["tag"] == "RESI" and (x.get("place") or {}).get("name") in ("62513", "12, 62513")]:
                s.post("DeleteFact", "testbaum", {"factId": f["id"]}, xref="I4")

    def test_kalender_tagesgrenze(self):
        """Calendar, Monat: hoechstens 40 Eintraege je Tag, damit spaete Tage nicht fehlen; Lebende zuerst."""
        s = U.sitzung("admin")
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        # 45 Verstorbene mit Geburt am 7. Juli und 3 mit Geburt am 30. Juli direkt in die Datenbank (ohne Aenderungsverlauf)
        neue = [(f"K{n}", 7, 1700 + n) for n in range(45)] + [(f"K{n}", 30, 1700 + n) for n in range(45, 48)]
        for xref, tag_im_monat, jahr in neue:
            ged = f"0 @{xref}@ INDI\n1 NAME Kalender /Grenze{xref}/\n1 SEX M\n1 BIRT\n2 DATE {tag_im_monat} JUL {jahr}\n1 DEAT Y"
            umgebung.sql("INSERT INTO wt_individuals (i_id, i_file, i_rin, i_sex, i_gedcom) VALUES (?, ?, ?, 'M', ?)", xref, baum, xref, ged)
            jd = datetime.date(jahr, 7, tag_im_monat).toordinal() + 1721425
            umgebung.sql("INSERT INTO wt_dates (d_day, d_month, d_mon, d_year, d_julianday1, d_julianday2, d_fact, d_gid, d_file, d_type) "
                         "VALUES (?, 'JUL', 7, ?, ?, ?, 'BIRT', ?, ?, '@#DGREGORIAN@')", tag_im_monat, jahr, jd, jd, xref, baum)
        try:
            juli = s.get("Calendar", "testbaum", view="month", year=2026, month=7, events="BIRT").json
            je_tag = {t["day"]: t["total"] for t in juli["perDay"]}
            self.assertEqual((45, 3), (je_tag[7], je_tag[30]), je_tag)
            am7 = [e for e in juli["data"] if e["day"] == 7]
            self.assertEqual(40, len(am7), "der 7. ist gekappt")
            self.assertEqual(3, len([e for e in juli["data"] if e["day"] == 30]), "der 30. fehlt trotzdem nicht")
            self.assertEqual((True, sum(je_tag.values())), (juli["more"], juli["total"]))
            # Unter den Verstorbenen bleiben zuerst die runden Jahrestage (2026 - 1701 = 325 ...), dann die aeltesten
            self.assertTrue({1701, 1726} <= {e["date"]["year"] for e in am7}, sorted(e["date"]["year"] for e in am7))
            self.assertEqual(sorted(e["date"]["year"] for e in am7), [e["date"]["year"] for e in am7], "innerhalb des Tags nach Datum")
            # der ganze Tag ueber view=day
            ganz = s.get("Calendar", "testbaum", view="day", year=2026, month=7, day=7, events="BIRT").json
            self.assertEqual((45, False), (len(ganz["data"]), ganz["more"]))
        finally:
            umgebung.sql("DELETE FROM wt_individuals WHERE i_file = ? AND i_id LIKE 'K%'", baum)
            umgebung.sql("DELETE FROM wt_dates WHERE d_file = ? AND d_gid LIKE 'K%'", baum)

    def test_kalender(self):
        """Calendar (Stufe 58): Jahrestage eines Tags und eines Monats, Ereignisse eines Jahres, Filter."""
        s = U.sitzung("admin")
        kurz = lambda a: [(e["day"], e["xref"], e["tag"], e["years"]) for e in a["data"]]  # noqa: E731
        # I1: geboren 1 MAR 1800, getauft 3 MAR 1800
        tag = s.get("Calendar", "testbaum", view="day", year=2026, month=3, day=1).json
        self.assertEqual(("day", 2026, 3, 1, False), (tag["view"], tag["year"], tag["month"], tag["day"], tag["more"]))
        self.assertIn((1, "I1", "BIRT", 226), kurz(tag))
        self.assertTrue(all(e["day"] == 1 for e in tag["data"]), kurz(tag))
        monat = s.get("Calendar", "testbaum", view="month", year=2026, month=3).json
        self.assertEqual((3, None, len(monat["data"])), (monat["month"], monat["day"], monat["total"]))
        self.assertTrue({(1, "I1", "BIRT", 226), (3, "I1", "CHR", 226)} <= set(kurz(monat)), kurz(monat))
        tage = [e["day"] or 99 for e in monat["data"]]
        self.assertEqual(sorted(tage), tage, "nach Tag, ohne Tag zuletzt")
        # perDay: je Tag die volle Zahl; im kleinen Testbaum ist kein Tag gekappt
        je_tag = {t["day"]: t["total"] for t in monat["perDay"]}
        self.assertEqual({t: tage.count(t or 99) for t in je_tag}, je_tag)
        self.assertEqual((monat["total"], False), (sum(je_tag.values()), monat["more"]))
        self.assertEqual([], tag["perDay"])
        erster = next(e for e in monat["data"] if (e["xref"], e["tag"]) == ("I1", "BIRT"))
        self.assertEqual(("I1", [], 1800), (erster["person"]["xref"], erster["couple"], erster["date"]["year"]))
        # Auswahl der Ereignisse
        self.assertEqual({"BIRT"}, {e["tag"] for e in s.get("Calendar", "testbaum", view="month", year=2026, month=3, events="BIRT").json["data"]})
        # Jahr: was 1800 geschah, ohne Jahrestag
        jahr = s.get("Calendar", "testbaum", view="year", year=1800).json
        self.assertEqual((None, None), (jahr["month"], jahr["day"]))
        self.assertTrue({(None, "I1", "BIRT", 0), (None, "I1", "CHR", 0)} <= set(kurz(jahr)), kurz(jahr))
        self.assertIn(("F1", "MARR"), [(e["xref"], e["tag"]) for e in s.get("Calendar", "testbaum", view="year", year=1828).json["data"]])
        paar = next(e for e in s.get("Calendar", "testbaum", view="year", year=1828).json["data"] if e["xref"] == "F1")
        self.assertEqual((None, ["I1", "I2"]), (paar["person"], [p["xref"] for p in paar["couple"]]))
        # nur Lebende: I3 (geboren 12 APR 1990) lebt, I1 nicht
        april = s.get("Calendar", "testbaum", view="month", year=2026, month=4, of="living").json
        self.assertIn((12, "I3", "BIRT", 36), kurz(april))
        self.assertEqual([], s.get("Calendar", "testbaum", view="month", year=2026, month=3, of="living", events="BIRT CHR").json["data"])
        self.assertNotIn("I1", [e["xref"] for e in s.get("Calendar", "testbaum", view="month", year=2026, month=3, sex="F").json["data"]])
        # Besucher sehen die lebende Person nicht
        self.assertNotIn("I3", [e["xref"] for e in U.sitzung().get("Calendar", "testbaum", view="month", year=2026, month=4).json["data"]])
        # Fehler
        for falsch in ({"view": "week"}, {"month": 13}, {"year": 0}, {"month": 2, "day": 30, "year": 2026}, {"of": "x"}, {"sex": "X"}):
            self.assertEqual("invalid-value", s.get("Calendar", "testbaum", **falsch).json["error"], falsch)

    def test_gedcom_ansehen(self):
        """Gedcom (Stufe 60): der GEDCOM-Text eines Datensatzes, vom Kern fuer den Benutzer gefiltert."""
        s = U.sitzung("admin")
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        for xref, art, tabelle in (("I1", "INDI", "wt_individuals WHERE i_id"), ("F1", "FAM", "wt_families WHERE f_id"),
                                   ("S1", "SOUR", "wt_sources WHERE s_id")):
            a = s.get("Gedcom", "testbaum", xref=xref).json
            self.assertEqual((xref, art, True), (a["xref"], a["type"], a["canEdit"]), a)
            spalte = tabelle[3] + "_gedcom"
            roh = umgebung.sql(f"SELECT {spalte} FROM {tabelle} = ? AND {tabelle[3]}_file = ?", xref, baum)[0][0]
            self.assertEqual(roh.strip(), a["gedcom"].strip(), "der Verwalter sieht den ganzen Datensatz")
        self.assertEqual("not-found", s.get("Gedcom", "testbaum", xref="X999").json["error"])
        # Wie im Kern: Verwalter der Website immer, wer bearbeiten darf nur mit der Baumeinstellung, sonst niemand
        zeigt = lambda wer: [t for t in U.sitzung(wer).get("Info").json["trees"] if t["name"] == "testbaum"][0]["showGedcom"]  # noqa: E731
        self.assertEqual([True, False, False, False], [zeigt(w) for w in ("admin", "bearbeiter", "mitglied", None)])
        for wer in ("bearbeiter", "mitglied", None):
            self.assertEqual("gedcom-hidden", U.sitzung(wer).get("Gedcom", "testbaum", xref="I1").json["error"], wer)
        self.assertEqual("private", U.sitzung(None).get("Gedcom", "testbaum", xref="F1").json["error"])
        umgebung.sql("REPLACE INTO wt_gedcom_setting (gedcom_id, setting_name, setting_value) VALUES (?, 'SHOW_GEDCOM_RECORD', '1')", baum)
        try:
            self.assertEqual([True, True, False, False], [zeigt(w) for w in ("admin", "bearbeiter", "mitglied", None)])
            for wer in ("mitglied", None):
                self.assertEqual("gedcom-hidden", U.sitzung(wer).get("Gedcom", "testbaum", xref="I1").json["error"], wer)
            voll = s.get("Gedcom", "testbaum", xref="I1").json["gedcom"]
            a = U.sitzung("bearbeiter").get("Gedcom", "testbaum", xref="I1").json
            self.assertTrue(a["gedcom"].startswith("0 @I1@ INDI"), a)
            self.assertTrue(set(a["gedcom"].split("\n")) <= set(voll.split("\n")), "nur Zeilen des Datensatzes, vom Kern gefiltert")
        finally:
            umgebung.sql("DELETE FROM wt_gedcom_setting WHERE gedcom_id = ? AND setting_name = 'SHOW_GEDCOM_RECORD'", baum)

    def test_gemeinsame_notizen(self):
        """Notes und Note (Stufe 57): Liste mit Zahl der Verweise, einzelne Notiz mit Text und Verweisen."""
        s = U.sitzung("admin")
        self.assertEqual({"total": 0, "notes": []}, s.get("Notes", "testbaum").json, "der Testbaum hat keine gemeinsamen Notizen")
        # Gemeinsame Notizen hat nur der Baum gedcoml. test_app_abschalten (Geraete) gibt nur testbaum und geheim fuer
        # die Schnittstelle frei - fuer diesen Test alle Baeume freigeben und die Einstellung danach zuruecksetzen.
        wo = "module_name = '_api4webtrees_' AND setting_name = 'app_trees'"
        vorher = umgebung.sql(f"SELECT setting_value FROM wt_module_setting WHERE {wo}")
        umgebung.sql(f"DELETE FROM wt_module_setting WHERE {wo}")
        try:
            liste = s.get("Notes", "gedcoml").json
            self.assertEqual(2, liste.get("total"), liste)
            self.assertEqual([("N2", "Familienüberlieferung", {"individuals": 1, "families": 1, "sources": 0, "media": 0}),
                              ("N1", "Hofgeschichte", {"individuals": 0, "families": 0, "sources": 1, "media": 0})],
                             [(n["xref"], n["title"], n["counts"]) for n in liste["notes"]])
            n2 = s.get("Note", "gedcoml", xref="N2").json
            self.assertEqual(("Familienüberlieferung", "Familienüberlieferung\nDer Hof kam 1850 an die Familie."), (n2["title"], n2["text"]))
            self.assertEqual((["I1"], ["F1"], [], []), ([x["xref"] for x in n2["individuals"]], [x["xref"] for x in n2["families"]], n2["sources"], n2["media"]))
            self.assertEqual((0, 0, 0, 0), (n2["moreIndividuals"], n2["moreFamilies"], n2["moreSources"], n2["moreMedia"]))
            self.assertEqual(["S1"], [x["xref"] for x in s.get("Note", "gedcoml", xref="N1").json["sources"]])
            self.assertEqual("not-found", s.get("Note", "gedcoml", xref="N999").json["error"])
            # Stufe 61: eine gemeinsame Notiz am Ereignis (2 NOTE @N2@) nennt ihre Kennung, eine Textnotiz null
            fakten = s.get("Individual", "gedcoml", xref="I1").json["facts"]
            beruf = [f for f in fakten if f["tag"] == "OCCU"][0]
            self.assertEqual(["N2"], beruf["noteXrefs"], beruf)
            self.assertEqual(n2["text"], beruf["notes"][0])
            for f in fakten:
                self.assertEqual(len(f["notes"]), len(f["noteXrefs"]), f)
            alle = [f for x in ("I1", "I2", "I3") for f in s.get("Individual", "gedcoml", xref=x).json.get("facts", []) if f["id"] != beruf["id"]]
            self.assertEqual(set(), {x for f in alle if f["tag"] != "OCCU" for x in f["noteXrefs"]} - {None}, "Textnotizen ohne Kennung")
            # gedcoml ist ein privater Baum: Besucher schickt webtrees zur Anmeldung, eine JSON-Antwort gibt es nicht
            self.assertIsNone(U.sitzung().get("Notes", "gedcoml").json)
        finally:
            for (wert,) in vorher:
                umgebung.sql("INSERT INTO wt_module_setting (module_name, setting_name, setting_value) VALUES ('_api4webtrees_', 'app_trees', ?)", wert)

    def test_verwandtschaft_aelter_juenger(self):
        """birthOrder (Stufe 54): bei Geschwistern aelter/juenger wie an der Linie im Diagramm, sonst null."""
        s = U.sitzung("admin")
        hin = s.get("Relationship", "testbaum", xref1="I4", xref2="I5").json["paths"][0]["steps"]
        self.assertEqual([(None, None), ("younger", hin[1]["relation"])], [(x["birthOrder"], x["relation"]) for x in hin], "I5 (1835) ist juenger als I4 (1830)")
        self.assertIn(hin[1]["relation"], ("brother", "sister", "sibling"))
        zurueck = s.get("Relationship", "testbaum", xref1="I5", xref2="I4").json["paths"][0]["steps"]
        self.assertEqual("older", zurueck[1]["birthOrder"])
        andere = s.get("Relationship", "testbaum", xref1="I3", xref2="I5").json["paths"][0]["steps"]
        self.assertTrue(all(x["birthOrder"] is None for x in andere if x["relation"] not in ("brother", "sister", "sibling")), andere)
        # Zwillinge: weniger als zwei Tage Abstand und auf beiden Seiten ein Tag. Der Testbaum hat keine - die Daten
        # von I4 und I5 fuer diesen Test in der Datenbank setzen und wieder zuruecknehmen.
        setzen = "UPDATE wt_individuals SET i_gedcom = REPLACE(i_gedcom, ?, ?) WHERE i_id = ?"
        umgebung.sql(setzen, "2 DATE 1830", "2 DATE 1 JAN 1835", "I4")
        umgebung.sql(setzen, "2 DATE 1835", "2 DATE 2 JAN 1835", "I5")
        try:
            zwilling = s.get("Relationship", "testbaum", xref1="I4", xref2="I5").json["paths"][0]["steps"]
            self.assertEqual("twin", zwilling[1]["birthOrder"], zwilling[1])
            umgebung.sql(setzen, "2 DATE 2 JAN 1835", "2 DATE ABT 1835", "I5")
            ungenau = s.get("Relationship", "testbaum", xref1="I4", xref2="I5").json["paths"][0]["steps"]
            self.assertIsNone(ungenau[1]["birthOrder"], "die Zeitraeume ueberschneiden sich: weder aelter noch juenger")
            umgebung.sql(setzen, "2 DATE ABT 1835", "2 DATE 2 JAN 1835", "I5")
        finally:
            umgebung.sql(setzen, "2 DATE 1 JAN 1835", "2 DATE 1830", "I4")
            umgebung.sql(setzen, "2 DATE 2 JAN 1835", "2 DATE 1835", "I5")
        self.assertEqual("younger", s.get("Relationship", "testbaum", xref1="I4", xref2="I5").json["paths"][0]["steps"][1]["birthOrder"])

    def test_reihenfolge(self):
        s = U.sitzung("admin")
        vorher = [c["xref"] for c in s.get("Family", "testbaum", xref="F1").json["children"]]
        self.assertEqual(["I4", "I5"], vorher)
        r = s.post("Reorder", "testbaum", {"type": "children", "order": ["I5"]}, xref="F1").json
        self.assertEqual((True, ["I5", "I4"]), (r["ok"], r["order"]), r)
        self.assertEqual(["I5", "I4"], [c["xref"] for c in s.get("Family", "testbaum", xref="F1").json["children"]])
        ged = umgebung.sql("SELECT f_gedcom FROM wt_families WHERE f_id = 'F1'")[0][0]
        self.assertIn("1 CHIL @I5@\n1 CHIL @I4@", ged, "nur die Reihenfolge der Zeilen aendert sich")
        self.assertIn("1 HUSB @I1@", ged)
        s.post("Reorder", "testbaum", {"type": "children", "order": ["I4", "I5"]}, xref="F1")
        self.assertEqual("invalid-value", s.post("Reorder", "testbaum", {"type": "children", "order": []}, xref="I1").json["error"], "Kinder nur an der Familie")
        self.assertIn(U.sitzung("mitglied").post("Reorder", "testbaum", {"type": "children", "order": []}, xref="F1").json["error"], ("not-editable", "private"))

    def test_aenderungsverlauf(self):
        s = U.sitzung("admin")
        s.post("Fact", "testbaum", {"tag": "OCCU", "value": "Verlaufsberuf"}, xref="I4")
        c = s.get("Changes", "testbaum", limit=5).json
        self.assertEqual(True, c["ok"], c)
        self.assertTrue(1 <= len(c["changes"]) <= 5)
        e = c["changes"][0]
        self.assertEqual(("I4", "INDI", "updated", False), (e["xref"], e["type"], e["action"], e["pending"]), e)
        self.assertTrue(e["time"].startswith("20") and e["user"])
        nur = s.get("Changes", "testbaum", xref="I4").json["changes"]
        self.assertTrue(all(x["xref"] == "I4" for x in nur) and nur)
        lc = s.get("Individual", "testbaum", xref="I4").json["lastChange"]
        self.assertTrue(lc and lc["time"].startswith("20"), lc)
        # Auch Besucher sehen, wann der Datensatz zuletzt geaendert wurde (wie im Kern) - nur der Verlauf (Changes)
        # verlangt die Anmeldung.
        self.assertEqual(lc["time"], U.sitzung().get("Individual", "testbaum", xref="I4").json["lastChange"]["time"])
        self.assertEqual("not-logged-in", U.sitzung().get("Changes", "testbaum").json["error"])
        self.assertTrue(len(U.sitzung("mitglied").get("Changes", "testbaum").json["changes"]) >= 1, "Mitglieder sehen den Verlauf sichtbarer Datensaetze")


class StufeAchtundvierzig(unittest.TestCase):
    """Weitere Namen mit Art, alle Ereignisarten von webtrees, Ursache und Alter, Kindschaftsverhaeltnis."""

    def ged(self, xref):
        return umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = ?", xref)[0][0]

    def test_liste_wie_bisher_ohne_all(self):
        s = U.sitzung("admin")
        indi = s.get("Tags", "testbaum", type="INDI").json
        self.assertEqual(22, len(indi["data"]))
        self.assertEqual({"tag", "label", "isEvent"}, set(indi["data"][0]))
        self.assertNotIn("nameTypes", indi)
        self.assertEqual(8, len(s.get("Tags", "testbaum", type="FAM").json["data"]))

    def test_alle_ereignisarten(self):
        s = U.sitzung("admin")
        indi = s.get("Tags", "testbaum", type="INDI", all=1).json
        tags = [t["tag"] for t in indi["data"]]
        self.assertEqual(len(tags), len(set(tags)), "nichts doppelt")
        self.assertEqual(["BIRT", "CHR", "BAPM"], tags[:3], "die haeufigen zuerst, in ihrer Reihenfolge")
        self.assertTrue(all(t["common"] for t in indi["data"][:22]) and not any(t["common"] for t in indi["data"][22:]))
        for tag in ["ADOP", "FCOM", "WILL", "PROB", "PROP", "DSCR", "NCHI", "ORDN", "IDNO", "REFN"]:
            self.assertIn(tag, tags)
        for tag in ["NAME", "SEX", "SOUR", "ASSO", "RESN", "FAMC", "FAMS", "OBJE", "CHAN", "BAPL", "SLGC", "AFN", "RFN", "RIN", "SSN", "ALIA", "SUBM", "ANCI", "DESI", "_TODO", "_UID"]:
            self.assertNotIn(tag, tags)
        self.assertTrue(all(t["label"] and t["label"] != t["tag"] for t in indi["data"]), [t for t in indi["data"] if not t["label"] or t["label"] == t["tag"]])
        mehr = [t["label"] for t in indi["data"][22:]]
        self.assertEqual(sorted(mehr, key=str.casefold), mehr, "der Rest nach Bezeichnung")
        ereignis = {t["tag"]: t["isEvent"] for t in indi["data"]}
        self.assertEqual((True, True, False), (ereignis["ADOP"], ereignis["WILL"], ereignis["PROP"]))
        arten = {a["value"]: a["label"] for a in indi["nameTypes"]}
        for art in ["BIRTH", "MARRIED", "AKA", "ESTATE", "CHANGE", "MAIDEN"]:
            self.assertTrue(arten.get(art), arten)
        self.assertNotIn("", arten)
        self.assertEqual({"BIRTH", "ADOPTED", "FOSTER"}, {"BIRTH", "ADOPTED", "FOSTER"} & {p["value"] for p in indi["pedigrees"]})
        fam = s.get("Tags", "testbaum", type="FAM", all=1).json
        ftags = [t["tag"] for t in fam["data"]]
        for tag in ["MARC", "MARL", "MARS", "ANUL", "DIVF", "NCHI"]:
            self.assertIn(tag, ftags)
        for tag in ["HUSB", "WIFE", "CHIL", "SLGS", "SUBM", "RESN"]:
            self.assertNotIn(tag, ftags)
        self.assertNotIn("nameTypes", fam)

    def test_weiterer_name_mit_art(self):
        s = U.sitzung("admin")
        a = s.post("Fact", "testbaum", {"tag": "NAME", "value": "Karl /Ehename/", "type": "MARRIED"}, xref="I4")
        self.assertEqual(True, a.json["ok"], a)
        namen = [f for f in s.get("Individual", "testbaum", xref="I4").json["facts"] if f["tag"] == "NAME"]
        self.assertEqual(2, len(namen))
        self.assertEqual(("MARRIED", "Ehename"), (namen[1]["type"], namen[1]["nameParts"]["surname"]))
        self.assertTrue(namen[1]["typeLabel"] and namen[1]["typeLabel"] != "MARRIED", namen[1])
        self.assertIn("1 NAME Karl /Ehename/\n2 TYPE MARRIED", self.ged("I4"))
        self.assertIn("2 SURN Ehename", self.ged("I4"))
        # Art am vorhandenen Namen setzen und wieder nehmen - der Name selbst bleibt
        self.assertEqual(True, s.post("Fact", "testbaum", {"factId": namen[0]["id"], "type": "BIRTH"}, xref="I4").json["ok"])
        self.assertIn("1 NAME Karl /Offen/\n2 TYPE BIRTH", self.ged("I4"))
        namen = [f for f in s.get("Individual", "testbaum", xref="I4").json["facts"] if f["tag"] == "NAME"]
        self.assertEqual(True, s.post("Fact", "testbaum", {"factId": namen[0]["id"], "type": ""}, xref="I4").json["ok"])
        self.assertNotIn("TYPE BIRTH", self.ged("I4"))
        # Der weitere Name laesst sich loeschen, der letzte nicht
        namen = [f for f in s.get("Individual", "testbaum", xref="I4").json["facts"] if f["tag"] == "NAME"]
        self.assertEqual(True, s.post("DeleteFact", "testbaum", {"factId": namen[1]["id"]}, xref="I4").json["ok"])
        namen = [f for f in s.get("Individual", "testbaum", xref="I4").json["facts"] if f["tag"] == "NAME"]
        self.assertEqual(1, len(namen))
        self.assertEqual("last-name", s.post("DeleteFact", "testbaum", {"factId": namen[0]["id"]}, xref="I4").json["error"])
        self.assertIn("1 NAME Karl /Offen/", self.ged("I4"))

    def test_weitere_ereignisse(self):
        s = U.sitzung("admin")
        self.assertEqual(True, s.post("Fact", "testbaum", {"tag": "WILL"}, xref="I4").json["ok"])
        self.assertEqual(True, s.post("Fact", "testbaum", {"tag": "ADOP", "date": "1851"}, xref="I4").json["ok"])
        self.assertEqual(True, s.post("Fact", "testbaum", {"tag": "PROP", "value": "Hof Nr. 7"}, xref="I4").json["ok"])
        ged = self.ged("I4")
        self.assertIn("1 WILL Y", ged)
        self.assertIn("1 ADOP\n2 DATE 1851", ged)
        self.assertIn("1 PROP Hof Nr. 7", ged)
        for f in s.get("Individual", "testbaum", xref="I4").json["facts"]:
            if f["tag"] in ("WILL", "ADOP", "PROP"):
                self.assertTrue(f["known"] and f["label"] != f["tag"], f)
                self.assertEqual(True, s.post("DeleteFact", "testbaum", {"factId": f["id"]}, xref="I4").json["ok"])

    def test_ursache_und_alter(self):
        s = U.sitzung("admin")
        a = s.post("Fact", "testbaum", {"tag": "DEAT", "date": "1901", "cause": "Fieber", "age": "72Y 3M"}, xref="I4")
        self.assertEqual(True, a.json["ok"], a)
        tod = lambda: next(f for f in s.get("Individual", "testbaum", xref="I4").json["facts"] if f["tag"] == "DEAT" and f["date"] and f["date"]["year"] == 1901)
        self.assertEqual(("Fieber", "72y 3m"), (tod()["cause"], tod()["age"]))
        self.assertIn("2 CAUS Fieber", self.ged("I4"))
        self.assertIn("2 AGE 72y 3m", self.ged("I4"))
        # nur die Ursache aendern: Alter und Datum bleiben
        self.assertEqual(True, s.post("Fact", "testbaum", {"factId": tod()["id"], "cause": "Typhus"}, xref="I4").json["ok"])
        self.assertEqual(("Typhus", "72y 3m", 1901), (tod()["cause"], tod()["age"], tod()["date"]["year"]))
        self.assertEqual(True, s.post("Fact", "testbaum", {"factId": tod()["id"], "cause": "", "age": "stillborn"}, xref="I4").json["ok"])
        self.assertEqual((None, "STILLBORN"), (tod()["cause"], tod()["age"]))
        self.assertNotIn("CAUS", self.ged("I4").split("2 DATE 1901")[1].split("\n1 ")[0])
        self.assertEqual("invalid-value", s.post("Fact", "testbaum", {"factId": tod()["id"], "cause": "@I1@"}, xref="I4").json["error"])
        fakten = s.get("Individual", "testbaum", xref="I4").json["facts"]
        ohne = next(f for f in fakten if f["tag"] == "BIRT")
        self.assertEqual((None, None), (ohne["cause"], ohne["age"]))
        alt = next(f for f in fakten if f["tag"] == "DEAT" and f["date"]["year"] == 1900)
        self.assertEqual(("Altersschwäche", "70y"), (alt["cause"], alt["age"]), "aus dem Testbaum")
        self.assertEqual(True, s.post("DeleteFact", "testbaum", {"factId": tod()["id"]}, xref="I4").json["ok"])

    def test_kindschaftsverhaeltnis(self):
        s = U.sitzung("admin")
        eltern = lambda: s.get("Individual", "testbaum", xref="I4").json["parentFamilies"][0]
        self.assertEqual(("F1", "BIRTH"), (eltern()["xref"], eltern()["pedigree"]))
        link = {"individual": "I4", "relation": "child", "relativeTo": "I1", "family": "F1"}
        self.assertEqual("link-exists", s.post("Link", "testbaum", link).json["error"], "ohne pedigree wie bisher")
        self.assertEqual("invalid-value", s.post("Link", "testbaum", link | {"pedigree": "erfunden"}).json["error"])
        a = s.post("Link", "testbaum", link | {"pedigree": "adopted"})
        self.assertEqual((True, "F1"), (a.json["ok"], a.json["family"]), a)
        self.assertIn("1 FAMC @F1@\n2 PEDI ADOPTED", self.ged("I4"))
        self.assertEqual("ADOPTED", eltern()["pedigree"])
        kinder = {c["xref"]: c["pedigree"] for c in s.get("Family", "testbaum", xref="F1").json["children"]}
        self.assertEqual("ADOPTED", kinder["I4"])
        self.assertIsNone(kinder["I5"])
        self.assertEqual(True, s.post("Link", "testbaum", link | {"pedigree": "FOSTER"}).json["ok"])
        self.assertEqual(1, self.ged("I4").count("2 PEDI"), "ersetzt, nicht angehaengt")
        self.assertEqual("FOSTER", eltern()["pedigree"])
        self.assertEqual(True, s.post("Link", "testbaum", link | {"pedigree": ""}).json["ok"])
        self.assertNotIn("PEDI", self.ged("I4"))
        self.assertEqual(1, self.ged("I4").count("1 FAMC @F1@"))
        self.assertIsNone(eltern()["pedigree"])
        self.assertEqual(True, s.post("Link", "testbaum", link | {"pedigree": "birth"}).json["ok"])
        self.assertIn(U.sitzung("mitglied").post("Link", "testbaum", link | {"pedigree": "ADOPTED"}).json["error"], ("not-editable", "not-editor", "private"))
        # neues Kind gleich mit Verhaeltnis
        neu = s.post("AddIndividual", "testbaum", {"relation": "child", "relativeTo": "I1", "family": "F1", "given": "Pflege", "surname": "Kind", "sex": "F", "pedigree": "foster"}).json
        self.assertEqual(True, neu["ok"], neu)
        self.assertIn("1 FAMC @F1@\n2 PEDI FOSTER", self.ged(neu["xref"]))
        self.assertEqual("invalid-value", s.post("AddIndividual", "testbaum", {"relation": "child", "relativeTo": "I1", "family": "F1", "given": "X", "surname": "Y", "pedigree": "nix"}).json["error"])
        self.assertEqual(True, s.post("DeleteRecord", "testbaum", {}, xref=neu["xref"]).json["ok"])


class StufeZweiundfuenfzig(unittest.TestCase):
    """Alter und Verwandtschaft der Paten und Zeugen, Ereignis der Fundstelle, Notizen am Bild."""

    def test_stufe(self):
        self.assertEqual(70, U.sitzung(None).get("Info").json["api"])

    def test_beteiligte_mit_alter_und_verwandtschaft(self):
        person = U.sitzung("admin").get("Individual", "testbaum", xref="I1").json
        paten = next(f for f in person["facts"] if f["tag"] == "CHR")["associates"]
        self.assertTrue(paten)
        for p in paten:
            self.assertIn("age", p)
            self.assertIsInstance(p["relationships"], list)
            for r in p["relationships"]:
                self.assertEqual("I1", r["xref"])
                self.assertTrue(r["name"])
                self.assertNotIn("<", r["name"])
        # die Schwester der Mutter bzw. Verwandte: mindestens ein Pate ist mit I1 verwandt und traegt die Bezeichnung von webtrees
        self.assertTrue(any(p["relationships"] for p in paten))
        # wer nicht gezeigt werden darf, verraet weder Alter noch Verwandtschaft
        for rolle in (None, "admin"):
            for f in U.sitzung(rolle).get("Individual", "testbaum", xref="I1").json.get("facts", []):
                for p in f.get("associates", []):
                    if p["private"]:
                        self.assertIsNone(p["age"])
                        self.assertEqual([], p["relationships"])

    def test_ereignis_der_fundstelle(self):
        person = U.sitzung("admin").get("Individual", "testbaum", xref="I1").json
        quellen = [q for f in person["facts"] for q in f.get("sources", [])]
        mit = [q for q in quellen if q["event"]]
        self.assertEqual(1, len(mit))
        self.assertEqual("CHR", mit[0]["event"]["tag"])
        self.assertTrue(mit[0]["event"]["label"])
        self.assertTrue(mit[0]["event"]["role"])
        self.assertNotIn("<", mit[0]["event"]["label"] + mit[0]["event"]["role"])
        self.assertTrue(all("event" in q for q in quellen))


class StufeEinundfuenfzig(unittest.TestCase):
    """Familiennamen mit Anzahl, Personen eines Familiennamens, Stand des Stammbaums, Herkunft von Geburt und Tod."""

    def test_familiennamen(self):
        gast = U.sitzung(None).get("Individuals", "testbaum", surnames=1).json
        namen = {n["surname"]: n["count"] for n in gast["surnames"]}
        self.assertNotIn("data", gast)
        self.assertEqual(gast["total"], sum(namen.values()))
        self.assertIn("Offen", namen)
        # Familiennamen verborgener Personen erscheinen fuer Gaeste nicht, auch nicht als Zahl
        self.assertNotIn(LEBEND, namen)
        self.assertNotIn(NAME_PRIVAT, namen)
        admin = U.sitzung("admin").get("Individuals", "testbaum", surnames=1).json
        alle = {n["surname"]: n["count"] for n in admin["surnames"]}
        self.assertIn(LEBEND, alle)
        self.assertIn(NAME_PRIVAT, alle)
        self.assertGreater(admin["total"], gast["total"])
        self.assertEqual(umgebung.sql("SELECT COUNT(*) FROM wt_individuals WHERE i_file = (SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum')")[0][0], admin["total"])

    def test_personen_eines_familiennamens(self):
        s = U.sitzung("admin")
        namen = {n["surname"]: n["count"] for n in s.get("Individuals", "testbaum", surnames=1).json["surnames"]}
        for name, anzahl in namen.items():
            liste = s.get("Individuals", "testbaum", surname=name).json
            self.assertEqual({name}, {p["surname"] for p in liste["data"]}, name)
            self.assertEqual(anzahl, len(liste["data"]), name)
        self.assertEqual([], s.get("Individuals", "testbaum", surname="Gibtesnicht").json["data"])
        # ohne die neuen Parameter bleibt die Liste, wie sie war
        self.assertEqual({"query", "page", "nextPage", "data"}, set(s.get("Individuals", "testbaum").json))
        self.assertEqual([], U.sitzung(None).get("Individuals", "testbaum", surname=LEBEND).json["data"])

    def test_stand_des_stammbaums(self):
        for rolle in (None, "admin"):
            info = U.sitzung(rolle).get("Info").json
            self.assertGreaterEqual(info["api"], 51)
            baum = next(b for b in info["trees"] if b["name"] == "testbaum")
            self.assertRegex(baum["updated"], r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}|$)")

    def test_herkunft_von_geburt_und_tod(self):
        s = U.sitzung("admin")
        gesehen = set()
        for p in s.get("Individuals", "testbaum").json["data"]:
            ged = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = ?", p["xref"])[0][0]
            hat = lambda tag: re.search(r"\n1 " + tag + r"\b[^\n]*(\n[2-9] [^\n]*)*?\n2 DATE [^(\s]", ged) is not None
            for feld, tags in (("birth", ("BIRT", "CHR", "BAPM")), ("death", ("DEAT", "BURI", "CREM"))):
                erwartet = next((t for t in tags if hat(t)), None)
                if p[feld] is None:
                    self.assertIsNone(erwartet, p["xref"])
                else:
                    self.assertEqual(erwartet, p[feld]["tag"], p["xref"] + " " + feld)
                    gesehen.add(erwartet)
            self.assertEqual({"birth", "death"}, set(p["lifespanGedcom"]))
        self.assertIn("BIRT", gesehen)
        # die Heirat einer Familie traegt kein tag - es gibt dort nur eine Quelle fuer das Datum
        self.assertNotIn("tag", s.get("Family", "testbaum", xref="F1").json["marriage"] or {})


class Zusammenfuehren(unittest.TestCase):
    """Stufe 29: POST Merge mit Vorschau, GET Merges, POST MergeUndo - nur Verwalter."""

    def person(self, s, **felder):
        a = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Doppel", "surname": "Testfall", "sex": "M", "dead": True} | felder)
        self.assertEqual(True, a.json["ok"], a)
        return a.json["xref"]

    def test_zzz_zusammenfuehren_und_rueckgaengig(self):
        s = U.sitzung("admin")
        p1 = self.person(s, birthDate="1850")
        p2 = self.person(s, birthDate="1850", deathDate="1900")
        s.post("Fact", "testbaum", {"tag": "OCCU", "value": "Schmied"}, xref=p1)
        s.post("Fact", "testbaum", {"tag": "OCCU", "value": "Schmied"}, xref=p2)
        s.post("Fact", "testbaum", {"tag": "RESI", "place": "Offenbach am Main"}, xref=p2)
        # Geburt von p2 um den Ort ergaenzen: die Geburt von p1 (nur Datum) ist darin enthalten
        geb2 = [f for f in s.get("Individual", "testbaum", xref=p2).json["facts"] if f["tag"] == "BIRT"][0]["id"]
        s.post("Fact", "testbaum", {"factId": geb2, "tag": "BIRT", "date": "1850", "place": "Offenbach am Main"}, xref=p2)
        # p2 ist Partner von I4 (neue Familie) und wird an einer Quelle zitiert
        fam = s.post("Link", "testbaum", {"individual": p2, "relation": "spouse", "relativeTo": "I4"}).json["family"]
        # Vorschau: alle Fakten von p1, von p2 nur Tod und Wohnort (Name, Geschlecht, Geburt, Beruf sind wortgleich)
        v = s.post("Merge", "testbaum", {"xref1": p1, "xref2": p2, "preview": True}).json
        self.assertEqual((True, True, p1, p2), (v["ok"], v["preview"], v["person1"]["xref"], v["person2"]["xref"]), v)
        # p1 hat "1 DEAT Y" (verstorben ohne Datum) - der Tod mit Datum von p2 ersetzt ihn
        # p1 hat "1 DEAT Y" (verstorben ohne Datum) und eine Geburt nur mit Datum - beides ist in p2 vollstaendiger enthalten
        self.assertEqual({"NAME": True, "SEX": True, "BIRT": False, "OCCU": True, "DEAT": False}, {f["tag"]: f["keep"] for f in v["facts1"]}, v["facts1"])
        behalten2 = {f["tag"]: f["keep"] for f in v["facts2"] if not f["link"]}
        self.assertEqual({"NAME": False, "SEX": False, "BIRT": True, "OCCU": False, "DEAT": True, "RESI": True}, behalten2, v["facts2"])
        self.assertTrue([f for f in v["facts1"] if f["tag"] == "BIRT"][0]["same"], "die Geburt von p1 gilt als enthalten")
        self.assertEqual([("FAMS", True)], [(f["tag"], f["keep"]) for f in v["facts2"] if f["link"]], "die Familie bleibt immer")
        self.assertEqual([fam], [l["xref"] for l in v["links"]], v["links"])
        self.assertEqual([], v["suggestions"])
        self.assertEqual(p2, s.get("Individual", "testbaum", xref=p2).json["person"]["xref"], "die Vorschau aendert nichts")
        # Zusammenfuehren mit dem Vorschlag
        a = s.post("Merge", "testbaum", {"xref1": p1, "xref2": p2}).json
        self.assertEqual((True, False, p1, p2, False), (a["ok"], a["preview"], a["xref"], a["removed"], a["pending"]), a)
        self.assertTrue(a["mergeId"])
        self.assertEqual("not-found", s.get("Individual", "testbaum", xref=p2).json["error"], "p2 ist weg")
        rest = s.get("Individual", "testbaum", xref=p1).json
        tags = sorted(f["tag"] for f in rest["facts"])
        self.assertEqual(["BIRT", "DEAT", "NAME", "OCCU", "RESI", "SEX"], tags, "Tod und Wohnort kamen dazu, nichts doppelt")
        self.assertEqual("Offenbach am Main", [f for f in rest["facts"] if f["tag"] == "BIRT"][0]["place"]["name"], "die vollstaendigere Geburt blieb")
        self.assertEqual([fam], [f["xref"] for f in rest["spouseFamilies"]], "p1 steht jetzt in der Familie")
        paar = s.get("Family", "testbaum", xref=fam).json
        self.assertEqual({"I4", p1}, {paar["husband"]["xref"], paar["wife"]["xref"]}, "die Familie zeigt auf p1")
        # Protokoll
        m = s.get("Merges", "testbaum").json["merges"]
        self.assertEqual((a["mergeId"], p1, p2, None), (m[0]["id"], m[0]["xref"], m[0]["removed"], m[0]["undone"]), m[0])
        self.assertEqual("not-manager", U.sitzung("bearbeiter").get("Merges", "testbaum").json["error"])
        # Rueckgaengig: Vorschau, dann wirklich
        u = s.post("MergeUndo", "testbaum", {"id": a["mergeId"], "preview": True}).json
        self.assertEqual((True, True, p2), (u["ok"], u["preview"], u["removed"]), u)
        u = s.post("MergeUndo", "testbaum", {"id": a["mergeId"]}).json
        self.assertEqual((True, False), (u["ok"], u["preview"]), u)
        zurueck = s.get("Individual", "testbaum", xref=p2).json
        self.assertEqual(["BIRT", "DEAT", "NAME", "OCCU", "RESI", "SEX"], sorted(f["tag"] for f in zurueck["facts"]), "p2 ist wieder da, mit allem")
        self.assertEqual([fam], [f["xref"] for f in zurueck["spouseFamilies"]])
        self.assertEqual(["BIRT", "DEAT", "NAME", "OCCU", "SEX"], sorted(f["tag"] for f in s.get("Individual", "testbaum", xref=p1).json["facts"]), "p1 wie vorher (mit DEAT Y)")
        paar = s.get("Family", "testbaum", xref=fam).json
        self.assertEqual({"I4", p2}, {paar["husband"]["xref"], paar["wife"]["xref"]}, "die Familie zeigt wieder auf p2")
        self.assertIsNotNone(s.get("Merges", "testbaum").json["merges"][0]["undone"])
        self.assertEqual("already-undone", s.post("MergeUndo", "testbaum", {"id": a["mergeId"]}).json["error"])
        # Noch einmal zusammenfuehren, dann p1 aendern: Rueckgaengig lehnt ab und aendert nichts
        b = s.post("Merge", "testbaum", {"xref1": p1, "xref2": p2}).json
        self.assertEqual(True, b["ok"], b)
        s.post("Fact", "testbaum", {"tag": "OCCU", "value": "Baecker"}, xref=p1)
        u = s.post("MergeUndo", "testbaum", {"id": b["mergeId"]}).json
        self.assertEqual(("changed-since", [p1]), (u["error"], [c["xref"] for c in u["changed"]]), u)
        self.assertEqual("not-found", s.get("Individual", "testbaum", xref=p2).json["error"], "nichts zurueckgedreht")
        # Fehler und Rechte
        self.assertEqual("same-record", s.post("Merge", "testbaum", {"xref1": p1, "xref2": p1}).json["error"])
        self.assertEqual("not-found", s.post("Merge", "testbaum", {"xref1": p1, "xref2": "I999"}).json["error"])
        self.assertEqual("xref-missing", s.post("Merge", "testbaum", {"xref1": p1}).json["error"])
        self.assertEqual("not-manager", U.sitzung("bearbeiter").post("Merge", "testbaum", {"xref1": "I1", "xref2": "I2", "preview": True}).json["error"])
        self.assertEqual("not-manager", U.sitzung("mitglied").post("MergeUndo", "testbaum", {"id": b["mergeId"]}).json["error"])
        self.assertEqual("not-found", s.post("MergeUndo", "testbaum", {"id": "gibtesnicht"}).json["error"])

    def test_zzz_verwalter_ohne_sofortfreigabe(self):
        """Ein Verwalter ohne auto_accept: Zusammenfuehren und Rueckgaengig sind ausstehende Aenderungen."""
        adm = U.sitzung("admin")
        p1 = self.person(adm, given="Ausstehend")
        p2 = self.person(adm, given="Ausstehend", deathDate="1901")
        v = U.sitzung("verwalter")
        try:
            a = v.post("Merge", "testbaum", {"xref1": p1, "xref2": p2}).json
            self.assertEqual((True, True), (a["ok"], a["pending"]), a)
            self.assertEqual(True, adm.get("Individual", "testbaum", xref=p2).json.get("ok", True), "p2 noch da (Loeschung wartet)")
            u = v.post("MergeUndo", "testbaum", {"id": a["mergeId"]}).json
            self.assertEqual(True, u["ok"], u)
            self.assertEqual([], umgebung.sql("SELECT change_id FROM wt_change WHERE status = 'pending' AND xref IN (?, ?)", p1, p2), "alles verworfen")
            self.assertEqual(True, adm.get("Individual", "testbaum", xref=p2).json.get("ok", True), "p2 bleibt")
            self.assertEqual("already-undone", v.post("MergeUndo", "testbaum", {"id": a["mergeId"]}).json["error"])
        finally:
            adm.post("Reject", "testbaum", {})


GEDCOML = ("_RUFNAME", "_UID", "_GOV", "_POST", "_MAIDENHEAD", "_NAME", "_GODP", "_ASSO", "_WITN", "_PRIM", "_TODO", "_CAT",
           "_PRTY", "_CDATE", "_RDATE", "_STAT", "_LOC", "_AIDN", "_DMGD", "_GOVTYPE")
GEDCOML_TABELLEN = {"I": ("wt_individuals", "i"), "F": ("wt_families", "f"), "S": ("wt_sources", "s"), "M": ("wt_media", "m")}


def gedcoml_ged(xref):
    """Der rohe Datensatz im Baum gedcoml (andere Baeume haben dieselben Kennungen)."""
    baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'gedcoml'")[0][0]
    tabelle, p = GEDCOML_TABELLEN.get(xref[0], ("wt_other", "o"))
    return umgebung.sql(f"SELECT {p}_gedcom FROM {tabelle} WHERE {p}_id = ? AND {p}_file = ?", xref, baum)[0][0]


def gedcoml_pfade(gedcom):
    """Jede Zeile mit einem GEDCOM-L-Tag oder unter einem: Pfad aus den Tags der Eltern plus eigene Zeile (ohne Ebene).
    So bleibt der Vergleich gueltig, wenn sich Werte der Eltern aendern (anderes Datum am Ereignis, anderer Aufgabentext)."""
    pfade, stapel = set(), []
    for zeile in gedcom.split("\n"):
        teile = zeile.split(" ", 2)
        if len(teile) < 2 or not teile[0].isdigit():
            continue
        ebene, tag, wert = int(teile[0]), teile[1], teile[2] if len(teile) > 2 else ""
        del stapel[ebene:]
        stapel.append(tag)
        if ebene > 0 and any(t in GEDCOML for t in stapel):
            pfade.add("/".join(stapel[:-1]) + "|" + tag + " " + wert)
    return pfade


class GedcomL(unittest.TestCase):
    """Stufe 34: alle Angaben des GEDCOM-L-Addendums lesen - und nichts davon verlieren, wenn die App schreibt."""

    def test_a_lesen(self):
        s = U.sitzung("admin")
        p = s.get("Individual", "gedcoml", xref="I1").json
        self.assertEqual(["2B7A6D3E1F904C5A8E1D2C3B4A5F6E7D8C9B"], p["uids"])
        birt = next(f for f in p["facts"] if f["tag"] == "BIRT")
        self.assertEqual([{"tag": "PLAC:_GOV", "value": "HOFNR3JO53PC", "date": None},
                          {"tag": "PLAC:_POST", "value": "29553", "date": "FROM 1993"},
                          {"tag": "PLAC:_MAIDENHEAD", "value": "JO53PC", "date": None},
                          {"tag": "ADDR:_NAME", "value": "Familie Mohwinkel", "date": None}], birt["extras"])
        self.assertEqual([], next(f for f in p["facts"] if f["tag"] == "OCCU")["extras"])
        self.assertEqual(True, p["media"][0]["highlighted"])
        aufgabe = p["tasks"][0]
        self.assertEqual(("Taufeintrag im Kirchenbuch prüfen", "Kirchenbuch", "1", "0", "open", "Eintrag gefunden auf Seite 19"),
                         (aufgabe["description"], aufgabe["category"], aufgabe["priority"], aufgabe["taskType"], aufgabe["status"], aufgabe["solution"]))
        self.assertEqual(("R1", "Pfarramt Bienenbüttel"), (aufgabe["repository"]["xref"], aufgabe["repository"]["name"]))
        self.assertEqual((2026, 2026), (aufgabe["completed"]["year"], aufgabe["reminder"]["year"]))
        fam = s.get("Family", "gedcoml", xref="F1").json
        self.assertEqual(["AAAABBBBCCCCDDDDEEEEFFFF00001111"], fam["uids"])
        # Notiz der Quelle als Verweis auf einen Notiz-Datensatz (1 NOTE @N1@): der Text der Notiz, nicht der Zeiger
        # (bis 1.26.0 fehlte in ReadActions der Import von Note)
        self.assertEqual(["Hofgeschichte"], s.get("Source", "gedcoml", xref="S1").json["notes"])
        # _STAT kommt als Fakt mit uebersetztem Wert (wie webtrees ihn zeigt)
        self.assertNotEqual("", next(f for f in fam["facts"] if f["tag"] == "_STAT")["value"])
        self.assertEqual(("6", None), (fam["tasks"][0]["priority"], fam["tasks"][0]["description"]))
        loc = s.get("Place", "gedcoml", name="Bienenbüttel").json["location"]
        self.assertEqual([{"value": "Bienenbüttel", "date": "FROM 1900", "lang": None, "abbr": "Bbüttel"},
                          {"value": "Bienenbuettel", "date": "BEF 1900", "lang": "German", "abbr": None}], loc["names"])
        self.assertEqual([{"value": "Dorf", "date": "BEF 1972", "govType": "55"},
                          {"value": "Gemeinde", "date": "FROM 1972", "govType": "54"}], loc["types"])
        self.assertEqual(("Gemeinde", "54"), (loc["type"], loc["govType"]))
        self.assertEqual([{"value": "03360004", "date": "FROM 1972", "type": "AGS"}], loc["adminIds"])
        self.assertEqual(["1200", "6500"], [d["value"] for d in loc["demographics"]])
        self.assertEqual([{"value": "29553", "date": "FROM 1993"}], loc["postalCodes"])
        self.assertEqual(("JO53PC", "evangelisch-lutherisch", ["8888DDDD8888DDDD8888DDDD8888DDDD"]),
                         (loc["maidenhead"], loc["religion"], loc["uids"]))
        # Export traegt die Zusatzangaben ebenso
        ex = next(i for i in s.get("Export", "gedcoml", page=1).json["individuals"] if i["xref"] == "I1")
        self.assertEqual(4, len(next(f for f in ex["facts"] if f["tag"] == "BIRT")["extras"]))

    def test_b_schreiben_verliert_nichts(self):
        s = U.sitzung("admin")
        xrefs = ["I1", "I2", "F1", "M1", "M2", "S1", "R1", "N1", "L1", "L2"]
        vorher = {x: gedcoml_pfade(gedcoml_ged(x)) for x in xrefs}
        self.assertGreater(sum(len(v) for v in vorher.values()), 60)
        fakten = {f["tag"]: f for f in s.get("Individual", "gedcoml", xref="I1").json["facts"]}
        ok = lambda r: self.assertEqual(True, r.json.get("ok"), r)
        # Ereignisse aendern: Datum, Beruf, Name
        ok(s.post("Fact", "gedcoml", {"factId": fakten["BIRT"]["id"], "tag": "BIRT", "date": "4 MAR 1850",
                                      "place": "Hof Nr. 3, Bienenbüttel"}, xref="I1"))
        ok(s.post("Fact", "gedcoml", {"factId": fakten["OCCU"]["id"], "tag": "OCCU", "value": "Hofbauer"}, xref="I1"))
        ok(s.post("Fact", "gedcoml", {"factId": fakten["NAME"]["id"], "value": "Johann Hinrich /Mohwinkel/"}, xref="I1"))
        # Paten unveraendert zurueckschreiben, wie der Dialog es tut, wenn man nur speichert
        bapm = next(f for f in s.get("Individual", "gedcoml", xref="I1").json["facts"] if f["tag"] == "BAPM")
        ok(s.post("Association", "gedcoml", {"factId": bapm["id"],
            # wie der Paten-Dialog: rela nur bei "other", die Notiz nur, wenn sie geaendert wurde
            "linked": [{"xref": a["xref"], "role": a["role"], **({"rela": a["rela"]} if a["role"] == "other" else {})} for a in bapm["associates"]],
            "free": [{"text": a["text"], "role": a["role"]} for a in bapm["freeAssociates"]]}, xref="I1"))
        # Quelle zitieren, Aufgabe aendern, Medium umbenennen
        birt = next(f for f in s.get("Individual", "gedcoml", xref="I1").json["facts"] if f["tag"] == "BIRT")
        ok(s.post("Citation", "gedcoml", {"factId": birt["id"], "source": "S1", "page": "S. 19"}, xref="I1"))
        aufgabe = s.get("Individual", "gedcoml", xref="I1").json["tasks"][0]
        ok(s.post("Task", "gedcoml", {"factId": aufgabe["factId"], "text": "Taufeintrag und Paten prüfen", "date": "2 OCT 2026",
                                      "note": "Pfarramt angeschrieben"}, xref="I1"))
        ok(s.post("MediaObject", "gedcoml", {"title": "Hof Mohwinkel um 1900"}, xref="M1"))
        # Familie: Heirat und Aufgabe
        fam = s.get("Family", "gedcoml", xref="F1").json
        marr = next(f for f in fam["facts"] if f["tag"] == "MARR")
        ok(s.post("Fact", "gedcoml", {"factId": marr["id"], "tag": "MARR", "date": "12 MAY 1875", "place": "Bienenbüttel"}, xref="F1"))
        ok(s.post("Task", "gedcoml", {"factId": fam["tasks"][0]["factId"], "text": "Heiratseintrag suchen (Standesamt)"}, xref="F1"))
        # Quelle, Archiv, Orte
        ok(s.post("Source", "gedcoml", {"author": "Pfarramt"}, xref="S1"))
        ok(s.post("Repository", "gedcoml", {"name": "Pfarramt Bienenbüttel (Archiv)"}, xref="R1"))
        ok(s.post("Place", "gedcoml", {"name": "Bienenbüttel", "lat": 53.15, "lng": 10.49, "type": "Samtgemeinde"}))
        ok(s.post("Place", "gedcoml", {"name": "Hof Nr. 3, Bienenbüttel", "type": "Bauernhof"}))
        # Umbenennen hin und zurueck
        ok(s.post("PlaceRename", "gedcoml", {"from": "Hof Nr. 3, Bienenbüttel", "to": "Hof Nr. 3a, Bienenbüttel"}))
        ok(s.post("PlaceRename", "gedcoml", {"from": "Hof Nr. 3a, Bienenbüttel", "to": "Hof Nr. 3, Bienenbüttel"}))
        # Text, Datum und Notiz der Aufgaben hat der Test selbst geaendert
        geaendert = re.compile(r"^@[^@]+@(\|_TODO |/_TODO\|(DATE|NOTE) )")
        verloren = {x: sorted(p for p in vorher[x] - gedcoml_pfade(gedcoml_ged(x)) if not geaendert.match(p)) for x in xrefs}
        self.assertEqual({x: [] for x in xrefs}, verloren)

    def test_c_schreiben_stufe35(self):
        """Stufe 35: Familienstand ueber Fact (roher Wert in gedcomValue), Hauptbild mit _PRIM, Aufgabenfelder."""
        s = U.sitzung("admin")
        ok = lambda r: self.assertEqual(True, r.json.get("ok"), r)
        stat = next(f for f in s.get("Family", "gedcoml", xref="F1").json["facts"] if f["tag"] == "_STAT")
        self.assertEqual("NOT MARRIED", stat["gedcomValue"])
        ok(s.post("Fact", "gedcoml", {"factId": stat["id"], "value": "NEVER MARRIED"}, xref="F1"))
        self.assertIn("\n1 _STAT NEVER MARRIED", gedcoml_ged("F1"))
        self.assertIsNone(next(f for f in s.get("Family", "gedcoml", xref="F1").json["facts"] if f["tag"] == "MARR")["gedcomValue"])
        # Hauptbild: zweites Medium anlegen und zum Hauptbild machen - _PRIM wandert mit
        medien = s.get("Individual", "gedcoml", xref="I1").json["media"]
        self.assertEqual([("M1", True), ("M2", False)], [(m["xref"], m["highlighted"]) for m in medien])
        zweit = next(m for m in medien if m["xref"] == "M2")
        ok(s.post("PrimaryMedia", "gedcoml", {"media": zweit["xref"]}, xref="I1"))
        g = gedcoml_ged("I1")
        self.assertIn("1 OBJE @" + zweit["xref"] + "@\n2 _PRIM Y", g)
        self.assertNotIn("1 OBJE @M1@\n2 _PRIM Y", g)
        medien = s.get("Individual", "gedcoml", xref="I1").json["media"]
        self.assertEqual([("M2", True), ("M1", True)], [(m["xref"], m["highlighted"]) for m in medien])  # M1 traegt _PRIM noch an der Datei
        # Aufgabe mit allen Feldern anlegen, dann nur den Status aendern
        a = s.post("Task", "gedcoml", {"text": "Grabstein fotografieren", "description": "Friedhof Bienenbüttel\nzweite Reihe",
            "category": "Friedhof", "priority": "3", "taskType": "2", "status": "open", "reminder": "1 MAY 2027", "repository": "R1"}, xref="I2").json
        self.assertEqual(True, a.get("ok"), a)
        g = gedcoml_ged("I2")
        for zeile in ("2 DESC Friedhof Bienenbüttel\n3 CONT zweite Reihe", "2 _CAT Friedhof", "2 _PRTY 3", "2 TYPE 2", "2 STAT open", "2 _RDATE 1 MAY 2027", "2 REPO @R1@"):
            self.assertIn(zeile, g)
        t = s.get("Individual", "gedcoml", xref="I2").json["tasks"][0]
        ok(s.post("Task", "gedcoml", {"factId": t["factId"], "text": t["text"], "status": "completed", "completed": "2 MAY 2027",
                                      "solution": "Foto im Archiv", "reminder": ""}, xref="I2"))
        t = s.get("Individual", "gedcoml", xref="I2").json["tasks"][0]
        self.assertEqual(("completed", 2027, "Foto im Archiv", None, "Friedhof", "3"),
                         (t["status"], t["completed"]["year"], t["solution"], t["reminder"], t["category"], t["priority"]))


class Ausschnitt(unittest.TestCase):
    """Stufe 38: Ausschnitt eines Medienverweises (GEDCOM 7 CROP) - jede Person ihr Teil desselben Bildes."""

    def test_ausschnitt(self):
        s = U.sitzung("admin")
        ausschnitt = {"top": 10, "left": 20, "height": 30, "width": 40}

        def medien():
            return {m["xref"]: m["crop"] for m in s.get("Individual", "gedcoml", xref="I2").json["media"]}

        # Noch nicht verknuepft: MediaCrop verknuepft mit Ausschnitt
        self.assertNotIn("M1", medien())
        a = s.post("MediaCrop", "gedcoml", {"media": "M1", "crop": ausschnitt}, xref="I2").json
        self.assertEqual((True, "M1"), (a.get("ok"), a.get("media")), a)
        self.assertIn("1 OBJE @M1@\n2 CROP\n3 TOP 10\n3 LEFT 20\n3 HEIGHT 30\n3 WIDTH 40", gedcoml_ged("I2"))
        self.assertEqual(ausschnitt, medien()["M1"])
        # Aendern ersetzt den Ausschnitt, die Verknuepfung bleibt eine
        ausschnitt = {"top": 0, "left": 5, "height": 100, "width": 80}
        self.assertEqual(True, s.post("MediaCrop", "gedcoml", {"media": "M1", "crop": ausschnitt}, xref="I2").json.get("ok"))
        self.assertEqual(1, gedcoml_ged("I2").count("1 OBJE @M1@"))
        self.assertEqual(1, gedcoml_ged("I2").count("2 CROP"))
        self.assertEqual(ausschnitt, medien()["M1"])
        # Die andere Person mit demselben Bild behaelt ihr Bild ohne Ausschnitt
        self.assertIsNone(next(m for m in s.get("Individual", "gedcoml", xref="I1").json["media"] if m["xref"] == "M1")["crop"])
        # Ungueltig
        for falsch in ({"top": -1, "left": 0, "height": 1, "width": 1}, {"top": 0, "left": 0, "height": 0, "width": 1},
                       {"top": 0, "left": 0, "height": 1}, {"top": "1", "left": 0, "height": 1, "width": 1}, "10,20,30,40"):
            r = s.post("MediaCrop", "gedcoml", {"media": "M1", "crop": falsch}, xref="I2")
            self.assertEqual((400, "invalid-crop"), (r.json.get("status"), r.json.get("error")), falsch)
        self.assertEqual("media-not-found", s.post("MediaCrop", "gedcoml", {"media": "M99", "crop": None}, xref="I2").json.get("error"))
        # webtrees kennt CROP als Tag des Moduls: das Bearbeitungsformular markiert es nicht als unbekannt (rot)
        fakt = next(m for m in s.get("Individual", "gedcoml", xref="I2").json["media"] if m["xref"] == "M1")["factId"]
        with s.oeffner.open(s.url(f"/tree/gedcoml/edit-fact/I2/{fakt}"), timeout=60) as r:
            formular = r.read().decode("utf-8", "replace")
        self.assertIn("CROP", formular)
        self.assertNotIn('<span class="error"', formular)
        # null entfernt den Ausschnitt, die Verknuepfung bleibt
        self.assertEqual(True, s.post("MediaCrop", "gedcoml", {"media": "M1", "crop": None}, xref="I2").json.get("ok"))
        self.assertNotIn("CROP", gedcoml_ged("I2"))
        self.assertIsNone(medien()["M1"])
        # Gaeste und Mitglieder duerfen nicht
        for rolle in (None, "mitglied"):
            r = U.sitzung(rolle).post("MediaCrop", "gedcoml", {"media": "M1", "crop": None}, xref="I2")
            self.assertNotEqual(True, (r.json or {}).get("ok"), rolle)
        s.post("UnlinkMedia", "gedcoml", {"media": "M1"}, xref="I2")

    def test_notizen_am_bild(self):
        """Stufe 52: die Notizen eines Medienobjekts stehen an jeder seiner Dateien."""
        s = U.sitzung("admin")
        objekt = s.get("MediaObject", "gedcoml", xref="M1").json
        self.assertEqual(["Blick von der Dorfstraße"], objekt.get("files", [{}])[0].get("notes"), objekt)
        # jede Datei jedes Medienobjekts traegt das Feld, ohne Notiz als leere Liste
        for person in s.get("Individuals", "gedcoml").json["data"]:
            for m in s.get("Individual", "gedcoml", xref=person["xref"]).json.get("media", []):
                self.assertIsInstance(m["notes"], list)

    def test_medienobjekt_familien_und_quellen(self):
        """Stufe 53: ein Medienobjekt nennt auch die Familien und Quellen, an denen es haengt."""
        s = U.sitzung("admin")
        m1 = s.get("MediaObject", "gedcoml", xref="M1").json
        self.assertEqual([{"xref": "S1", "title": "Kirchenbuch Bienenbüttel"}], m1["sources"], m1)
        self.assertEqual([], m1["families"])
        m2 = s.get("MediaObject", "gedcoml", xref="M2").json
        self.assertEqual([("F1", "I1", "I2")], [(f["xref"], f["husband"], f["wife"]) for f in m2["families"]], m2)
        self.assertTrue(m2["families"][0]["name"])
        self.assertEqual([], m2["sources"])

    def test_medienobjekt(self):
        """Stufe 40: wer auf einem Bild markiert ist - alle verknuepften Personen mit ihrem Ausschnitt."""
        s = U.sitzung("admin")
        ausschnitt = {"top": 1, "left": 2, "height": 3, "width": 4}
        s.post("MediaCrop", "gedcoml", {"media": "M1", "crop": ausschnitt}, xref="I2")
        m = s.get("MediaObject", "gedcoml", xref="M1").json
        self.assertEqual(("M1", True), (m["xref"], m["canEdit"]))
        self.assertTrue(m["files"])
        personen = {p["xref"]: p["crop"] for p in m["people"]}
        self.assertEqual(ausschnitt, personen["I2"])
        self.assertIsNone(personen["I1"])
        self.assertTrue(all(p["factId"] for p in m["people"]))
        self.assertEqual("not-found", s.get("MediaObject", "gedcoml", xref="M99").json.get("error"))
        s.post("UnlinkMedia", "gedcoml", {"media": "M1"}, xref="I2")

    def test_portrait(self):
        """Stufe 39: thumb zeigt den Ausschnitt des Hauptfotos (Route Portrait)."""
        import struct
        import zlib
        s = U.sitzung("admin")
        # 100 x 60: links rot, rechts blau
        zeile = b"\x00" + (b"\xff\x00\x00" * 50) + (b"\x00\x00\xff" * 50)
        def block(art, daten):
            return struct.pack(">I", len(daten)) + art + daten + struct.pack(">I", zlib.crc32(art + daten) & 0xffffffff)
        png = (b"\x89PNG\r\n\x1a\n" + block(b"IHDR", struct.pack(">IIBBBBB", 100, 60, 8, 2, 0, 0, 0))
               + block(b"IDAT", zlib.compress(zeile * 60)) + block(b"IEND", b""))
        rumpf, art = manifest.multipart({"title": "Rot und Blau"}, ("rotblau.png", png, "image/png"))
        req = urllib.request.Request(s.url("/module/_api4webtrees_/Media/gedcoml", xref="I2"), data=rumpf, method="POST")
        req.add_header("Content-Type", art)
        req.add_header("X-CSRF-TOKEN", s.csrf)
        m = s._senden(req).json["media"]
        self.assertEqual(True, s.post("PrimaryMedia", "gedcoml", {"media": m}, xref="I2").json.get("ok"))

        def thumb():
            return s.get("Individual", "gedcoml", xref="I2").json["person"]["thumb"]

        def bild(url):
            with s.oeffner.open(url, timeout=60) as r:
                return r.headers.get("Content-Type"), r.read()

        self.assertNotIn("Portrait", thumb())
        s.post("MediaCrop", "gedcoml", {"media": m, "crop": {"top": 0, "left": 0, "height": 60, "width": 50}}, xref="I2")
        rot_url = thumb()
        self.assertIn("Portrait", rot_url)
        art, rot = bild(rot_url)
        self.assertEqual("image/png", art)
        self.assertEqual((200, 200), struct.unpack(">II", rot[16:24]))
        # Stufe 66: size waehlt die Kantenlaenge (200, 400, 800); alles andere gibt 200
        for size, kante in (("400", 400), ("800", 800), ("200", 200), ("123", 200), ("gross", 200)):
            self.assertEqual((kante, kante), struct.unpack(">II", bild(rot_url + "&size=" + size)[1][16:24]), size)
        s.post("MediaCrop", "gedcoml", {"media": m, "crop": {"top": 0, "left": 50, "height": 60, "width": 50}}, xref="I2")
        blau_url = thumb()
        self.assertNotEqual(rot_url, blau_url, "neuer Ausschnitt, neue Adresse")
        self.assertNotEqual(rot, bild(blau_url)[1])
        # Ueber den Rand: endet am Rand statt zu scheitern
        s.post("MediaCrop", "gedcoml", {"media": m, "crop": {"top": 50, "left": 90, "height": 500, "width": 500}}, xref="I2")
        self.assertEqual("image/png", bild(thumb())[0])
        # Ohne Ausschnitt wieder die Vorschau von webtrees; Portrait meldet no-portrait
        s.post("MediaCrop", "gedcoml", {"media": m, "crop": None}, xref="I2")
        self.assertNotIn("Portrait", thumb())
        self.assertEqual("no-portrait", s.get("Portrait", "gedcoml", xref="I2").json.get("error"))
        s.post("UnlinkMedia", "gedcoml", {"media": m}, xref="I2")


    @staticmethod
    def rot_blau():
        """100 x 60: links rot, rechts blau."""
        import struct
        import zlib
        zeile = b"\x00" + (b"\xff\x00\x00" * 50) + (b"\x00\x00\xff" * 50)
        def block(art, daten):
            return struct.pack(">I", len(daten)) + art + daten + struct.pack(">I", zlib.crc32(art + daten) & 0xffffffff)
        return (b"\x89PNG\r\n\x1a\n" + block(b"IHDR", struct.pack(">IIBBBBB", 100, 60, 8, 2, 0, 0, 0))
                + block(b"IDAT", zlib.compress(zeile * 60)) + block(b"IEND", b""))

    @staticmethod
    def hochladen(s, baum, xref, png):
        rumpf, art = manifest.multipart({"title": "Rot und Blau"}, ("drehen.png", png, "image/png"))
        req = urllib.request.Request(s.url(f"/module/_api4webtrees_/Media/{baum}", xref=xref), data=rumpf, method="POST")
        req.add_header("Content-Type", art)
        req.add_header("X-CSRF-TOKEN", s.csrf)
        return s._senden(req).json["media"]

    def test_drehen_wartet(self):
        """Stufe 69: ohne automatische Freigabe warten neue Datei und Rahmen zusammen; abgelehnt bleibt beides wie vorher."""
        s = U.sitzung("admin")
        m = self.hochladen(s, "testbaum", "I1", self.rot_blau())
        s.post("MediaCrop", "testbaum", {"media": m, "crop": {"top": 0, "left": 0, "height": 60, "width": 50}}, xref="I1")
        vorher = s.get("MediaObject", "testbaum", xref=m).json["files"][0]["path"]
        b = U.sitzung("bearbeiter").post("MediaRotate", "testbaum", {"quarterTurns": 1}, xref=m).json
        self.assertEqual((True, True, 1), (b.get("ok"), b.get("pending"), b.get("turnedCrops")), b)
        self.assertTrue(os.path.exists(os.path.join(umgebung.WT, "data", "media", b["file"])), b)
        s.post("Reject", "testbaum", {}, xref=m)
        s.post("Reject", "testbaum", {}, xref="I1")
        self.assertEqual(vorher, s.get("MediaObject", "testbaum", xref=m).json["files"][0]["path"])
        rahmen = next(x for x in s.get("Individual", "testbaum", xref="I1").json["media"] if x["xref"] == m)["crop"]
        self.assertEqual({"top": 0, "left": 0, "height": 60, "width": 50}, rahmen)
        s.post("UnlinkMedia", "testbaum", {"media": m}, xref="I1")

    def test_drehen(self):
        """Stufe 69: Bild drehen - die Datei dreht sich, die Ausschnitte aller Verweise drehen mit."""
        s = U.sitzung("admin")
        m = self.hochladen(s, "gedcoml", "I2", self.rot_blau())
        # Rahmen um die linke (rote) Haelfte
        s.post("MediaCrop", "gedcoml", {"media": m, "crop": {"top": 0, "left": 0, "height": 60, "width": 50}}, xref="I2")

        for falsch in (0, 4, "1", None):
            r = s.post("MediaRotate", "gedcoml", {"quarterTurns": falsch}, xref=m)
            self.assertEqual("invalid-turns", r.json.get("error"), falsch)
        self.assertNotEqual(True, (U.sitzung(None).post("MediaRotate", "gedcoml", {"quarterTurns": 1}, xref=m).json or {}).get("ok"))

        a = s.post("MediaRotate", "gedcoml", {"quarterTurns": 1}, xref=m).json
        self.assertEqual((True, 1), (a.get("ok"), a.get("turnedCrops")), a)
        # Im Uhrzeigersinn: 60 x 100, die rote linke Haelfte liegt jetzt oben - und der Rahmen mit ihr
        pfad = s.get("MediaObject", "gedcoml", xref=m).json["files"][0]["path"]
        datei = os.path.join(umgebung.WT, "data", "media", pfad)
        bild = subprocess.run(["php", "-r", f"$i = imagecreatefrompng('{datei}'); echo imagesx($i), ' ', imagesy($i), ' ', "
                               "dechex(imagecolorat($i, 30, 10)), ' ', dechex(imagecolorat($i, 30, 90));"],
                              capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(["60", "100", "ff0000", "ff"], bild)
        rahmen = next(x for x in s.get("Individual", "gedcoml", xref="I2").json["media"] if x["xref"] == m)["crop"]
        self.assertEqual({"top": 0, "left": 0, "height": 50, "width": 60}, rahmen)
        # Das gedrehte Bild ist eine neue Datei, die alte bleibt fuer die Verwaltung liegen
        self.assertEqual((a["file"], True), (pfad, pfad.endswith("-turned.png")), a)
        self.assertTrue(os.path.exists(os.path.join(umgebung.WT, "data", "media", pfad.replace("-turned", ""))))

        s.post("UnlinkMedia", "gedcoml", {"media": m}, xref="I2")

    def test_dateiname_gedreht(self):
        """Stufe 69: das gedrehte Bild bekommt einen freien Namen, ohne den Zusatz zu stapeln."""
        code = (f"require '{umgebung.MODUL}/src/WriteActions.php'; final class T {{ use \\Api4Webtrees\\WriteActions; }} "
                "$belegt = ['a/foto-turned.jpg']; $f = fn ($n) => in_array($n, $belegt, true); "
                "echo json_encode([T::turnedFilename('a/foto.jpg', $f), T::turnedFilename('a/foto-turned.jpg', $f), "
                "T::turnedFilename('a/foto-turned-2.jpg', $f), T::turnedFilename('scan', $f)]);")
        namen = json.loads(subprocess.run(["php", "-r", code], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(["a/foto-turned-2.jpg", "a/foto-turned-2.jpg", "a/foto-turned-2.jpg", "scan-turned"], namen)

    def test_exif_bleibt(self):
        """Stufe 69: das gedrehte JPEG behaelt die EXIF-Daten des alten, mit Ausrichtung 1 und ohne altes Vorschaubild."""
        import base64
        import struct
        jpeg = base64.b64decode(subprocess.run(
            ["php", "-r", "$i = imagecreatetruecolor(4, 2); ob_start(); imagejpeg($i); echo base64_encode(ob_get_clean());"],
            capture_output=True, text=True, check=True).stdout)
        # IFD0 mit Kamera (0x010F, ASCII) und Ausrichtung 6, danach ein Verweis auf IFD1 (Vorschaubild)
        kamera = b"Testcam\x00"
        tiff = (b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 2)
                + struct.pack("<HHII", 0x010F, 2, len(kamera), 38) + struct.pack("<HHIHH", 0x0112, 3, 1, 6, 0)
                + struct.pack("<I", 46) + kamera)
        app1 = b"\xff\xe1" + struct.pack(">H", len(tiff) + 8) + b"Exif\x00\x00" + tiff
        original = jpeg[:2] + app1 + jpeg[2:]
        code = (f"require '{umgebung.MODUL}/src/WriteActions.php'; final class T {{ use \\Api4Webtrees\\WriteActions; }} "
                "[$a, $b] = explode(',', stream_get_contents(STDIN)); "
                "echo base64_encode(T::withExif(base64_decode($a), base64_decode($b)));")
        ein = base64.b64encode(original) + b"," + base64.b64encode(original)
        aus = base64.b64decode(subprocess.run(["php", "-r", code], input=ein, capture_output=True, check=True).stdout)
        self.assertEqual(1, aus.count(b"Exif\x00\x00"))
        self.assertIn(b"Testcam", aus)
        neu = aus[aus.index(b"Exif\x00\x00") + 6:]
        self.assertEqual((0x0112, 1), struct.unpack("<HHIH", neu[22:32])[0:4:3])
        self.assertEqual(0, struct.unpack("<I", neu[34:38])[0])
        # Ohne EXIF oder bei PNG bleibt das gedrehte Bild, wie es ist
        roh = base64.b64decode(subprocess.run(["php", "-r", code], input=base64.b64encode(jpeg) + b"," + base64.b64encode(jpeg),
                                              capture_output=True, check=True).stdout)
        self.assertEqual(jpeg, roh)

    def test_ausschnitt_drehen(self):
        """Stufe 69: Ausschnitte drehen rechnerisch richtig, auch mit fehlenden Angaben und mehreren Vierteldrehungen."""
        dreh = api_modul_turned_crop
        self.assertEqual({"TOP": 0, "LEFT": 0, "HEIGHT": 50, "WIDTH": 60}, dreh({"top": 0, "left": 0, "height": 60, "width": 50}, 100, 60, 1))
        self.assertEqual({"TOP": 0, "LEFT": 50, "HEIGHT": 60, "WIDTH": 50}, dreh({"top": 0, "left": 0, "height": 60, "width": 50}, 100, 60, 2))
        self.assertEqual({"TOP": 50, "LEFT": 0, "HEIGHT": 50, "WIDTH": 60}, dreh({"top": 0, "left": 0, "height": 60, "width": 50}, 100, 60, 3))
        self.assertEqual({"TOP": 0, "LEFT": 0, "HEIGHT": 100, "WIDTH": 60}, dreh({"top": None, "left": None, "height": None, "width": None}, 100, 60, 1))

class Zugang(unittest.TestCase):
    """Stufe 36: wer ein Ereignis, eine Person, eine Familie sehen darf - fuer Buecher, die weitergegeben werden (Issue 21)."""

    def test_zugang(self):
        s = U.sitzung("admin")
        i1 = s.get("Individual", "testbaum", xref="I1").json
        self.assertEqual("visitor", i1["person"]["access"])
        berufe = {f["value"]: f["access"] for f in i1["facts"] if f["tag"] == "OCCU"}
        # andere Tests legen weitere Berufe an I1 an - geprueft werden die beiden aus dem Testbaum
        self.assertEqual(("visitor", "member"), (berufe["Schmied"], berufe["Markerberuf"]))
        # RESN locked sperrt nur das Bearbeiten, nicht das Ansehen
        self.assertEqual("visitor", next(f for f in i1["facts"] if f["tag"] == "RELI")["access"])
        self.assertEqual("visitor", next(f for f in i1["facts"] if f["tag"] == "NAME")["access"])
        self.assertIn("OCCU", i1["person"]["restricted"])
        # Paten tragen ihre Sichtbarkeit: an der Taufe von I1 ist der lebende I3 Pate, I5 vertraulich
        paten = {a["xref"]: a["access"] for f in i1["facts"] if f["tag"] == "CHR" for a in f["associates"]}
        self.assertEqual(("member", "manager"), (paten["I3"], paten["I5"]))
        self.assertEqual("manager", s.get("Individual", "testbaum", xref="I5").json["person"]["access"])
        # I3 lebt; der Testbaum verbirgt Lebende vor Besuchern
        lebend = s.get("Individual", "testbaum", xref="I3").json["person"]
        self.assertEqual(("member", "member"), (lebend["access"], lebend["nameAccess"]))
        self.assertEqual("visitor", i1["person"]["nameAccess"])
        # webtrees verbirgt eine Familie, sobald ein Mitglied privat ist: F1 hat das vertrauliche Kind I5
        self.assertEqual("manager", s.get("Family", "testbaum", xref="F1").json["access"])
        # F2 hat das lebende Kind I3: fuer Besucher verborgen, fuer Mitglieder sichtbar
        self.assertEqual("member", s.get("Family", "testbaum", xref="F2").json["access"])
        ex = s.get("Export", "testbaum", page=1).json
        self.assertTrue(all("access" in f for f in ex["families"]))
        self.assertIn("member", [f["access"] for f in next(i for i in ex["individuals"] if i["xref"] == "I1")["facts"] if f["tag"] == "OCCU"])


class Schreiben(unittest.TestCase):
    def fakten(self, s, xref):
        return s.get("Individual", "testbaum", xref=xref).json["facts"]

    def beruf_anlegen(self, s, wert, **extra):
        return s.post("Fact", "testbaum", {"tag": "OCCU", "value": wert}, xref="I1", **extra)

    def test_adresse_am_ereignis(self):
        """Stufe 33: Adresse lesen und schreiben; Ort aendern und Adresse leeren laesst den Rest des Ereignisses stehen."""
        s = U.sitzung("admin")
        p = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Adresse", "surname": "Probe", "sex": "F", "dead": True}).json["xref"]
        s.post("Fact", "testbaum", {"tag": "RESI", "date": "FROM 1850 TO 1870", "place": "Offenbach", "address": "Klosterstraße 3\nHinterhaus", "note": "Mieter"}, xref=p)
        resi = next(f for f in self.fakten(s, p) if f["tag"] == "RESI")
        self.assertEqual("Klosterstraße 3\nHinterhaus", resi["address"])
        self.assertIsNone(next(f for f in self.fakten(s, p) if f["tag"] == "NAME")["address"])
        g = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = ?", p)[0][0]
        self.assertIn("\n2 ADDR Klosterstraße 3\n3 CONT Hinterhaus\n2 PLAC Offenbach", g)
        # Ort auf den Hof, Adresse weg: Datum und Notiz bleiben
        s.post("Fact", "testbaum", {"factId": resi["id"], "tag": "RESI", "place": "Klosterstraße 3, Offenbach", "address": ""}, xref=p)
        resi = next(f for f in self.fakten(s, p) if f["tag"] == "RESI")
        self.assertIsNone(resi["address"])
        self.assertEqual("Klosterstraße 3, Offenbach", resi["place"]["name"])
        g = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = ?", p)[0][0]
        self.assertNotIn("ADDR", g)
        self.assertIn("2 DATE FROM 1850 TO 1870", g)
        self.assertIn("2 NOTE Mieter", g)
        # Export liefert das Feld ebenso
        ex = next(i for i in s.get("Export", "testbaum", page=1).json["individuals"] if i["xref"] == p)
        self.assertIn("address", next(f for f in ex["facts"] if f["tag"] == "RESI"))
        s.post("DeleteRecord", "testbaum", {}, xref=p)

    def test_gast_darf_nicht_schreiben(self):
        a = self.beruf_anlegen(U.sitzung(), "Gastberuf")
        self.assertEqual(False, a.json and a.json.get("ok"), a)
        self.assertNotIn("Gastberuf", U.sitzung("verwalter").get("Individual", "testbaum", xref="I1").text)

    def test_mitglied_darf_nicht_schreiben(self):
        a = self.beruf_anlegen(U.sitzung("mitglied"), "Mitgliedberuf")
        self.assertEqual({"ok": False, "error": "not-editable", "status": 403}, a.json)

    def test_ohne_csrf_wird_nichts_ausgefuehrt(self):
        s = U.sitzung("admin")
        a = self.beruf_anlegen(s, "Ohnecsrf", csrf=False)
        self.assertIn(a.status, (302, 303), a)  # webtrees CheckCsrf: Umleitung statt Ausfuehrung
        self.assertNotIn("Ohnecsrf", U.sitzung("verwalter").get("Individual", "testbaum", xref="I1").text)

    def test_bearbeiter_schreibt_als_ausstehende_aenderung(self):
        s = U.sitzung("bearbeiter")
        a = self.beruf_anlegen(s, "Bearbeiterberuf")
        self.assertEqual(True, a.json["ok"], a)
        self.assertEqual(True, a.json["pending"], "ohne auto_accept muss die Aenderung auf Freigabe warten")
        # Gaeste sehen ausstehende Aenderungen nicht
        self.assertNotIn("Bearbeiterberuf", U.sitzung().get("Individual", "testbaum", xref="I1").text)
        pending = U.sitzung("verwalter").get("Pending", "testbaum")
        self.assertIn("I1", pending.text)

    def test_admin_mit_auto_accept_schreibt_sofort(self):
        s = U.sitzung("admin")
        a = self.beruf_anlegen(s, "Adminberuf")
        self.assertEqual((True, False), (a.json["ok"], a.json["pending"]), a)
        self.assertIn("Adminberuf", U.sitzung().get("Individual", "testbaum", xref="I1").text)

    def test_vertrauliche_person_fuer_bearbeiter_nicht_bearbeitbar(self):
        a = U.sitzung("bearbeiter").post("Fact", "testbaum", {"tag": "OCCU", "value": "x"}, xref="I5")
        self.assertEqual("private", a.json["error"], a)

    def test_gesperrtes_ereignis_nicht_loeschbar(self):
        s = U.sitzung("bearbeiter")
        reli = [f for f in self.fakten(s, "I1") if f.get("tag") == "RELI"]
        self.assertEqual(1, len(reli), "RELI mit RESN locked muss sichtbar sein")
        a = s.post("DeleteFact", "testbaum", {"factId": reli[0]["id"]}, xref="I1")
        self.assertEqual("fact-locked", a.json["error"], a)

    def test_details(self):
        """Stufe 37: Angaben ohne eigenes Feld kommen als details - Bezeichnung und Wert, wie webtrees sie zeigt."""
        s = U.sitzung("admin")
        a = s.post("Fact", "testbaum", {"gedcom": "1 DEAT\n2 DATE 1900\n2 AGE 72y\n2 CAUS Fieber\n2 AGNC Standesamt"}, xref="I3")
        self.assertEqual(True, a.json["ok"], a)
        tod = next(f for f in s.get("Individual", "testbaum", xref="I3").json["facts"] if f["tag"] == "DEAT" and f["date"] and f["date"]["year"] == 1900)
        self.assertEqual([("AGE", 0), ("CAUS", 0), ("AGNC", 0)], [(d["tag"], d["level"]) for d in tod["details"]])
        self.assertTrue(all(d["label"] for d in tod["details"]), tod["details"])
        self.assertIn("72", tod["details"][0]["value"])
        self.assertEqual(("Fieber", "Standesamt"), (tod["details"][1]["value"], tod["details"][2]["value"]))
        self.assertEqual(True, s.post("DeleteFact", "testbaum", {"factId": tod["id"]}, xref="I3").json["ok"])

    def test_person_anlegen(self):
        s = U.sitzung("admin")
        a = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Neue", "surname": "Testperson", "sex": "F",
                                                  "dead": True, "birthDate": "1850"})
        self.assertEqual(True, a.json["ok"], a)
        self.assertIn("Testperson", s.get("Individual", "testbaum", xref=a.json["xref"]).text)

    def test_quellenverweis_mit_seite(self):
        # Die Seitenangabe (3 PAGE, mehrzeilig) kommt mit; eine vertrauliche Quelle nur fuer den Verwalter.
        # Gaesten zeigt webtrees in diesem Baum keine Quellen - dann auch keine Seite (das deckt der Lecktest ab).
        for benutzer, sieht_konfidenz in (("verwalter", True), ("bearbeiter", False), ("mitglied", False)):
            fakten = U.sitzung(benutzer).get("Individual", "testbaum", xref="I1").json["facts"]
            geburt = next(f for f in fakten if f.get("tag") == "BIRT")
            q = geburt["sources"]
            self.assertEqual((1, "S1", "Kirchenbuch Offenbach", "Taufen 1800,\nNr. 4"), (len(q), q[0]["xref"], q[0]["title"], q[0]["page"]), benutzer)
            tod = next(f for f in fakten if f.get("tag") == "DEAT")
            self.assertEqual(sieht_konfidenz, any(q.get("page") == "Markerkonfidenz-Seite" for q in tod["sources"]), benutzer)
        gast = U.sitzung().get("Individual", "testbaum", xref="I1").json["facts"]
        self.assertNotIn("Taufen 1800", json.dumps(gast, ensure_ascii=False))

    def test_quellenverweis_vollstaendig(self):
        # Stufe 18: Qualitaet, Datum und Text der Fundstelle, Notiz - und Text-Quellen ohne Datensatz
        fakten = U.sitzung("bearbeiter").get("Individual", "testbaum", xref="I1").json["facts"]
        q = next(f for f in fakten if f.get("tag") == "BIRT")["sources"][0]
        self.assertEqual(3, q["quality"])
        self.assertEqual("2 MAR 1800", q["date"]["gedcom"])
        self.assertEqual("Theodor, Sohn des\nSchmieds, getauft", q["text"])
        self.assertEqual(["Eintrag gut lesbar"], q["notes"])
        beruf = next(f for f in fakten if f.get("tag") == "OCCU" and f.get("value") == "Schmied")
        self.assertEqual([("", "laut Martha Meier", ["mündlich 1950"])], [(x["xref"], x["title"], x["notes"]) for x in beruf["sources"]])

    def test_quellen_liste_und_einzeln(self):
        s = U.sitzung("bearbeiter")
        liste = s.get("Sources", "testbaum").json
        self.assertEqual(["S1"], [x["xref"] for x in liste["sources"]])  # S2 ist vertraulich
        s1 = liste["sources"][0]
        self.assertEqual(("Pfarramt Offenbach", "Offenbach, 1790–1830", "Bistumsarchiv Mainz", "KB 12", 4),
                         (s1["author"], s1["publication"], s1["repository"], s1["callNumber"], s1["uses"]))
        einzeln = s.get("Source", "testbaum", xref="S1").json
        self.assertEqual("Taufen, Trauungen, Begräbnisse", einzeln["text"])
        self.assertEqual(["Digitalisat im Archiv"], einzeln["notes"])
        self.assertEqual({("I1", ("Geburt", "Kindstaufe")), ("I2", ("Tod",))}, {(p["xref"], tuple(p["facts"])) for p in einzeln["individuals"]})
        self.assertEqual("private", s.get("Source", "testbaum", xref="S2").json["error"])
        verwalter = U.sitzung("verwalter").get("Sources", "testbaum").json
        self.assertEqual(["Kirchenbuch Offenbach", "Markerkonfidenz-Quelle"], [x["title"] for x in verwalter["sources"]])

    def test_quellenverweis_schreiben(self):
        # Verweis anlegen, gezielt aendern, verschieben, loeschen - das Ereignis und die anderen Teile bleiben unberuehrt.
        # Die Kennung des Ereignisses aendert sich mit jedem Schreiben (Hash); die Antwort liefert die neue.
        s = U.sitzung("admin")
        a = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Zita", "surname": "Quell", "sex": "F", "dead": True,
                                                  "birthDate": "1 MAY 1850", "birthPlace": "Zitadorf"})
        xref = a.json["xref"]
        fid = next(f for f in self.fakten(s, xref) if f.get("tag") == "BIRT")["id"]

        def zitat(**rumpf):
            nonlocal fid
            a = s.post("Citation", "testbaum", {"factId": fid, **rumpf}, xref=xref)
            self.assertEqual(True, a.json["ok"], a)
            fid = a.json["factId"]
            return next(f for f in self.fakten(s, xref) if f.get("tag") == "BIRT")

        # 1. anlegen: Quelle S1 mit Seite, Qualitaet, Datum, Zitat, Notiz; 2. eine Text-Quelle dazu
        zitat(source="S1", page="Taufen 1850, Nr. 7", quality=3, date="3 MAY 1850", text="Zita, Tochter\ndes Quell", note="gut lesbar")
        geburt = zitat(source="laut Oma Quell", quality=1)
        self.assertEqual(fid, geburt["id"])
        q = geburt["sources"]
        self.assertEqual([("S1", "Taufen 1850, Nr. 7", 3, "Zita, Tochter\ndes Quell", ["gut lesbar"]), ("", "", 1, "", [])],
                         [(x["xref"], x["page"], x["quality"], x["text"], x["notes"]) for x in q])
        self.assertEqual("laut Oma Quell", q[1]["title"])
        # 3. nur die Seite aendern: Qualitaet, Datum, Zitat, Notiz bleiben
        q0 = zitat(index=0, page="Taufen 1850, Nr. 8")["sources"][0]
        self.assertEqual(("Taufen 1850, Nr. 8", 3, "3 MAY 1850", "Zita, Tochter\ndes Quell", ["gut lesbar"]),
                         (q0["page"], q0["quality"], q0["date"]["gedcom"], q0["text"], q0["notes"]))
        # 4. verschieben: die Text-Quelle nach vorn
        self.assertEqual(["", "S1"], [x["xref"] for x in zitat(index=1, moveTo=0)["sources"]])
        # Ort und Datum des Ereignisses selbst sind unveraendert, DATA ist richtig aufgebaut
        ged = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = ?", xref)[0][0]
        self.assertIn("2 DATE 1 MAY 1850\n2 PLAC Zitadorf", ged)
        self.assertIn("3 DATA\n4 DATE 3 MAY 1850\n4 TEXT Zita, Tochter\n5 CONT des Quell", ged)
        # 5. loeschen
        self.assertEqual(["S1"], [x["xref"] for x in zitat(index=0, delete=True)["sources"]])
        # 6. allgemeiner Verweis am Datensatz und Fehler
        a = s.post("Citation", "testbaum", {"source": "S1", "page": "Familienbogen"}, xref=xref)
        self.assertEqual(True, a.json["ok"], a)
        allgemein = [f for f in self.fakten(s, xref) if f.get("tag") == "SOUR"]
        self.assertEqual([("S1", "Familienbogen")], [(x["sources"][0]["xref"], x["sources"][0]["page"]) for x in allgemein])
        self.assertEqual("source-not-found", s.post("Citation", "testbaum", {"factId": fid, "source": "@S999@"}, xref=xref).json["error"])
        self.assertEqual("invalid-quality", s.post("Citation", "testbaum", {"factId": fid, "index": 0, "quality": 7}, xref=xref).json["error"])
        self.assertEqual("not-editable", U.sitzung("mitglied").post("Citation", "testbaum", {"factId": fid, "source": "S1"}, xref=xref).json["error"])

    def test_paten_schreiben(self):
        # Stufe 20: Paten verknuepft und frei schreiben, Unterzeilen und Schreibweise bleiben, 1 ASSO in die Taufe
        s = U.sitzung("admin")
        a = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Pia", "surname": "Pate", "sex": "F", "dead": True,
                                                  "birthDate": "1 MAY 1850"})
        xref = a.json["xref"]
        taufe_alt = ("1 CHR\n2 DATE 3 MAY 1850\n2 PLAC Patendorf\n2 _ASSO @I2@\n3 RELA Godmother\n3 SOUR @S1@\n4 PAGE Taufen 1850"
                     "\n2 _ASSO @I5@\n3 RELA godfather\n2 NOTE Paten: Hans Alt, Bauer; Grete Alt\n2 NOTE Alte Randnotiz\n2 SOUR @S1@\n3 PAGE Taufen 1850, Nr. 3")
        self.assertEqual(True, s.post("Fact", "testbaum", {"gedcom": taufe_alt}, xref=xref).json["ok"])
        self.assertEqual(True, s.post("Fact", "testbaum", {"gedcom": "1 ASSO @I4@\n2 RELA Godfather\n2 NOTE in Abwesenheit"}, xref=xref).json["ok"])

        def taufe():
            return next(f for f in self.fakten(s, xref) if f.get("tag") == "CHR")

        def ged():
            return umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = ?", xref)[0][0]

        # Die gewoehnliche Notiz aendern: die Patenliste bleibt (sie ist nicht "die erste Notiz")
        a = s.post("Fact", "testbaum", {"factId": taufe()["id"], "note": "Randnotiz"}, xref=xref)
        self.assertEqual(True, a.json["ok"], a)
        self.assertEqual(["Paten: Hans Alt, Bauer; Grete Alt", "Randnotiz"], taufe()["notes"])
        fid = taufe()["id"]
        # Reihenfolge tauschen, I3 neu als Pate mit Notiz, I5 (fuer Mitglieder privat) bleibt, I4 aus 1 ASSO hereinholen,
        # freie Paten neu - die alte Notiz "Paten: ..." geht in _GODP ueber, die Randnotiz bleibt
        a = s.post("Association", "testbaum", {"factId": fid, "convertLevel1": True,
                                               "linked": [{"xref": "I5", "role": "godparent"}, {"xref": "I2", "role": "godparent"},
                                                          {"xref": "I3", "role": "godparent", "note": "Bruder des Vaters"},
                                                          {"xref": "I4", "role": "godparent"}],
                                               "free": [{"text": "Hans Alt, Bauer", "role": "godparent"}, {"text": "Fritz Neu, Schmied", "role": "godparent"}]},
                   xref=xref)
        self.assertEqual(True, a.json["ok"], a)
        t = taufe()
        self.assertEqual(a.json["factId"], t["id"])
        self.assertEqual(["I5", "I2", "I3", "I4"], [x["xref"] for x in t["associates"]])
        self.assertEqual([False] * 4, [x["level1"] for x in t["associates"]], "I4 steht jetzt an der Taufe selbst")
        self.assertEqual([("Hans Alt", "Bauer"), ("Fritz Neu", "Schmied")], [(x["name"], x["detail"]) for x in t["freeAssociates"]])
        self.assertEqual(["Randnotiz"], t["notes"])
        g = ged()
        self.assertIn("2 _ASSO @I5@\n3 RELA godfather\n2 _ASSO @I2@\n3 RELA Godmother\n3 SOUR @S1@\n4 PAGE Taufen 1850"
                      "\n2 _ASSO @I3@\n3 RELA godparent\n3 NOTE Bruder des Vaters\n2 _ASSO @I4@\n3 RELA godparent\n3 NOTE in Abwesenheit"
                      "\n2 _GODP Hans Alt, Bauer\n2 _GODP Fritz Neu, Schmied\n2 SOUR @S1@\n3 PAGE Taufen 1850, Nr. 3\n2 NOTE Randnotiz", g)
        self.assertNotIn("1 ASSO", g, "der 1 ASSO ist in die Taufe gewandert")
        self.assertIn("2 DATE 3 MAY 1850\n2 PLAC Patendorf", g)
        # Nur die freien aendern: verknuepfte bleiben; einen verknuepften entfernen: die freien bleiben
        fid = s.post("Association", "testbaum", {"factId": t["id"], "free": []}, xref=xref).json["factId"]
        self.assertEqual(([], 4), (taufe()["freeAssociates"], len(taufe()["associates"])))
        a = s.post("Association", "testbaum", {"factId": fid, "linked": [{"xref": "I2", "role": "godparent"}]}, xref=xref)
        self.assertEqual(["I2"], [x["xref"] for x in taufe()["associates"]])
        self.assertIn("3 SOUR @S1@", ged(), "Quelle am Paten bleibt")
        # Fehler
        fid = a.json["factId"]
        self.assertEqual("invalid-role", s.post("Association", "testbaum", {"factId": fid, "linked": [{"xref": "I3", "role": "nachbar"}]}, xref=xref).json["error"])
        self.assertEqual("individual-not-found", s.post("Association", "testbaum", {"factId": fid, "linked": [{"xref": "I999", "role": "godparent"}]}, xref=xref).json["error"])
        self.assertEqual("invalid-value", s.post("Association", "testbaum", {"factId": fid, "free": [{"text": "@I1@", "role": "godparent"}]}, xref=xref).json["error"])
        self.assertEqual("not-editable", U.sitzung("mitglied").post("Association", "testbaum", {"factId": fid, "free": []}, xref=xref).json["error"])
        # Andere Beteiligte mit freier Rolle
        s.post("Association", "testbaum", {"factId": fid, "linked": [{"xref": "I2", "role": "godparent"}, {"xref": "I3", "role": "other", "rela": "Hebamme"}]}, xref=xref)
        self.assertEqual([("godparent", "Godmother"), ("other", "Hebamme")], [(x["role"], x["rela"]) for x in taufe()["associates"]])
        # Aufraeumen: die Testperson zitiert S1 und wuerde die Zaehlung anderer Tests verfaelschen
        self.assertEqual(True, s.post("DeleteRecord", "testbaum", {}, xref=xref).json["ok"])

    def test_heiratsart_und_trauzeugen_schreiben(self):
        s = U.sitzung("admin")
        a = s.post("Fact", "testbaum", {"tag": "MARR", "date": "5 JUN 1830", "type": "religious"}, xref="F1")
        self.assertEqual(True, a.json["ok"], a)
        heiraten = [f for f in s.get("Family", "testbaum", xref="F1").json["facts"] if f["tag"] == "MARR"]
        kirchlich = next(f for f in heiraten if f["type"] == "RELIGIOUS")
        self.assertTrue(kirchlich["typeLabel"])
        a = s.post("Association", "testbaum", {"factId": kirchlich["id"], "linked": [{"xref": "I4", "role": "witness"}],
                                               "free": [{"text": "Otto Zeuge, Kuester", "role": "witness"}]}, xref="F1")
        self.assertEqual(True, a.json["ok"], a)
        g = umgebung.sql("SELECT f_gedcom FROM wt_families WHERE f_id = 'F1'")[0][0]
        self.assertIn("1 MARR\n2 TYPE RELIGIOUS\n2 DATE 5 JUN 1830\n2 _ASSO @I4@\n3 RELA witness\n2 _WITN Otto Zeuge, Kuester", g)
        # Art aendern und wieder aufraeumen; die erste Heirat (civil) bleibt unberuehrt
        a = s.post("Fact", "testbaum", {"factId": a.json["factId"], "type": "Civil"}, xref="F1")
        self.assertIn("2 TYPE CIVIL\n2 DATE 5 JUN 1830", umgebung.sql("SELECT f_gedcom FROM wt_families WHERE f_id = 'F1'")[0][0])
        neu = [f for f in s.get("Family", "testbaum", xref="F1").json["facts"] if f["tag"] == "MARR" and f["date"] and f["date"]["year"] == 1830 and f["date"]["gedcom"] == "5 JUN 1830"]
        self.assertEqual(True, s.post("DeleteFact", "testbaum", {"factId": neu[0]["id"]}, xref="F1").json["ok"])
        self.assertIn("2 DATE 1828\n2 TYPE civil", umgebung.sql("SELECT f_gedcom FROM wt_families WHERE f_id = 'F1'")[0][0])

    def test_archiv_anschrift_schreiben(self):
        """POST Repository (Stufe 63): Anschrift, Telefon, E-Mail, Webadresse - gesendet = setzen, '' = entfernen, sonst bleibt alles."""
        s = U.sitzung("admin")
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        lesen = lambda x: (lambda a: (a["name"], a["address"], a["phone"], a["email"], a["www"]))(s.get("Repository", "testbaum", xref=x).json)
        roh = lambda x: umgebung.sql("SELECT o_gedcom FROM wt_other WHERE o_file = ? AND o_id = ?", baum, x)[0][0]
        # anlegen mit allen Angaben, die Anschrift mehrzeilig
        r = s.post("Repository", "testbaum", {"name": "Kreisarchiv Anschrift", "address": "Schlossplatz 1\r\n12345 Zitadorf", "phone": " 06181 123 ",
                                              "email": "archiv@example.org", "www": "https://archiv.example.org"})
        self.assertEqual(True, r.json["ok"], r); x = r.json["xref"]
        self.assertEqual(("Kreisarchiv Anschrift", "Schlossplatz 1\n12345 Zitadorf", "06181 123", "archiv@example.org", "https://archiv.example.org"), lesen(x))
        self.assertIn("\n1 ADDR Schlossplatz 1\n2 CONT 12345 Zitadorf", roh(x))
        # nur das Telefon aendern, ohne Namen: alles andere bleibt
        self.assertEqual(True, s.post("Repository", "testbaum", {"phone": "06181 999"}, xref=x).json["ok"])
        self.assertEqual(("Kreisarchiv Anschrift", "Schlossplatz 1\n12345 Zitadorf", "06181 999", "archiv@example.org", "https://archiv.example.org"), lesen(x))
        # leer = Zeile entfernen; null und weggelassen = nicht anfassen
        self.assertEqual(True, s.post("Repository", "testbaum", {"email": "", "www": None}, xref=x).json["ok"])
        self.assertEqual(("Kreisarchiv Anschrift", "Schlossplatz 1\n12345 Zitadorf", "06181 999", "", "https://archiv.example.org"), lesen(x))
        self.assertNotIn("EMAIL", roh(x))
        # verlustfrei: zweite Telefonnummer, gegliederte Anschrift, Notiz und fremde Zeilen bleiben; nur die erste Zeile ihrer Art wird ersetzt
        umgebung.sql("UPDATE wt_other SET o_gedcom = ? WHERE o_file = ? AND o_id = ?",
                     f"0 @{x}@ REPO\n1 NAME Kreisarchiv Anschrift\n1 ADDR Alt 1\n2 CONT Alt 2\n2 CITY Zitadorf\n2 POST 12345\n1 PHON 111\n1 PHON 222\n1 NOTE Montags zu\n2 CONT auch dienstags\n1 _EIGEN Wert\n1 WWW https://alt.example.org", baum, x)
        self.assertEqual(True, s.post("Repository", "testbaum", {"address": "Neu 1\nNeu 2\nNeu 3", "phone": "333", "www": ""}, xref=x).json["ok"])
        text = roh(x)
        self.assertIn("\n1 ADDR Neu 1\n2 CONT Neu 2\n2 CONT Neu 3\n2 CITY Zitadorf\n2 POST 12345\n1 PHON 333\n1 PHON 222\n1 NOTE Montags zu\n2 CONT auch dienstags\n1 _EIGEN Wert", text)
        self.assertNotIn("Alt", text)
        self.assertNotIn("WWW", text)
        self.assertEqual(("Kreisarchiv Anschrift", "Neu 1\nNeu 2\nNeu 3", "333", "", ""), lesen(x))
        # Anschrift entfernen nimmt ihre Unterzeilen mit; Name und Angaben in einem Aufruf
        self.assertEqual(True, s.post("Repository", "testbaum", {"name": "Kreisarchiv (neu)", "address": "", "email": "neu@example.org"}, xref=x).json["ok"])
        text = roh(x)
        self.assertNotIn("ADDR", text); self.assertNotIn("CITY", text)
        self.assertEqual(("Kreisarchiv (neu)", "", "333", "neu@example.org", ""), lesen(x))
        self.assertTrue(text.startswith(f"0 @{x}@ REPO\n1 NAME Kreisarchiv (neu)\n1 PHON 333"), "der Name bleibt an seiner Stelle: " + text)
        self.assertIn("\n1 PHON 222\n1 NOTE Montags zu\n2 CONT auch dienstags\n1 _EIGEN Wert", text)
        # Fehler: Name beim Anlegen Pflicht, leerer Name, nichts gesendet, Verweis als Wert, Rechte
        self.assertEqual("name-missing", s.post("Repository", "testbaum", {"phone": "1"}).json["error"])
        self.assertEqual("name-missing", s.post("Repository", "testbaum", {"name": "", "phone": "1"}, xref=x).json["error"])
        self.assertEqual("name-missing", s.post("Repository", "testbaum", {}, xref=x).json["error"])
        self.assertEqual("invalid-value", s.post("Repository", "testbaum", {"www": "@I1@"}, xref=x).json["error"])
        self.assertIn(U.sitzung("mitglied").post("Repository", "testbaum", {"phone": "1"}, xref=x).json["error"], ("not-editable", "forbidden"))
        self.assertEqual("333", lesen(x)[2])
        # eine eingeschleuste Zeile bleibt Text
        self.assertEqual(True, s.post("Repository", "testbaum", {"phone": "1\n1 NOTE eingeschleust"}, xref=x).json["ok"])
        self.assertIn("\n1 PHON 1 1 NOTE eingeschleust", roh(x))

    def test_heirat_der_eltern_in_der_ahnentafel(self):
        """Pedigree.ancestors[].parentsMarriage (Stufe 64): Heirat der Eltern je Ahn, wie families[].marriage bei den Nachkommen."""
        s = U.sitzung("verwalter")
        ahnen = {a["n"]: a for a in s.get("Pedigree", "testbaum", xref="I4", generations=3).json["ancestors"]}
        f1 = s.get("Family", "testbaum", xref="F1").json
        self.assertIsNotNone(f1["marriage"])
        self.assertEqual(f1["marriage"], ahnen[1]["parentsMarriage"], "I4 ist Kind in F1")
        self.assertIsNone(ahnen[2]["parentsMarriage"], "I1 hat keine Elternfamilie")
        # F1 ist im Testbaum nur fuer Verwalter sichtbar: wer die Familie nicht sieht, erfaehrt auch die Heirat nicht
        for rolle in ("mitglied", None):
            antwort = U.sitzung(rolle).get("Pedigree", "testbaum", xref="I4", generations=2).json
            if antwort.get("ok") is not False:
                self.assertIsNone(antwort["ancestors"][0]["parentsMarriage"], rolle)

    def test_quelle_und_archiv_pflegen(self):
        s = U.sitzung("admin")
        # Archiv anlegen, Quelle anlegen mit Archiv und Signatur
        r = s.post("Repository", "testbaum", {"name": "Stadtarchiv Zitadorf"})
        self.assertEqual(True, r.json["ok"], r); repo = r.json["xref"]
        a = s.post("Source", "testbaum", {"title": "Adressbuch Zitadorf 1900", "author": "Magistrat", "publication": "Zitadorf, 1900",
                                           "text": "Seite 1\nSeite 2", "note": "Digitalisat", "repository": repo, "callNumber": "AB 1900"})
        self.assertEqual(True, a.json["ok"], a); quelle = a.json["xref"]
        q = s.get("Source", "testbaum", xref=quelle).json
        self.assertEqual(("Adressbuch Zitadorf 1900", "Magistrat", "Zitadorf, 1900", "Seite 1\nSeite 2", ["Digitalisat"], "Stadtarchiv Zitadorf", "AB 1900"),
                         (q["title"], q["author"], q["publication"], q["text"], q["notes"], q["repository"], q["callNumber"]))
        # Stufe 55: die Quelle nennt alle ihre Archive, das Archiv seine Quellen
        self.assertEqual([{"xref": repo, "name": "Stadtarchiv Zitadorf", "callNumber": "AB 1900"}], q["repositories"])
        in_liste = next(x for x in s.get("Sources", "testbaum").json["sources"] if x["xref"] == quelle)
        self.assertEqual(q["repositories"], in_liste["repositories"])
        archiv = s.get("Repository", "testbaum", xref=repo).json
        self.assertEqual((repo, "Stadtarchiv Zitadorf", "", [], 0, True), (archiv["xref"], archiv["name"], archiv["address"], archiv["notes"], archiv["moreSources"], archiv["canEdit"]))
        self.assertEqual([(quelle, "Adressbuch Zitadorf 1900", "AB 1900")], [(x["xref"], x["title"], x["callNumber"]) for x in archiv["sources"]])
        r1 = U.sitzung("mitglied").get("Repository", "testbaum", xref="R1").json
        self.assertEqual(("Bistumsarchiv Mainz", ["S1"], False), (r1["name"], [x["xref"] for x in r1["sources"]], r1["canEdit"]))
        # Archive und Quellen zeigt webtrees in diesem Baum erst Mitgliedern - wie die Liste Repositories.
        self.assertEqual("private", U.sitzung().get("Repository", "testbaum", xref="R1").json["error"])
        self.assertEqual("not-found", s.get("Repository", "testbaum", xref="R999").json["error"])
        # nur den Autor aendern: alles andere bleibt
        a = s.post("Source", "testbaum", {"author": "Magistrat der Stadt"}, xref=quelle)
        self.assertEqual(True, a.json["ok"], a)
        q = s.get("Source", "testbaum", xref=quelle).json
        self.assertEqual(("Adressbuch Zitadorf 1900", "Magistrat der Stadt", "Zitadorf, 1900", "AB 1900"), (q["title"], q["author"], q["publication"], q["callNumber"]))
        # nur die Signatur aendern, dann das Archiv entfernen
        s.post("Source", "testbaum", {"callNumber": "AB 1900/2"}, xref=quelle)
        self.assertEqual(("Stadtarchiv Zitadorf", "AB 1900/2"), (lambda q: (q["repository"], q["callNumber"]))(s.get("Source", "testbaum", xref=quelle).json))
        s.post("Source", "testbaum", {"repository": ""}, xref=quelle)
        self.assertEqual(("", ""), (lambda q: (q["repository"], q["callNumber"]))(s.get("Source", "testbaum", xref=quelle).json))
        # Archiv umbenennen, Liste
        self.assertEqual(True, s.post("Repository", "testbaum", {"name": "Stadtarchiv Zitadorf (neu)"}, xref=repo).json["ok"])
        repos = s.get("Repositories", "testbaum").json["repositories"]
        self.assertIn(("Stadtarchiv Zitadorf (neu)", 0), [(x["name"], x["uses"]) for x in repos])
        # Fehler und Rechte
        self.assertEqual("title-missing", s.post("Source", "testbaum", {"author": "x"}).json["error"])
        self.assertEqual("repository-not-found", s.post("Source", "testbaum", {"title": "x", "repository": "R999"}).json["error"])
        self.assertEqual("not-editable", U.sitzung("mitglied").post("Source", "testbaum", {"title": "x"}).json["error"])
        # Medium ohne Verknuepfung hochladen (link=false), dann an die Quelle und an einen Verweis haengen
        rumpf, art = manifest.multipart({"title": "Scan", "type": "document", "link": "false"}, ("scan.png", manifest.PNG, "image/png"))
        req = urllib.request.Request(s.url("/module/_api4webtrees_/Media/testbaum", xref="I1"), data=rumpf, method="POST")
        req.add_header("Content-Type", art); req.add_header("X-CSRF-TOKEN", s.csrf)
        m = s._senden(req).json
        self.assertEqual(True, m["ok"], m)
        self.assertNotIn(m["media"], json.dumps(self.fakten(s, "I1")), "link=false darf die Person nicht verknuepfen")
        self.assertEqual(True, s.post("Source", "testbaum", {"media": [m["media"]]}, xref=quelle).json["ok"])
        self.assertEqual(["Scan"], [x["title"] for x in s.get("Source", "testbaum", xref=quelle).json["media"]])
        self.assertEqual(True, s.post("Source", "testbaum", {"media": []}, xref=quelle).json["ok"])
        self.assertEqual([], s.get("Source", "testbaum", xref=quelle).json["media"])
        geburt = next(f for f in self.fakten(s, "I2") if f.get("tag") == "DEAT")
        a = s.post("Citation", "testbaum", {"factId": geburt["id"], "index": 0, "media": [m["media"]]}, xref="I2")
        self.assertEqual(True, a.json["ok"], a)
        tod = next(f for f in self.fakten(s, "I2") if f.get("tag") == "DEAT")["sources"][0]
        self.assertEqual(("Begräbnisse 1880", ["Scan"]), (tod["page"], [x["title"] for x in tod["media"]]))
        # unbenutzte Quelle loeschen
        self.assertEqual(0, next(x["uses"] for x in s.get("Sources", "testbaum").json["sources"] if x["xref"] == quelle))
        self.assertEqual(True, s.post("DeleteRecord", "testbaum", {}, xref=quelle).json["ok"])
        self.assertEqual("not-found", s.get("Source", "testbaum", xref=quelle).json["error"])

    def test_medienobjekt_aus_archivdatei(self):
        # Eine Datei im Medienordner (Archiv) wird auf Wunsch ein Medienobjekt - einmal; ohne Verknuepfung an die Person
        s = U.sitzung("admin")
        ordner = os.path.join(umgebung.WT, "data", "media", "kirchenbuch")
        os.makedirs(ordner, exist_ok=True)
        open(os.path.join(ordner, "taufe_1833.png"), "wb").write(manifest.PNG)
        a = s.post("MediaFromFile", "testbaum", {"file": "kirchenbuch/taufe_1833.png", "title": "Taufe 1833"}, xref="I1")
        self.assertEqual((True, False), (a.json["ok"], a.json["existing"]), a)
        m = a.json["media"]
        b = s.post("MediaFromFile", "testbaum", {"file": "kirchenbuch/taufe_1833.png"}, xref="I1")
        self.assertEqual((m, True), (b.json["media"], b.json["existing"]), b)
        self.assertNotIn(m, json.dumps(self.fakten(s, "I1")), "darf die Person nicht verknuepfen")
        self.assertEqual("file-not-found", s.post("MediaFromFile", "testbaum", {"file": "kirchenbuch/gibtsnicht.png"}, xref="I1").json["error"])
        self.assertEqual("invalid-value", s.post("MediaFromFile", "testbaum", {"file": "../config.ini.php"}, xref="I1").json["error"])
        self.assertEqual("upload-not-allowed", U.sitzung("mitglied").post("MediaFromFile", "testbaum", {"file": "kirchenbuch/taufe_1833.png"}, xref="I1").json["error"])
        # Am Verweis haengt es dann wie jedes Medium
        tod = next(f for f in self.fakten(s, "I2") if f.get("tag") == "DEAT")
        self.assertEqual(True, s.post("Citation", "testbaum", {"factId": tod["id"], "index": 0, "media": [m]}, xref="I2").json["ok"])
        self.assertEqual(["Taufe 1833"], [x["title"] for x in next(f for f in self.fakten(s, "I2") if f.get("tag") == "DEAT")["sources"][0]["media"]])

    def test_notiz_und_vorhandenes_medium_an_person(self):
        """Stufe 23: Notizen an der Person (Route Fact, Tag NOTE), Verweis auf Notiz-Datensatz erkennbar (noteXref),
        vorhandenes Medium verknuepfen (Route Media mit media) und wieder loesen (UnlinkMedia)."""
        s = U.sitzung("admin")
        a = s.post("Fact", "testbaum", {"tag": "NOTE", "value": "Erste Zeile\nzweite Zeile"}, xref="I2")
        self.assertEqual(True, a.json["ok"], a)
        notiz = next(f for f in self.fakten(s, "I2") if f.get("tag") == "NOTE")
        self.assertEqual(("Erste Zeile\nzweite Zeile", None), (notiz["value"], notiz["noteXref"]))
        # Medium an I1 hochladen, dann dasselbe Medium an I2 haengen, doppelt verknuepfen bleibt einfach
        rumpf, art = manifest.multipart({"title": "Gemeinsames Bild"}, ("bild.png", manifest.PNG, "image/png"))
        req = urllib.request.Request(s.url("/module/_api4webtrees_/Media/testbaum", xref="I1"), data=rumpf, method="POST")
        req.add_header("Content-Type", art); req.add_header("X-CSRF-TOKEN", s.csrf)
        mx = s._senden(req).json["media"]
        self.assertEqual(True, s.post("Media", "testbaum", {"media": mx}, xref="I2").json["ok"])
        self.assertEqual(True, s.post("Media", "testbaum", {"media": mx}, xref="I2").json["ok"])
        ged = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = 'I2'")[0][0]
        self.assertEqual(1, ged.count("1 OBJE @" + mx + "@"))
        self.assertEqual("media-not-found", s.post("Media", "testbaum", {"media": "M999"}, xref="I2").json["error"])
        self.assertEqual(True, s.post("UnlinkMedia", "testbaum", {"media": mx}, xref="I2").json["ok"])
        self.assertNotIn("@" + mx + "@", umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = 'I2'")[0][0])

    def test_ort_in_zwei_schreibweisen(self):
        """SQLite: "Ort" und "ort" sind zwei Eintraege der Ortstabelle - Place zaehlt beide und nennt die Schreibweise
        der Mehrheit; PlaceRename nimmt beide mit."""
        s = U.sitzung("admin")
        liste = s.get("Places", "testbaum", list="1").json["places"]
        ort = max(liste, key=lambda o: o["events"])
        vorher = s.get("Place", "testbaum", name=ort["name"]).json
        a = s.post("Fact", "testbaum", {"tag": "RESI", "date": "1900", "place": ort["name"].lower()}, xref="I2")
        self.assertEqual(True, a.json["ok"], a)
        nachher = s.get("Place", "testbaum", name=ort["name"]).json
        self.assertEqual(vorher["events"] + 1, nachher["events"])
        self.assertEqual(vorher["events"] + 1, s.get("Place", "testbaum", name=ort["name"].lower()).json["events"])
        neu = [f for f in self.fakten(s, "I2") if f.get("tag") == "RESI" and (f.get("place") or {}).get("name") == ort["name"].lower()]
        self.assertEqual(True, s.post("DeleteFact", "testbaum", {"factId": neu[0]["id"]}, xref="I2").json["ok"])

    def test_verfuegbare_module(self):
        """Stufe 31: Info nennt je Baum die Module, die der Benutzer dort nutzen kann - ein abgeschaltetes fehlt."""
        def module(sitzung):
            return next(b for b in sitzung.info()["trees"] if b["name"] == "testbaum")["availableModules"]
        m = U.sitzung("mitglied")
        self.assertIn("privacy-policy", module(m))
        self.assertIn("_api4webtrees_", module(m))
        umgebung.sql("INSERT INTO wt_module (module_name, status) VALUES ('privacy-policy', 'disabled') "
                     "ON CONFLICT (module_name) DO UPDATE SET status = 'disabled'")
        try:
            self.assertNotIn("privacy-policy", module(U.sitzung("mitglied")))
        finally:
            umgebung.sql("UPDATE wt_module SET status = 'enabled' WHERE module_name = 'privacy-policy'")

    def test_startperson(self):
        """Stufe 24: Info nennt die Startperson wie webtrees; StartPerson setzt die eigene Standardperson, die des
        Stammbaums nur fuer Verwalter."""
        def baum(sitzung):
            return next(b for b in sitzung.info()["trees"] if b["name"] == "testbaum")
        m = U.sitzung("mitglied")
        self.assertTrue(baum(m)["startXref"])
        r = m.post("StartPerson", "testbaum", {"xref": "I2"})
        self.assertEqual((True, "I2", "I2"), (r.json["ok"], r.json["startXref"], r.json["defaultXref"]), r)
        self.assertEqual("I2", baum(m)["startXref"])
        self.assertEqual("not-manager", m.post("StartPerson", "testbaum", {"xref": "I2", "forTree": True}).json["error"])
        self.assertEqual("not-found", m.post("StartPerson", "testbaum", {"xref": "I999"}).json["error"])
        # Eigene Standardperson wieder entfernen: dann gilt die des Stammbaums
        v = U.sitzung("verwalter")
        self.assertEqual(True, v.post("StartPerson", "testbaum", {"xref": "I1", "forTree": True}).json["ok"])
        r = m.post("StartPerson", "testbaum", {"xref": ""})
        self.assertEqual(("", "I1"), (r.json["defaultXref"], r.json["treeDefaultXref"]))
        self.assertEqual("not-logged-in", U.sitzung().post("StartPerson", "testbaum", {"xref": "I1"}).json["error"])

    def test_mein_konto(self):
        """Stufe 25: MyAccount aendert den eigenen angezeigten Namen."""
        m = U.sitzung("mitglied")
        alt = m.info()["user"]["realName"]
        r = m.post("MyAccount", None, {"realName": "  Neuer Name  "})
        self.assertEqual((True, "Neuer Name"), (r.json["ok"], r.json["realName"]), r)
        self.assertEqual("Neuer Name", m.info()["user"]["realName"])
        self.assertEqual("missing-real-name", m.post("MyAccount", None, {"realName": " "}).json["error"])
        self.assertEqual("not-logged-in", U.sitzung().post("MyAccount", None, {"realName": "X"}).json["error"])
        # Spalte real_name: 64 Zeichen; Zeilenumbrueche werden zu Leerzeichen
        self.assertEqual("real-name-too-long", m.post("MyAccount", None, {"realName": "X" * 65}).json["error"])
        self.assertTrue(m.post("MyAccount", None, {"realName": "Ä" * 64}).json["ok"])
        self.assertEqual("Anna Bauer", m.post("MyAccount", None, {"realName": "Anna\nBauer"}).json["realName"])
        self.assertEqual("Anna Bauer", m.info()["user"]["realName"])
        m.post("MyAccount", None, {"realName": alt})

    def test_ausstehendes_geschlecht(self):
        """Stufe 28: Eine ausstehende Aenderung des Geschlechts zeigt der Bearbeiter in person.sex wie im SEX-Fakt und
        mit pending; Mitglieder sehen weiter den freigegebenen Wert, ohne pending."""
        ed, mi, adm = U.sitzung("bearbeiter"), U.sitzung("mitglied"), U.sitzung("admin")

        def ansicht(s):
            p = s.get("Individual", "testbaum", xref="I1").json
            return p["person"]["sex"], [(f["value"], f["pending"]) for f in p["facts"] if f["tag"] == "SEX"]

        self.assertEqual(("M", [("männlich", False)]), ansicht(ed))
        fid = next(f["id"] for f in ed.get("Individual", "testbaum", xref="I1").json["facts"] if f["tag"] == "SEX")
        try:
            r = ed.post("Fact", "testbaum", {"factId": fid, "tag": "SEX", "value": "F"}, xref="I1")
            self.assertEqual((True, True), (r.json["ok"], r.json["pending"]), r)
            self.assertEqual(("F", [("weiblich", True)]), ansicht(ed))
            self.assertEqual(("M", [("männlich", False)]), ansicht(mi))
            liste = ed.get("Individuals", "testbaum", q="Theodor").json["data"]
            self.assertEqual({"F"}, {e["sex"] for e in liste if e["xref"] == "I1"})
            alle = ed.get("Individual", "testbaum", xref="I1").json["facts"]
            self.assertEqual(1, sum(1 for f in alle if f["pending"]))
            self.assertFalse(any(f["pending"] for f in mi.get("Individual", "testbaum", xref="I1").json["facts"]))
        finally:
            adm.post("Reject", "testbaum", {}, xref="I1")
        self.assertEqual(("M", [("männlich", False)]), ansicht(ed))

    def test_sprache_des_kontos_in_info(self):
        """Stufe 41: Info.user.language ist die unter "Mein Konto" gewaehlte Sprache - leer fuer Gaeste."""
        self.assertEqual("", U.sitzung().info()["user"]["language"])
        user_id = umgebung.sql("SELECT user_id FROM wt_user WHERE user_name = 'mitglied'")[0][0]
        try:
            umgebung.sql("INSERT OR REPLACE INTO wt_user_setting (user_id, setting_name, setting_value) VALUES (?, 'language', 'nl')", user_id)
            self.assertEqual("nl", U.sitzung("mitglied").info()["user"]["language"])
        finally:
            umgebung.sql("DELETE FROM wt_user_setting WHERE user_id = ? AND setting_name = 'language'", user_id)

    def test_anmeldeseite_in_info(self):
        """Stufe 26: Info.loginForm nennt Begruessungstext, Selbstregistrierung und Bedingungen - auch Gaesten."""
        def form():
            return U.sitzung().info()["loginForm"]
        f = form()
        self.assertEqual({"welcomeMessage", "isSelfRegistrationAllowed", "isInAppRegistrationSupported", "registrationTerms"}, set(f))
        self.assertTrue(f["welcomeMessage"])
        self.assertIsNone(f["registrationTerms"])
        self.assertGreaterEqual(U.sitzung().info()["api"], 26)
        try:
            umgebung.sql("INSERT OR REPLACE INTO wt_site_setting (setting_name, setting_value) VALUES ('SHOW_REGISTER_CAUTION', '1')")
            umgebung.sql("INSERT OR REPLACE INTO wt_site_setting (setting_name, setting_value) VALUES ('USE_REGISTRATION_MODULE', '0')")
            f = form()
            self.assertIn("<p>", f["registrationTerms"])
            self.assertFalse(f["isSelfRegistrationAllowed"])
        finally:
            umgebung.sql("DELETE FROM wt_site_setting WHERE setting_name = 'SHOW_REGISTER_CAUTION'")
            umgebung.sql("INSERT OR REPLACE INTO wt_site_setting (setting_name, setting_value) VALUES ('USE_REGISTRATION_MODULE', '1')")
        self.assertTrue(form()["isSelfRegistrationAllowed"])

    def _rechtsseiten_speichern(self, impressum, datenschutz):
        """Die Einstellungsseite absenden, wie der Verwalter es tut; die uebrigen Felder bleiben, wie sie sind."""
        s = U.sitzung("admin")
        admin_url = s.url("/module/_api4webtrees_/Admin")
        formular = s._senden(urllib.request.Request(admin_url)).text
        csrf = re.search(r'name="_csrf" value="([^"]+)"', formular).group(1)
        felder = [("_csrf", csrf), ("legal_imprint", impressum), ("legal_privacy", datenschutz)]
        felder += [("trees[]", b) for b in re.findall(r'name="trees\[\]" value="([^"]+)"[^>]* checked', formular)]
        felder += [("apps[]", a) for a in re.findall(r'name="apps\[\]" value="([^"]+)"[^>]* checked', formular)]
        felder += [("hint_role", re.search(r'<option value="([^"]*)" selected>', formular).group(1))]
        req = urllib.request.Request(admin_url, data=urllib.parse.urlencode(felder).encode(), method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        self.assertIn(s._senden(req).status, (302, 303))
        return s._senden(urllib.request.Request(admin_url)).text

    def test_rechtsseiten_in_info(self):
        """Stufe 70: Info.legalLinks nennt die rechtlichen Seiten des Betreibers - auch Gaesten, ohne Eintrag die von webtrees."""
        def seiten(sitzung=None):
            return (sitzung or U.sitzung()).info()["legalLinks"]

        # Ohne Eintrag: die Datenschutzseite von webtrees, mit dem Baum, den der Gast sehen darf
        kern = seiten()
        self.assertEqual(1, len(kern))
        self.assertEqual({"types", "title", "url"}, set(kern[0]))
        self.assertEqual((["privacy"], "Datenschutzerklärung"), (kern[0]["types"], kern[0]["title"]))
        self.assertIn("privacy-policy", kern[0]["url"])
        self.assertIn("testbaum", kern[0]["url"])
        self.assertTrue(kern[0]["url"].startswith("http"))
        s = U.sitzung()
        self.assertEqual(200, s._senden(urllib.request.Request(kern[0]["url"])).status)
        # In der Sprache der Anfrage
        self.assertEqual("Privacy policy", U.sitzung().get("Info", lang="en-GB").json["legalLinks"][0]["title"])

        try:
            # Der Betreiber traegt zwei Adressen ein, auch ausserhalb von webtrees: sie stehen vorn
            formular = self._rechtsseiten_speichern("https://verein.example/impressum/", "https://verein.example/datenschutz/")
            self.assertIn('value="https://verein.example/impressum/"', formular)
            alle = seiten()
            self.assertEqual([(["imprint"], "Impressum", "https://verein.example/impressum/"),
                              (["privacy"], "Datenschutzerklärung", "https://verein.example/datenschutz/")],
                             [(e["types"], e["title"], e["url"]) for e in alle[:2]])
            self.assertEqual(kern, alle[2:])
            self.assertEqual("Legal notice", U.sitzung().get("Info", lang="en-GB").json["legalLinks"][0]["title"])
            # Angemeldet dasselbe
            self.assertEqual(alle, seiten(U.sitzung("mitglied")))

            # Eine Seite fuer beides: ein Eintrag mit beiden Arten
            self._rechtsseiten_speichern("https://verein.example/recht/", "https://verein.example/recht/")
            self.assertEqual((["imprint", "privacy"], "Impressum und Datenschutzerklärung", "https://verein.example/recht/"),
                             tuple(seiten()[0][k] for k in ("types", "title", "url")))
            self.assertEqual(2, len(seiten()))

            # Keine vollstaendige http(s)-Adresse: nicht uebernommen, der alte Wert bleibt
            for falsch in ("javascript:alert(1)", "impressum.html", "ftp://verein.example/impressum", "https://"):
                formular = self._rechtsseiten_speichern(falsch, "https://verein.example/recht/")
                self.assertIn("wurde nicht übernommen", formular)
                self.assertEqual("https://verein.example/recht/", seiten()[0]["url"])

            # Die Datenschutzseite von webtrees abgeschaltet: sie fehlt, das Eingetragene bleibt
            umgebung.sql("INSERT INTO wt_module (module_name, status) VALUES ('privacy-policy', 'disabled') "
                         "ON CONFLICT (module_name) DO UPDATE SET status = 'disabled'")
            try:
                self.assertEqual(["https://verein.example/recht/"], [e["url"] for e in seiten()])
            finally:
                umgebung.sql("UPDATE wt_module SET status = 'enabled' WHERE module_name = 'privacy-policy'")
        finally:
            # Leer loescht
            self._rechtsseiten_speichern("", "")
        self.assertEqual(kern, seiten())

        # Sind alle Stammbaeume privat, kaeme ein Gast an die Seite von webtrees nicht heran: sie fehlt ihm, Angemeldeten nicht
        umgebung.sql("UPDATE wt_gedcom SET private=1 WHERE gedcom_name = 'testbaum'")
        try:
            self.assertEqual([], seiten())
            self.assertEqual(["privacy"], seiten(U.sitzung("mitglied"))[0]["types"])
        finally:
            umgebung.sql("UPDATE wt_gedcom SET private=0 WHERE gedcom_name = 'testbaum'")
        self.assertEqual(kern, seiten())

    def test_rechtsseiten_von_modulen(self):
        """Stufe 70: Info.legalLinks nimmt auf, was Module ueber legalLinks() melden (hh_legal_notice#177) - Ungueltiges
        und ein Modul, das eine Ausnahme wirft, werden uebergangen."""
        kopf = ("<?php\nuse Fisharebest\\Webtrees\\Module\\AbstractModule;\nuse Fisharebest\\Webtrees\\Module\\ModuleCustomInterface;\n"
                "use Fisharebest\\Webtrees\\Module\\ModuleCustomTrait;\nreturn new class extends AbstractModule implements ModuleCustomInterface {\n"
                "    use ModuleCustomTrait;\n    public function title(): string { return '%s'; }\n    public function legalLinks(): array { %s }\n};\n")
        melder = """return [
            ['types' => ['imprint', 'privacy'], 'title' => 'Impressum & Datenschutz <Verein>', 'url' => 'https://modul.example/recht', 'extra' => 'x'],
            ['types' => ['terms', 'unbekannt'], 'title' => 'Nutzungsbedingungen', 'url' => 'http://modul.example/agb'],
            ['types' => ['imprint'], 'title' => 'Noch einmal', 'url' => 'https://modul.example/recht'],
            ['types' => [], 'title' => 'Ohne Art', 'url' => 'https://modul.example/a'],
            ['types' => 'imprint', 'title' => 'Art keine Liste', 'url' => 'https://modul.example/b'],
            ['types' => ['imprint', 5], 'title' => 'Art keine Zeichenkette', 'url' => 'https://modul.example/c'],
            ['types' => ['imprint'], 'title' => '  ', 'url' => 'https://modul.example/d'],
            ['types' => ['imprint'], 'url' => 'https://modul.example/e'],
            ['types' => ['imprint'], 'title' => 'Kein http', 'url' => 'javascript:alert(1)'],
            ['types' => ['imprint'], 'title' => 'Nicht vollstaendig', 'url' => '/module/x/Page'],
            'kein Eintrag',
        ];"""
        ordner = {"legalmelder": kopf % ("Legal Melder", melder),
                  "legalwurf": kopf % ("Legal Wurf", "throw new \\RuntimeException('kaputt');"),
                  "legalfalsch": (kopf % ("Legal Falsch", "return 'nichts';")).replace("legalLinks(): array", "legalLinks(): mixed")}
        vorher = U.sitzung().info()["legalLinks"]
        try:
            for name, inhalt in ordner.items():
                os.makedirs(os.path.join(umgebung.WT, "modules_v4", name), exist_ok=True)
                with open(os.path.join(umgebung.WT, "modules_v4", name, "module.php"), "w", encoding="utf-8") as f:
                    f.write(inhalt)
            info = U.sitzung().get("Info")
            self.assertEqual(200, info.status)
            neu = [e for e in info.json["legalLinks"] if e not in vorher]
            self.assertEqual([{"types": ["imprint", "privacy"], "title": "Impressum & Datenschutz <Verein>", "url": "https://modul.example/recht"},
                              {"types": ["terms", "unbekannt"], "title": "Nutzungsbedingungen", "url": "http://modul.example/agb"}], neu)
            # Die Seite von webtrees bleibt dabei, hinter den Modulen
            self.assertEqual(vorher, info.json["legalLinks"][len(neu):])
            # Die Module sind geladen: sie zaehlen zu den verfuegbaren
            module = next(b for b in U.sitzung("mitglied").info()["trees"] if b["name"] == "testbaum")["availableModules"]
            self.assertTrue({"_legalmelder_", "_legalwurf_", "_legalfalsch_"} <= set(module))
        finally:
            for name in ordner:
                shutil.rmtree(os.path.join(umgebung.WT, "modules_v4", name), ignore_errors=True)
                umgebung.sql("DELETE FROM wt_module WHERE module_name = ?", f"_{name}_")
        self.assertEqual(vorher, U.sitzung().info()["legalLinks"])

    def test_name_aendern_behaelt_unterangaben(self):
        # Beim Aendern des Namens darf nichts verloren gehen: Praefix, Spitzname und Notiz bleiben,
        # GIVN/SURN/NSFX folgen dem neuen Namen.
        s = U.sitzung("admin")
        a = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Karl", "surname": "Muster", "sex": "M", "dead": True})
        xref = a.json["xref"]
        name = next(f for f in self.fakten(s, xref) if f.get("tag") == "NAME")
        voll = "1 NAME Dr. Karl /Muster/\n2 NPFX Dr.\n2 GIVN Karl\n2 SURN Muster\n2 NICK Kalle\n2 NOTE Namensnotiz"
        self.assertEqual(True, s.post("Fact", "testbaum", {"factId": name["id"], "gedcom": voll}, xref=xref).json["ok"])
        name = next(f for f in self.fakten(s, xref) if f.get("tag") == "NAME")
        a = s.post("Fact", "testbaum", {"factId": name["id"], "value": "Dr. Karl Heinz /Muster-Meier/ jun."}, xref=xref)
        self.assertEqual(True, a.json["ok"], a)
        ged = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = ?", xref)[0][0]
        for zeile in ("1 NAME Dr. Karl Heinz /Muster-Meier/ jun.", "2 NPFX Dr.", "2 NICK Kalle", "2 NOTE Namensnotiz",
                      "2 GIVN Karl Heinz", "2 SURN Muster-Meier", "2 NSFX jun."):
            self.assertIn(zeile, ged)
        self.assertNotIn("2 SURN Muster\n", ged + "\n")

    def test_jahrestag_heute(self):
        heute = datetime.date.today()
        datum = f"{heute.day} {'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()[heute.month - 1]} {heute.year - 100}"
        s = U.sitzung("admin")
        neu = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Hundert", "surname": "Jahre", "sex": "M",
                                                    "birthDate": datum, "dead": True})
        self.assertEqual(True, neu.json["ok"], neu)
        a = U.sitzung().get("Anniversaries", "testbaum", days=1)
        treffer = [e for e in a.json["data"] if e["xref"] == neu.json["xref"]]
        self.assertEqual(1, len(treffer), a)
        self.assertEqual((0, 100, "BIRT"), (treffer[0]["inDays"], treffer[0]["years"], treffer[0]["tag"]))
        self.assertEqual(neu.json["xref"], treffer[0]["person"]["xref"])
        self.assertEqual("gregorian", treffer[0]["date"]["calendar"])
        self.assertIn("more", a.json)
        self.assertLessEqual(len(a.json["data"]), a.json["total"])

    def test_jahrestag_anderer_kalender(self):
        """Stufe 43: date.calendar nennt den Kalender, Jahrestage bringen das GEDCOM-Datum (Issue #43)."""
        # Heutiger Tag im julianischen Kalender: gregorianisch minus 13 Tage (gilt 1900-2100)
        jul = datetime.date.today() - datetime.timedelta(days=13)
        datum = f"@#DJULIAN@ {jul.day} {'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()[jul.month - 1]} 1850"
        s = U.sitzung("admin")
        neu = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Kalender", "surname": "Julian", "sex": "M", "dead": True})
        self.assertEqual(True, neu.json["ok"], neu)
        f = s.post("Fact", "testbaum", {"tag": "BIRT", "date": datum}, xref=neu.json["xref"])
        self.assertEqual(True, f.json["ok"], f)
        a = U.sitzung().get("Anniversaries", "testbaum", days=1)
        treffer = [e for e in a.json["data"] if e["xref"] == neu.json["xref"]]
        self.assertEqual(1, len(treffer), a)
        self.assertEqual("julian", treffer[0]["date"]["calendar"])
        self.assertEqual(datum, treffer[0]["date"]["gedcom"])

    def test_ungenaue_daten_und_unterzeilen(self):
        """Stufe 44: Zusaetze und Freitext bleiben beim Schreiben wie eingegeben, 3 TIME bleibt beim Aendern des Datums,
        lifespanGedcom nennt die Daten hinter lifespan (app4webtrees#44)."""
        s = U.sitzung("admin")
        neu = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Ungenau", "surname": "Datumsprobe", "sex": "M", "dead": True,
                                                    "birthDate": "abt 1865", "deathDate": "bet 1915 and 1918 (laut Grabstein)"})
        self.assertEqual(True, neu.json["ok"], neu)
        p = neu.json["xref"]

        def gedcom():
            return umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = ?", p)[0][0]

        def fakt(tag):
            return next(f for f in self.fakten(s, p) if f["tag"] == tag)

        # Anlegen: Schluesselwoerter gross, Text in Klammern wie eingegeben
        self.assertIn("\n1 BIRT\n2 DATE ABT 1865", gedcom())
        self.assertIn("\n1 DEAT\n2 DATE BET 1915 AND 1918 (laut Grabstein)", gedcom())

        # lifespanGedcom in der Person, in birth/death und in Listen (personShort)
        person = s.get("Individual", "testbaum", xref=p).json["person"]
        self.assertEqual({"birth": "ABT 1865", "death": "BET 1915 AND 1918 (laut Grabstein)"}, person["lifespanGedcom"])
        self.assertEqual(("ABT 1865", "BET 1915 AND 1918 (laut Grabstein)"), (person["birth"]["date"]["gedcom"], person["death"]["date"]["gedcom"]))
        liste = s.get("Individuals", "testbaum", q="Datumsprobe").json["data"]
        self.assertEqual({"birth": "ABT 1865", "death": "BET 1915 AND 1918 (laut Grabstein)"}, next(x for x in liste if x["xref"] == p)["lifespanGedcom"])

        # Jeder Zusatz einmal ueber die Route Fact schreiben und wieder lesen
        for eingabe, soll in [("est 1865", "EST 1865"), ("cal 1865", "CAL 1865"), ("bef 1865", "BEF 1865"), ("aft 1865", "AFT 1865"),
                              ("bet 1860 and 1865", "BET 1860 AND 1865"), ("from 1860 to 1865", "FROM 1860 TO 1865"),
                              ("int 1865 (kurz nach Neujahr)", "INT 1865 (kurz nach Neujahr)"),
                              ("@#djulian@ 1 jan 1865", "@#DJULIAN@ 1 JAN 1865"), ("abt 1865", "ABT 1865"),
                              ("(um die Jahrhundertwende)", "(um die Jahrhundertwende)")]:
            a = s.post("Fact", "testbaum", {"factId": fakt("BIRT")["id"], "date": eingabe}, xref=p)
            self.assertEqual(True, a.json["ok"], (eingabe, a))
            self.assertEqual(soll, fakt("BIRT")["date"]["gedcom"], eingabe)
            if eingabe.startswith("@#"):
                self.assertEqual("julian", fakt("BIRT")["date"]["calendar"])

        # Nur Text in Klammern: lesbar mit year 0 und jd 0; lifespan kennt kein Geburtsjahr mehr, lifespanGedcom auch nicht
        self.assertEqual(("um die Jahrhundertwende", 0, 0), tuple(fakt("BIRT")["date"][k] for k in ("text", "year", "jd")))
        self.assertIsNone(s.get("Individual", "testbaum", xref=p).json["person"]["lifespanGedcom"]["birth"])
        self.assertEqual("invalid-date", s.post("Fact", "testbaum", {"factId": fakt("BIRT")["id"], "date": "irgendwann"}, xref=p).json["error"])

        # 3 TIME unter dem Datum bleibt, wenn sich das Datum aendert; ohne Datum geht sie mit
        a = s.post("Fact", "testbaum", {"factId": fakt("DEAT")["id"], "gedcom": "1 DEAT\n2 DATE 3 MAR 1916\n3 TIME 10:30\n2 PLAC Offenbach"}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        a = s.post("Fact", "testbaum", {"factId": fakt("DEAT")["id"], "date": "abt 4 mar 1916"}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        self.assertIn("\n1 DEAT\n2 DATE ABT 4 MAR 1916\n3 TIME 10:30\n2 PLAC Offenbach", gedcom())
        a = s.post("Fact", "testbaum", {"factId": fakt("DEAT")["id"], "date": ""}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        self.assertIn("\n1 DEAT\n2 PLAC Offenbach\n1 ", gedcom())  # Datum samt 3 TIME weg (1 CHAN hat eine eigene TIME)

        # Fundstelle: Datum der Fundstelle ebenso (2 DATA / 3 DATE)
        a = s.post("Citation", "testbaum", {"factId": fakt("DEAT")["id"], "source": "S1", "date": "int 1916 (laut Pfarrer)"}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        self.assertEqual("INT 1916 (laut Pfarrer)", fakt("DEAT")["sources"][0]["date"]["gedcom"])

    def test_name_schreiben_vorsatz_spitzname_rufname(self):
        """Name ueber value aendern: SURN ohne Vorsatz (SPFX), Spitzname aus der Anzeige nach NICK statt in GIVN,
        _RUFNAME bleibt, auch wenn er nicht mehr woertlich unter den Vornamen steht (gemeldet aus app4webtrees)."""
        s = U.sitzung("admin")
        neu = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Johanna", "surname": "Vorsatzprobe", "sex": "F", "dead": True})
        self.assertEqual(True, neu.json["ok"], neu)
        p = neu.json["xref"]

        def name():
            return next(f for f in self.fakten(s, p) if f["tag"] == "NAME")

        def name_gedcom():
            g = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = ?", p)[0][0]
            return re.search(r"\n1 NAME .*?(?=\n1 |$)", g, re.S).group(0)

        a = s.post("Fact", "testbaum", {"factId": name()["id"], "gedcom": "1 NAME Johanna Maria /von Berg/\n2 GIVN Johanna Maria\n2 SPFX von\n"
                                        "2 SURN Berg\n2 NICK Hanne\n2 _RUFNAME Maria"}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        # So zeigt das Modul den Namen - eine App schickt ihn so zurueck
        angezeigt = s.get("Individual", "testbaum", xref=p).json["person"]["name"]
        self.assertIn('"Hanne"', angezeigt)

        # 1. Vorsatz und Spitzname: unveraendert zurueckgeschickt bleibt alles, wie es war
        a = s.post("Fact", "testbaum", {"factId": name()["id"], "value": 'Johanna "Hanne" Maria /von Berg/'}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        g = name_gedcom()
        self.assertTrue(g.startswith("\n1 NAME Johanna Maria /von Berg/\n"), g)
        for zeile in ("2 GIVN Johanna Maria", "2 SPFX von", "2 SURN Berg", "2 NICK Hanne", "2 _RUFNAME Maria"):
            self.assertIn("\n" + zeile, g)
        self.assertNotIn("SURN von Berg", g)

        # 2. Spitzname in der Anzeige geaendert: NICK folgt, der Name bleibt ohne Anfuehrungszeichen
        s.post("Fact", "testbaum", {"factId": name()["id"], "value": 'Johanna "Hannchen" Maria /von Berg/'}, xref=p)
        g = name_gedcom()
        self.assertIn("\n2 NICK Hannchen", g)
        self.assertNotIn('"', g)

        # 3. Rufname nicht mehr woertlich unter den Vornamen: _RUFNAME bleibt (Schreibweise korrigiert, nichts verlieren)
        s.post("Fact", "testbaum", {"factId": name()["id"], "value": "Johanna /von Berg/"}, xref=p)
        g = name_gedcom()
        self.assertIn("\n2 GIVN Johanna\n", g)
        self.assertIn("\n2 _RUFNAME Maria", g)

    def test_namensteile_jedes_namens(self):
        """Stufe 45: nameParts an jedem NAME-Fakt, auch am Ehenamen (Issue #27)."""
        s = U.sitzung("admin")
        neu = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Johanna", "surname": "Teilprobe", "sex": "F", "dead": True})
        self.assertEqual(True, neu.json["ok"], neu)
        p = neu.json["xref"]
        name = next(f for f in self.fakten(s, p) if f["tag"] == "NAME")
        a = s.post("Fact", "testbaum", {"factId": name["id"], "gedcom": "1 NAME Dr. Johanna /von Teilprobe/ jr.\n2 TYPE birth\n2 NPFX Dr.\n"
                                        "2 GIVN Johanna\n2 NICK Hanne\n2 SPFX von\n2 SURN Teilprobe\n2 NSFX jr.\n2 _RUFNAME Johanna"}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        a = s.post("Fact", "testbaum", {"gedcom": "1 NAME Johanna /Ehemann/\n2 TYPE married\n2 GIVN Johanna\n2 SURN Ehemann"}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        namen = [f for f in self.fakten(s, p) if f["tag"] == "NAME"]
        self.assertEqual([
            {"prefix": "Dr.", "given": "Johanna", "nickname": "Hanne", "surnamePrefix": "von", "surname": "Teilprobe", "suffix": "jr.", "callName": "Johanna"},
            {"prefix": None, "given": "Johanna", "nickname": None, "surnamePrefix": None, "surname": "Ehemann", "suffix": None, "callName": None},
        ], [n["nameParts"] for n in namen])
        self.assertEqual(["birth", "married"], [n["type"].lower() for n in namen])
        # andere Fakten: null; die Teile stehen nicht doppelt in details
        self.assertIsNone(next(f for f in self.fakten(s, p) if f["tag"] == "SEX")["nameParts"])
        self.assertEqual([], [d for n in namen for d in n["details"] if d["tag"] in ("NPFX", "GIVN", "NICK", "SPFX", "SURN", "NSFX", "_RUFNAME")])

    def test_spitzname_beim_anlegen(self):
        """Stufe 49: AddIndividual mit nickname schreibt 2 NICK unter den Namen, nicht in den Namen."""
        s = U.sitzung("admin")
        neu = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Johannes", "surname": "Rufprobe", "sex": "M", "dead": True,
                                                   "nickname": ' "Jonny" '})
        self.assertEqual(True, neu.json["ok"], neu)
        name = next(f for f in self.fakten(s, neu.json["xref"]) if f["tag"] == "NAME")
        self.assertEqual({"prefix": None, "given": "Johannes", "nickname": "Jonny", "surnamePrefix": None, "surname": "Rufprobe", "suffix": None,
                          "callName": None}, name["nameParts"])
        g = umgebung.sql("SELECT i_gedcom FROM wt_individuals WHERE i_id = ?", neu.json["xref"])[0][0]
        self.assertIn("\n1 NAME Johannes /Rufprobe/\n2 GIVN Johannes\n2 SURN Rufprobe\n2 NICK Jonny\n", g)
        ohne = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Ohne", "surname": "Rufprobe", "sex": "M", "dead": True, "nickname": ""})
        name = next(f for f in self.fakten(s, ohne.json["xref"]) if f["tag"] == "NAME")
        self.assertIsNone(name["nameParts"]["nickname"])

    def test_namensteile_schreiben(self):
        """Stufe 46: nameParts beim Aendern eines NAME-Fakts - gesendet wird gesetzt, leer entfernt, nicht gesendet bleibt (Issue #28)."""
        s = U.sitzung("admin")
        neu = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Hans", "surname": "Muster", "sex": "M", "dead": True})
        self.assertEqual(True, neu.json["ok"], neu)
        p = neu.json["xref"]
        name = next(f for f in self.fakten(s, p) if f["tag"] == "NAME")
        a = s.post("Fact", "testbaum", {"factId": name["id"], "gedcom": "1 NAME Hans /Muster/\n2 GIVN Hans Peter Josef\n2 SURN Muster\n2 NICK Hansi"}, xref=p)
        self.assertEqual(True, a.json["ok"], a)

        def teile():
            n = next(f for f in self.fakten(s, p) if f["tag"] == "NAME")
            return n["id"], n["value"], n["nameParts"]

        fid, _, _ = teile()
        # nur Familienname aendern: GIVN bleibt, auch wenn er vom Anzeigenamen abweicht
        a = s.post("Fact", "testbaum", {"factId": fid, "value": "Hans /Beispiel/", "nameParts": {"surname": "Beispiel"}}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        fid, wert, t = teile()
        self.assertEqual("Hans /Beispiel/", wert)
        self.assertEqual(("Hans Peter Josef", "Beispiel", "Hansi"), (t["given"], t["surname"], t["nickname"]))
        # Teile setzen, entfernen (null und leer), andere bleiben
        a = s.post("Fact", "testbaum", {"factId": fid, "nameParts": {"prefix": "Dr.", "nickname": None, "suffix": "jr.", "callName": "Hans"}}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        fid, wert, t = teile()
        self.assertEqual("Hans /Beispiel/", wert)
        self.assertEqual({"prefix": "Dr.", "given": "Hans Peter Josef", "nickname": None, "surnamePrefix": None, "surname": "Beispiel",
                          "suffix": "jr.", "callName": "Hans"}, t)
        a = s.post("Fact", "testbaum", {"factId": fid, "nameParts": {"suffix": "", "prefix": None}}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        self.assertEqual((None, None, "Hans Peter Josef"), (teile()[2]["prefix"], teile()[2]["suffix"], teile()[2]["given"]))
        # ohne nameParts wie bisher: GIVN aus dem Wert
        fid = teile()[0]
        a = s.post("Fact", "testbaum", {"factId": fid, "value": "Hans /Neu/"}, xref=p)
        self.assertEqual(True, a.json["ok"], a)
        self.assertEqual(("Hans", "Neu"), (teile()[2]["given"], teile()[2]["surname"]))
        # ungueltig
        fid = teile()[0]
        for kaputt, code in (({"gibbet": "x"}, "invalid-name"), ({"given": 5}, "invalid-name"), (["Hans"], "invalid-name"), ({"given": "@I1@"}, "invalid-value")):
            a = s.post("Fact", "testbaum", {"factId": fid, "nameParts": kaputt}, xref=p)
            self.assertEqual(code, a.json.get("error"), (kaputt, a))

    def test_app_liste_gueltig(self):
        """src/Apps.php: jeder Eintrag vollstaendig, https, Schema eindeutig - die Pruefung, die ein Pull Request bestehen muss."""
        modul = os.path.join(umgebung.HIER, "..")
        code = 'require "src/Apps.php"; echo json_encode([Api4Webtrees\\Apps::check(), array_keys(Api4Webtrees\\Apps::ALL)]);'
        fehler, kennungen = json.loads(subprocess.check_output(["php", "-r", code], cwd=modul, text=True))
        self.assertEqual([], fehler)
        self.assertEqual(["wtwin", "wtand", "wttux", "wtmac"], kennungen[:4])

    def test_seite_app_je_geraet(self):
        """Die Seite App zeigt die Apps fuer das Geraet des Besuchers zuerst; ein Geraet ohne passende App bekommt den Browser-Hinweis."""
        s = U.sitzung("admin")

        def seite(user_agent):
            req = urllib.request.Request(s.url("/module/_api4webtrees_/App"))
            req.add_header("User-Agent", user_agent)
            return s._senden(req).text

        android = seite("Mozilla/5.0 (Linux; Android 14) Mobile")
        self.assertLess(android.index("wtAnd"), android.index("wtWin"))
        # Logo und Satz des Modulautors bei den eigenen Apps (Apps.php: icon, forDevice: own)
        self.assertIn("wt-apps.png", android)
        self.assertIn("App und Schnittstelle werden gemeinsam entwickelt", android)
        self.assertLess(android.index("wtWin"), android.index("wtTux"))
        self.assertIn("webtreesand://connect?", android)
        self.assertIn("github.com/thobgg/api4webtrees", android)
        self.assertNotIn("noch kein eigenes Programm", android)
        # Pro Geraet ist eine App offen (Apps.php: open): wtAnd aufgeklappt, webtrees mobile als Zeile darunter
        self.assertNotIn("wtAnd</summary>", android)
        self.assertIn("webtrees mobile</summary>", android)

        windows = seite("Mozilla/5.0 (Windows NT 10.0; Win64; x64)")
        self.assertLess(windows.index("wtWin"), windows.index("wtAnd"))
        self.assertIn("wtwin://connect?", windows)

        # iPhone: die App aus der Liste fuer iOS steht oben, mit Store-Badge und Koppel-Link, kein Browser-Hinweis
        iphone = seite("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)")
        self.assertNotIn("noch kein eigenes Programm", iphone)
        self.assertIn("webtreesmobile://connect?", iphone)
        self.assertIn("app-store.svg", iphone)
        self.assertLess(iphone.index("webtrees mobile"), iphone.index("wtAnd"))
        # Die fremde App hat kein Logo und nicht den Satz des Modulautors - der steht erst bei wtAnd darunter
        self.assertLess(iphone.index("webtrees mobile"), iphone.index("gemeinsam entwickelt"))
        self.assertNotIn("webtrees mobile</summary>", iphone)
        self.assertIn("wtAnd</summary>", iphone)

        mac = seite("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)")
        self.assertNotIn("noch kein eigenes Programm", mac)
        self.assertLess(mac.index("wtMac"), mac.index("wtWin"))
        self.assertIn("wtmac://connect?", mac)

        # Verbinden-Seite (Ziel des QR-Codes): ein Knopf je Handy-App mit Schema, Download je App.
        verbinden = s._senden(urllib.request.Request(s.url("/module/_api4webtrees_/Connect"))).text
        self.assertIn('data-scheme="webtreesand"', verbinden)
        self.assertIn("wt-apps.png", verbinden)
        self.assertIn("wtAnd herunterladen", verbinden)
        self.assertNotIn("wtWin", verbinden)
        self.assertIn("github.com/thobgg/api4webtrees", verbinden)

    def test_app_abschalten(self):
        """Einstellungen: eine abgehakte App verschwindet von der Seite App und aus der Fusszeile."""
        s = U.sitzung("admin")
        admin_url = s.url("/module/_api4webtrees_/Admin")
        formular = s._senden(urllib.request.Request(admin_url)).text
        alle = re.findall(r'name="apps\[\]" value="([^"]+)"', formular)
        self.assertIn("wttux", alle)
        csrf = re.search(r'name="_csrf" value="([^"]+)"', formular).group(1)

        def speichern(apps, rolle=""):
            daten = urllib.parse.urlencode([("_csrf", csrf), ("trees[]", "testbaum"), ("trees[]", "geheim"), ("hint_role", rolle)]
                                           + [("apps[]", a) for a in apps]).encode()
            req = urllib.request.Request(admin_url, data=daten, method="POST")
            req.add_header("Content-Type", "application/x-www-form-urlencoded")
            return s._senden(req)

        try:
            self.assertIn(speichern(["wtand", "wtwin"]).status, (302, 303))
            seite = s._senden(urllib.request.Request(s.url("/module/_api4webtrees_/App/testbaum"))).text
            self.assertNotIn("wtTux", seite)
            self.assertIn("wtWin", seite)
            # Linux ohne freigeschaltete App: der Browser-Hinweis, die uebrigen Apps darunter
            req = urllib.request.Request(s.url("/module/_api4webtrees_/App/testbaum"))
            req.add_header("User-Agent", "Mozilla/5.0 (X11; Linux x86_64)")
            linux = s._senden(req).text
            self.assertIn("noch kein eigenes Programm", linux)
            self.assertIn("Weiter unten findest du Apps für andere Geräte", linux)
        finally:
            speichern(alle)

        seite = s._senden(urllib.request.Request(s.url("/module/_api4webtrees_/App/testbaum"))).text
        self.assertIn("wtTux", seite)

        # Issue #26: wer Hinweis und Fusszeilen-Link sieht, waehlt der Verwalter nach Rolle; Vorgabe alle.
        self.assertIn('<option value="" selected>', formular)

        def hinweis_frei(name):
            uid = umgebung.sql("SELECT user_id FROM wt_user WHERE user_name = ?", name)[0][0]
            umgebung.sql("DELETE FROM wt_user_setting WHERE user_id = ? AND setting_name = 'webtreesand_hint'", uid)

        def baumseite(sitzung):
            return sitzung._senden(urllib.request.Request(sitzung.url("/tree/testbaum"))).text

        m = U.sitzung("mitglied")
        for name in ("admin", "mitglied"):
            hinweis_frei(name)
        self.assertIn("wt-webtreesand-hint", baumseite(m))
        self.assertIn("wt-footer-webtreesand", baumseite(m))
        try:
            speichern(alle, rolle="manager")
            self.assertNotIn("wt-webtreesand-hint", baumseite(m))
            self.assertNotIn("wt-footer-webtreesand", baumseite(m))
            self.assertIn("wt-webtreesand-hint", baumseite(s))
            self.assertIn('<option value="manager" selected>', s._senden(urllib.request.Request(admin_url)).text)
            # Die Seite "App" bleibt erreichbar
            self.assertIn("wtAnd", m._senden(urllib.request.Request(m.url("/module/_api4webtrees_/App/testbaum"))).text)
            speichern(alle, rolle="none")
            self.assertNotIn("wt-footer-webtreesand", baumseite(s))
            speichern(alle, rolle="unsinn")
            self.assertIn("wt-footer-webtreesand", baumseite(m))
        finally:
            speichern(alle)
        self.assertIn("wt-webtreesand-hint", baumseite(m))

    def test_links_in_der_app_oeffnen(self):
        """Eine Seite, die eine App zeigen kann, von aussen geoeffnet: die Fusszeile bietet die App an (#22)."""
        IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"
        ANDROID = "Mozilla/5.0 (Linux; Android 14) Mobile"

        def seite(s, user_agent, route="/tree/testbaum/individual/I1", von="none"):
            adresse = s.url(route)
            # webtrees leitet auf die Adresse mit dem Namen um (301) - wie ein Browser folgen
            for _ in range(2):
                req = urllib.request.Request(adresse)
                req.add_header("User-Agent", user_agent)
                req.add_header("Sec-Fetch-Site", von)
                antwort = s._senden(req)
                if antwort.status != 301:
                    return antwort
                adresse = urllib.parse.urljoin(adresse, antwort.umleitung)
            return antwort

        def formular(s, aktion, felder, baum=None):
            route = f"/module/_api4webtrees_/{aktion}" + (f"/{baum}" if baum else "")
            daten = urllib.parse.urlencode({"_csrf": s.csrf, **felder}).encode()
            req = urllib.request.Request(s.url(route), data=daten, method="POST")
            req.add_header("Content-Type", "application/x-www-form-urlencoded")
            return s._senden(req)

        # iPhone: webtrees mobile mit seinem Schema - bei jedem Aufruf von aussen, solange nichts gemerkt ist
        s = U.sitzung("admin")
        erste = seite(s, IPHONE).text
        self.assertIn("wt-open-in-app", erste)
        self.assertIn("webtreesmobile:\\/\\/open?url=", erste)
        self.assertIn("Im Browser bleiben", erste)
        self.assertIn("Entscheidung merken", erste)
        self.assertIn("wt-open-in-app", seite(s, IPHONE).text)

        # Innerhalb von webtrees weitergeklickt: nichts
        self.assertNotIn("wt-open-in-app", seite(U.sitzung("admin"), IPHONE, von="same-origin").text)
        # Android: intent:// mit Paket, Chrome faellt ohne App auf den Store zurueck
        android = seite(U.sitzung("admin"), ANDROID).text
        self.assertIn("intent:\\/\\/open?url=", android)
        self.assertIn("package=net.webtrees.webtreesmobile", android)
        # Keine App fuer diesen Bereich (Familie) oder dieses Geraet (Mac): nichts
        self.assertNotIn("wt-open-in-app", seite(U.sitzung("admin"), IPHONE, route="/tree/testbaum/family/F1").text)
        self.assertNotIn("wt-open-in-app", seite(U.sitzung("admin"), "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)").text)

        # "Im Browser bleiben" gemerkt: nie mehr
        s = U.sitzung("admin")
        self.assertEqual(200, formular(s, "OpenChoice", {"never": "1"}).status)
        self.assertNotIn("wt-open-in-app", seite(s, IPHONE).text)

        # App gemerkt: iPhone oeffnet sie gleich, Android per Umleitung
        s = U.sitzung("admin")
        formular(s, "OpenChoice", {"app": "webtrees-mobile"})
        self.assertIn("Wird in webtrees mobile geöffnet", seite(s, IPHONE).text)
        s = U.sitzung("admin")
        formular(s, "OpenChoice", {"app": "webtrees-mobile"})
        umleitung = seite(s, ANDROID)
        self.assertEqual(302, umleitung.status)
        self.assertTrue(umleitung.umleitung.startswith("intent://open?url="), umleitung.umleitung)
        self.assertIn("open-stay%3D1", umleitung.umleitung)

        # Seite "App": die Einstellungen; Personen auf "nie" - dann kein Angebot mehr
        s = U.sitzung("admin")
        req = urllib.request.Request(s.url("/module/_api4webtrees_/App/testbaum", **{"open-in": "webtrees-mobile"}))
        req.add_header("User-Agent", IPHONE)
        app = s._senden(req).text
        self.assertIn("Links in der App öffnen", app)
        self.assertIn("Ja, immer in webtrees mobile öffnen", app)
        self.assertIn('name="mode-individual"', app)
        self.assertNotIn('name="mode-family"', app)
        gespeichert = formular(s, "OpenSettings", {"app": "webtrees-mobile", "mode-individual": "never"}, "testbaum")
        self.assertIn(gespeichert.status, (302, 303))
        self.assertNotIn("wt-open-in-app", seite(s, IPHONE).text)

        # Aus der App eingerichtet: alles immer, dann der Knopf zurueck in die App
        s = U.sitzung("admin")
        zurueck = formular(s, "OpenSettings", {"on": "1", "app": "webtrees-mobile", "all": "always"}, "testbaum")
        self.assertIn("open-done=webtrees-mobile", zurueck.umleitung)
        req = urllib.request.Request(s.url("/module/_api4webtrees_/App/testbaum", **{"open-done": "webtrees-mobile"}))
        req.add_header("User-Agent", IPHONE)
        self.assertIn("webtreesmobile://open-in?result=on", s._senden(req).text)
        req = urllib.request.Request(s.url("/module/_api4webtrees_/App/testbaum", **{"open-in": "webtrees-mobile"}))
        req.add_header("User-Agent", IPHONE)
        self.assertIn("Zurzeit: eingeschaltet.", s._senden(req).text)

        # Aus der App ausgeschaltet: zurueck in die App, Links bleiben im Browser
        aus = formular(s, "OpenSettings", {"on": "0", "app": "webtrees-mobile", "all": "off"}, "testbaum")
        self.assertIn("open-result=off", aus.umleitung)
        req = urllib.request.Request(s.url("/module/_api4webtrees_/App/testbaum", **{"open-done": "webtrees-mobile", "open-result": "off"}))
        req.add_header("User-Agent", IPHONE)
        self.assertIn("webtreesmobile://open-in?result=off", s._senden(req).text)
        req = urllib.request.Request(s.url("/module/_api4webtrees_/App/testbaum", **{"open-in": "webtrees-mobile"}))
        req.add_header("User-Agent", IPHONE)
        self.assertIn("Zurzeit: ausgeschaltet.", s._senden(req).text)

    def test_ungueltiger_koppelcode(self):
        s = U.sitzung()
        a = s.post("Pair", None, {"code": "0" * 48})
        self.assertEqual(False, a.json["ok"], a)
        self.assertFalse(s.info()["user"]["loggedIn"])


class Geraete(unittest.TestCase):
    """Stufe 47: Geraete-Token - ausstellen, einloesen mit Wechsel, Frist des Vorgaengers, Sperre, Verfall, Trennen."""

    @staticmethod
    def uid(name):
        return umgebung.sql("SELECT user_id FROM wt_user WHERE user_name = ?", name)[0][0]

    def zeilen(self, name):
        return umgebung.sql("SELECT setting_name, setting_value FROM wt_user_setting WHERE user_id = ? AND setting_name LIKE 'api4wt_dev_%'", self.uid(name))

    def aufraeumen(self):
        umgebung.sql("DELETE FROM wt_user_setting WHERE setting_name LIKE 'api4wt_dev_%'")

    def setUp(self):
        self.aufraeumen()

    def tearDown(self):
        self.aufraeumen()

    def ausstellen(self, benutzer="mitglied", name="Testhandy"):
        a = U.sitzung(benutzer).post("Device", None, {"deviceName": name})
        self.assertTrue(a.json["ok"], a)
        self.assertRegex(a.json["deviceToken"], r"^[0-9a-f]{16}\.[0-9a-f]{64}$")
        return a.json["deviceToken"]

    def einloesen(self, token, sitzung=None):
        s = sitzung or U.sitzung()
        return s, s.post("Device", None, {"deviceToken": token})

    def feld(self, token, nummer, wert):
        """Ein Feld des gespeicherten Eintrags aendern (hash|prev|prevUntil|created|used|password|name)."""
        name = "api4wt_dev_" + token.split(".")[0]
        teile = umgebung.sql("SELECT setting_value FROM wt_user_setting WHERE setting_name = ?", name)[0][0].split("|")
        teile[nummer] = str(wert)
        umgebung.sql("UPDATE wt_user_setting SET setting_value = ? WHERE setting_name = ?", "|".join(teile), name)

    def test_ausstellen_nur_angemeldet(self):
        a = U.sitzung().post("Device", None, {"deviceName": "Fremd"})
        self.assertEqual("not-logged-in", a.json["error"])
        self.assertEqual([], self.zeilen("mitglied"))

    def test_einloesen_meldet_an_und_wechselt(self):
        t0 = self.ausstellen()
        # Gespeichert ist nur der Hash: das Geheimnis steht nirgends in der Datenbank
        (name, wert), = self.zeilen("mitglied")
        self.assertEqual("api4wt_dev_" + t0.split(".")[0], name)
        self.assertNotIn(t0.split(".")[1], wert)
        self.assertLessEqual(len(name), 32)
        self.assertTrue(wert.endswith("|Testhandy"))

        s, a = self.einloesen(t0)
        self.assertTrue(a.json["ok"], a)
        self.assertEqual("mitglied", a.json["user"])
        t1 = a.json["deviceToken"]
        self.assertNotEqual(t0, t1)
        self.assertEqual(t0.split(".")[0], t1.split(".")[0])
        info = s.info()
        self.assertEqual("mitglied", info["user"]["userName"])
        self.assertEqual(a.json["csrf"], info["csrf"])
        # Die Sitzung traegt: ein POST, der eine Anmeldung braucht
        self.assertTrue(s.post("Device", None, {"deviceName": "Zweites"}).json["ok"])

        # Der Vorgaenger gilt noch in seiner Frist (Antwort verloren) und liefert wieder ein neues Token
        s2, b = self.einloesen(t0)
        self.assertTrue(b.json["ok"], b)
        t2 = b.json["deviceToken"]
        self.assertNotIn(t2, (t0, t1))
        # ... und das bisher aktuelle ist jetzt der Vorgaenger, ebenfalls noch gueltig
        self.assertTrue(self.einloesen(t1)[1].json["ok"])

    def test_altes_token_sperrt_das_geraet(self):
        t0 = self.ausstellen()
        t1 = self.einloesen(t0)[1].json["deviceToken"]
        self.feld(t0, 2, 1)  # Frist des Vorgaengers abgelaufen
        s, a = self.einloesen(t0)
        self.assertEqual("device-revoked", a.json["error"])
        self.assertFalse(s.info()["user"]["loggedIn"])
        self.assertEqual([], self.zeilen("mitglied"))
        # auch das neueste Token ist damit weg
        self.assertEqual("device-invalid", self.einloesen(t1)[1].json["error"])
        log = umgebung.sql("SELECT log_message FROM wt_log WHERE log_type = 'auth' ORDER BY log_id DESC LIMIT 1")[0][0]
        self.assertIn("Gerät getrennt", log)

    def test_falsches_geheimnis_sperrt(self):
        t0 = self.ausstellen()
        falsch = t0.split(".")[0] + "." + "0" * 64
        self.assertEqual("device-revoked", self.einloesen(falsch)[1].json["error"])
        self.assertEqual("device-invalid", self.einloesen(t0)[1].json["error"])

    def test_unbekannt_und_unlesbar(self):
        self.assertEqual("device-invalid", self.einloesen("0" * 16 + "." + "0" * 64)[1].json["error"])
        self.assertEqual("device-invalid", self.einloesen("unsinn")[1].json["error"])
        self.assertEqual("device-invalid", self.einloesen("%" * 16 + "." + "_" * 64)[1].json["error"])

    def test_verfall_nach_90_tagen(self):
        t0 = self.ausstellen()
        self.feld(t0, 4, int(time.time()) - 89 * 86400)
        t1 = self.einloesen(t0)[1].json["deviceToken"]
        self.feld(t1, 4, int(time.time()) - 91 * 86400)
        s, a = self.einloesen(t1)
        self.assertEqual("device-expired", a.json["error"])
        self.assertFalse(s.info()["user"]["loggedIn"])
        self.assertEqual([], self.zeilen("mitglied"))

    def test_passwortaenderung_macht_ungueltig(self):
        t0 = self.ausstellen()
        uid = self.uid("mitglied")
        alt = umgebung.sql("SELECT password FROM wt_user WHERE user_id = ?", uid)[0][0]
        try:
            umgebung.sql("UPDATE wt_user SET password = ? WHERE user_id = ?", alt + "x", uid)
            self.assertEqual("device-expired", self.einloesen(t0)[1].json["error"])
        finally:
            umgebung.sql("UPDATE wt_user SET password = ? WHERE user_id = ?", alt, uid)
        self.assertEqual([], self.zeilen("mitglied"))

    def test_nicht_freigegebenes_konto(self):
        t0 = self.ausstellen()
        uid = self.uid("mitglied")
        try:
            umgebung.sql("UPDATE wt_user_setting SET setting_value = '0' WHERE user_id = ? AND setting_name = 'verified_by_admin'", uid)
            s, a = self.einloesen(t0)
            self.assertEqual("device-invalid", a.json["error"])
            self.assertFalse(s.info()["user"]["loggedIn"])
        finally:
            umgebung.sql("UPDATE wt_user_setting SET setting_value = '1' WHERE user_id = ? AND setting_name = 'verified_by_admin'", uid)
        self.assertTrue(self.einloesen(t0)[1].json["ok"])

    def test_ohne_csrf_passiert_nichts(self):
        t0 = self.ausstellen()
        vorher = self.zeilen("mitglied")
        s = U.sitzung()
        a = s.post("Device", None, {"deviceToken": t0}, csrf=False)
        self.assertIsNone(a.json)
        self.assertFalse(s.info()["user"]["loggedIn"])
        self.assertEqual(vorher, self.zeilen("mitglied"))

    def test_anderer_benutzer_angemeldet(self):
        """Eine als admin angemeldete Sitzung loest das Token von mitglied ein: danach mitglied, mit frischer Sitzung."""
        t0 = self.ausstellen()
        s = U.sitzung("admin")
        _, a = self.einloesen(t0, s)
        self.assertTrue(a.json["ok"], a)
        info = s.info()
        self.assertEqual("mitglied", info["user"]["userName"])
        self.assertFalse(info["user"]["isAdmin"])
        self.assertEqual("mitglied", s.info()["user"]["userName"])
        self.assertEqual("not-manager", s.post("Merge", "testbaum", {"xref1": "I1", "xref2": "I2", "preview": True}).json["error"])

    def test_schon_angemeldet_wechselt_nur_das_token(self):
        t0 = self.ausstellen()
        s = U.sitzung("mitglied")
        _, a = self.einloesen(t0, s)
        self.assertTrue(a.json["ok"], a)
        self.assertEqual(s.csrf, a.json["csrf"])
        self.assertEqual("mitglied", s.info()["user"]["userName"])

    def test_trennen_mit_token(self):
        t0 = self.ausstellen()
        t1 = self.einloesen(t0)[1].json["deviceToken"]
        s = U.sitzung()
        self.assertEqual({"ok": True}, s.post("DeviceDelete", None, {"deviceToken": t1.split(".")[0] + "." + "0" * 64}).json)
        self.assertEqual(1, len(self.zeilen("mitglied")))
        self.assertEqual({"ok": True}, s.post("DeviceDelete", None, {"deviceToken": "unsinn"}).json)
        self.assertEqual({"ok": True}, s.post("DeviceDelete", None, {"deviceToken": t1}).json)
        self.assertEqual([], self.zeilen("mitglied"))
        self.assertEqual("device-invalid", self.einloesen(t1)[1].json["error"])

    def test_geraeteliste_und_trennen_auf_der_seite(self):
        t_m = self.ausstellen("mitglied", "Handy <b>von</b> Mia|x")
        t_b = self.ausstellen("bearbeiter", "Bearbeiter-PC")
        m = U.sitzung("mitglied")
        seite = lambda: m._senden(urllib.request.Request(m.url("/module/_api4webtrees_/App/testbaum"))).text  # noqa: E731
        html = seite()
        self.assertIn("Verbundene Geräte", html)
        self.assertIn("Handy &lt;b&gt;von&lt;/b&gt; Mia x", html)
        self.assertNotIn("Bearbeiter-PC", html)
        self.assertNotIn(t_m.split(".")[1], html)

        def trennen(kennung):
            form = urllib.parse.urlencode({"_csrf": m.csrf, "id": kennung}).encode()
            return m._senden(urllib.request.Request(m.url("/module/_api4webtrees_/DeviceOff"), data=form, method="POST"))

        # Fremdes Geraet: bleibt
        trennen(t_b.split(".")[0])
        self.assertEqual(1, len(self.zeilen("bearbeiter")))
        trennen(t_m.split(".")[0])
        self.assertEqual([], self.zeilen("mitglied"))
        self.assertNotIn("Verbundene Geräte", seite())
        self.assertEqual("device-invalid", self.einloesen(t_m)[1].json["error"])
        self.assertTrue(self.einloesen(t_b)[1].json["ok"])

    def test_name_und_hoechstzahl(self):
        s = U.sitzung("mitglied")
        s.post("Device", None, {"deviceName": "x" * 100})
        (_, wert), = self.zeilen("mitglied")
        self.assertTrue(wert.endswith("|" + "x" * 32))
        self.assertLessEqual(len(wert), 255)
        erstes = self.zeilen("mitglied")[0][0]
        self.feld(erstes[len("api4wt_dev_"):] + ".", 4, int(time.time()) - 86400)
        for n in range(22):
            self.assertTrue(s.post("Device", None, {"deviceName": f"Nr {n}"}).json["ok"])
        zeilen = self.zeilen("mitglied")
        self.assertEqual(20, len(zeilen))
        # das am laengsten unbenutzte ist herausgefallen
        self.assertNotIn(erstes, [z[0] for z in zeilen])

    def test_koppeln_mit_geraetename(self):
        admin = U.sitzung("admin")
        code = lambda: re.findall(r"[0-9a-f]{48}", admin._senden(urllib.request.Request(admin.url("/module/_api4webtrees_/App"))).text)[0]  # noqa: E731
        a = U.sitzung().post("Pair", None, {"code": code()})
        self.assertTrue(a.json["ok"], a)
        self.assertIsNone(a.json["deviceToken"])
        self.assertEqual([], self.zeilen("admin"))
        a = U.sitzung().post("Pair", None, {"code": code(), "deviceName": "Per QR"})
        token = a.json["deviceToken"]
        s, b = self.einloesen(token)
        self.assertTrue(b.json["ok"], b)
        self.assertTrue(s.info()["user"]["isAdmin"])


class Nachrichten(unittest.TestCase):
    """Stufe 42: Posteingang, Senden und Loeschen ueber webtrees' eigenes Nachrichtensystem (Tabelle message, MessageService)."""

    @staticmethod
    def kontakt(name, art):
        uid = umgebung.sql("SELECT user_id FROM wt_user WHERE user_name = ?", name)[0][0]
        umgebung.sql("DELETE FROM wt_user_setting WHERE user_id = ? AND setting_name = 'contactmethod'", uid)
        if art is not None:
            umgebung.sql("INSERT INTO wt_user_setting (user_id, setting_name, setting_value) VALUES (?, 'contactmethod', ?)", uid, art)
        return uid

    def test_nachrichten(self):
        # Kontaktarten: admin und mitglied intern, bearbeiter nur E-Mail, verwalter kein Kontakt
        self.kontakt("admin", "messaging")
        mid = self.kontakt("mitglied", "messaging")
        bid = self.kontakt("bearbeiter", "messaging3")
        self.kontakt("verwalter", "none")
        umgebung.sql("DELETE FROM wt_message WHERE user_id IN (?, ?)", mid, bid)
        admin = U.sitzung("admin")
        m = U.sitzung("mitglied")
        basis = m.info()["baseUrl"].rstrip("/")

        self.assertEqual("not-logged-in", U.sitzung().get("Messages", "testbaum").json["error"])
        self.assertEqual("not-logged-in", U.sitzung().post("Messages", "testbaum", {"to": "admin", "body": "x"}).json["error"])

        # Empfaengerliste wie im Block: ohne sich selbst, ohne "none", ohne Konten ohne Kontaktart
        empfaenger = {r["user"]: r["contact"] for r in m.get("Messages", "testbaum").json["recipients"]}
        self.assertEqual({"admin": "messaging", "bearbeiter": "messaging3"}, empfaenger)

        self.assertEqual("missing-to", admin.post("Messages", "testbaum", {"body": "x"}).json["error"])
        self.assertEqual("missing-body", admin.post("Messages", "testbaum", {"to": "mitglied"}).json["error"])
        self.assertEqual("unknown-user", admin.post("Messages", "testbaum", {"to": "niemand", "body": "x"}).json["error"])
        self.assertEqual("contact-none", admin.post("Messages", "testbaum", {"to": "verwalter", "body": "x"}).json["error"])
        self.assertEqual("contact-none", admin.post("Messages", "testbaum", {"to": ["mitglied", "verwalter"], "body": "x"}).json["error"],
                         "ein unerreichbarer Empfaenger in der Liste: nichts wird gesendet")
        self.assertEqual(0, umgebung.sql("SELECT COUNT(*) FROM wt_message WHERE user_id = ?", mid)[0][0])

        # Senden mit Link auf eine vertrauliche (I5) und eine sichtbare Person (I1), dazu ein fremder Server und die Form ohne schoene URLs
        text = (f"Schau dir {basis}/tree/testbaum/individual/I1/Max-Muster an, und {basis}/tree/testbaum/individual/I5 -\n"
                f"nicht aber https://example.org/tree/testbaum/individual/I1 oder {basis}/index.php?route=%2Ftree%2Ftestbaum%2Ffamily%2FF2&x=1")
        url = f"{basis}/tree/testbaum/individual/I1/Max-Muster"
        a = admin.post("Messages", "testbaum", {"to": "mitglied", "subject": "  Max   Muster I1 ", "body": text, "url": url}).json
        self.assertEqual(["mitglied"], a["delivered"], a)

        posteingang = m.get("Messages", "testbaum").json
        self.assertEqual((1, None), (posteingang["page"], posteingang["nextPage"]))
        n = posteingang["messages"][0]
        self.assertEqual("Max Muster I1", n["subject"])
        self.assertEqual(text, n["text"], "nur der Text zwischen den Strichlinien, die Mail-Floskeln bleiben in body")
        self.assertEqual(url, n["url"])
        self.assertIn("------------------------------------------------------------", n["body"])
        self.assertEqual(("admin", "Admin", "admin@example.invalid"), (n["senderUser"], n["senderName"], n["sender"]))
        self.assertRegex(n["created"], r"^\d{4}-\d{2}-\d{2}T")
        links = {(l["type"], l["url"]): l["xref"] for l in n["links"]}
        self.assertEqual("I1", links[("INDI", f"{basis}/tree/testbaum/individual/I1/Max-Muster")], "Link aus Text und url nur einmal")
        self.assertIsNone(links[("INDI", f"{basis}/tree/testbaum/individual/I5")], "vertraulich: Art ja, Kennung nein")
        self.assertEqual("F2", links[("FAM", f"{basis}/index.php?route=%2Ftree%2Ftestbaum%2Ffamily%2FF2&x=1")])
        self.assertEqual(3, len(links), "fremder Server kommt nicht vor")
        self.assertEqual(1, m.info()["user"]["messages"])
        self.assertEqual(0, admin.info()["user"]["messages"])

        # Antwort an admin landet in dessen Posteingang, nicht in Lesern des Baums
        self.assertEqual(["admin"], m.post("Messages", "testbaum", {"to": "admin", "subject": "RE: Max Muster I1", "body": "Danke"}).json["delivered"])
        self.assertEqual(["Danke"], [x["text"] for x in admin.get("Messages", "testbaum").json["messages"]])

        # Nur E-Mail (messaging3): nichts in der Tabelle; ob der Testserver Mail verschicken kann, entscheidet er
        a = admin.post("Messages", "testbaum", {"to": "bearbeiter", "body": "Mailtest"}).json
        self.assertIn(a.get("error", "ok"), ("ok", "send-failed"), a)
        self.assertEqual(0, umgebung.sql("SELECT COUNT(*) FROM wt_message WHERE user_id = ?", bid)[0][0])

        # Loeschen: nur eigene
        self.assertEqual("missing-ids", m.post("MessageDelete", "testbaum", {"ids": []}).json["error"])
        self.assertEqual(0, U.sitzung("bearbeiter").post("MessageDelete", "testbaum", {"ids": [n["id"]]}).json["deleted"])
        self.assertEqual(1, m.info()["user"]["messages"])
        self.assertEqual(1, m.post("MessageDelete", "testbaum", {"ids": [n["id"], 999999]}).json["deleted"])
        self.assertEqual([], m.get("Messages", "testbaum").json["messages"])
        self.assertEqual(0, m.info()["user"]["messages"])


class Auszug(unittest.TestCase):
    """Stufe 50: POST Extract - ein Ausschnitt des Baums als GEDCOM, wie der Sammelbehaelter von webtrees."""

    def roh(self, s, rumpf):
        req = urllib.request.Request(s.url("/module/_api4webtrees_/Extract/testbaum"), data=json.dumps(rumpf).encode(), method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("X-CSRF-TOKEN", s.csrf)
        with s.oeffner.open(req, timeout=60) as r:
            return r.headers.get("content-type", ""), r.read()

    def test_auszug_mit_familien_und_verweisen(self):
        s = U.sitzung("admin")
        art, daten = self.roh(s, {"xrefs": ["I1", "I2", "I4"], "privacy": "none"})
        self.assertIn("gedcom", art)
        g = daten.decode("utf-8")
        for x in ["0 @I1@ INDI", "0 @I2@ INDI", "0 @I4@ INDI", "0 @F1@ FAM", "0 @S1@ SOUR", "0 @S2@ SOUR", "0 @R1@ REPO", "0 @L1@ _LOC",
                  "0 @L3@ _LOC", "1 HUSB @I1@", "1 CHIL @I4@"]:
            self.assertIn(x, g)
        # F2 verbindet nur Karl mit seinem nicht gewaehlten Sohn: weder die Familie noch Verweise darauf; Konrad (I5) fehlt
        for x in ["@F2@", "@I3@", "@I5@", LEBEND]:
            self.assertNotIn(x, g)
        self.assertTrue(g.rstrip().endswith("0 TRLR"))

    def test_auszug_wie_fuer_besucher(self):
        """Wie im Sammelbehaelter: was Besucher nicht sehen, fehlt samt Verweis - hier Quellen und Archive (webtrees'
        Voreinstellung: nur fuer Mitglieder) und F1, weil Konrad darin vertraulich ist (webtrees verbirgt dann die Familie)."""
        g = self.roh(U.sitzung("admin"), {"xrefs": ["I1", "I2", "I4"]})[1].decode("utf-8")
        for x in ["0 @I1@ INDI", "0 @I2@ INDI", "0 @I4@ INDI", "0 @L1@ _LOC", "0 @L3@ _LOC"]:
            self.assertIn(x, g)
        for x in ["@F1@", "@S1@", "@S2@", "@R1@", BERUF, KONFIDENZ, SEGMENT_PRIVAT]:
            self.assertNotIn(x, g)

    def test_datenschutz_je_rolle(self):
        admin = U.sitzung("admin")
        g = self.roh(admin, {"xrefs": ["I1"], "privacy": "none"})[1].decode("utf-8")
        self.assertIn(BERUF, g)
        self.assertIn("0 @S2@ SOUR", g)
        m = U.sitzung("mitglied")
        self.assertEqual("privacy-not-allowed", m.post("Extract", "testbaum", {"xrefs": ["I1"], "privacy": "none"}).json["error"])
        g = self.roh(m, {"xrefs": ["I1"], "privacy": "member"})[1].decode("utf-8")
        self.assertIn(BERUF, g)
        self.assertIn("0 @S1@ SOUR", g)
        self.assertNotIn(KONFIDENZ, g)
        self.assertEqual("not-logged-in", U.sitzung().post("Extract", "testbaum", {"xrefs": ["I1"]}).json["error"])
        self.assertEqual("missing-xrefs", admin.post("Extract", "testbaum", {"xrefs": []}).json["error"])
        self.assertEqual("invalid-value", admin.post("Extract", "testbaum", {"xrefs": ["I1"], "privacy": "alle"}).json["error"])
        self.assertEqual("not-found", admin.post("Extract", "testbaum", {"xrefs": ["X999"]}).json["error"])

    def test_gedzip_mit_bildern(self):
        import io
        import zipfile
        s = U.sitzung("admin")
        neu = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Bild", "surname": "Auszug", "sex": "F", "dead": True}).json["xref"]
        rumpf, art = manifest.multipart({"title": "Auszugsbild"}, ("auszug.png", manifest.PNG, "image/png"))
        req = urllib.request.Request(s.url("/module/_api4webtrees_/Media/testbaum", xref=neu), data=rumpf, method="POST")
        req.add_header("Content-Type", art)
        req.add_header("X-CSRF-TOKEN", s.csrf)
        self.assertTrue(s._senden(req).json.get("ok"))
        art, daten = self.roh(s, {"xrefs": [neu], "privacy": "visitor", "media": True})
        self.assertIn("zip", art)
        z = zipfile.ZipFile(io.BytesIO(daten))
        namen = z.namelist()
        self.assertIn("gedcom.ged", namen)
        g = z.read("gedcom.ged").decode("utf-8")
        datei = re.search(r"\n0 @[^@]+@ OBJE\r?\n1 FILE (.+)", g).group(1).strip()
        self.assertIn(datei, namen)
        self.assertEqual(manifest.PNG, z.read(datei))


class StufeFuenfundsechzig(unittest.TestCase):
    """Stufe 65: POST Fact mit factId und tag wechselt die Ereignisart innerhalb Geburt/Taufe, Tod/Bestattung, Heirat/Verlobung."""

    def ged(self, tabelle, spalte, xref):
        return umgebung.sql(f"SELECT {spalte} FROM {tabelle} WHERE {spalte[0]}_id = ?", xref)[0][0]

    def test_ereignisart_wechseln(self):
        s = U.sitzung("bearbeiter")
        a = U.sitzung("admin")
        p = a.post("AddIndividual", "testbaum", {"relation": "none", "given": "Art", "surname": "Wechsel", "sex": "F", "dead": True}).json["xref"]
        taufe = "\n2 DATE 3 MAR 1850\n2 PLAC Offenbach\n2 SOUR @S1@\n3 PAGE Seite 7\n2 NOTE Eigentlich die Geburt\n2 _GODP Anna Pate"
        self.assertTrue(a.post("Fact", "testbaum", {"gedcom": "1 CHR" + taufe}, xref=p).json["ok"])
        fakt = next(f for f in s.get("Individual", "testbaum", xref=p).json["facts"] if f["tag"] == "CHR")
        vorher = re.search(r"\n1 CHR(\n[2-9] [^\n]*)+", self.ged("wt_individuals", "i_gedcom", p)).group(0)
        # Bearbeiter darf; nur die erste Zeile aendert sich, die neue factId kommt aus den Fakten
        self.assertTrue(s.post("Fact", "testbaum", {"factId": fakt["id"], "tag": "birt"}, xref=p).json["ok"])
        a.post("Accept", "testbaum", {}, xref=p)
        self.assertIn(vorher.replace("1 CHR", "1 BIRT", 1), self.ged("wt_individuals", "i_gedcom", p))
        self.assertNotIn("1 CHR", self.ged("wt_individuals", "i_gedcom", p))
        geb = next(f for f in a.get("Individual", "testbaum", xref=p).json["facts"] if f["tag"] == "BIRT")
        # Wechsel und zugleich Datum aendern; andere Gruppe oder unbekannte Art: invalid-tag, nichts geschrieben
        for falsch in ("DEAT", "MARR", "OCCU", "XYZ"):
            self.assertEqual("invalid-tag", a.post("Fact", "testbaum", {"factId": geb["id"], "tag": falsch}, xref=p).json["error"], falsch)
        self.assertTrue(a.post("Fact", "testbaum", {"factId": geb["id"], "tag": "BAPM", "date": "4 MAR 1850"}, xref=p).json["ok"])
        ged = self.ged("wt_individuals", "i_gedcom", p)
        self.assertIn(vorher.replace("1 CHR", "1 BAPM", 1).replace("3 MAR", "4 MAR"), ged)
        # gleiche Art wie bisher: wie immer, kein Fehler
        bapm = next(f for f in a.get("Individual", "testbaum", xref=p).json["facts"] if f["tag"] == "BAPM")
        self.assertTrue(a.post("Fact", "testbaum", {"factId": bapm["id"], "tag": "BAPM", "place": "Hanau"}, xref=p).json["ok"])
        # "1 DEAT Y" ohne alles: die neue Art behaelt das Y (GEDCOM schreibt ein leeres Ereignis so)
        self.assertTrue(a.post("Fact", "testbaum", {"gedcom": "1 DEAT Y"}, xref=p).json["ok"])
        tod = next(f for f in a.get("Individual", "testbaum", xref=p).json["facts"] if f["tag"] == "DEAT")
        self.assertTrue(a.post("Fact", "testbaum", {"factId": tod["id"], "tag": "BURI"}, xref=p).json["ok"])
        self.assertIn("\n1 BURI Y", self.ged("wt_individuals", "i_gedcom", p))
        # Familie: Heirat -> Verlobung; Mitglied darf nicht
        p2 = a.post("AddIndividual", "testbaum", {"relation": "none", "given": "Bert", "surname": "Wechsel", "sex": "M", "dead": True}).json["xref"]
        fam = a.post("Link", "testbaum", {"individual": p2, "relation": "spouse", "relativeTo": p}).json["family"]
        self.assertTrue(a.post("Fact", "testbaum", {"gedcom": "1 MARR\n2 DATE 1870\n2 TYPE RELIGIOUS"}, xref=fam).json["ok"])
        ehe = next(f for f in a.get("Family", "testbaum", xref=fam).json["facts"] if f["tag"] == "MARR")
        self.assertNotEqual(True, U.sitzung("mitglied").post("Fact", "testbaum", {"factId": ehe["id"], "tag": "ENGA"}, xref=fam).json.get("ok"))
        self.assertEqual("invalid-tag", a.post("Fact", "testbaum", {"factId": ehe["id"], "tag": "BIRT"}, xref=fam).json["error"])
        self.assertTrue(a.post("Fact", "testbaum", {"factId": ehe["id"], "tag": "ENGA"}, xref=fam).json["ok"])
        self.assertIn("\n1 ENGA\n2 DATE 1870\n2 TYPE RELIGIOUS", self.ged("wt_families", "f_gedcom", fam))


class StufeSechsundsechzig(unittest.TestCase):
    """Stufe 66 (Wunschliste family4webtrees): vorhandenes Bild verknuepfen und suchen, gemeinsame Notiz schreiben,
    Notizen an Quelle und Archiv, Quellen und Archive zusammenfuehren, Datensatz roh ersetzen."""

    BAUM = None

    def ged(self, xref):
        """Der gespeicherte Text eines Datensatzes (neue Datensaetze heissen in der Testumgebung alle X...), sonst None."""
        for tabelle, k in (("wt_individuals", "i"), ("wt_families", "f"), ("wt_sources", "s"), ("wt_media", "m"), ("wt_other", "o")):
            zeilen = umgebung.sql(f"SELECT {k}_gedcom FROM {tabelle} WHERE {k}_id = ? AND {k}_file = ?", xref, self.baum())
            if zeilen:
                return zeilen[0][0]
        return None

    def baum(self):
        return umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]

    def person(self, s, **felder):
        a = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Sechs", "surname": "Stufe", "sex": "M", "dead": True} | felder)
        self.assertEqual(True, a.json["ok"], a)
        return a.json["xref"]

    def test_bild_verknuepfen_und_suchen(self):
        a = U.sitzung("admin")
        p1, p2 = self.person(a), self.person(a)
        rumpf, art = manifest.multipart({"title": "Suchbild Sechsundsechzig"}, ("suchbild.png", manifest.PNG, "image/png"))
        req = urllib.request.Request(a.url("/module/_api4webtrees_/Media/testbaum", xref=p1), data=rumpf, method="POST")
        req.add_header("Content-Type", art)
        req.add_header("X-CSRF-TOKEN", a.csrf)
        m = a._senden(req).json["media"]
        # Verknuepfen: beim ersten Mal neu, beim zweiten Mal alreadyLinked - und nur eine Verknuepfung
        erst = a.post("Media", "testbaum", {"media": m}, xref=p2).json
        self.assertEqual((True, m, False), (erst["ok"], erst["media"], erst["alreadyLinked"]), erst)
        noch = a.post("Media", "testbaum", {"media": m}, xref=p2).json
        self.assertEqual((True, m, True), (noch["ok"], noch["media"], noch["alreadyLinked"]), noch)
        self.assertEqual(1, self.ged(p2).count(f"1 OBJE @{m}@"))
        self.assertEqual("media-not-found", a.post("Media", "testbaum", {"media": "M999"}, xref=p2).json["error"])
        # Suche nach Titel (Gross/Klein egal) und Dateiname; % und _ sind Text, keine Platzhalter
        for q in ("suchbild sechs", "Sechsundsechzig"):
            liste = a.get("MediaList", "testbaum", q=q).json
            self.assertEqual(([m], q, None), ([e["xref"] for e in liste["data"]], liste["query"], liste["nextPage"]), liste)
        datei = umgebung.sql("SELECT multimedia_file_refn FROM wt_media_file WHERE m_id = ? AND m_file = ?", m, self.baum())[0][0]
        # (andere Tests laden dieselbe Datei hoch - der Dateiname ist der Hash des Inhalts, also mehrere Treffer)
        self.assertIn(m, [e["xref"] for e in a.get("MediaList", "testbaum", q=datei[:12]).json["data"]])
        for q in ("gibtesnichtsechs", "%", "Suchbild_Sechs"):
            self.assertEqual([], a.get("MediaList", "testbaum", q=q).json["data"], q)
        ohne = a.get("MediaList", "testbaum").json
        self.assertNotIn("query", ohne)
        self.assertIn(m, [e["xref"] for e in ohne["data"]])
        # Gast: die Suche zeigt nur, was er sehen darf - das Bild haengt nur an Verstorbenen, also sichtbar
        self.assertEqual([m], [e["xref"] for e in U.sitzung(None).get("MediaList", "testbaum", q="Suchbild").json["data"]])
        for x in (m, p1, p2):
            self.assertTrue(a.post("DeleteRecord", "testbaum", {}, xref=x).json["ok"])

    def test_gemeinsame_notiz_schreiben(self):
        a = U.sitzung("admin")
        b = U.sitzung("bearbeiter")
        for wer in (None, "mitglied"):
            self.assertNotEqual(True, U.sitzung(wer).post("Note", "testbaum", {"text": "darf nicht"}).json.get("ok"), wer)
        self.assertEqual("text-missing", a.post("Note", "testbaum", {"text": "  \n "}).json["error"])
        self.assertEqual("text-missing", a.post("Note", "testbaum", {}).json["error"])
        self.assertEqual("invalid-value", a.post("Note", "testbaum", {"text": "@I1@"}).json["error"])
        neu = a.post("Note", "testbaum", {"text": "Erste Zeile\r\nzweite Zeile"}).json
        self.assertEqual((True, False), (neu["ok"], neu["pending"]), neu)
        n = neu["xref"]
        self.assertTrue(self.ged(n).startswith(f"0 @{n}@ NOTE Erste Zeile\n1 CONT zweite Zeile"), self.ged(n))
        self.assertEqual("Erste Zeile\nzweite Zeile", a.get("Note", "testbaum", xref=n).json["text"])
        # Aendern ersetzt nur den Text; eine weitere Zeile des Datensatzes bleibt
        self.assertTrue(a.post("Fact", "testbaum", {"gedcom": "1 REFN Sechsundsechzig"}, xref=n).json["ok"])
        self.assertTrue(a.post("Note", "testbaum", {"text": "Kurz $1 \\0"}, xref=n).json["ok"])
        ged = self.ged(n)
        self.assertTrue(ged.startswith(f"0 @{n}@ NOTE Kurz $1 \\0\n1 "), ged)
        self.assertIn("\n1 REFN Sechsundsechzig", ged)
        self.assertNotIn("zweite Zeile", ged)
        self.assertEqual("text-missing", a.post("Note", "testbaum", {"text": ""}, xref=n).json["error"])
        self.assertEqual("not-found", a.post("Note", "testbaum", {"text": "x"}, xref="N999").json["error"])
        self.assertEqual("not-found", a.post("Note", "testbaum", {"text": "x"}, xref="I1").json["error"], "nur Notizen")
        self.assertNotEqual(True, U.sitzung("mitglied").post("Note", "testbaum", {"text": "x"}, xref=n).json.get("ok"))
        # Bearbeiter: anlegen und aendern sind ausstehende Aenderungen
        wartet = b.post("Note", "testbaum", {"text": "Vom Bearbeiter"}).json
        self.assertEqual((True, True), (wartet["ok"], wartet["pending"]), wartet)
        self.assertTrue(a.post("Reject", "testbaum", {}, xref=wartet["xref"]).json["ok"])
        # Anhaengen an eine Person ueber Fact mit gedcom, Loeschen ueber DeleteRecord
        p = self.person(a)
        self.assertTrue(a.post("Fact", "testbaum", {"gedcom": f"1 NOTE @{n}@"}, xref=p).json["ok"])
        self.assertIn(f"\n1 NOTE @{n}@", self.ged(p))
        self.assertEqual([p], [i["xref"] for i in a.get("Note", "testbaum", xref=n).json["individuals"]])
        for x in (p, n):
            self.assertTrue(a.post("DeleteRecord", "testbaum", {}, xref=x).json["ok"])

    def test_notizen_an_quelle_und_archiv(self):
        a = U.sitzung("admin")
        n = a.post("Note", "testbaum", {"text": "Gemeinsam fuer Quelle und Archiv"}).json["xref"]
        archiv = a.post("Repository", "testbaum", {"name": "Notizarchiv"}).json["xref"]
        quelle = a.post("Source", "testbaum", {"title": "Notizquelle", "note": "Erste Notiz"}).json["xref"]
        for route, x in (("Source", quelle), ("Repository", archiv)):
            def notizen():
                return a.get(route, "testbaum", xref=x).json["noteFacts"]
            vorher = len(notizen())
            self.assertEqual(1 if route == "Source" else 0, vorher)
            # hinzufuegen: als Text (mehrzeilig) und als Verweis auf die gemeinsame Notiz
            self.assertTrue(a.post("Fact", "testbaum", {"gedcom": "1 NOTE Zweite Notiz\n2 CONT mit <b>Zeile</b>"}, xref=x).json["ok"])
            self.assertTrue(a.post("Fact", "testbaum", {"gedcom": f"1 NOTE @{n}@"}, xref=x).json["ok"])
            liste = notizen()
            self.assertEqual(vorher + 2, len(liste), liste)
            text, gemeinsam = liste[-2], liste[-1]
            self.assertEqual(("Zweite Notiz\nmit <b>Zeile</b>", None, True), (text["text"], text["xref"], text["canEdit"]), text)
            self.assertEqual(("Gemeinsam fuer Quelle und Archiv", n, True), (gemeinsam["text"], gemeinsam["xref"], gemeinsam["canEdit"]), gemeinsam)
            # aendern ueber die Fakt-Kennung, entfernen ueber DeleteFact
            self.assertTrue(a.post("Fact", "testbaum", {"factId": text["factId"], "gedcom": "1 NOTE Geaendert"}, xref=x).json["ok"])
            self.assertEqual(["Geaendert", "Gemeinsam fuer Quelle und Archiv"], [e["text"] for e in notizen()][-2:])
            self.assertTrue(a.post("DeleteFact", "testbaum", {"factId": gemeinsam["factId"]}, xref=x).json["ok"])
            liste = notizen()
            self.assertEqual((vorher + 1, "Geaendert"), (len(liste), liste[-1]["text"]), liste)
            self.assertEqual("fact-not-found", a.post("DeleteFact", "testbaum", {"factId": gemeinsam["factId"]}, xref=x).json["error"])
            # notes (seit Stufe 18/55) bleibt die Liste der Texte; Mitglieder sehen die Notizen, duerfen aber nicht aendern
            self.assertIn("Geaendert", a.get(route, "testbaum", xref=x).json["notes"])
            mitglied = U.sitzung("mitglied")
            self.assertEqual([False], list({e["canEdit"] for e in mitglied.get(route, "testbaum", xref=x).json["noteFacts"]}))
            self.assertNotEqual(True, mitglied.post("Fact", "testbaum", {"gedcom": "1 NOTE Mitglied"}, xref=x).json.get("ok"))
            self.assertNotEqual(True, mitglied.post("DeleteFact", "testbaum", {"factId": liste[-1]["factId"]}, xref=x).json.get("ok"))
            self.assertEqual(vorher + 1, len(notizen()))
        for x in (quelle, archiv, n):
            self.assertTrue(a.post("DeleteRecord", "testbaum", {}, xref=x).json["ok"])

    def test_zzz_quellen_und_archive_zusammenfuehren(self):
        a = U.sitzung("admin")
        r1 = a.post("Repository", "testbaum", {"name": "Doppelarchiv", "address": "Weg 1"}).json["xref"]
        r2 = a.post("Repository", "testbaum", {"name": "Doppelarchiv (alt)", "phone": "0123"}).json["xref"]
        s1 = a.post("Source", "testbaum", {"title": "Doppelquelle", "author": "Amt", "repository": r1}).json["xref"]
        s2 = a.post("Source", "testbaum", {"title": "Doppelquelle (Import)", "author": "Amt", "publication": "1900", "note": "Aus dem Import",
                                           "repository": r2, "callNumber": "D 2"}).json["xref"]
        p = self.person(a, birthDate="1850")
        geburt = [f for f in a.get("Individual", "testbaum", xref=p).json["facts"] if f["tag"] == "BIRT"][0]["id"]
        self.assertTrue(a.post("Citation", "testbaum", {"factId": geburt, "source": s2, "page": "Blatt 66"}, xref=p).json["ok"])
        # Rechte und Fehler
        self.assertEqual("not-manager", U.sitzung("bearbeiter").post("Merge", "testbaum", {"xref1": s1, "xref2": s2, "preview": True}).json["error"])
        self.assertEqual("different-types", a.post("Merge", "testbaum", {"xref1": s1, "xref2": r1, "preview": True}).json["error"])
        self.assertEqual("different-types", a.post("Merge", "testbaum", {"xref1": "I1", "xref2": s1}).json["error"])
        self.assertEqual("not-found", a.post("Merge", "testbaum", {"xref1": "F1", "xref2": "F2", "preview": True}).json["error"], "Familien nicht")
        # Vorschau Quelle: Titel und Autor der zweiten nicht (die erste hat sie), Veroeffentlichung, Notiz und Archiv schon
        v = a.post("Merge", "testbaum", {"xref1": s1, "xref2": s2, "preview": True}).json
        self.assertEqual((True, True, "SOUR", s1, s2), (v["ok"], v["preview"], v["type"], v["record1"]["xref"], v["record2"]["xref"]), v)
        self.assertEqual(("SOUR", "Doppelquelle"), (v["record1"]["type"], v["record1"]["name"]))
        self.assertNotIn("person1", v)
        self.assertEqual([], v["suggestions"])
        self.assertEqual({"TITL": True, "AUTH": True, "REPO": True}, {f["tag"]: f["keep"] for f in v["facts1"]}, v["facts1"])
        self.assertEqual({"TITL": False, "AUTH": False, "PUBL": True, "NOTE": True, "REPO": True}, {f["tag"]: f["keep"] for f in v["facts2"]}, v["facts2"])
        self.assertEqual("Doppelarchiv (alt) · D 2", [f for f in v["facts2"] if f["tag"] == "REPO"][0]["text"])
        self.assertEqual([p], [l["xref"] for l in v["links"]], v["links"])
        self.assertIn(f"@{s2}@", self.ged(p), "die Vorschau aendert nichts")
        # Zusammenfuehren mit dem Vorschlag: s2 weg, das Zitat zeigt auf s1 und behaelt die Seite
        m = a.post("Merge", "testbaum", {"xref1": s1, "xref2": s2}).json
        self.assertEqual((True, False, "SOUR", s1, s2, False), (m["ok"], m["preview"], m["type"], m["xref"], m["removed"], m["pending"]), m)
        self.assertEqual("not-found", a.get("Source", "testbaum", xref=s2).json["error"])
        self.assertIn(f"2 SOUR @{s1}@\n3 PAGE Blatt 66", self.ged(p))
        ged = self.ged(s1)
        self.assertEqual((1, 1, 1, 1), (ged.count("\n1 TITL "), ged.count("\n1 AUTH "), ged.count("\n1 PUBL 1900"), ged.count("\n1 NOTE Aus dem Import")), ged)
        self.assertIn("\n1 TITL Doppelquelle\n", ged)
        self.assertIn(f"\n1 REPO @{r1}@", ged)
        self.assertIn(f"\n1 REPO @{r2}@\n2 CALN D 2", ged)
        protokoll = a.get("Merges", "testbaum").json["merges"]
        self.assertEqual((m["mergeId"], "SOUR", s1, s2, "Doppelquelle (Import)"),
                         (protokoll[0]["id"], protokoll[0]["type"], protokoll[0]["xref"], protokoll[0]["removed"], protokoll[0]["removedName"]), protokoll[0])
        self.assertTrue(all(e["type"] in ("INDI", "SOUR", "REPO") for e in protokoll), protokoll)
        # Rueckgaengig: s2 ist wieder da, das Zitat zeigt wieder darauf
        u = a.post("MergeUndo", "testbaum", {"id": m["mergeId"]}).json
        self.assertEqual((True, s2), (u["ok"], u["removed"]), u)
        self.assertEqual("Doppelquelle (Import)", a.get("Source", "testbaum", xref=s2).json["title"])
        self.assertIn(f"2 SOUR @{s2}@\n3 PAGE Blatt 66", self.ged(p))
        self.assertNotIn("PUBL", self.ged(s1))
        # Archive: der Client waehlt selbst (keep2 mit der Telefonnummer, der alte Name nicht); die Quelle zeigt danach auf r1
        v = a.post("Merge", "testbaum", {"xref1": r1, "xref2": r2, "preview": True}).json
        self.assertEqual(("REPO", {"NAME": False, "PHON": True}), (v["type"], {f["tag"]: f["keep"] for f in v["facts2"]}), v)
        self.assertEqual([s2], [l["xref"] for l in v["links"]])
        telefon = [f["id"] for f in v["facts2"] if f["tag"] == "PHON"]
        m = a.post("Merge", "testbaum", {"xref1": r1, "xref2": r2, "keep1": [f["id"] for f in v["facts1"]], "keep2": telefon}).json
        self.assertEqual((True, "REPO", r1, r2), (m["ok"], m["type"], m["xref"], m["removed"]), m)
        self.assertIsNone(self.ged(r2))
        ged = self.ged(r1)
        self.assertEqual((1, 1, 1), (ged.count("\n1 NAME Doppelarchiv"), ged.count("\n1 ADDR Weg 1"), ged.count("\n1 PHON 0123")), ged)
        self.assertIn(f"\n1 REPO @{r1}@\n2 CALN D 2", self.ged(s2))
        self.assertEqual("REPO", a.get("Merges", "testbaum").json["merges"][0]["type"])
        for x in (p, s1, s2, r1):
            self.assertTrue(a.post("DeleteRecord", "testbaum", {}, xref=x).json["ok"])

    def test_datensatz_roh_schreiben(self):
        a = U.sitzung("admin")
        b = U.sitzung("bearbeiter")
        p = self.person(a, birthDate="1850")

        def ohne_chan(text):
            return re.sub(r"\n1 CHAN(\n[2-9] [^\n]*)*", "", text).strip()

        roh = a.get("Gedcom", "testbaum", xref=p).json["gedcom"]
        kopf = roh.split("\n")[0]
        self.assertEqual(f"0 @{p}@ INDI", kopf)
        # Wer darf: wie GET Gedcom - Verwalter der Website immer, Bearbeiter nur mit der Baumeinstellung, sonst niemand
        self.assertEqual("gedcom-hidden", b.post("Gedcom", "testbaum", {"gedcom": roh}, xref=p).json["error"])
        self.assertEqual("gedcom-hidden", U.sitzung("verwalter").post("Gedcom", "testbaum", {"gedcom": roh}, xref=p).json["error"])
        for wer in (None, "mitglied"):
            self.assertNotEqual(True, U.sitzung(wer).post("Gedcom", "testbaum", {"gedcom": roh}, xref=p).json.get("ok"), wer)
        self.assertEqual("not-found", a.post("Gedcom", "testbaum", {"gedcom": "0 @I999@ INDI"}, xref="I999").json["error"])
        # Unveraendert zurueckgeschrieben: nichts passiert
        aenderungen = umgebung.sql("SELECT COUNT(*) FROM wt_change WHERE xref = ?", p)[0][0]
        self.assertTrue(a.post("Gedcom", "testbaum", {"gedcom": roh}, xref=p).json["ok"])
        self.assertEqual(aenderungen, umgebung.sql("SELECT COUNT(*) FROM wt_change WHERE xref = ?", p)[0][0])
        # Ersetzen: Leerzeilen und Windows-Zeilenenden fallen weg, die Reihenfolge ist die gesendete
        neu = ohne_chan(roh).replace("2 DATE 1850", "2 DATE 1851\n2 PLAC Rohstadt") + "\n1 OCCU Rohberuf\n2 DATE 1880\n3 TIME 12:00"
        r = a.post("Gedcom", "testbaum", {"gedcom": neu.replace("\n", "\r\n\r\n") + "\n\n"}, xref=p).json
        self.assertEqual((True, p, False), (r["ok"], r["xref"], r["pending"]), r)
        self.assertEqual(neu, ohne_chan(self.ged(p)))
        self.assertEqual(1, self.ged(p).count("\n1 CHAN"), "der Aenderungsvermerk ist neu gesetzt, nicht doppelt")
        self.assertEqual(neu, ohne_chan(a.get("Gedcom", "testbaum", xref=p).json["gedcom"]))
        person = a.get("Individual", "testbaum", xref=p).json
        self.assertEqual("Rohstadt", [f for f in person["facts"] if f["tag"] == "BIRT"][0]["place"]["name"])
        # Ungueltig: nichts wird geschrieben
        stand = self.ged(p)
        for falsch in ("", "   ", neu.replace(kopf, f"0 @{p}@ FAM"), neu.replace(kopf, "0 @I1@ INDI"), neu.replace(kopf, kopf + " Text"),
                       neu[len(kopf) + 1:], neu + "\n0 @X1@ SOUR", neu + "\n5 DATE 1900", neu + "\n1 occu klein", neu + "\nohne Ebene",
                       neu + "\n1", neu + "\n1 @I1@ INDI", kopf + "\n2 DATE 1850"):
            self.assertEqual("invalid-gedcom", a.post("Gedcom", "testbaum", {"gedcom": falsch}, xref=p).json.get("error"), falsch)
        self.assertEqual("invalid-gedcom", a.post("Gedcom", "testbaum", {}, xref=p).json["error"])
        self.assertEqual(stand, self.ged(p))
        # Nur die Kopfzeile: alle Fakten weg (wie im Kern moeglich)
        leer = self.person(a)
        self.assertTrue(a.post("Gedcom", "testbaum", {"gedcom": f"0 @{leer}@ INDI\n1 NAME Nur /Name/"}, xref=leer).json["ok"])
        self.assertEqual(f"0 @{leer}@ INDI\n1 NAME Nur /Name/", ohne_chan(self.ged(leer)))
        # Gemeinsame Notiz: der Text steht in der Kopfzeile und darf sich aendern, Kennung und Art nicht
        n = a.post("Note", "testbaum", {"text": "Alter Text\nzweite Zeile"}).json["xref"]
        self.assertTrue(a.post("Gedcom", "testbaum", {"gedcom": f"0 @{n}@ NOTE Neuer Text\n1 CONT neue zweite Zeile\n1 REFN roh"}, xref=n).json["ok"])
        self.assertEqual("Neuer Text\nneue zweite Zeile", a.get("Note", "testbaum", xref=n).json["text"])
        self.assertEqual("invalid-gedcom", a.post("Gedcom", "testbaum", {"gedcom": f"0 @{n}@ SOUR Neuer Text"}, xref=n).json["error"])
        # Quelle
        q = a.post("Source", "testbaum", {"title": "Rohquelle"}).json["xref"]
        self.assertTrue(a.post("Gedcom", "testbaum", {"gedcom": f"0 @{q}@ SOUR\n1 TITL Rohquelle neu\n1 AUTH Roh"}, xref=q).json["ok"])
        self.assertEqual(("Rohquelle neu", "Roh"), (lambda j: (j["title"], j["author"]))(a.get("Source", "testbaum", xref=q).json))

        umgebung.sql("REPLACE INTO wt_gedcom_setting (gedcom_id, setting_name, setting_value) VALUES (?, 'SHOW_GEDCOM_RECORD', '1')", self.baum())
        try:
            self.assertNotEqual(True, U.sitzung("mitglied").post("Gedcom", "testbaum", {"gedcom": roh}, xref=p).json.get("ok"))
            # Bearbeiter: ein vertraulicher Fakt fehlt in seinem Text und bleibt beim Schreiben erhalten
            g = self.person(a, birthDate="1840")
            self.assertTrue(a.post("Fact", "testbaum", {"gedcom": "1 OCCU Geheimberuf66\n2 RESN confidential"}, xref=g).json["ok"])
            vorher = self.ged(g)
            sicht = b.get("Gedcom", "testbaum", xref=g).json["gedcom"]
            self.assertNotIn("Geheimberuf66", sicht)
            self.assertIn("2 DATE 1840", sicht)
            r = b.post("Gedcom", "testbaum", {"gedcom": ohne_chan(sicht).replace("2 DATE 1840", "2 DATE 1841") + "\n1 OCCU Rohbearbeiter"}, xref=g).json
            self.assertEqual((True, True), (r["ok"], r.get("pending")), (r, sicht))
            # Ausstehend: GET Gedcom zeigt den neuen Stand, jede Zeile einmal (nicht alte und neue Fassung nebeneinander)
            wartend = b.get("Gedcom", "testbaum", xref=g).json["gedcom"]
            self.assertEqual((1, 1, 1, 0), (wartend.count("1 OCCU Rohbearbeiter"), wartend.count("\n1 SEX M"), wartend.count("\n1 BIRT"), wartend.count("1840")), wartend)
            self.assertNotIn("Geheimberuf66", wartend)
            self.assertTrue(a.post("Accept", "testbaum", {}, xref=g).json["ok"])
            nachher = self.ged(g)
            self.assertIn("\n1 OCCU Geheimberuf66\n2 RESN confidential", nachher, "der verborgene Fakt ist noch da")
            self.assertEqual(sorted(ohne_chan(vorher).replace("1840", "1841").split("\n") + ["1 OCCU Rohbearbeiter"]), sorted(ohne_chan(nachher).split("\n")), "sonst nichts verloren")
            self.assertTrue(a.post("DeleteRecord", "testbaum", {}, xref=g).json["ok"])
            # Anna (I2): ihre Familie F1 hat ein vertrauliches Kind, der Bearbeiter sieht den Verweis darauf nicht -
            # zurueckschreiben wuerde sie aus der Familie loesen, also wird nichts geschrieben
            vorher = self.ged("I2")
            sicht = b.get("Gedcom", "testbaum", xref="I2").json["gedcom"]
            self.assertNotIn(SEGMENT_KONFIDENZ, sicht)
            self.assertIn(SEGMENT_PRIVAT, sicht)
            self.assertNotIn("@F1@", sicht)
            self.assertEqual("hidden-links", b.post("Gedcom", "testbaum", {"gedcom": sicht + "\n1 OCCU Rohbearbeiter"}, xref="I2").json["error"])
            self.assertEqual(vorher, self.ged("I2"))
            # Ein Verweis auf einen Datensatz, den der Bearbeiter nicht sehen darf (S2 ist vertraulich): nichts wird geschrieben
            self.assertTrue(a.post("Fact", "testbaum", {"gedcom": "1 RESI\n2 PLAC Verweisort\n2 SOUR @S2@\n3 PAGE Seite 6"}, xref=p).json["ok"])
            sicht = b.get("Gedcom", "testbaum", xref=p).json["gedcom"]
            self.assertIn("Verweisort", sicht)
            self.assertNotIn("@S2@", sicht)
            stand = self.ged(p)
            self.assertEqual("hidden-links", b.post("Gedcom", "testbaum", {"gedcom": sicht + "\n1 OCCU Geht nicht"}, xref=p).json["error"])
            self.assertEqual(stand, self.ged(p))
            self.assertEqual([], umgebung.sql("SELECT change_id FROM wt_change WHERE status = 'pending' AND xref = ?", p))
            # der Verwalter der Website sieht den Verweis und kann schreiben
            voll = a.get("Gedcom", "testbaum", xref=p).json["gedcom"]
            self.assertIn("2 SOUR @S2@\n3 PAGE Seite 6", voll)
            self.assertTrue(a.post("Gedcom", "testbaum", {"gedcom": voll + "\n1 OCCU Geht"}, xref=p).json["ok"])
            self.assertIn("2 SOUR @S2@\n3 PAGE Seite 6", self.ged(p))
            # Zum Loeschen vorgemerkt: wie bei jeder Schreibroute not-editable
            weg = self.person(a)
            self.assertTrue(b.post("DeleteRecord", "testbaum", {}, xref=weg).json["ok"])
            self.assertEqual("not-editable", a.post("Gedcom", "testbaum", {"gedcom": f"0 @{weg}@ INDI\n1 NAME X /Y/"}, xref=weg).json["error"])
            self.assertTrue(a.post("Accept", "testbaum", {}, xref=weg).json["ok"])
        finally:
            umgebung.sql("DELETE FROM wt_gedcom_setting WHERE gedcom_id = ? AND setting_name = 'SHOW_GEDCOM_RECORD'", self.baum())
        for x in (p, leer, n, q):
            self.assertTrue(a.post("DeleteRecord", "testbaum", {}, xref=x).json["ok"])


class StufeSiebenundsechzig(unittest.TestCase):
    """Stufe 67 (app4webtrees#126): Medien direkt am Ereignis (2 OBJE @M1@) lesen, anhaengen, hochladen und loesen."""

    def baum(self):
        return umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]

    def ged(self, xref, tabelle="wt_individuals", k="i"):
        return umgebung.sql(f"SELECT {k}_gedcom FROM {tabelle} WHERE {k}_id = ? AND {k}_file = ?", xref, self.baum())[0][0]

    def person(self, s):
        a = s.post("AddIndividual", "testbaum", {"relation": "none", "given": "Sieben", "surname": "Stufe", "sex": "F",
                                                 "dead": True, "birthDate": "3 MAR 1850", "birthPlace": "Musterdorf"})
        self.assertEqual(True, a.json["ok"], a)
        return a.json["xref"]

    def fakt(self, s, xref, tag, aktion="Individual"):
        return next(f for f in s.get(aktion, "testbaum", xref=xref).json["facts"] if f["tag"] == tag)

    def hochladen(self, s, xref, **felder):
        rumpf, art = manifest.multipart({"title": "Urkunde Siebenundsechzig"} | felder, ("urkunde.png", manifest.PNG, "image/png"))
        req = urllib.request.Request(s.url("/module/_api4webtrees_/Media/testbaum", xref=xref), data=rumpf, method="POST")
        req.add_header("Content-Type", art)
        req.add_header("X-CSRF-TOKEN", s.csrf)
        return s._senden(req)

    def test_medium_am_ereignis_der_person(self):
        a = U.sitzung("admin")
        p = self.person(a)
        geburt = self.fakt(a, p, "BIRT")
        self.assertEqual([], geburt["media"])
        # Hochladen direkt ans Ereignis: 2 OBJE unter 1 BIRT, keine Verknuepfung am Datensatz
        oben = self.hochladen(a, p, factId=geburt["id"])
        self.assertEqual((201, True), (oben.status, oben.json["ok"]), oben)
        m = oben.json["media"]
        geburt = self.fakt(a, p, "BIRT")
        self.assertEqual(oben.json["factId"], geburt["id"])
        self.assertEqual([m], [e["xref"] for e in geburt["media"]])
        eintrag = geburt["media"][0]
        self.assertEqual(("Urkunde Siebenundsechzig", True, "image/png"), (eintrag["title"], eintrag["isImage"], eintrag["mime"]))
        self.assertTrue(eintrag["thumb"] and eintrag["file"])
        text = self.ged(p)
        self.assertIn(f"\n2 OBJE @{m}@", text)
        self.assertNotIn(f"\n1 OBJE @{m}@", text)
        self.assertEqual([], a.get("Individual", "testbaum", xref=p).json["media"])
        self.assertEqual(("3 MAR 1850", "Musterdorf"), (geburt["date"]["gedcom"], geburt["place"]["name"]))
        # Dasselbe Medium noch einmal: alreadyLinked, nichts aendert sich
        noch = a.post("Media", "testbaum", {"media": m, "factId": geburt["id"]}, xref=p).json
        self.assertEqual((True, True, geburt["id"]), (noch["ok"], noch["alreadyLinked"], noch["factId"]), noch)
        self.assertEqual(1, self.ged(p).count(f"2 OBJE @{m}@"))
        # Ereignis aendern (Datum, dann Ereignisart): das Medium bleibt stehen
        self.assertEqual(True, a.post("Fact", "testbaum", {"factId": geburt["id"], "tag": "BIRT", "date": "4 MAR 1850", "place": "Musterdorf"}, xref=p).json["ok"])
        geburt = self.fakt(a, p, "BIRT")
        self.assertEqual(("4 MAR 1850", [m]), (geburt["date"]["gedcom"], [e["xref"] for e in geburt["media"]]))
        self.assertEqual(True, a.post("Fact", "testbaum", {"factId": geburt["id"], "tag": "CHR"}, xref=p).json["ok"])
        taufe = self.fakt(a, p, "CHR")
        self.assertEqual([m], [e["xref"] for e in taufe["media"]])
        # Ein zweites, vorhandenes Medium dazu; dann das erste loesen - das zweite und das Ereignis bleiben
        m2 = self.hochladen(a, p, link="false").json["media"]
        zwei = a.post("Media", "testbaum", {"media": m2, "factId": taufe["id"]}, xref=p).json
        self.assertEqual((True, False), (zwei["ok"], zwei["alreadyLinked"]), zwei)
        self.assertEqual([m, m2], [e["xref"] for e in self.fakt(a, p, "CHR")["media"]])
        los = a.post("UnlinkMedia", "testbaum", {"media": m, "factId": zwei["factId"]}, xref=p).json
        self.assertEqual(True, los["ok"], los)
        taufe = self.fakt(a, p, "CHR")
        self.assertEqual((los["factId"], [m2], "4 MAR 1850"), (taufe["id"], [e["xref"] for e in taufe["media"]], taufe["date"]["gedcom"]))
        self.assertEqual("link-not-found", a.post("UnlinkMedia", "testbaum", {"media": m, "factId": taufe["id"]}, xref=p).json["error"])
        # Das Medienobjekt selbst bleibt
        self.assertEqual(m, a.get("MediaObject", "testbaum", xref=m).json["xref"])

    def test_fehler_und_verknuepfung_am_datensatz(self):
        a = U.sitzung("admin")
        p = self.person(a)
        geburt = self.fakt(a, p, "BIRT")
        m = self.hochladen(a, p).json["media"]                      # am Datensatz (1 OBJE)
        self.assertEqual("fact-not-found", a.post("Media", "testbaum", {"media": m, "factId": "gibtesnicht"}, xref=p).json["error"])
        self.assertEqual("fact-not-found", self.hochladen(a, p, factId="gibtesnicht").json["error"])
        self.assertEqual("media-not-found", a.post("Media", "testbaum", {"media": "M999", "factId": geburt["id"]}, xref=p).json["error"])
        # Die Verknuepfung des Datensatzes ist kein Ereignis
        link = a.get("Individual", "testbaum", xref=p).json["media"][0]["factId"]
        self.assertEqual("invalid-fact", a.post("Media", "testbaum", {"media": m, "factId": link}, xref=p).json["error"])
        self.assertEqual("invalid-fact", a.post("UnlinkMedia", "testbaum", {"media": m, "factId": link}, xref=p).json["error"])
        # Dasselbe Medium am Datensatz und am Ereignis: Loesen mit factId nimmt nur das am Ereignis, ohne nur das am Datensatz
        am = a.post("Media", "testbaum", {"media": m, "factId": geburt["id"]}, xref=p).json
        self.assertEqual(False, am["alreadyLinked"], am)
        self.assertEqual(True, a.post("UnlinkMedia", "testbaum", {"media": m, "factId": am["factId"]}, xref=p).json["ok"])
        text = self.ged(p)
        self.assertEqual((1, 0), (text.count(f"1 OBJE @{m}@"), text.count(f"2 OBJE @{m}@")))
        geburt = self.fakt(a, p, "BIRT")
        am = a.post("Media", "testbaum", {"media": m, "factId": geburt["id"]}, xref=p).json
        self.assertEqual(True, a.post("UnlinkMedia", "testbaum", {"media": m}, xref=p).json["ok"])
        text = self.ged(p)
        self.assertEqual((0, 1), (text.count(f"1 OBJE @{m}@"), text.count(f"2 OBJE @{m}@")))
        # Ohne Anmeldung und als Mitglied: kein Schreiben
        for wer in (None, "mitglied"):
            for aktion in ("Media", "UnlinkMedia"):
                antwort = U.sitzung(wer).post(aktion, "testbaum", {"media": m, "factId": am["factId"]}, xref=p)
                self.assertNotEqual(True, (antwort.json or {}).get("ok"), (wer, aktion, antwort))
        self.assertEqual(text, self.ged(p))

    def test_medium_am_ereignis_der_familie(self):
        a = U.sitzung("admin")
        heirat = self.fakt(a, "F2", "MARR", "Family")
        m = self.hochladen(a, "F2", link="false").json["media"]
        am = a.post("Media", "testbaum", {"media": m, "factId": heirat["id"]}, xref="F2").json
        self.assertEqual((True, False), (am["ok"], am["alreadyLinked"]), am)
        neu = self.fakt(a, "F2", "MARR", "Family")
        self.assertEqual((am["factId"], [m]), (neu["id"], [e["xref"] for e in neu["media"]]))
        self.assertEqual((heirat["date"], heirat["place"]), (neu["date"], neu["place"]))
        self.assertIn(f"\n2 OBJE @{m}@", self.ged("F2", "wt_families", "f"))
        los = a.post("UnlinkMedia", "testbaum", {"media": m, "factId": neu["id"]}, xref="F2").json
        self.assertEqual(True, los["ok"], los)
        self.assertEqual([], self.fakt(a, "F2", "MARR", "Family")["media"])

    def test_verborgenes_medium_fehlt(self):
        """Ein Medium, das der Betrachter nicht sehen darf (1 RESN confidential: nur Verwalter), fehlt am Ereignis."""
        a = U.sitzung("admin")
        p = self.person(a)
        m = self.hochladen(a, p, factId=self.fakt(a, p, "BIRT")["id"]).json["media"]
        for wer in (None, "mitglied", "admin"):
            s = U.sitzung(wer)
            antwort = s.get("Individual", "testbaum", xref=p)
            if antwort.status == 200:
                self.assertEqual([m], [e["xref"] for e in self.fakt(s, p, "BIRT")["media"]], wer)
        umgebung.sql("UPDATE wt_media SET m_gedcom = m_gedcom || char(10) || '1 RESN confidential' WHERE m_id = ? AND m_file = ?", m, self.baum())
        self.assertEqual([m], [e["xref"] for e in self.fakt(a, p, "BIRT")["media"]])
        gesehen = 0
        for wer in (None, "mitglied", "bearbeiter"):
            s = U.sitzung(wer)
            if s.get("Individual", "testbaum", xref=p).status == 200:
                gesehen += 1
                self.assertEqual([], self.fakt(s, p, "BIRT")["media"], wer)
        self.assertGreater(gesehen, 0)


class StufeAchtundsechzig(unittest.TestCase):
    """Stufe 68 (app4webtrees#101): der Abschnitt "Daten" der Quelle (1 DATA mit 2 EVEN, 3 DATE, 3 PLAC, 2 AGNC) als
    Feld data an GET Source und POST Source."""

    DATEN = ("1 DATA\n2 EVEN BAPM, MARR, BURI\n3 DATE FROM 1700 TO 1750\n3 PLAC Créquy, Pas-de-Calais, France\n4 _GOV CREQUYJO00AA\n"
             "4 _LOC @L1@\n3 _FREMD unter dem ersten\n2 EVEN MARR\n3 DATE FROM 1720 TO 1760\n3 PLAC Fruges, Pas-de-Calais, France\n"
             "4 _GOV FRUGESJO00AB\n2 EVEN deat _xyz\n3 PLAC Torcy, Pas-de-Calais, France\n4 _GOV TORCYJO00AC\n3 _FREMD unter dem dritten\n"
             "2 AGNC Paroisse de Créquy\n2 NOTE Lücken 1712–1714\n3 CONT zweite Zeile\n2 NOTE @N1@\n2 _FREMD unter DATA")

    def quelle(self, s, daten=None):
        xref = s.post("Source", "testbaum", {"title": "Registre Créquy", "author": "Curé"}).json["xref"]
        if daten is not None:
            a = s.post("Gedcom", "testbaum", {"gedcom": f"0 @{xref}@ SOUR\n1 TITL Registre Créquy\n1 AUTH Curé\n{daten}\n1 NOTE am Ende"}, xref=xref)
            self.assertEqual(True, a.json["ok"], a)
        return xref

    def ged(self, xref):
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        return umgebung.sql("SELECT s_gedcom FROM wt_sources WHERE s_id = ? AND s_file = ?", xref, baum)[0][0]

    def daten(self, xref):
        """Die Zeilen des Abschnitts DATA, wie sie gespeichert sind."""
        zeilen, drin = [], False
        for zeile in self.ged(xref).split("\n"):
            drin = zeile.startswith("1 DATA") or (drin and not zeile.startswith(("0 ", "1 ")))
            if drin:
                zeilen.append(zeile)
        return zeilen

    def test_lesen(self):
        s = U.sitzung("admin")
        leer = s.get("Source", "testbaum", xref=self.quelle(s)).json["data"]
        self.assertEqual({"events": [], "agency": "", "notes": []}, leer)
        d = s.get("Source", "testbaum", xref=self.quelle(s, self.DATEN)).json["data"]
        self.assertEqual([["BAPM", "MARR", "BURI"], ["MARR"], ["DEAT", "_XYZ"]], [[t["tag"] for t in e["types"]] for e in d["events"]])
        for e in d["events"]:
            for t in e["types"]:
                # Beschriftung aus webtrees; eine unbekannte Kennung erscheint als sie selbst
                self.assertEqual(t["tag"] == "_XYZ", t["label"] == t["tag"], t)
        self.assertEqual([("FROM 1700 TO 1750", 1725), ("FROM 1720 TO 1760", 1740), None],
                         [e["date"] and (e["date"]["gedcom"], e["date"]["year"]) for e in d["events"]])
        self.assertNotEqual("", d["events"][0]["date"]["text"])
        self.assertEqual(["Créquy, Pas-de-Calais, France", "Fruges, Pas-de-Calais, France", "Torcy, Pas-de-Calais, France"], [e["place"] for e in d["events"]])
        self.assertEqual("Paroisse de Créquy", d["agency"])
        self.assertEqual("Lücken 1712–1714\nzweite Zeile", d["notes"][0])
        # Die Notiz unter DATA steht nicht bei den Notizen der Quelle (dort nur 1 NOTE)
        q = s.get("Source", "testbaum", xref=self.quelle(s, self.DATEN)).json
        self.assertEqual(["am Ende"], q["notes"])
        self.assertEqual(["am Ende"], [n["text"] for n in q["noteFacts"]])
        # Liste und Suche tragen das Feld nicht
        self.assertNotIn("data", s.get("Sources", "testbaum").json["sources"][0])
        # Testbaum: S1 mit sichtbarem Abschnitt und einem vertraulichen (2 RESN confidential)
        s1 = U.sitzung("bearbeiter").get("Source", "testbaum", xref="S1").json["data"]
        self.assertEqual((["BAPM", "MARR"], "FROM 1790 TO 1830", "Offenbach", "Pfarramt Offenbach", []),
                         ([t["tag"] for t in s1["events"][0]["types"]], s1["events"][0]["date"]["gedcom"], s1["events"][0]["place"], s1["agency"], s1["notes"]))
        self.assertEqual(1, len(s1["events"]))
        self.assertEqual(2, len(U.sitzung("verwalter").get("Source", "testbaum", xref="S1").json["data"]["events"]))

    def test_ereignisarten_in_tags(self):
        """Die 44 Ereignisarten, die webtrees fuer 2 EVEN anbietet (EventsRecorded), stehen in Tags mit all=1 - bis auf
        SSN, das Tags nicht fuehrt (Stand Stufe 68; die Beschriftung kommt dann nur aus data.events[].types[].label)."""
        s = U.sitzung("admin")
        person = "ADOP BAPM BARM BASM BIRT BLES BURI CAST CHR CENS CHRA CONF CREM DEAT DSCR EDUC EMIG FCOM GRAD IDNO IMMI NATI NATU NCHI NMR OCCU ORDN PROB PROP RELI RESI RETI SSN TITL WILL"
        familie = "ANUL DIV DIVF ENGA MARB MARC MARL MARS MARR"
        for art, kennungen in (("INDI", person), ("FAM", familie)):
            tags = {t["tag"] for t in s.get("Tags", "testbaum", type=art, all=1).json["data"]}
            self.assertEqual(["SSN"] if art == "INDI" else [], sorted(set(kennungen.split()) - tags), art)

    def test_hin_und_zurueck(self):
        """Lesen, einen Zeitraum aendern, speichern: alles Uebrige steht unveraendert im GEDCOM."""
        s = U.sitzung("admin")
        x = self.quelle(s, self.DATEN)
        vorher = self.daten(x)
        self.assertEqual(self.DATEN.split("\n"), vorher)
        d = s.get("Source", "testbaum", xref=x).json["data"]
        # Gelesenes unveraendert zurueck (Objekte {tag, label} und das Datumsobjekt): nur die Schreibweise der Kennungen aendert sich
        self.assertEqual(True, s.post("Source", "testbaum", {"data": d}, xref=x).json["ok"])
        gleich = [z.replace("2 EVEN BAPM, MARR, BURI", "2 EVEN BAPM,MARR,BURI").replace("2 EVEN deat _xyz", "2 EVEN DEAT,_XYZ") for z in vorher]
        self.assertEqual(sorted(gleich), sorted(self.daten(x)))
        # Wie der Dialog: Kennungen und GEDCOM-Datum, ein Zeitraum geaendert
        events = [{"types": [t["tag"] for t in e["types"]], "date": e["date"]["gedcom"] if e["date"] else "", "place": e["place"]} for e in d["events"]]
        events[1]["date"] = "from 1725 to 1765"
        self.assertEqual(True, s.post("Source", "testbaum", {"data": {"events": events, "agency": d["agency"]}}, xref=x).json["ok"])
        self.assertEqual(sorted(z.replace("3 DATE FROM 1720 TO 1760", "3 DATE FROM 1725 TO 1765") for z in gleich), sorted(self.daten(x)))
        self.assertEqual("FROM 1725 TO 1765", s.get("Source", "testbaum", xref=x).json["data"]["events"][1]["date"]["gedcom"])
        # Der Rest der Quelle bleibt; ohne data aendert sich an DATA nichts
        stand = self.daten(x)
        self.assertEqual(True, s.post("Source", "testbaum", {"author": "Curé de Créquy"}, xref=x).json["ok"])
        self.assertEqual(stand, self.daten(x))
        self.assertIn("1 NOTE am Ende", self.ged(x))
        # Nur agency gesendet: die Ereignisse bleiben; nur events gesendet: die Behoerde bleibt
        self.assertEqual(True, s.post("Source", "testbaum", {"data": {"agency": "Mairie de Créquy"}}, xref=x).json["ok"])
        self.assertEqual([z.replace("2 AGNC Paroisse de Créquy", "2 AGNC Mairie de Créquy") for z in stand], self.daten(x))
        self.assertEqual(True, s.post("Source", "testbaum", {"data": {"events": events}}, xref=x).json["ok"])
        self.assertIn("2 AGNC Mairie de Créquy", self.daten(x))

    def test_block_in_der_mitte_geloescht(self):
        """Der mittlere Block faellt weg, die Orte der uebrigen bleiben: deren Zeilen unter PLAC (_GOV, _LOC) und ihre
        unbekannten Zeilen bleiben, weil die Zuordnung ueber den Ortstext laeuft, nicht nur ueber die Position."""
        s = U.sitzung("admin")
        x = self.quelle(s, self.DATEN)
        d = s.get("Source", "testbaum", xref=x).json["data"]
        events = [{"types": [t["tag"] for t in e["types"]], "date": e["date"]["gedcom"] if e["date"] else "", "place": e["place"]} for e in d["events"]]
        self.assertEqual(True, s.post("Source", "testbaum", {"data": {"events": [events[0], events[2]]}}, xref=x).json["ok"])
        self.assertEqual(["1 DATA", "2 EVEN BAPM,MARR,BURI", "3 DATE FROM 1700 TO 1750", "3 PLAC Créquy, Pas-de-Calais, France", "4 _GOV CREQUYJO00AA",
                          "4 _LOC @L1@", "3 _FREMD unter dem ersten", "2 EVEN DEAT,_XYZ", "3 PLAC Torcy, Pas-de-Calais, France", "4 _GOV TORCYJO00AC",
                          "3 _FREMD unter dem dritten", "2 AGNC Paroisse de Créquy", "2 NOTE Lücken 1712–1714", "3 CONT zweite Zeile", "2 NOTE @N1@",
                          "2 _FREMD unter DATA"], self.daten(x))
        # Ort geaendert: die Zeilen unter dem alten Ort gehoeren zu diesem und fallen weg, das Unbekannte am Block bleibt
        events[0]["place"] = "Créquy"
        self.assertEqual(True, s.post("Source", "testbaum", {"data": {"events": [events[0], events[2]]}}, xref=x).json["ok"])
        self.assertEqual(["2 EVEN BAPM,MARR,BURI", "3 DATE FROM 1700 TO 1750", "3 PLAC Créquy", "3 _FREMD unter dem ersten", "2 EVEN DEAT,_XYZ"], self.daten(x)[1:6])
        self.assertIn("4 _GOV TORCYJO00AC", self.daten(x))
        # Reihenfolge getauscht und ein neuer Block: jeder Ort behaelt seine Zeilen
        self.assertEqual(True, s.post("Source", "testbaum", {"data": {"events": [events[2], {"types": ["BIRT"], "place": "Neu"}, events[0]]}}, xref=x).json["ok"])
        self.assertEqual(["2 EVEN DEAT,_XYZ", "3 PLAC Torcy, Pas-de-Calais, France", "4 _GOV TORCYJO00AC", "3 _FREMD unter dem dritten", "2 EVEN BIRT", "3 PLAC Neu",
                          "2 EVEN BAPM,MARR,BURI", "3 DATE FROM 1700 TO 1750", "3 PLAC Créquy", "3 _FREMD unter dem ersten", "2 AGNC Paroisse de Créquy"], self.daten(x)[1:12])

    def test_entfernen_und_anlegen(self):
        s = U.sitzung("admin")
        x = self.quelle(s, self.DATEN)
        # Leere Liste und leere Behoerde entfernen EVEN und AGNC; Notizen und Unbekanntes halten DATA
        self.assertEqual(True, s.post("Source", "testbaum", {"data": {"events": [], "agency": ""}}, xref=x).json["ok"])
        self.assertEqual(["1 DATA", "2 NOTE Lücken 1712–1714", "3 CONT zweite Zeile", "2 NOTE @N1@", "2 _FREMD unter DATA"], self.daten(x))
        # Bleibt nichts unter DATA, faellt die Zeile weg
        y = self.quelle(s, "1 DATA\n2 EVEN BIRT\n3 PLAC Créquy\n2 AGNC Paroisse")
        self.assertEqual(True, s.post("Source", "testbaum", {"data": {"events": [], "agency": ""}}, xref=y).json["ok"])
        self.assertEqual([], self.daten(y))
        self.assertIn("1 NOTE am Ende", self.ged(y))
        # Auf einer Quelle ohne DATA anlegen - auch gleich beim Anlegen der Quelle
        self.assertEqual(True, s.post("Source", "testbaum", {"data": {"events": [{"types": ["bapm", "MARR"], "date": "from 1800 to 1850", "place": " Créquy "},
                                                                              {"types": [], "date": "", "place": ""}], "agency": "Paroisse"}}, xref=y).json["ok"])
        self.assertEqual(["1 DATA", "2 EVEN BAPM,MARR", "3 DATE FROM 1800 TO 1850", "3 PLAC Créquy", "2 AGNC Paroisse"], self.daten(y))
        z = s.post("Source", "testbaum", {"title": "Neu mit Daten", "data": {"events": [{"types": "BIRT, DEAT"}], "agency": "Standesamt"}}).json["xref"]
        self.assertEqual(["1 DATA", "2 EVEN BIRT,DEAT", "2 AGNC Standesamt"], self.daten(z))
        self.assertEqual(["BIRT", "DEAT"], [t["tag"] for t in s.get("Source", "testbaum", xref=z).json["data"]["events"][0]["types"]])

    def test_fehler_und_rechte(self):
        s = U.sitzung("admin")
        x = self.quelle(s, self.DATEN)
        stand = self.daten(x)
        for falsch, fehler in (({"data": "x"}, "invalid-value"), ({"data": {"events": "x"}}, "invalid-value"), ({"data": {"events": ["x"]}}, "invalid-value"),
                               ({"data": {"events": [{"types": ["BI RT;"]}]}}, "invalid-value"), ({"data": {"events": [{"types": ["@I1@"]}]}}, "invalid-value"),
                               ({"data": {"events": [{"types": ["BIRT"], "place": "@I1@"}]}}, "invalid-value"), ({"data": {"agency": "@R1@"}}, "invalid-value"),
                               ({"data": {"agency": 5}}, "invalid-value"), ({"data": {"events": [{"types": ["BIRT"], "date": "irgendwann"}]}}, "invalid-date")):
            self.assertEqual(fehler, s.post("Source", "testbaum", falsch, xref=x).json.get("error"), falsch)
        # Zeilenumbruch schleust keine Zeile ein
        self.assertEqual(True, s.post("Source", "testbaum", {"data": {"agency": "Paroisse\n1 RESN locked"}}, xref=x).json["ok"])
        self.assertIn("2 AGNC Paroisse 1 RESN locked", self.daten(x))
        self.assertEqual(len(stand), len(self.daten(x)))
        self.assertEqual("not-editable", U.sitzung("mitglied").post("Source", "testbaum", {"data": {"agency": "x"}}, xref=x).json["error"])

    def test_vertraulicher_abschnitt_bleibt(self):
        """Den vertraulichen Abschnitt DATA von S1 sieht der Bearbeiter nicht - und er schreibt nicht hinein."""
        b = U.sitzung("bearbeiter")
        baum = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
        self.assertNotIn(KONFIDENZ, b.get("Source", "testbaum", xref="S1").text)
        self.assertIn(KONFIDENZ, U.sitzung("verwalter").get("Source", "testbaum", xref="S1").text)
        try:
            self.assertEqual(True, b.post("Source", "testbaum", {"data": {"events": [], "agency": "Dekanat Offenbach"}}, xref="S1").json["ok"])
            neu = umgebung.sql("SELECT new_gedcom FROM wt_change WHERE xref = 'S1' AND gedcom_id = ? AND status = 'pending' ORDER BY change_id DESC", baum)[0][0]
            self.assertIn("1 DATA\n2 AGNC Dekanat Offenbach", neu)
            self.assertIn("1 DATA\n2 RESN confidential\n2 EVEN BURI\n3 PLAC Markerkonfidenzort\n2 AGNC Markerkonfidenz-Pfarramt\n2 NOTE Markerkonfidenz-Datennotiz", neu)
            self.assertNotIn("2 EVEN BAPM", neu)
        finally:
            umgebung.sql("DELETE FROM wt_change WHERE xref = 'S1' AND gedcom_id = ? AND status = 'pending'", baum)


if __name__ == "__main__":
    sys.path.insert(0, umgebung.HIER)
    unittest.main(verbosity=2)
