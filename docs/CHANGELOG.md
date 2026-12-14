# Changelog — Lore Editor

Format: skrót dla deweloperów i pisarzy. Szczegóły w README / F1.

## 0.8.0

### Źródło silnika — GitHub, nie PyPI
- `cynober-db` przypięty w `pyproject.toml` do commita [`87916bd`](https://github.com/Maciej-EriAmo/DBase/tree/87916bd0b9ebd33641a0eb31e3b0fe418733af27) (DBase 9.0.0) przez `git+https`. Projekt `cynober-db` na PyPI jest poza kontrolą autora — wymaganie `>=9.0.0` mogłoby pobrać stamtąd obcy pakiet.
- `build_nuitka.ps1` / `install_writer.ps1` / README / F1: instalacja wyłącznie z GitHuba; usunięte wskazówki PyPI.

### Silnik — cynober-db 9.0.0 (Cynober-Secure-1.3)
- Wymaganie **cynober-db ≥ 9.0.0**. Zmiana niekompatybilna w sieci: serwer 9.x odrzuca klientów 1.2, a klient 9.x nie gada z serwerem 8.x — aktualizuj serwer i wszystkich klientów razem. Tryb lokalny (bez `--rpc`) bez zmian.
- Połączenie RPC przez `CynoberClient(server_pk=…, trust_prompt=…)` — `cynober_client.connect()` z 9.0.0 nie przekazuje pinu ani pytania, więc lore-editor składa klienta sam (`lore.backend.otworz_klienta_rpc`).
- **Zaufanie serwera:** nieznany serwer → okno z odciskiem klucza (`lore/trust_dialog.py`), „Tak” zapamiętuje klucz w `znane_wezly.json`; zmieniony klucz = odmowa z czytelną radą. Pin bez pytania: `--server-pk`, `LORE_RPC_SERVER_PK`, `server_pk` / `server_node_id` w profilu.
- **Zespół:** przed push/pull/sync jeden handshake z tym samym oknem zaufania; klucz serwera trafia do `peers.json` (replikacja cynober-db łączy się bez pytania, więc bez tego nieznany serwer byłby odrzucony).
- Komunikaty błędów połączenia rozróżniają: brak zaufania, zmieniony klucz, stary serwer 8.x.

### Połączenia lore (relacje)
- Jeden słownik relacji (`relacja_klucz` / `relacja_etykieta`), jedna droga `polacz` / `rozlacz`, `relacje()` w obu kierunkach; „Połącz z…” z listy, nowe „Rozłącz…”; ostatni rozdział liczony z każdej relacji do rozdziału.

### Release / dokumentacja
- `scripts/build_nuitka.ps1` / `install_writer.ps1`: pin `cynober-db>=9.0.0`; `karmazyn_identity` jawnie w paczce.
- `scripts/dev/verify_standalone.ps1` (zamiast `verify_standalone_079.ps1`): wersja z `pyproject.toml`, sprawdza też `karmazyn_identity`.
- Checklista release: cynober-db z GitHuba (sprawdzenie `direct_url.json`); smoke `--rpc` z oknem zaufania.
- README / README_EN / F1 PL+EN / docs kierunków i pluginów: wersja 0.8.0, cynober-db 9.0.0, Cynober-Secure-1.3, zaufanie serwera.

### Testy
- `tests/test_rpc_secure13.py`, `tests/test_relacje.py`. Na żywo przeciw serwerowi 9.0.0: TOFU tak/nie, brak promptu, znany węzeł, pin dobry/zły, zmieniony klucz, sesja lore przez RPC, Zespół push/sync/pull, okno zaufania przy `run_lore_editor.py --rpc`.

### Upgrade u pisarza
```powershell
pip install -U -e C:\Users\drwis\lore-editor   # cynober-db 9.0.0 z GitHuba (pyproject.toml)
python run_lore_editor.py --rpc --host ADRES   # pierwszy raz: potwierdź odcisk serwera
```

## 0.7.9

### Silnik
- Wymaganie **cynober-db ≥ 8.2.5** (hotfix `cynober_paths` w wheel; **8.2.4 z PyPI psuło** `import cynober_worlds` / lokalny lore / serwer).
- Kompatybilność z torami 8.2.4 silnika (gdy pakiet ≥8.2.5): HSL1 (szyfrowane link/cap), auth scrypt+lockout, reconnect klienta, NativeStore hydrate przez `bind`, Mazur opcjonalnie.
- `read_kafd_vfs_meta`: nierozpoznany blob → komunikat „uszkodzony” (czytelniej dla pisarza).
- Docs/pomoc/README/EN/F1: bump wymagań z 8.2.2 → **8.2.5**.
- Smoke: `scripts/dev/smoke_gui_825.py` (LoreStore + okno EditorWindow).

### Release / standalone
- Rebuild Nuitka → `dist/LoreEditor-0.7.9-win64.zip` (zastępuje artefakt 0.7.5).
- `scripts/build_nuitka.ps1` / `install_writer.ps1`: pin `cynober-db>=8.2.5`.
- Checklista: [docs/RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md).

### Upgrade u pisarza
```powershell
pip install -U -e C:\Users\drwis\lore-editor   # albo pip z wheel 0.7.9
python run_lore_editor.py
```
**Standalone (bez Pythona):** `.\scripts\build_nuitka.ps1` potem `.\scripts\install_standalone.ps1`  
albo rozpakuj `dist\LoreEditor-0.7.9-win64.zip`.

*(Od 0.8.0 silnik instaluje się wyłącznie z GitHuba — dawne polecenia `pip install cynober-db` z PyPI usunięte; projekt na PyPI jest poza kontrolą autora.)*

## 0.7.8

### Kierunek (docs)
- [GAME_STUDIO.md](GAME_STUDIO.md) v0.2 — generator z opisu własnego lore; silnik = KarmazynOs + substrat.
- Projekcja Play / ujęcie: sibling repo `lore-game` (nie trzecie Studio).

### Porządek (uczciwość)
- RPC `lista_mediow`: błąd tunelu/serwera nie udaje pustej listy.
- `_resolve_media_atom_id` nie zmyśla `m_{encja}_{rola}` gdy listy nie ma.
- `session_info` legacy nie zgłasza `connected: True` bez gniazda.
- `_run_line`: `status=error` zawsze wyjątek (nie „brak wyników”).
- Historia: zepsuty/brakujący manifest odtwarzany z `snapshots/`.
- Odczyt: brak pliku to OSError, nie „plik binarny”.
- Zmiana katalogu: błąd przywrócenia poprzedniego projektu nie jest połykany.
- Zapis karty: `end-1c` zamiast `tk.END` (nie dopisuje dodatkowego `\\n` przy każdym Ctrl+S).
- `write_text`: `errors=strict` — nie zamienia cicho znaków na `?`.
- Uszkodzony JSON (sesja, locale, typografia, słownik pisowni): kwarantanna `*.bak`, nie nadpisanie.
- `parse_stany`: zły JSON to wyjątek, nie puste stany.
- Mapa lore: błąd otwarcia rozdziału nie udaje pustego grafu.
- Historia strict: nieudane usunięcie sieroty to błąd, nie „pełny restore”.
- `read_kafd_vfs_meta`: `store_stats.error` to wyjątek, nie pusta meta.
- `world_meta_from_disk`: zepsuty sidecar → `*.bak`; bez fallbacku błąd .kafd nie jest ukrywany.
- `sync_atom_id_counter`: jak API i fallback padną — wyjątek, nie cichy licznik.
- AstraEdit: zapis anulowany/nieudany nie flushuje lore; błąd lore po zapisie jest widoczny; menu Lore nie znika po cichu.
- Loader AstraEdit: „Brak AstraEdit” zawiera przyczyny nieudanego importu.
- Lista przy rozdziale: zepsuty podgląd = typ „błąd” + komunikat, nie „?”.
- Po restore: nieczytelna karta to ostrzeżenie, nie pominięcie.
- Pomoc F1: przy locale EN nie spada na PL tytuł (crash `index`).
- `help_topics`: tylko `ImportError` na i18n — inne błędy nie są chowane.
- Paczka locale z pustym/zepsutym `ui.json` nie rejestruje się jako język.
- Entry-point locale: `warnings.warn`, nie ciche `continue`.
- Jawny profil RPC (`--profile`) + błąd configu = wyjątek, nie puste creds.
- `scripts/dev`: `ROOT` to repo, nie `scripts/` (audyt nie udaje braku `.kafd`).
- SJP: pliki są, a hunspell nie wstał → „SJP.PL nie wczytany”, nie „brak słownika”.

### Media — menu i panel
- **Menu „Media”** na belce: dodaj zdjęcie / muzykę / film / dowolny plik, podgląd, lista, eksport.
- Duplikaty w **Lore** + skróty: `Ctrl+Shift+I` (obraz), `Ctrl+Shift+U` (audio), `Ctrl+Shift+M` (wideo).
- Panel Lore: ramka **Media** z przyciskami +Zdjęcie / +Dźwięk / +Film.
- F1: temat **Media (zdjęcia, dźwięk, film)** · pełny **EN** (`locales/en/help.json` + ui).
- README / README_EN zaktualizowane.

### Media — naprawy backendu
- **Nuitka / wheel:** `karmazyn_media*` + `cynober_media_rpc` + PIL w buildzie; `pyproject` cynober-db eksportuje preview/canvas.
- **Lazy load:** atomy `media` / `media_seg` nie są zwijane; T mediów ≥ T_HOT.
- **Restore bąbli:** bindings z `metadata.v.bindings` (nie tylko top-level).
- **GUI:** filetypes z spacjami (Windows Tk); dirty rejestru po `dodaj_media`.
- **Weryfikacja:** `tests/test_media_lore_store.py`, `scripts/dev/verify_media_pipeline.py` (`--rpc` opcjonalnie).

## 0.7.6

### Grafiki / media (teraz)
- **Lokalnie:** Dołącz plik → atom w bąblu postaci; lista + podgląd (płótno / player).
- **RPC:** `put_media` / `get_media` (KAFS); **`MEDIA LIST "encja"`** na serwerze → `lista_mediow` nie jest pusta.
- Auto-postaci przy dołączaniu; check `kafs_enabled` przed uploadem.

### Sieć (cynober-db 8.2+)
- **RPC** — czytelne błędy połączenia (HSS/HSL); ostrzeżenie bez **kafs-stream**.
- **RpcLoreBackend.client** + `session_info()`.
- Zależność: `cynober-db>=8.2.5` (od 0.7.9; wcześniej 8.2.2+).

## 0.7.5

### Naprawy i hardening
- **ROZWIŃ** — lokalny unfold przez `unfold_runtime` (wcześniej martwa składnia `ROZWIJ` w silniku); na RPC mapowane do `ROZWIJ` (cynober-server).
- **Historia** — pełne przywrócenie (`strict=True`): usuwa rozdziały `.txt`/`.md` spoza snapshota; `strict=False` = merge.
- **RPC / Zespół** — host poza 127.0.0.1 wymaga user+token (fail-fast); `LORE_RPC_ALLOW_ANON=1`, `LORE_RPC_REQUIRE_AUTH=1`.
- **Panel Zespół** — pola User/Token; ostrzeżenie przy syncu na zdalny host (zaufana sieć LAN).
- **Zapis** — partial (tekst OK, lore nie) → nie udaje pełnego sukcesu; autosave jak ręczny zapis.
- **Zamykanie** — dialog lore: tak / nie / anuluj.

### Docs i release
- README (PL/EN), F1 (sieć, historia), `docs/PLUGINY_*` / `LANGUAGE_PLUGINS`.
- Build: `scripts/build_nuitka.ps1` → `dist/LoreEditor-0.7.5-win64.zip` (+ exe).

### Testy
- 104 unittestów (ROZWIŃ, strict/merge restore, auth remote/loopback).

## 0.7.4

- Locale packs PL / EN / plugin `tlh`
- RPC login (`--rpc-user` / `LORE_RPC_*`)
- Safe close bez fałszywego flush
- Dirty-on-read naprawy; izolacja projektów
- Autosave: raport błędów

## 0.7.3 i wcześniej

- Panel lore, temporal, zapytania, historia, spellcheck SJP, standalone Nuitka, katalog pracy `dokumenty/lore`.
