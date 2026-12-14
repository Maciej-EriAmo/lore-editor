"""
Panel lore dla edytora — Tkinter, bez KarminQL.
"""

from __future__ import annotations

import io
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Callable, Optional

from lore.backend import _is_loopback_host
from lore.graph_view import open_graph_window
from lore.i18n import t
from lore.store import LoreStore
from lore.theme import style_listbox, style_text
from lore.trust_dialog import tk_trust_prompt
from lore.types import (
    POLE_NOTATKA,
    POLE_OPIS,
    POLE_STANY,
    POLE_TEKST,
    POLE_ŹRÓDŁO,
    REL_KOLIGUJE,
    RELACJE_LORE,
    TypLore,
)

_POLA_EDYCJI: dict[str, tuple[str, ...]] = {
    TypLore.POSTAĆ.value: (POLE_NOTATKA, POLE_OPIS),
    TypLore.WPŁYW.value: (POLE_NOTATKA, POLE_ŹRÓDŁO),
    TypLore.POMYSŁ.value: (POLE_TEKST, POLE_ŹRÓDŁO),
    TypLore.DOKUMENT.value: (POLE_OPIS,),
    TypLore.MIEJSCE.value: (POLE_NOTATKA, POLE_OPIS),
    TypLore.SCENA.value: (POLE_NOTATKA, POLE_OPIS),
    TypLore.INNE.value: (POLE_NOTATKA, POLE_OPIS, POLE_TEKST),
}


def _okno_modalne(parent: tk.Misc, tytul: str) -> tk.Toplevel:
    dlg = tk.Toplevel(parent)
    dlg.title(tytul)
    dlg.transient(parent.winfo_toplevel())
    dlg.resizable(False, False)
    return dlg


def _wybierz_relacje(
    parent: tk.Misc,
    *,
    tytul: str,
    cele: list[str],
    relacje: list[str],
    domyslna: str,
) -> Optional[tuple[str, str]]:
    """Dialog „Połącz z…”: cel (lista wpisów, można wpisać) + relacja (tylko z listy)."""
    dlg = _okno_modalne(parent, tytul)
    frm = ttk.Frame(dlg, padding=10)
    frm.pack(fill="both", expand=True)
    cel_var = tk.StringVar()
    rel_var = tk.StringVar(value=domyslna if domyslna in relacje else relacje[0])
    ttk.Label(frm, text=t("panel.connect_target")).grid(row=0, column=0, sticky="w", pady=2)
    cel_box = ttk.Combobox(frm, textvariable=cel_var, values=cele, width=32)
    cel_box.grid(row=0, column=1, sticky="ew", pady=2)
    ttk.Label(frm, text=t("panel.connect_relation")).grid(row=1, column=0, sticky="w", pady=2)
    ttk.Combobox(
        frm, textvariable=rel_var, values=relacje, state="readonly", width=32
    ).grid(row=1, column=1, sticky="ew", pady=2)
    wynik: list[tuple[str, str]] = []

    def ok(_e: Any = None) -> None:
        cel = cel_var.get().strip()
        if not cel:
            cel_box.focus_set()
            return
        wynik.append((cel, rel_var.get()))
        dlg.destroy()

    btns = ttk.Frame(frm)
    btns.grid(row=2, column=0, columnspan=2, sticky="e", pady=(8, 0))
    ttk.Button(btns, text="OK", command=ok).pack(side="left", padx=2)
    ttk.Button(btns, text=t("dialog.cancel"), command=dlg.destroy).pack(side="left", padx=2)
    dlg.bind("<Return>", ok)
    dlg.bind("<Escape>", lambda _e: dlg.destroy())
    cel_box.focus_set()
    dlg.grab_set()
    dlg.wait_window()
    return wynik[0] if wynik else None


def _wybierz_z_listy(parent: tk.Misc, tytul: str, pozycje: list[str]) -> Optional[int]:
    """Dialog „Rozłącz…”: wybór jednej relacji z listy."""
    dlg = _okno_modalne(parent, tytul)
    frm = ttk.Frame(dlg, padding=10)
    frm.pack(fill="both", expand=True)
    lb = tk.Listbox(frm, height=min(12, max(3, len(pozycje))), width=56)
    style_listbox(lb)
    for p in pozycje:
        lb.insert(tk.END, p)
    lb.selection_set(0)
    lb.pack(fill="both", expand=True)
    wynik: list[int] = []

    def ok(_e: Any = None) -> None:
        sel = lb.curselection()
        if sel:
            wynik.append(int(sel[0]))
            dlg.destroy()

    btns = ttk.Frame(frm)
    btns.pack(anchor="e", pady=(8, 0))
    ttk.Button(btns, text="OK", command=ok).pack(side="left", padx=2)
    ttk.Button(btns, text=t("dialog.cancel"), command=dlg.destroy).pack(side="left", padx=2)
    lb.bind("<Double-Button-1>", ok)
    dlg.bind("<Return>", ok)
    dlg.bind("<Escape>", lambda _e: dlg.destroy())
    lb.focus_set()
    dlg.grab_set()
    dlg.wait_window()
    return wynik[0] if wynik else None


