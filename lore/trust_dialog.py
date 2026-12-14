"""Okno zaufania serwera (TOFU, Cynober-Secure-1.3) — pisarz potwierdza odcisk klucza."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Optional

from lore.backend import TrustPrompt
from lore.i18n import t


def tk_trust_prompt(parent: Optional[tk.Misc] = None) -> TrustPrompt:
    """TrustPrompt dla cynober-db: pytanie Tak/Nie z odciskiem serwera.

    Bez okna rodzica (start z --rpc, zanim powstanie edytor) tworzy chwilowy,
    ukryty korzeń Tk tylko na czas pytania.
    """

    def ask(adres: str, odcisk: str, node_id: str) -> bool:
        owner = parent
        temp_root: Optional[tk.Tk] = None
        if owner is None:
            temp_root = tk.Tk()
            temp_root.withdraw()
            owner = temp_root
        try:
            return bool(
                messagebox.askyesno(
                    t("trust.title"),
                    t("trust.body", address=adres, fingerprint=odcisk, node_id=node_id),
                    icon="warning",
                    default="no",
                    parent=owner,
                )
            )
        finally:
            if temp_root is not None:
                temp_root.destroy()

    return ask
