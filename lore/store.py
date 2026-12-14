"""
LoreStore — API lore dla pisarza. Zero KarminQL w interfejsie.
Narzędzie pisarskie — bez Lua, bez silnika gry.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from cynober_worlds import validate_world_name

from lore.backend import (
    EngineBackend,
    LocalLoreBackend,
    LoreBackendError,
    RpcLoreBackend,
    _esc,
    _last,
    connect_local,
    TrustPrompt,
    connect_rpc,
)
from lore.history import LoreHistoria, SnapshotInfo
from lore.lifecycle import metadane_zycia, sortuj_po_temperaturze
from lore.paths import LORE_PROJECT_FILE, ProjectPaths
from lore.query import parsuj_zapytanie, wykonaj_zapytanie
from lore.team_sync import ZespolLore
from lore.temporal import (
    dokumenty_uporzadkowane,
    parse_stany,
    pole_temporalne,
    scal_stan,
    ustaw_stan_rozdzialu,
)
from lore.types import (
    POLE_DOTYK,
    POLE_NOTATKA,
    POLE_OPIS,
    POLE_PLIK,
    POLE_STANY,
    POLE_TEKST,
    POLE_ŹRÓDŁO,
    REL_TO_GRAPH,
    RELACJE_LORE,
    TYPY_LORE,
    TypLore,
    relacja_etykieta,
    relacja_klucz,
)


class LoreStore:
    """
    Warstwa dla pisarza: postacie, pomysły, wpływy, koligacje.
    Wszystkie operacje na grafie lore są ukryte pod prostymi metodami.
    """

    def __init__(
        self,
        backend: EngineBackend,
        paths: ProjectPaths,
    ):
        self._backend = backend
        self._paths = paths
        self._project = paths.name
        self._opened_doc: Optional[str] = None
        self._dirty = False
        self._historia = LoreHistoria(paths.root, paths.name)

    @classmethod
    def open_local(
        cls,
        project: str | None = None,
        *,
        project_dir: str | Path | None = None,
    ) -> "LoreStore":
        paths = ProjectPaths.discover(project, project_dir)
        store = cls(connect_local(paths), paths)
        store._ensure_project()
        if not (paths.root / LORE_PROJECT_FILE).is_file():
            paths.write_marker()
        return store

    @classmethod
    def open_rpc(
        cls,
        project: str | None = None,
        host: str = "127.0.0.1",
        port: int = 8080,
        *,
        profile: Optional[str] = None,
        project_dir: str | Path | None = None,
        user: Optional[str] = None,
        token: Optional[str] = None,
        server_pk: Optional[str] = None,
        trust_prompt: Optional[TrustPrompt] = None,
    ) -> "LoreStore":
        paths = ProjectPaths.discover(project, project_dir)
        store = cls(
            connect_rpc(
                host,
                port,
                profile=profile,
                user=user,
                token=token,
                login=True,
                server_pk=server_pk,
                trust_prompt=trust_prompt,
            ),
            paths,
        )
        store._ensure_project()
        return store

    def close(self, *, zapisz_lore: bool = True) -> None:
        """
        Zamyka backend.
        zapisz_lore=True  → zapisz() potem release bez drugiego flush.
        zapisz_lore=False → porzuć dirty w RAM (bez zapisu na dysk).
        Błędy zapisu/close nie są połykane.
        """
        if zapisz_lore:
            try:
                # zawsze ZAPISZ gdy proszono — indeksy + spójność .kafd
                self.zapisz()
            except Exception as e:
                # Świat zostaje w RAM. Puszczenie go tutaj gubiło edycje,
                # gdy pisarz po błędzie zapisu odmawiał zmiany katalogu.
                raise LoreBackendError(
                    f"Zapis lore przy zamykaniu nieudany: {e}"
                ) from e
        close_err: Exception | None = None
        try:
            # NIGDY auto-flush tu: przy zapisz_lore=False to byłby wyciek zapisu
            close_fn = getattr(self._backend, "close")
            try:
                close_fn(flush=False)
            except TypeError:
                close_fn()
        except Exception as e:
            close_err = e
        if close_err is not None:
            raise LoreBackendError(f"Błąd zamykania backendu: {close_err}") from close_err

    # ── Projekt ───────────────────────────────────────────────────────────

    def _ensure_project(self) -> None:
        worlds = self._run_line("LISTA ŚWIATÓW", strict=False)
        if worlds.get("status") == "error":
            raise LoreBackendError(
                worlds.get("message")
                or "LISTA ŚWIATÓW nieudana — sprawdź auth RPC (LORE_RPC_USER/TOKEN)."
            )
        names = {w.get("name") for w in worlds.get("worlds", [])}
        if self._project not in names:
            self._run_line(f'UTWÓRZ ŚWIAT "{_esc(self._project)}"')
        attach = self._run_line(f'WYBIERZ ŚWIAT "{_esc(self._project)}"')
        if attach.get("status") == "error":
            raise LoreBackendError(
                attach.get("message")
                or f"Nie dołączono świata '{self._project}' (ACL / logowanie RPC)."
            )
        if self.tryb_lokalny():
            self._historia.inicjalizuj()
            self._historia.utworz_bazowy_jesli_pusty()

    def zapisz(self, *, historia_auto: bool = True, historia_label: str = "") -> None:
        """Zapis lore na dysk (pisarz: „Zapisz projekt”)."""
        self._odswiez_indeksy()
        self._run_line("ZAPISZ ŚWIAT")
        self._dirty = False
        if historia_auto and self.tryb_lokalny():
            if historia_label:
                self._historia.utworz(label=historia_label, reason="save")
            else:
                self._historia.moze_auto_snapshot()

    def historia(self) -> LoreHistoria:
        return self._historia

    def utworz_snapshot(self, opis: str = "") -> Optional[SnapshotInfo]:
        """Ręczny punkt przywracania (lore + rozdziały)."""
        if not self.tryb_lokalny():
            raise LoreBackendError("Historia wymaga trybu lokalnego.")
        return self._historia.utworz(label=opis, reason="manual", force=True)

    def lista_historii(self) -> List[SnapshotInfo]:
        return self._historia.lista()

    def przywroc_historie(
        self,
        snap_id: str,
        *,
        strict: bool = True,
    ) -> SnapshotInfo:
        """
        Przywraca snapshot; bieżący stan zapisywany jest automatycznie.

        strict=True (domyślnie): usuwa rozdziały .txt/.md spoza snapshota
        (pełny powrót w czasie). strict=False: tylko nadpisuje pliki ze snapshota.
        """
        if not self.tryb_lokalny():
            raise LoreBackendError("Historia wymaga trybu lokalnego.")
        info = self._historia.przywroc(snap_id, strict=strict)
        backend = self._backend
        if hasattr(backend, "reload"):
            backend.reload()  # type: ignore[attr-defined]
        self._opened_doc = None
        self._dirty = False
        self._run_line(f'WYBIERZ ŚWIAT "{_esc(self._project)}"')
        return info

    def lore_niezapisane(self) -> bool:
        """Czy graf lore ma zmiany niezsynchronizowane z .kafd."""
        if self._dirty:
            return True
        # desync: mutacja tylko na world.dirty (np. ROZWIŃ / inject poza API)
        backend = self._backend
        world = getattr(backend, "_world", None)
        if world is not None and getattr(world, "dirty", False):
            return True
        return False

    def nazwa_projektu(self) -> str:
        return self._project

    def katalog_projektu(self) -> Path:
        """Folder z rozdziałami i plikami .kafd."""
        return self._paths.root

    def tryb_lokalny(self) -> bool:
        return isinstance(self._backend, LocalLoreBackend)

    def zespol(self, *, trust_prompt: Optional[TrustPrompt] = None) -> ZespolLore:
        if not self.tryb_lokalny():
            raise LoreBackendError("Sync plików wymaga trybu lokalnego (bez --rpc).")
        return ZespolLore(self._paths, trust_prompt=trust_prompt)

    # ── Encje lore ────────────────────────────────────────────────────────

    def dodaj(
        self,
        nazwa: str,
        typ: Union[TypLore, str],
        *,
        notatka: str = "",
        opis: str = "",
        tekst: str = "",
        zrodlo: str = "",
        **extra: Any,
    ) -> str:
        """Utwórz wpis lore (postać, pomysł, wpływ, …). Zwraca nazwę encji."""
        name = self._sanitize_entity(nazwa)
        typ_val = typ.value if isinstance(typ, TypLore) else str(typ)
        self._run_line(f'UTRWAL "{_esc(name)}"')
        self._inject(name, "Typ", typ_val)
        if notatka:
            self._inject(name, POLE_NOTATKA, notatka)
        if opis:
            self._inject(name, POLE_OPIS, opis)
        if tekst:
            self._inject(name, POLE_TEKST, tekst)
        if zrodlo:
            self._inject(name, POLE_ŹRÓDŁO, zrodlo)
        for key, val in extra.items():
            if val is not None and val != "":
                self._inject(name, key, val)
        self._dotknij(name)
        self._oznacz_brudne()
        return name

    def dodaj_postac(self, nazwa: str, *, notatka: str = "", opis: str = "") -> str:
        return self.dodaj(nazwa, TypLore.POSTAĆ, notatka=notatka, opis=opis)

    def dodaj_pomysl(self, tekst: str, *, nazwa: str = "", zrodlo: str = "") -> str:
        label = nazwa or self._pomysl_z_tekstu(tekst)
        return self.dodaj(label, TypLore.POMYSŁ, tekst=tekst, zrodlo=zrodlo)

    def dodaj_wplyw(
        self,
        nazwa: str,
        *,
        zrodlo: str = "",
        notatka: str = "",
    ) -> str:
        return self.dodaj(nazwa, TypLore.WPŁYW, zrodlo=zrodlo, notatka=notatka)

    def ustaw(
        self,
        encja: str,
        pole: str,
        wartosc: Any,
        *,
        as_of: Optional[str] = None,
    ) -> None:
        """Uzupełnij cechę — w kontekście rozdziału zapisuje mutację czasową."""
        name = self._sanitize_entity(encja)
        doc = as_of or self._opened_doc
        data = self.podglad(name, as_of=doc, surowe=True)
        typ = str(data.get("Typ") or TypLore.INNE.value)

        if doc and pole_temporalne(pole, typ):
            try:
                stany = parse_stany(data.get(POLE_STANY))
            except ValueError as e:
                raise LoreBackendError(str(e)) from e
            stany = ustaw_stan_rozdzialu(stany, doc, pole, wartosc)
            self._inject(name, POLE_STANY, stany)
        else:
            self._inject(name, pole, wartosc)

        self._dotknij(name)
        self._oznacz_brudne()

    def podglad(
        self,
        encja: str,
        *,
        as_of: Optional[str] = None,
        surowe: bool = False,
    ) -> Dict[str, Any]:
        """Szczegóły encji; as_of = bąbel dokumentu dla widoku „w tym rozdziale”."""
        name = self._sanitize_entity(encja)
        row = self._run_line(f'POKAŻ "{_esc(name)}"')
        raw = row.get("data") or row.get("bubble") or {}
        if isinstance(raw, dict) and "properties" in raw:
            out = dict(raw.get("properties") or {})
            out["_relations"] = list(raw.get("relations") or [])
            out["BĄBEL"] = name
        else:
            out = dict(raw) if isinstance(raw, dict) else {}

        if surowe:
            return out

        ctx = as_of or self._opened_doc
        try:
            stany = parse_stany(out.get(POLE_STANY))
        except ValueError as e:
            raise LoreBackendError(str(e)) from e
        kolejnosc = self._kolejnosc_dokumentow()
        resolved = scal_stan(out, stany, as_of=ctx, kolejnosc=kolejnosc)
        resolved["_relations"] = out.get("_relations", [])
        resolved["BĄBEL"] = name
        if ctx:
            resolved["_as_of"] = ctx
        meta = metadane_zycia(name, out, kolejnosc, biezacy_doc=ctx)
        resolved["_temperatura"] = meta["temperatura"]
        resolved["_ostatni_rozdzial"] = meta["ostatni_rozdzial"]
        return resolved

    # ── Relacje (koligacje, wpływy) ───────────────────────────────────────

    def polacz(
        self,
        skad: str,
        dokad: str,
        relacja: str,
    ) -> None:
        """Jedyne miejsce tworzenia relacji — wpis↔wpis i wpis↔rozdział."""
        rel_key = self._rel_key(relacja)
        a = self._sanitize_entity(skad)
        b = self._sanitize_entity(dokad)
        if a == b:
            raise LoreBackendError("Nie można połączyć wpisu z samym sobą.")
        if not self.encja_istnieje(a):
            raise LoreBackendError(f"Nie ma wpisu „{skad}”.")
        if not self.encja_istnieje(b):
            raise LoreBackendError(f"Nie ma wpisu „{dokad}”.")
        self._run_line(f'POŁĄCZ "{_esc(a)}" Z "{_esc(b)}" JAKO "{_esc(rel_key)}"')
        self._dotknij(a)
        self._dotknij(b)
        self._oznacz_brudne()

    def rozlacz(
        self,
        skad: str,
        dokad: str,
        relacja: Optional[str] = None,
    ) -> int:
        """Jedyne miejsce usuwania relacji.

        relacja=None → wszystkie relacje między wpisami, w obu kierunkach.
        Zwraca liczbę usuniętych relacji; 0 → LoreBackendError (nie było czego rozłączyć).
        """
        rel_key = self._rel_key(relacja) if relacja else None
        a = self._sanitize_entity(skad)
        b = self._sanitize_entity(dokad)
        removed = self._rozlacz_kierunek(a, b, rel_key)
        if rel_key is None:
            removed += self._rozlacz_kierunek(b, a, None)
        if not removed:
            opis = f" jako „{relacja_etykieta(rel_key)}”" if rel_key else ""
            raise LoreBackendError(f"„{skad}” i „{dokad}” nie są połączone{opis}.")
        for n in (a, b):
            if self.encja_istnieje(n):
                self._dotknij(n)
        self._oznacz_brudne()
        return removed

    def relacje(self, encja: str) -> List[Dict[str, str]]:
        """Relacje wpisu w obu kierunkach.

        [{"z", "do", "relacja", "etykieta", "z_plik", "do_plik"}] — *_plik to nazwa
        pliku rozdziału, gdy ta strona relacji jest dokumentem (inaczej "").
        """
        name = self._sanitize_entity(encja)
        out: List[Dict[str, str]] = []
        seen: set[tuple] = set()
        pliki = self._pliki_rozdzialow()

        def add(a: str, b: str, key: str) -> None:
            if (a, b, key) in seen:
                return
            seen.add((a, b, key))
            out.append({
                "z": a,
                "do": b,
                "relacja": key,
                "etykieta": relacja_etykieta(key),
                "z_plik": pliki.get(a, ""),
                "do_plik": pliki.get(b, ""),
            })

        for rel in self._relacje_wychodzace(name):
            add(name, rel["target"], rel["relation"])
        for other in self.sasiedzi(name, promien=1):
            for rel in self._relacje_wychodzace(other):
                if rel["target"] == name:
                    add(other, name, rel["relation"])
        return out

    def wpisy_do_polaczenia(self, encja: str) -> List[str]:
        """Cele dla „Połącz z…” — wpisy lore bez rozdziałów (te: „Powiąż z rozdziałem”)."""
        name = self._sanitize_entity(encja)
        rozdzialy = set(self.lista_po_typie(TypLore.DOKUMENT))
        return [n for n in self.wszystkie_wpisy() if n != name and n not in rozdzialy]

    def _pliki_rozdzialow(self) -> Dict[str, str]:
        """Bąbel dokumentu → nazwa pliku rozdziału (do wyświetlania zamiast Dok_…)."""
        return {doc_id: Path(plik).name for _, doc_id, plik in self._kolejnosc_dokumentow()}

    def usun_encje(self, encja: str) -> None:
        """Trwale usuwa wpis lore (postać, pomysł, wpływ…)."""
        name = self._sanitize_entity(encja)
        if not self.encja_istnieje(name):
            raise LoreBackendError(f"Nie ma wpisu „{encja}”.")
        if self.tryb_lokalny():
            self._historia.utworz(label=f"przed usunięciem {name}", reason="pre_delete", force=True)
        self._rozlacz_wszystkie_relacje(name)
        self._run_line(f'USUŃ BĄBEL "{_esc(name)}"')
        if self._opened_doc == name:
            self._opened_doc = None
        self._odswiez_indeksy()
        self._oznacz_brudne()

    def odlacz_od_dokumentu(
        self,
        encja: str,
        sciezka_pliku: Optional[str] = None,
    ) -> None:
        """Usuwa powiązanie z rozdziałem — wpis lore zostaje w projekcie."""
        doc = self._opened_doc
        if sciezka_pliku:
            doc = self._dokument_z_pliku(sciezka_pliku)
        if not doc:
            raise LoreBackendError("Brak otwartego dokumentu — otwórz plik w edytorze.")
        try:
            self.rozlacz(encja, doc)
        except LoreBackendError:
            raise LoreBackendError(f"„{encja}” nie jest powiązane z tym rozdziałem.") from None
        self._odswiez_indeksy()

    def _rozlacz_wszystkie_relacje(self, encja: str) -> None:
        """Usuwa relacje przychodzące i wychodzące przed skasowaniem bąbla."""
        name = self._sanitize_entity(encja)
        for other in list(self.wszystkie_wpisy()):
            if other != name:
                self._rozlacz_kierunek(other, name, None)
        for rel in self._relacje_wychodzace(name):
            self._rozlacz_kierunek(name, rel["target"], None)

    def _relacje_wychodzace(self, encja: str) -> List[Dict[str, str]]:
        try:
            data = self.podglad(encja, surowe=True)
        except LoreBackendError:
            return []
        out: List[Dict[str, str]] = []
        for rel in data.get("_relations") or []:
            if not isinstance(rel, dict):
                continue
            target, key = rel.get("target"), rel.get("relation")
            if target and key:
                out.append({"target": str(target), "relation": str(key)})
        return out

    def _rozlacz_kierunek(self, skad: str, dokad: str, rel_key: Optional[str]) -> int:
        removed = 0
        for rel in self._relacje_wychodzace(skad):
            if rel["target"] != dokad:
                continue
            if rel_key is not None and rel["relation"] != rel_key:
                continue
            self._run_line(
                f'ROZŁĄCZ "{_esc(skad)}" Z "{_esc(dokad)}" JAKO "{_esc(rel["relation"])}"'
            )
            removed += 1
        return removed

    def graf_powiazan(
        self,
        seed: Optional[str] = None,
        promien: int = 2,
    ) -> Dict[str, Any]:
        raw_seed = seed or self._opened_doc
        if not raw_seed:
            return {"seed": "", "nodes": [], "edges": []}
        seed_name = self._sanitize_entity(raw_seed)
        visited: set[str] = {seed_name}
        frontier: set[str] = {seed_name}
        for _ in range(max(0, promien)):
            nxt: set[str] = set()
            for n in frontier:
                for s in self.sasiedzi(n, promien=1):
                    if s not in visited:
                        nxt.add(s)
            visited.update(nxt)
            frontier = nxt

        nodes: List[Dict[str, Any]] = []
        edges: List[Dict[str, Any]] = []
        seen_edges: set[tuple] = set()

        for name in sorted(visited):
            data = self.podglad(name, surowe=True)
            nodes.append({"id": name, "typ": data.get("Typ", "Inne")})
            for rel in self._relacje_wychodzace(name):
                rel_key = rel["relation"]
                target = rel["target"]
                if target not in visited:
                    continue
                edge_key = (name, target, rel_key)
                if edge_key in seen_edges:
                    continue
                seen_edges.add(edge_key)
                edges.append({
                    "from": name,
                    "to": target,
                    "rel": relacja_etykieta(rel_key),
                })

        return {"seed": seed_name, "nodes": nodes, "edges": edges}

    def sasiedzi(self, encja: str, promien: int = 2) -> List[str]:
        name = self._sanitize_entity(encja)
        self._run_line(f'ROZWIŃ "{_esc(name)}" PROMIEŃ {int(promien)}', strict=False)
        out: set[str] = set()
        for rel in REL_TO_GRAPH.values():
            row = self._run_line(
                f'ZNAJDŹ POŁĄCZONE JAKO "{_esc(rel)}" Z "{_esc(name)}"',
                strict=False,
            )
            out.update(row.get("matches") or [])
        out.update(rel["target"] for rel in self._relacje_wychodzace(name))
        out.discard(name)
        return sorted(out)

    def encja_istnieje(self, encja: str) -> bool:
        name = self._sanitize_entity(encja)
        row = self._run_line(f'ZNAJDŹ GDZIE "BĄBEL" = "{_esc(name)}"', strict=False)
        return name in (row.get("matches") or [])

    def wszystkie_wpisy(self) -> List[str]:
        out: set[str] = set()
        for typ in TYPY_LORE:
            out.update(self.lista_po_typie(typ))
        return sorted(out)

    # ── Dokument ↔ lore (edytor) ──────────────────────────────────────────

    def otworz_dokument(self, sciezka_pliku: str) -> str:
        path = str(Path(sciezka_pliku).resolve())
        doc = self._dokument_z_pliku(path)
        plik = self._paths.plik_wzgledny(path)
        worlds = {w.get("name") for w in self._run_line("LISTA ŚWIATÓW").get("worlds", [])}
        if self._project in worlds:
            self._run_line(f'WYBIERZ ŚWIAT "{_esc(self._project)}"')
        row = self._run_line(f'ZNAJDŹ GDZIE "BĄBEL" = "{_esc(doc)}"', strict=False)
        if doc not in (row.get("matches") or []):
            self.dodaj(doc, TypLore.DOKUMENT, Plik=plik, Opis=Path(path).name)
        else:
            try:
                cur = self.podglad(doc, surowe=True)
            except LoreBackendError:
                cur = {}
            if cur.get(POLE_PLIK) != plik:
                self.ustaw(doc, POLE_PLIK, plik)
        self._opened_doc = doc
        self._run_line(f'ROZWIŃ "{_esc(doc)}" PROMIEŃ 1', strict=False)
        return doc

    def powiaz_z_dokumentem(
        self,
        encja: str,
        sciezka_pliku: Optional[str] = None,
        relacja: str = "występuje w",
    ) -> None:
        enc = self._sanitize_entity(encja)
        if not self.encja_istnieje(enc):
            raise LoreBackendError(
                f"Nie ma wpisu „{encja}”. Dodaj go (+ Postać / + Pomysł / + Wpływ) lub użyj Szukaj."
            )
        doc = self._opened_doc
        if sciezka_pliku:
            self.otworz_dokument(sciezka_pliku)
            doc = self._dokument_z_pliku(sciezka_pliku)
        if not doc:
            raise LoreBackendError("Brak otwartego dokumentu — otwórz i zapisz plik rozdziału w edytorze.")
        self.polacz(enc, doc, relacja)

    def lore_przy_dokumencie(
        self,
        sciezka_pliku: Optional[str] = None,
        *,
        ukryj_grobowiec: bool = True,
    ) -> List[Dict[str, Any]]:
        doc = self._opened_doc
        if sciezka_pliku:
            doc = self._dokument_z_pliku(sciezka_pliku)
        if not doc:
            return []
        items: List[Dict[str, Any]] = []
        for name in self.sasiedzi(doc, promien=1):
            try:
                data = self.podglad(name, as_of=doc)
                items.append({
                    "nazwa": name,
                    "typ": data.get("Typ", data.get("v", "Inne")),
                    "opis": self._skrot(
                        data.get(POLE_OPIS) or data.get(POLE_TEKST) or data.get(POLE_NOTATKA) or ""
                    ),
                    "temperatura": data.get("_temperatura"),
                    "ostatni_rozdzial": data.get("_ostatni_rozdzial"),
                })
            except LoreBackendError as e:
                items.append({
                    "nazwa": name,
                    "typ": "błąd",
                    "opis": str(e),
                })
        return sortuj_po_temperaturze(items, ukryj_grobowiec=ukryj_grobowiec)

    def wklej_pomysl_do_dokumentu(
        self,
        tekst: str,
        *,
        zrodlo: str = "edytor",
        sciezka_pliku: Optional[str] = None,
    ) -> str:
        name = self.dodaj_pomysl(tekst, zrodlo=zrodlo)
        if sciezka_pliku:
            self.powiaz_z_dokumentem(name, sciezka_pliku, relacja="koliguje z")
        elif self._opened_doc:
            self.polacz(name, self._opened_doc, "koliguje z")
        return name

    # ── Multimedia (Faza 1 — lokalnie; RPC przez put_media) ────────────────

    def _phi_store(self) -> Any:
        """Surowy Store Karmazyna (tylko LocalLoreBackend)."""
        if not self.tryb_lokalny():
            raise LoreBackendError(
                "Bezpośredni Store wymaga trybu lokalnego. "
                "W --rpc użyj dodaj_media (KAFS) lub pracuj lokalnie."
            )
        backend = self._backend
        world = backend._attach()  # type: ignore[attr-defined]
        rt = world.runtime
        if hasattr(rt, "engine") and hasattr(rt.engine, "api"):
            return rt.engine.api.store
        return rt.store

    def dodaj_media(
        self,
        encja: str,
        rola: str,
        sciezka_lub_bajty: Union[str, Path, bytes, bytearray],
        *,
        mime: Optional[str] = None,
        force_stream: bool = False,
    ) -> Dict[str, Any]:
        """
        Dołącz plik/bajty do encji lore (binding w bąblu).

        Lokalnie: karmazyn_media.attach_* + dirty.
        RPC: CynoberClient.put_media (wymaga kafs-stream).
        """
        name = self._sanitize_entity(encja)
        role = (rola or "").strip() or "portret"
        if not self.encja_istnieje(name) and self.tryb_lokalny():
            # auto-utwórz postać gdy brak
            self.dodaj_postac(name)

        if isinstance(self._backend, RpcLoreBackend):
            client = getattr(self._backend, "client", None) or getattr(
                self._backend, "_client", None
            )
            if client is None or not callable(getattr(client, "put_media", None)):
                raise LoreBackendError(
                    "Klient RPC bez put_media — zainstaluj cynober-db≥9.0 "
                    "(pip install -e path/to/DBase)."
                )
            if not getattr(client, "kafs_enabled", False):
                info = {}
                if callable(getattr(self._backend, "session_info", None)):
                    info = self._backend.session_info()
                raise LoreBackendError(
                    "Sesja bez KAFS (kafs-stream) — nie można wgrać grafiki na serwer. "
                    f"session={info or 'n/a'}. Zsynchronizuj wersję serwera i klienta."
                )
            # jak lokalnie: utwórz postać gdy brak (RPC)
            if not self.encja_istnieje(name):
                self.dodaj_postac(name)
            if isinstance(sciezka_lub_bajty, (bytes, bytearray)):
                data = bytes(sciezka_lub_bajty)
                use_mime = mime or "application/octet-stream"
            else:
                p = Path(sciezka_lub_bajty).expanduser()
                if not p.is_file():
                    raise LoreBackendError(f"Brak pliku: {p}")
                data = p.read_bytes()
                if mime:
                    use_mime = mime
                else:
                    import mimetypes

                    use_mime = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
            atom_id = f"m_{name}_{role}".replace(" ", "_")[:48]
            try:
                end = client.put_media(
                    atom_id,
                    data,
                    mime=use_mime,
                    bubble=name,
                    binding=role,
                )
            except Exception as e:
                raise LoreBackendError(f"put_media ({name}/{role}): {e}") from e
            if not isinstance(end, dict) or end.get("status") != "ok":
                msg = end.get("message") if isinstance(end, dict) else None
                raise LoreBackendError(msg or "put_media nieudane")
            self._oznacz_brudne()
            return {
                "atom_id": atom_id,
                "binding": role,
                "mime": use_mime,
                "size": len(data),
                "bubble": name,
                "rpc": True,
            }

        import karmazyn_media as km

        store = self._phi_store()
        if isinstance(sciezka_lub_bajty, (bytes, bytearray)):
            ref = km.attach_bytes(
                store,
                name,
                role,
                bytes(sciezka_lub_bajty),
                mime=mime or "application/octet-stream",
                as_root=True,
                force_stream=force_stream,
            )
        else:
            ref = km.attach_file(
                store,
                name,
                role,
                sciezka_lub_bajty,
                mime=mime,
                as_root=True,
                force_stream=force_stream,
            )
        self._oznacz_brudne()
        # wprost dirty na rejestrze — media omijają execute()/query_may_mutate
        try:
            world = self._backend._attach()  # type: ignore[attr-defined]
            self._backend._registry.mark_dirty(world.name)  # type: ignore[attr-defined]
        except Exception as e:
            raise LoreBackendError(
                f"Media w RAM, ale świat nieoznaczony jako brudny: {e}"
            ) from e
        return {
            "atom_id": ref.atom_id,
            "binding": ref.binding,
            "mime": ref.mime,
            "size": ref.size,
            "bubble": ref.bubble_label,
            "cas12": ref.cas12,
            "rpc": False,
            "stream": km.is_stream_atom(store.get_atom(ref.atom_id)),
        }

    def lista_mediow(self, encja: str) -> List[Dict[str, Any]]:
        """Lista bindingów mediów przy encji (lokalnie lub RPC MEDIA LIST)."""
        name = self._sanitize_entity(encja)
        if isinstance(self._backend, RpcLoreBackend):
            from lore.backend import _esc

            rows = self._backend.execute(
                f'MEDIA LIST "{_esc(name)}"', strict=False
            )
            row = rows[-1] if rows else {}
            if row.get("status") != "ok":
                raise LoreBackendError(
                    row.get("message")
                    or "MEDIA LIST nieudane — serwer nie zwrócił listy mediów."
                )
            media = row.get("media") or []
            out: List[Dict[str, Any]] = []
            for m in media:
                if not isinstance(m, dict):
                    continue
                out.append({
                    "atom_id": m.get("atom_id") or "",
                    "binding": m.get("binding") or "",
                    "mime": m.get("mime") or "",
                    "size": int(m.get("size") or 0),
                    "cas12": m.get("cas12") or "",
                })
            return out
        import karmazyn_media as km

        store = self._phi_store()
        out = []
        for ref in km.list_bindings(store, name):
            out.append({
                "atom_id": ref.atom_id,
                "binding": ref.binding,
                "mime": ref.mime,
                "size": ref.size,
                "cas12": ref.cas12,
            })
        return out

    def eksport_media(
        self,
        encja: str,
        rola: str,
        sciezka: str | Path,
    ) -> int:
        """Zapisz medium bindingu do pliku. Zwraca bajty."""
        name = self._sanitize_entity(encja)
        role = (rola or "").strip()
        if isinstance(self._backend, RpcLoreBackend):
            client = getattr(self._backend, "client", None) or getattr(
                self._backend, "_client", None
            )
            if client is None or not callable(getattr(client, "get_media", None)):
                raise LoreBackendError("Klient RPC bez get_media.")
            atom_id = self._resolve_media_atom_id(name, role)
            data, _mime, _meta = client.get_media(atom_id)
            p = Path(sciezka).expanduser()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            return len(data)

        import karmazyn_media as km

        store = self._phi_store()
        for ref in km.list_bindings(store, name):
            if ref.binding == role:
                return km.export_to_path(store, ref.atom_id, sciezka)
        raise LoreBackendError(f"Brak media „{role}” przy „{name}”.")

    def odczyt_media(self, encja: str, rola: str) -> Tuple[bytes, str]:
        """(bytes, mime) dla bindingu."""
        name = self._sanitize_entity(encja)
        role = (rola or "").strip()
        if isinstance(self._backend, RpcLoreBackend):
            client = getattr(self._backend, "client", None) or getattr(
                self._backend, "_client", None
            )
            atom_id = self._resolve_media_atom_id(name, role)
            data, mime, _ = client.get_media(atom_id)
            return data, mime
        import karmazyn_media as km

        store = self._phi_store()
        for ref in km.list_bindings(store, name):
            if ref.binding == role:
                return km.get_bytes(store, ref.atom_id)
        raise LoreBackendError(f"Brak media „{role}” przy „{name}”.")

    def _resolve_media_atom_id(self, encja: str, rola: str) -> str:
        name = self._sanitize_entity(encja)
        role = (rola or "").strip()
        for m in self.lista_mediow(name):
            if (m.get("binding") or "") == role and m.get("atom_id"):
                return str(m["atom_id"])
        raise LoreBackendError(f"Brak media „{role}” przy „{name}”.")

    def podglad_media(
        self,
        encja: str,
        rola: str = "portret",
        *,
        parent: Any = None,
    ) -> Dict[str, Any]:
        """
        Faza 5: podgląd na **płótnie atomów** (jak Luneta):

        PNG/GIF/klatki wideo — ThermalFramePump; malowane tylko dirty/hot.
        RPC: get_media → temp Store → to samo płótno.
        """
        name = self._sanitize_entity(encja)
        role = (rola or "portret").strip() or "portret"
        atom_id = self._resolve_media_atom_id(name, role)

        if isinstance(self._backend, RpcLoreBackend):
            client = getattr(self._backend, "client", None) or getattr(
                self._backend, "_client", None
            )
            if client is None or not callable(getattr(client, "get_media", None)):
                raise LoreBackendError("RPC bez get_media — zaktualizuj cynober-db.")
            data, mime, _ = client.get_media(atom_id)
            import karmazyn_kernel as kernel
            import karmazyn_media as km

            tmp = kernel.Store(thermal=True)
            ref = km.attach_bytes(
                tmp, name, role, data, mime=mime or "application/octet-stream"
            )
            ok, msg = km.open_preview(tmp, ref.atom_id, parent=parent)
            return {"ok": ok, "message": msg, "atom_id": atom_id, "rpc": True, "mime": mime}

        # re-export open_preview w karmazyn_media (działa gdy preview jest w path)
        import karmazyn_media as km

        store = self._phi_store()
        ok, msg = km.open_preview(store, atom_id, parent=parent)
        return {"ok": ok, "message": msg, "atom_id": atom_id, "rpc": False}

    # ── Wyszukiwanie ──────────────────────────────────────────────────────

    def zapytaj(self, tekst: str) -> List[Dict[str, Any]]:
        """Zapytanie semantyczne po grafie (np. postacie przy X nie od 5)."""
        zap = parsuj_zapytanie(tekst)
        ctx = self._opened_doc
        return wykonaj_zapytanie(
            zap,
            wszystkie=self.wszystkie_wpisy,
            sasiedzi=lambda n: self.sasiedzi(n, promien=1),
            podglad=lambda n: self.podglad(n, as_of=ctx),
            szukaj_tekst=lambda f: self.szukaj(f),
            kolejnosc=self._kolejnosc_dokumentow(),
            sanitize=self._sanitize_entity,
        )

    def kolejnosc_rozdzialow(self) -> List[Tuple[int, str, str]]:
        """Uporządkowana oś narracji: (nr rozdziału, bąbel, ścieżka pliku)."""
        return self._kolejnosc_dokumentow()

    def dokument_biezacy(self, sciezka_pliku: Optional[str] = None) -> Optional[str]:
        """Bąbel dokumentu dla kontekstu as_of (bez zapisu)."""
        if sciezka_pliku:
            return self._dokument_z_pliku(sciezka_pliku)
        return self._opened_doc

    def szukaj(self, fraza: str, *, typ: Optional[str] = None) -> List[str]:
        pattern = _esc(fraza)
        clauses = [
            f'"{POLE_NOTATKA}" ILIKE "%{pattern}%"',
            f'"{POLE_OPIS}" ILIKE "%{pattern}%"',
            f'"{POLE_TEKST}" ILIKE "%{pattern}%"',
            f'"{POLE_ŹRÓDŁO}" ILIKE "%{pattern}%"',
        ]
        where = " LUB ".join(clauses)
        if typ:
            where = f'({where}) ORAZ "Typ" = "{_esc(typ)}"'
        row = self._run_line(f"ZNAJDŹ GDZIE {where}", strict=False)
        return list(row.get("matches") or [])

    def lista_po_typie(self, typ: Union[TypLore, str]) -> List[str]:
        t = typ.value if isinstance(typ, TypLore) else str(typ)
        row = self._run_line(f'ZNAJDŹ GDZIE "Typ" = "{_esc(t)}"', strict=False)
        return list(row.get("matches") or [])

    # ── Wewnętrzne ────────────────────────────────────────────────────────

    def _kolejnosc_dokumentow(self) -> List[Tuple[int, str, str]]:
        docs: List[Tuple[str, Dict[str, Any]]] = []
        for name in self.lista_po_typie(TypLore.DOKUMENT):
            try:
                docs.append((name, self.podglad(name, surowe=True)))
            except LoreBackendError:
                continue
        return dokumenty_uporzadkowane(docs)

    def _dotknij(self, encja: str) -> None:
        self._inject(self._sanitize_entity(encja), POLE_DOTYK, time.time())

    def _oznacz_brudne(self) -> None:
        self._dirty = True

    def _odswiez_indeksy(self) -> None:
        """Przebuduj inv_index/atom_index z aktualnych bąbli — usuwa martwe wpisy."""
        if not self.tryb_lokalny():
            return
        from cynober_worlds import rebuild_all_indexes

        world = self._backend._attach()  # type: ignore[attr-defined]
        with world.runtime.lock:
            rebuild_all_indexes(world.runtime.engine.api)
        self._backend._registry.mark_dirty(world.name)  # type: ignore[attr-defined]

    def _run(self, script: str, *, strict: bool = True) -> List[dict]:
        return self._backend.execute(script.strip(), strict=strict)

    def _run_line(self, line: str, *, strict: bool = True) -> dict:
        row = _last(self._run(line, strict=strict))
        # Błąd silnika/RPC nie jest „pustym wynikiem” — nawet przy strict=False.
        if row.get("status") == "error":
            raise LoreBackendError(row.get("message") or "Błąd zapytania lore")
        return row

    def _inject(self, bubble: str, key: str, value: Any) -> None:
        verb = "WSTRZYKNIJ"
        if self.encja_istnieje(bubble):
            props = self.podglad(bubble, surowe=True)
            if key in props:
                verb = "ZAKTUALIZUJ"
        target = f'"{_esc(bubble)}"'
        if isinstance(value, (dict, list)):
            payload = json.dumps(value, ensure_ascii=False)
            self._run_line(f'{verb} "{_esc(key)}" = {payload} DO {target}')
        elif isinstance(value, bool):
            self._run_line(
                f'{verb} "{_esc(key)}" = {"true" if value else "false"} DO {target}'
            )
        elif isinstance(value, (int, float)):
            self._run_line(f'{verb} "{_esc(key)}" = {value} DO {target}')
        else:
            self._run_line(f'{verb} "{_esc(key)}" = "{_esc(str(value))}" DO {target}')

    @staticmethod
    def _sanitize_entity(name: str) -> str:
        name = name.strip()
        if not name:
            raise LoreBackendError("Podaj nazwę.")
        clean = re.sub(r"[^\w\-]", "_", name, flags=re.UNICODE)
        clean = re.sub(r"_+", "_", clean).strip("_")
        if not clean:
            raise LoreBackendError("Nieprawidłowa nazwa.")
        return clean[:64]

    @staticmethod
    def _sanitize_project(name: str) -> str:
        return validate_world_name(name)

    @staticmethod
    def _rel_key(relacja: str) -> str:
        try:
            return relacja_klucz(relacja)
        except ValueError as e:
            raise LoreBackendError(str(e)) from None

    def _dokument_z_pliku(self, path: str) -> str:
        p = Path(path).resolve()
        try:
            rel = p.relative_to(self._paths.root)
            slug_base = str(rel.with_suffix("")).replace("\\", "/").replace("/", "_")
        except ValueError:
            slug_base = p.stem
        slug = re.sub(r"[^\w\-]", "_", slug_base, flags=re.UNICODE)[:48]
        return f"Dok_{slug or 'bez_nazwy'}"

    @staticmethod
    def _pomysl_z_tekstu(tekst: str) -> str:
        words = re.findall(r"\w+", tekst, flags=re.UNICODE)[:4]
        base = "_".join(words) if words else "pomysl"
        return LoreStore._sanitize_entity(f"Pomysl_{base}")[:48]

    @staticmethod
    def _skrot(text: str, n: int = 80) -> str:
        t = str(text).replace("\n", " ").strip()
        return t if len(t) <= n else t[: n - 1] + "…"