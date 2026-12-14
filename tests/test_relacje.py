"""Jeden system połączeń: słownik relacji, polacz/rozlacz, relacje(), rozdziały."""

import os
import tempfile
import unittest
from pathlib import Path

from lore.backend import LocalLoreBackend, LoreBackendError
from lore.paths import ProjectPaths
from lore.store import LoreStore
from lore.temporal import ostatni_rozdzial_wystapienia
from lore.types import RELACJE_LORE, REL_TO_GRAPH, relacja_etykieta, relacja_klucz


class TestSlownikRelacji(unittest.TestCase):
    def test_etykieta_i_klucz_daja_ten_sam_klucz(self):
        for etykieta, klucz in REL_TO_GRAPH.items():
            self.assertEqual(relacja_klucz(etykieta), klucz)
            self.assertEqual(relacja_klucz(klucz), klucz)
            self.assertEqual(relacja_etykieta(klucz), etykieta)

    def test_warianty_pisowni(self):
        self.assertEqual(relacja_klucz("  Wpływa  NA "), "wplywa_na")
        self.assertEqual(relacja_klucz("wplywa na"), "wplywa_na")
        self.assertEqual(relacja_klucz("WYSTĘPUJE_W"), "wystepuje_w")

    def test_nieznana_relacja(self):
        with self.assertRaises(ValueError):
            relacja_klucz("kocha")
        with self.assertRaises(ValueError):
            relacja_klucz("")

    def test_kazda_relacja_ui_ma_klucz(self):
        self.assertEqual(set(RELACJE_LORE), set(REL_TO_GRAPH))


class TestPolaczRozlacz(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._paths = ProjectPaths.resolve(f"rel_{os.getpid()}", self._tmp.name)
        self.lore = LoreStore(LocalLoreBackend(self._paths), self._paths)
        self.lore._ensure_project()
        self.lore.dodaj_postac("Anna")
        self.lore.dodaj_postac("Boris")

    def tearDown(self):
        self.lore.close(zapisz_lore=False)
        self._tmp.cleanup()

    def _rozdzial(self, nazwa: str) -> str:
        path = str(self._paths.root / nazwa)
        Path(path).write_text("Tekst.", encoding="utf-8")
        return path

    def test_polacz_odrzuca_relacje_spoza_slownika(self):
        with self.assertRaises(LoreBackendError):
            self.lore.polacz("Anna", "Boris", "kocha")
        self.assertEqual(self.lore.relacje("Anna"), [])

    def test_polacz_przyjmuje_klucz_grafu(self):
        self.lore.polacz("Anna", "Boris", "koliguje_z")
        self.assertEqual(
            self.lore.relacje("Anna"),
            [{
                "z": "Anna", "do": "Boris", "relacja": "koliguje_z", "etykieta": "koliguje z",
                "z_plik": "", "do_plik": "",
            }],
        )

    def test_relacja_z_rozdzialem_niesie_nazwe_pliku(self):
        path = self._rozdzial("rozdzial_07.txt")
        doc = self.lore.otworz_dokument(path)
        self.lore.powiaz_z_dokumentem("Anna", path)
        [rel] = self.lore.relacje("Anna")
        self.assertEqual((rel["do"], rel["do_plik"], rel["z_plik"]), (doc, "rozdzial_07.txt", ""))

    def test_cele_polaczenia_bez_rozdzialow(self):
        path = self._rozdzial("r1.txt")
        doc = self.lore.otworz_dokument(path)
        cele = self.lore.wpisy_do_polaczenia("Anna")
        self.assertIn("Boris", cele)
        self.assertNotIn("Anna", cele)
        self.assertNotIn(doc, cele)

    def test_polacz_z_samym_soba(self):
        with self.assertRaises(LoreBackendError):
            self.lore.polacz("Anna", "Anna", "koliguje z")

    def test_relacje_w_obu_kierunkach(self):
        self.lore.polacz("Boris", "Anna", "wpływa na")
        rel = self.lore.relacje("Anna")
        self.assertEqual([(r["z"], r["do"], r["relacja"]) for r in rel], [("Boris", "Anna", "wplywa_na")])

    def test_rozlacz_konkretna_relacja(self):
        self.lore.polacz("Anna", "Boris", "koliguje z")
        self.lore.polacz("Anna", "Boris", "wpływa na")
        self.assertEqual(self.lore.rozlacz("Anna", "Boris", "wpływa na"), 1)
        self.assertEqual([r["relacja"] for r in self.lore.relacje("Anna")], ["koliguje_z"])

    def test_rozlacz_wszystko_w_obu_kierunkach(self):
        self.lore.polacz("Anna", "Boris", "koliguje z")
        self.lore.polacz("Boris", "Anna", "wpływa na")
        self.assertEqual(self.lore.rozlacz("Anna", "Boris"), 2)
        self.assertEqual(self.lore.relacje("Anna"), [])
        self.assertNotIn("Anna", self.lore.sasiedzi("Boris"))

    def test_rozlacz_niepolaczonych(self):
        with self.assertRaises(LoreBackendError):
            self.lore.rozlacz("Anna", "Boris")
        self.lore.polacz("Anna", "Boris", "koliguje z")
        with self.assertRaises(LoreBackendError):
            self.lore.rozlacz("Anna", "Boris", "inspiruje")

    def test_odlacz_od_rozdzialu_usuwa_kazda_relacje(self):
        path = self._rozdzial("r1.txt")
        doc = self.lore.otworz_dokument(path)
        self.lore.powiaz_z_dokumentem("Anna", path, relacja="inspiruje")
        self.lore.powiaz_z_dokumentem("Anna", path)
        self.lore.odlacz_od_dokumentu("Anna", path)
        self.assertNotIn("Anna", self.lore.sasiedzi(doc))
        with self.assertRaises(LoreBackendError):
            self.lore.odlacz_od_dokumentu("Anna", path)

    def test_pomysl_przy_rozdziale_liczy_sie_jako_wystapienie(self):
        path = self._rozdzial("r1.txt")
        self.lore.otworz_dokument(path)
        pomysl = self.lore.wklej_pomysl_do_dokumentu("smok w piwnicy", sciezka_pliku=path)
        dane = self.lore.podglad(pomysl)
        self.assertEqual(dane["_ostatni_rozdzial"], 1)


class TestOstatniRozdzial(unittest.TestCase):
    def test_kazda_relacja_do_rozdzialu(self):
        kolejnosc = [(1, "Dok_r1", "r1.txt"), (2, "Dok_r2", "r2.txt")]
        rel = [
            {"relation": "wystepuje_w", "target": "Dok_r1"},
            {"relation": "inspiruje", "target": "Dok_r2"},
            {"relation": "koliguje_z", "target": "Boris"},
        ]
        self.assertEqual(ostatni_rozdzial_wystapienia("X", rel, kolejnosc), 2)


if __name__ == "__main__":
    unittest.main()