def pola_do_edycji(typ: str) -> tuple[str, ...]:
    """Pola lore edytowalne w panelu — zależne od typu wpisu."""
    return _POLA_EDYCJI.get(typ, _POLA_EDYCJI[TypLore.INNE.value])


_RODZAJE_MEDIÓW = ("media", "media_stream", "media_stream_head")
_PODGLAD_PX = 220


def rekord_mediow(value: Any) -> bool:
    """True, gdy wartość z POKAŻ to metadane atomu grafiki, nie tekst postaci."""
    return isinstance(value, dict) and value.get("kind") in _RODZAJE_MEDIÓW


def miniatura_z_bajtow(data: bytes, mime: str = "") -> Optional[tk.PhotoImage]:
    """Miniatura do karty postaci. None, gdy bajty nie są obrazem."""
    if not data:
        return None
    low = (mime or "").lower()
    if low and not low.startswith("image/"):
        return None
    try:
        from PIL import Image, ImageTk

        image = Image.open(io.BytesIO(data))
        image.thumbnail((_PODGLAD_PX, _PODGLAD_PX))
        return ImageTk.PhotoImage(image)
    except Exception:
        if not (low in ("image/png", "image/gif", "") or data[:8] == b"\x89PNG\r\n\x1a\n"):
            return None
        try:
            photo = tk.PhotoImage(data=data)
        except tk.TclError:
            return None
        w, h = photo.width(), photo.height()
        factor = max(1, (max(w, h) + _PODGLAD_PX - 1) // _PODGLAD_PX)
        if factor > 1:
            photo = photo.subsample(factor, factor)
        return photo


class _EditEntityDialog(tk.Toplevel):
    """Okno edycji notatki, opisu, tekstu pomysłu itd."""

    def __init__(
        self,
        parent: LorePanel,
        lore: LoreStore,
        name: str,
        typ: str,
        fields: tuple[str, ...],
        data: dict,
    ) -> None:
        super().__init__(parent)
        self._panel = parent
        self._lore = lore
        self._name = name
        self._fields = fields
        self._widgets: dict[str, tk.Text] = {}

        self.title(t("dialog.edit", name=name))
        self.transient(parent.winfo_toplevel())
        self.resizable(True, True)
        self.minsize(320, 240)

        hdr = ttk.Frame(self, padding=8)
        hdr.pack(fill="x")
        ttk.Label(hdr, text=name, style="Head.TLabel").pack(anchor="w")
        ttk.Label(hdr, text=typ, style="Dim.TLabel").pack(anchor="w")

        body = ttk.Frame(self, padding=(8, 0))
        body.pack(fill="both", expand=True)

        for field in fields:
            block = ttk.Frame(body)
            block.pack(fill="x", pady=(0, 8))
            ttk.Label(block, text=field).pack(anchor="w")
            height = 5 if field in (POLE_TEKST, POLE_OPIS, POLE_NOTATKA) else 2
            txt = tk.Text(block, height=height, wrap="word")
            style_text(txt, height=height)
            txt.pack(fill="x", expand=True)
            val = data.get(field)
            if val is not None and val != "":
                txt.insert("1.0", str(val))
            self._widgets[field] = txt

        btns = ttk.Frame(self, padding=8)
        btns.pack(fill="x")
        ttk.Button(btns, text=t("dialog.save"), command=self._save).pack(side="right", padx=(4, 0))
        ttk.Button(btns, text=t("dialog.cancel"), command=self.destroy).pack(side="right")

        self.bind("<Escape>", lambda _e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.grab_set()
        if self._widgets:
            next(iter(self._widgets.values())).focus_set()

    def _save(self) -> None:
        try:
            for field, widget in self._widgets.items():
                value = widget.get("1.0", "end-1c").strip()
                self._lore.ustaw(self._name, field, value)
            self._lore.zapisz()
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)
            return
        self.destroy()
        self._panel._po_edycji_wpisu(self._name)


class LorePanel(ttk.Frame):
    """Boczny panel do osadzenia w AstraEdit lub standalone."""

    def __init__(
        self,
        parent,
        lore: LoreStore,
        *,
        get_current_file: Optional[Callable[[], str]] = None,
        on_open_entity: Optional[Callable[[str], None]] = None,
        **kwargs,
    ):
        super().__init__(parent, padding=4, **kwargs)
        self._lore = lore
        self._get_file = get_current_file or (lambda: "")
        self._on_open = on_open_entity

        self._proj_name_var = tk.StringVar(value=self._lore.nazwa_projektu())
        self._proj_folder_var = tk.StringVar(value=self._format_folder(self._lore.katalog_projektu()))

        self._build_ui()
        self.odswiez()

    @staticmethod
    def _format_folder(path) -> str:
        folder = str(path)
        if len(folder) > 42:
            return "…" + folder[-39:]
        return folder

    def set_lore(self, lore: LoreStore) -> None:
        """Podmień store po zmianie katalogu projektu z GUI."""
        self._lore = lore
        self._proj_name_var.set(lore.nazwa_projektu())
        self._proj_folder_var.set(self._format_folder(lore.katalog_projektu()))
        self.odswiez()

    def _build_ui(self) -> None:
        hdr = ttk.Frame(self)
        hdr.pack(fill="x", pady=(0, 6))
        ttk.Label(hdr, text=t("menu.lore"), style="Head.TLabel").pack(anchor="w")
        ttk.Label(
            hdr,
            textvariable=self._proj_name_var,
            style="Dim.TLabel",
        ).pack(anchor="w")
        ttk.Label(hdr, textvariable=self._proj_folder_var, style="Dim.TLabel").pack(anchor="w")

        add = ttk.LabelFrame(self, text=t("panel.add"), padding=4)
        add.pack(fill="x", pady=(0, 6))
        row = ttk.Frame(add)
        row.pack(fill="x")
        ttk.Button(row, text=t("panel.add_character"), command=self._dlg_postac).pack(
            side="left", expand=True, fill="x", padx=1
        )
        ttk.Button(row, text=t("panel.add_idea"), command=self._dlg_pomysl).pack(
            side="left", expand=True, fill="x", padx=1
        )
        ttk.Button(row, text=t("panel.add_influence"), command=self._dlg_wplyw).pack(
            side="left", expand=True, fill="x", padx=1
        )

        self._notebook = ttk.Notebook(self)
        self._notebook.pack(fill="both", expand=True)

        tab_lore = ttk.Frame(self._notebook, padding=2)
        self._notebook.add(tab_lore, text=t("panel.tab_chapter"))

        ttk.Label(tab_lore, text=t("panel.linked_to_file"), style="Dim.TLabel").pack(
            anchor="w", pady=(0, 4)
        )

        list_frame = ttk.Frame(tab_lore)
        list_frame.pack(fill="both", expand=True)
        self._list = tk.Listbox(list_frame, height=10)
        style_listbox(self._list)
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self._list.yview)
        self._list.configure(yscrollcommand=scroll.set)
        self._list.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self._list.bind("<Double-Button-1>", self._on_double_click)
        self._list.bind("<<ListboxSelect>>", self._on_select)
        self._list.bind("<Delete>", lambda _e: self._usun_wpis())

        act = ttk.Frame(tab_lore)
        act.pack(fill="x", pady=6)
        ttk.Button(act, text=t("panel.link_chapter"), command=self._powiaz).pack(fill="x", pady=1)
        ttk.Button(act, text=t("panel.link_other"), command=self._dlg_powiaz).pack(fill="x", pady=1)
        ttk.Button(act, text=t("panel.connect"), command=self._dlg_polacz).pack(fill="x", pady=1)
        ttk.Button(act, text=t("panel.disconnect"), command=self._dlg_rozlacz).pack(fill="x", pady=1)
        ttk.Button(act, text=t("panel.unlink"), command=self._odlacz).pack(fill="x", pady=1)
        ttk.Button(act, text=t("panel.edit_entry"), command=self._dlg_edytuj).pack(fill="x", pady=1)
        ttk.Button(act, text=t("panel.delete_entry"), command=self._usun_wpis).pack(fill="x", pady=1)

        media_box = ttk.LabelFrame(tab_lore, text=t("panel.media_box"), padding=4)
        media_box.pack(fill="x", pady=(0, 6))
        mrow = ttk.Frame(media_box)
        mrow.pack(fill="x")
        ttk.Button(
            mrow, text=t("panel.attach_image"), command=lambda: self.attach_media("image")
        ).pack(side="left", expand=True, fill="x", padx=1)
        ttk.Button(
            mrow, text=t("panel.attach_audio"), command=lambda: self.attach_media("audio")
        ).pack(side="left", expand=True, fill="x", padx=1)
        ttk.Button(
            mrow, text=t("panel.attach_video"), command=lambda: self.attach_media("video")
        ).pack(side="left", expand=True, fill="x", padx=1)
        ttk.Button(
            media_box, text=t("panel.attach_media"), command=lambda: self.attach_media("any")
        ).pack(fill="x", pady=(4, 1))
        ttk.Button(
            media_box, text=t("panel.preview_media"), command=self.preview_media
        ).pack(fill="x", pady=1)
        ttk.Button(
            media_box, text=t("media.list"), command=self.list_media
        ).pack(fill="x", pady=1)
        ttk.Button(
            media_box, text=t("media.export"), command=self.export_media
        ).pack(fill="x", pady=1)
        ttk.Button(act, text=t("panel.map"), command=self._mapa).pack(fill="x", pady=1)
        ttk.Button(act, text=t("panel.refresh"), command=self.odswiez).pack(fill="x", pady=1)

        self._detail = tk.Text(tab_lore, height=5)
        style_text(self._detail, height=5)
        self._detail.pack(fill="x", pady=(4, 0))
        self._detail.configure(state="disabled")
        self._media_preview = ttk.Frame(tab_lore)
        self._media_preview.pack(fill="x", pady=(2, 0))
        self._detail_photos: list[tk.PhotoImage] = []

        tab_search = ttk.Frame(self._notebook, padding=4)
        self._notebook.add(tab_search, text=t("panel.tab_search"))
        sf = ttk.Frame(tab_search)
        sf.pack(fill="x", pady=4)
        self._search_var = tk.StringVar()
        ttk.Entry(sf, textvariable=self._search_var).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(sf, text=t("panel.search_btn"), command=self._szukaj).pack(side="left")
        ttk.Label(
            tab_search,
            text=t("panel.search_hint"),
            style="Dim.TLabel",
            wraplength=240,
        ).pack(anchor="w", pady=8)

        if self._lore.tryb_lokalny():
            tab_team = ttk.Frame(self._notebook, padding=4)
            self._notebook.add(tab_team, text=t("panel.tab_team"))
            ttk.Label(
                tab_team,
                text=t("panel.team_hint"),
                style="Dim.TLabel",
                wraplength=240,
            ).pack(anchor="w", pady=(0, 8))
            team_row = ttk.Frame(tab_team)
            team_row.pack(fill="x", pady=2)
            self._host_var = tk.StringVar(value="127.0.0.1")
            self._port_var = tk.StringVar(value="8080")
            ttk.Label(team_row, text="Host").pack(side="left")
            ttk.Entry(team_row, textvariable=self._host_var, width=12).pack(side="left", fill="x", expand=True, padx=4)
            ttk.Label(team_row, text=":").pack(side="left")
            ttk.Entry(team_row, textvariable=self._port_var, width=5).pack(side="left", padx=2)
            cred_row = ttk.Frame(tab_team)
            cred_row.pack(fill="x", pady=2)
            self._rpc_user_var = tk.StringVar(value=os.environ.get("LORE_RPC_USER", ""))
            self._rpc_token_var = tk.StringVar(value=os.environ.get("LORE_RPC_TOKEN", ""))
            ttk.Label(cred_row, text="User").pack(side="left")
            ttk.Entry(cred_row, textvariable=self._rpc_user_var, width=8).pack(
                side="left", padx=2
            )
            ttk.Label(cred_row, text="Token").pack(side="left")
            ttk.Entry(cred_row, textvariable=self._rpc_token_var, width=10, show="*").pack(
                side="left", fill="x", expand=True, padx=2
            )
            ttk.Label(
                tab_team,
                text="Host poza 127.0.0.1 wymaga user+token (lub LORE_RPC_*).",
                style="Dim.TLabel",
                wraplength=240,
            ).pack(anchor="w", pady=(0, 4))
            ttk.Button(tab_team, text=t("panel.push"), command=self._sync_wyslij).pack(fill="x", pady=3)
            ttk.Button(tab_team, text=t("panel.pull"), command=self._sync_pobierz).pack(fill="x", pady=3)
            ttk.Button(tab_team, text=t("panel.sync"), command=self._sync_auto).pack(fill="x", pady=3)
        else:
            self._host_var = tk.StringVar()
            self._port_var = tk.StringVar()
            self._rpc_user_var = tk.StringVar()
            self._rpc_token_var = tk.StringVar()

    def _sciezka_rozdzialu(self) -> str:
        path = self._get_file()
        if not path:
            raise ValueError(t("panel.open_chapter_first"))
        return path

    def odswiez(self) -> None:
        self._notebook.select(0)
        path = self._get_file()
        if path:
            try:
                self._lore.otworz_dokument(path)
            except Exception as e:
                self._set_detail(f"Błąd otwarcia dokumentu: {e}")
                return
        self._list.delete(0, tk.END)
        try:
            items = self._lore.lore_przy_dokumencie(path or None)
        except Exception as e:
            items = []
            self._set_detail(f"Błąd: {e}")
        for it in items:
            typ = it.get("typ", "?")
            temp = it.get("temperatura") or ""
            badge = f"[{temp[:4]}] " if temp else ""
            self._list.insert(tk.END, f"  {badge}{typ:<8}  {it['nazwa']}")
        self._items = items
        if items and not self._list.curselection():
            self._list.selection_set(0)
            self._on_select()

    def _selected_name(self) -> Optional[str]:
        sel = self._list.curselection()
        if not sel:
            return None
        idx = int(sel[0])
        if idx < len(getattr(self, "_items", [])):
            return self._items[idx]["nazwa"]
        return None

    def _on_select(self, _event=None) -> None:
        name = self._selected_name()
        if not name:
            return
        try:
            as_of = self._lore.dokument_biezacy(self._get_file() or None)
            data = self._lore.podglad(name, as_of=as_of)
            ctx = data.get("_as_of", "")
            temp = data.get("_temperatura", "")
            hdr = f"【{name}】"
            if ctx:
                hdr += f"  ·  rozdział: {ctx}"
            if temp:
                hdr += f"  ·  {temp}"
            lines = [hdr]
            for k, v in sorted(data.items()):
                if k.startswith("_") or k in ("BĄBEL", POLE_STANY) or v in (None, ""):
                    continue
                if rekord_mediow(v):
                    continue
                lines.append(f"{k}: {v}")
            images: list[tuple[str, tk.PhotoImage]] = []
            try:
                media = self._lore.lista_mediow(name)
                if media:
                    lines.append("— media —")
                    for m in media:
                        role = str(m.get("binding") or "")
                        mime = str(m.get("mime") or "")
                        lines.append(
                            f"  · {role}: {mime} ({m.get('size')} B)"
                        )
                        if mime.lower().startswith("image/") and role:
                            try:
                                raw, got_mime = self._lore.odczyt_media(name, role)
                            except Exception:
                                continue
                            photo = miniatura_z_bajtow(raw, got_mime or mime)
                            if photo is not None:
                                images.append((role, photo))
            except Exception as e:
                lines.append(f"— media: {e}")
            self._set_detail("\n".join(lines), images)
        except Exception as e:
            self._set_detail(str(e))

    def _on_double_click(self, _event=None) -> None:
        name = self._selected_name()
        if not name:
            return
        if self._on_open:
            self._on_open(name)
        else:
            self._dlg_edytuj()

    def _set_detail(
        self,
        text: str,
        images: Optional[list[tuple[str, tk.PhotoImage]]] = None,
    ) -> None:
        self._detail.configure(state="normal")
        self._detail.delete("1.0", tk.END)
        self._detail.insert("1.0", text)
        self._detail.configure(state="disabled")
        for child in self._media_preview.winfo_children():
            child.destroy()
        # Referencja musi żyć: Tk kasuje obraz, gdy zniknie ostatni Pythonowy uchwyt.
        self._detail_photos = []
        for role, photo in images or []:
            self._detail_photos.append(photo)
            ttk.Label(
                self._media_preview,
                image=photo,
                text=role,
                compound="top",
            ).pack(anchor="w", pady=2)

    def _dlg_postac(self) -> None:
        nazwa = simpledialog.askstring("Postać", "Imię / nazwa postaci:", parent=self)
        if not nazwa:
            return
        notatka = simpledialog.askstring("Postać", "Krótka notatka (opcjonalnie):", parent=self) or ""
        try:
            encja = self._lore.dodaj_postac(nazwa, notatka=notatka)
            try:
                path = self._sciezka_rozdzialu()
                self._lore.powiaz_z_dokumentem(encja, path)
            except ValueError:
                pass
            self._lore.zapisz()
            self.odswiez()
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)

    def _dlg_pomysl(self) -> None:
        tekst = simpledialog.askstring("Pomysł", "Zapisz myśl / pomysł:", parent=self)
        if not tekst:
            return
        try:
            path = None
            try:
                path = self._sciezka_rozdzialu()
            except ValueError:
                pass
            self._lore.wklej_pomysl_do_dokumentu(tekst, sciezka_pliku=path)
            self._lore.zapisz()
            self.odswiez()
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)

    def _dlg_wplyw(self) -> None:
        nazwa = simpledialog.askstring("Wpływ", "Np. Tolkien, Mit grecki…:", parent=self)
        if not nazwa:
            return
        notatka = simpledialog.askstring("Wpływ", "Co Cię inspirowało?", parent=self) or ""
        try:
            encja = self._lore.dodaj_wplyw(nazwa, notatka=notatka)
            try:
                path = self._sciezka_rozdzialu()
                self._lore.powiaz_z_dokumentem(encja, path, relacja="inspiruje")
            except ValueError:
                pass
            self._lore.zapisz()
            self.odswiez()
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)

    def _powiaz_wpis(self, name: str, *, relacja: str = "występuje w") -> None:
        path = self._sciezka_rozdzialu()
        self._lore.powiaz_z_dokumentem(name, path, relacja=relacja)
        self._lore.zapisz()
        self.odswiez()

    def _powiaz(self) -> None:
        name = self._selected_name()
        if not name:
            self._dlg_powiaz()
            return
        try:
            self._powiaz_wpis(name)
        except ValueError as e:
            messagebox.showinfo("Lore", str(e), parent=self)
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)

    def _dlg_powiaz(self) -> None:
        try:
            path = self._sciezka_rozdzialu()
        except ValueError as e:
            messagebox.showinfo("Lore", str(e), parent=self)
            return
        name = simpledialog.askstring(
            "Powiąż z rozdziałem",
            "Nazwa istniejącego wpisu lore (postać, pomysł, wpływ…):",
            parent=self,
        )
        if not name:
            return
        try:
            self._lore.powiaz_z_dokumentem(name.strip(), path)
            self._lore.zapisz()
            self.odswiez()
            messagebox.showinfo("Lore", f"Powiązano „{name.strip()}” z rozdziałem.", parent=self)
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)

    def _dlg_edytuj(self) -> None:
        name = self._selected_name()
        if not name:
            messagebox.showinfo(t("menu.lore"), t("panel.select_to_edit"), parent=self)
            return
        try:
            as_of = self._lore.dokument_biezacy(self._get_file() or None)
            data = self._lore.podglad(name, as_of=as_of)
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)
            return
        typ = str(data.get("Typ") or TypLore.INNE.value)
        fields = pola_do_edycji(typ)
        _EditEntityDialog(self, self._lore, name, typ, fields, data)

    # ── Media API (menu główne + panel) ───────────────────────────────────

    def _media_filetypes(self, kind: str) -> list[tuple[str, str]]:
        """Windows Tk: spacje między maskami (nie średniki)."""
        kind = (kind or "any").lower()
        images = (t("media.ft_images"), "*.png *.jpg *.jpeg *.gif *.webp *.bmp *.tif *.tiff")
        audio = (t("media.ft_audio"), "*.wav *.mp3 *.ogg *.flac *.m4a *.aac")
        video = (t("media.ft_video"), "*.mp4 *.webm *.mkv *.avi *.mov")
        all_f = (t("media.ft_all"), "*.*")
        if kind in ("image", "photo", "grafika", "zdjecie", "zdjęcie"):
            return [images, all_f]
        if kind in ("audio", "music", "sound", "muzyka", "dzwiek", "dźwięk"):
            return [audio, all_f]
        if kind in ("video", "film", "klip"):
            return [video, all_f]
        return [images, audio, video, all_f]

    def _media_role_defaults(self, kind: str) -> tuple[str, str]:
        """(prompt_key, default_role)."""
        kind = (kind or "any").lower()
        if kind in ("image", "photo", "grafika", "zdjecie", "zdjęcie"):
            return "media.role_image", "portret"
        if kind in ("audio", "music", "sound", "muzyka", "dzwiek", "dźwięk"):
            return "media.role_audio", "glos"
        if kind in ("video", "film", "klip"):
            return "media.role_video", "klip"
        return "media.role_any", "portret"

    def attach_media(self, kind: str = "any") -> None:
        """Dołącz zdjęcie / dźwięk / film (lub dowolny plik) do wybranego wpisu."""
        name = self._selected_name()
        if not name:
            messagebox.showinfo(
                t("menu.media"),
                t("media.hint_select") + "\n\n" + t("panel.select_entry"),
                parent=self,
            )
            return
        prompt_key, default_role = self._media_role_defaults(kind)
        title = {
            "image": t("media.attach_image"),
            "photo": t("media.attach_image"),
            "audio": t("media.attach_audio"),
            "music": t("media.attach_audio"),
            "video": t("media.attach_video"),
            "film": t("media.attach_video"),
        }.get((kind or "any").lower(), t("media.attach_any"))
        path = filedialog.askopenfilename(
            parent=self,
            title=title,
            filetypes=self._media_filetypes(kind),
        )
        if not path:
            return
        role = simpledialog.askstring(
            title,
            t(prompt_key),
            initialvalue=default_role,
            parent=self,
        )
        if role is None:
            return
        role = (role or default_role).strip() or default_role
        try:
            info = self._lore.dodaj_media(name, role, path)
            self._lore.zapisz()
            self.odswiez()
            self._on_select()
            messagebox.showinfo(
                t("menu.media"),
                t(
                    "panel.media_attached",
                    role=info.get("binding", role),
                    size=info.get("size", 0),
                    mime=info.get("mime", ""),
                ),
                parent=self,
            )
        except Exception as e:
            messagebox.showerror(t("menu.media"), str(e), parent=self)

    def preview_media(self) -> None:
        """Podgląd grafiki / odtwarzanie a/v dla wybranego wpisu."""
        name = self._selected_name()
        if not name:
            messagebox.showinfo(
                t("menu.media"),
                t("media.hint_select"),
                parent=self,
            )
            return
        try:
            media = self._lore.lista_mediow(name)
        except Exception as e:
            messagebox.showerror(t("menu.media"), str(e), parent=self)
            return
        role = "portret"
        if media:
            if len(media) == 1:
                role = media[0].get("binding") or "portret"
            else:
                roles = ", ".join(m.get("binding") or "?" for m in media)
                role = simpledialog.askstring(
                    t("media.preview"),
                    t("panel.media_role_prompt") + f"\n({roles})",
                    initialvalue=media[0].get("binding") or "portret",
                    parent=self,
                )
                if role is None:
                    return
                role = (role or "portret").strip() or "portret"
        else:
            messagebox.showinfo(
                t("menu.media"),
                t("media.none", name=name),
                parent=self,
            )
            return
        try:
            res = self._lore.podglad_media(name, role, parent=self.winfo_toplevel())
            if not res.get("ok"):
                messagebox.showwarning(
                    t("menu.media"),
                    res.get("message") or t("panel.preview_failed"),
                    parent=self,
                )
        except Exception as e:
            messagebox.showerror(t("menu.media"), str(e), parent=self)

    def list_media(self) -> None:
        """Pokaż listę bindingów mediów wybranego wpisu."""
        name = self._selected_name()
        if not name:
            messagebox.showinfo(t("menu.media"), t("media.hint_select"), parent=self)
            return
        try:
            media = self._lore.lista_mediow(name)
        except Exception as e:
            messagebox.showerror(t("menu.media"), str(e), parent=self)
            return
        if not media:
            messagebox.showinfo(
                t("menu.media"), t("media.none", name=name), parent=self
            )
            return
        lines = [t("media.list_title", name=name), ""]
        for m in media:
            lines.append(
                f"• {m.get('binding') or '?'}  ·  {m.get('mime') or '?'}  ·  "
                f"{int(m.get('size') or 0)} B  ·  id={m.get('atom_id') or '?'}"
            )
        messagebox.showinfo(t("menu.media"), "\n".join(lines), parent=self)

    def export_media(self) -> None:
        """Eksport medium bindingu do pliku na dysku."""
        name = self._selected_name()
        if not name:
            messagebox.showinfo(t("menu.media"), t("media.hint_select"), parent=self)
            return
        try:
            media = self._lore.lista_mediow(name)
        except Exception as e:
            messagebox.showerror(t("menu.media"), str(e), parent=self)
            return
        if not media:
            messagebox.showinfo(
                t("menu.media"), t("media.none", name=name), parent=self
            )
            return
        if len(media) == 1:
            role = media[0].get("binding") or "portret"
        else:
            roles = ", ".join(m.get("binding") or "?" for m in media)
            role = simpledialog.askstring(
                t("media.export"),
                t("panel.media_role_prompt") + f"\n({roles})",
                initialvalue=media[0].get("binding") or "portret",
                parent=self,
            )
            if role is None:
                return
            role = (role or "portret").strip() or "portret"
        # domyślne rozszerzenie z mime
        mime = ""
        for m in media:
            if (m.get("binding") or "") == role:
                mime = str(m.get("mime") or "")
                break
        ext = ".bin"
        if "png" in mime:
            ext = ".png"
        elif "jpeg" in mime or "jpg" in mime:
            ext = ".jpg"
        elif "gif" in mime:
            ext = ".gif"
        elif "webp" in mime:
            ext = ".webp"
        elif "mp3" in mime:
            ext = ".mp3"
        elif "wav" in mime:
            ext = ".wav"
        elif "ogg" in mime:
            ext = ".ogg"
        elif "mp4" in mime:
            ext = ".mp4"
        elif "webm" in mime:
            ext = ".webm"
        path = filedialog.asksaveasfilename(
            parent=self,
            title=t("media.export_title"),
            defaultextension=ext,
            initialfile=f"{name}_{role}{ext}",
            filetypes=[
                (t("media.ft_all"), "*.*"),
                (t("media.ft_images"), "*.png *.jpg *.jpeg *.gif *.webp"),
                (t("media.ft_audio"), "*.mp3 *.wav *.ogg *.flac"),
                (t("media.ft_video"), "*.mp4 *.webm *.mkv"),
            ],
        )
        if not path:
            return
        try:
            n = self._lore.eksport_media(name, role, path)
            messagebox.showinfo(
                t("menu.media"),
                t("media.export_ok", path=path, size=n),
                parent=self,
            )
        except Exception as e:
            messagebox.showerror(t("menu.media"), str(e), parent=self)

    # aliasy starych nazw (gdyby coś wołało)
    def _dlg_media(self) -> None:
        self.attach_media("any")

    def _dlg_preview_media(self) -> None:
        self.preview_media()

    def _po_edycji_wpisu(self, name: str) -> None:
        """Odśwież listę i ponownie pokaż zaktualizowany podgląd."""
        self.odswiez()
        for idx, item in enumerate(getattr(self, "_items", [])):
            if item.get("nazwa") == name:
                self._list.selection_clear(0, tk.END)
                self._list.selection_set(idx)
                self._list.see(idx)
                break
        self._on_select()

    def _odlacz(self) -> None:
        name = self._selected_name()
        if not name:
            messagebox.showinfo(t("menu.lore"), t("panel.select_entry"), parent=self)
            return
        try:
            path = self._sciezka_rozdzialu()
            self._lore.odlacz_od_dokumentu(name, path)
            self._lore.zapisz()
            self.odswiez()
        except ValueError as e:
            messagebox.showinfo("Lore", str(e), parent=self)
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)

    def _usun_wpis(self) -> None:
        name = self._selected_name()
        if not name:
            messagebox.showinfo("Lore", "Wybierz element do usunięcia.", parent=self)
            return
        if not messagebox.askyesno(
            "Usuń wpis",
            f"Trwale usunąć „{name}” z projektu lore?\nTej operacji nie można cofnąć.",
            parent=self,
        ):
            return
        try:
            self._lore.usun_encje(name)
            self._lore.zapisz()
            self._set_detail("")
            self.odswiez()
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)

    def _dlg_polacz(self) -> None:
        a = self._selected_name()
        if not a:
            messagebox.showinfo("Lore", t("panel.select_first"), parent=self)
            return
        try:
            kandydaci = self._lore.wpisy_do_polaczenia(a)
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)
            return
        wynik = _wybierz_relacje(
            self,
            tytul=t("panel.connect_title", name=a),
            cele=kandydaci,
            relacje=RELACJE_LORE,
            domyslna=REL_KOLIGUJE,
        )
        if not wynik:
            return
        b, rel = wynik
        try:
            self._lore.polacz(a, b, rel)
            self._lore.zapisz()
            self.odswiez()
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)

    def _dlg_rozlacz(self) -> None:
        a = self._selected_name()
        if not a:
            messagebox.showinfo("Lore", t("panel.select_first"), parent=self)
            return
        try:
            relacje = self._lore.relacje(a)
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)
            return
        if not relacje:
            messagebox.showinfo("Lore", t("panel.no_relations", name=a), parent=self)
            return
        def nazwa(wpis: str, plik: str) -> str:
            return t("panel.chapter_ref", file=plik) if plik else wpis

        opisy = [
            f"{nazwa(r['z'], r.get('z_plik', ''))}  —{r['etykieta']}→  "
            f"{nazwa(r['do'], r.get('do_plik', ''))}"
            for r in relacje
        ]
        idx = _wybierz_z_listy(self, t("panel.disconnect_title", name=a), opisy)
        if idx is None:
            return
        r = relacje[idx]
        try:
            self._lore.rozlacz(r["z"], r["do"], r["relacja"])
            self._lore.zapisz()
            self.odswiez()
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)

    def _szukaj(self) -> None:
        q = self._search_var.get().strip()
        if not q:
            return
        try:
            hits = self._lore.zapytaj(q)
        except Exception as e:
            messagebox.showerror("Lore", str(e), parent=self)
            return
        self._notebook.select(0)
        self._list.delete(0, tk.END)
        self._items = hits
        for it in hits:
            typ = it.get("typ", "?")
            temp = it.get("temperatura") or ""
            badge = f"[{temp[:4]}] " if temp else ""
            self._list.insert(tk.END, f"  {badge}{typ:<8}  {it['nazwa']}")
        self._set_detail(f"Znaleziono: {len(hits)}")

    def _mapa(self) -> None:
        seed = self._selected_name()
        if not seed:
            path = self._get_file()
            if path:
                try:
                    seed = self._lore.otworz_dokument(path)
                except Exception as e:
                    messagebox.showerror("Mapa lore", str(e), parent=self)
                    return
        try:
            open_graph_window(self.winfo_toplevel(), self._lore, seed=seed)
        except Exception as e:
            messagebox.showerror("Mapa lore", str(e), parent=self)

    def _sync_host_port(self) -> tuple[str, int]:
        host = self._host_var.get().strip()
        if not host:
            raise ValueError("Podaj adres serwera.")
        try:
            port = int(self._port_var.get().strip() or "8080")
        except ValueError as e:
            raise ValueError("Port musi być liczbą.") from e
        return host, port

    def _sync_credentials(self) -> tuple[str | None, str | None]:
        user = (self._rpc_user_var.get() or "").strip() or None
        token = (self._rpc_token_var.get() or "").strip() or None
        return user, token

    def _confirm_remote_team(self, host: str) -> bool:
        """Ostrzeżenie przy sync poza loopback (zaufana sieć LAN)."""
        if _is_loopback_host(host):
            return True
        return bool(
            messagebox.askyesno(
                "Zespół — zdalny host",
                f"Host „{host}” nie jest lokalny (127.0.0.1).\n\n"
                "Synchronizacja idzie protokołem Karmazyn do cynober-server.\n"
                "Używaj tylko zaufanej sieci LAN lub VPN — nie publicznego internetu.\n"
                "Wymagane: user + token (pola poniżej lub LORE_RPC_USER/TOKEN).\n\n"
                "Kontynuować?",
                parent=self,
            )
        )

    def _sync_wyslij(self) -> None:
        try:
            host, port = self._sync_host_port()
            if not self._confirm_remote_team(host):
                return
            user, token = self._sync_credentials()
            self._lore.zapisz()
            wynik = self._lore.zespol(trust_prompt=tk_trust_prompt(self)).wyslij_na_serwer(
                host, port, user=user, token=token
            )
            messagebox.showinfo("Zespół", wynik.komunikat, parent=self)
        except Exception as e:
            messagebox.showerror("Zespół", str(e), parent=self)

    def _sync_pobierz(self) -> None:
        try:
            host, port = self._sync_host_port()
            if not self._confirm_remote_team(host):
                return
            user, token = self._sync_credentials()
            wynik = self._lore.zespol(trust_prompt=tk_trust_prompt(self)).pobierz_z_serwera(
                host, port, user=user, token=token
            )
            self.odswiez()
            messagebox.showinfo("Zespół", wynik.komunikat, parent=self)
        except Exception as e:
            messagebox.showerror("Zespół", str(e), parent=self)

    def _sync_auto(self) -> None:
        try:
            host, port = self._sync_host_port()
            if not self._confirm_remote_team(host):
                return
            user, token = self._sync_credentials()
            self._lore.zapisz()
            wynik = self._lore.zespol(trust_prompt=tk_trust_prompt(self)).synchronizuj(
                host, port, user=user, token=token
            )
            self.odswiez()
            messagebox.showinfo("Zespół", wynik.komunikat, parent=self)
        except Exception as e:
            messagebox.showerror("Zespół", str(e), parent=self)