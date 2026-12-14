"""Połączenie RPC na Cynober-Secure-1.3 (cynober-db ≥ 9.0): pin klucza, TOFU, błędy."""

from __future__ import annotations

import os
import unittest
from unittest.mock import MagicMock, patch

from lore.backend import (
    LoreBackendError,
    _opis_bledu_polaczenia,
    _resolve_server_pk,
    otworz_klienta_rpc,
    zaufaj_serwerowi,
)

PK = "0f" * 32


class _FakeClient:
    """Zapisuje argumenty jak CynoberClient; connect() nie dotyka sieci."""

    instances: list["_FakeClient"] = []

    def __init__(self, host="127.0.0.1", port=8080, timeout=0, *, server_pk=None, trust_prompt=None):
        self.host, self.port = host, port
        self.server_pk, self.trust_prompt = server_pk, trust_prompt
        self.remote_caps = {"auth_peer": {"pk": PK, "fingerprint": "k1:0f0f", "source": "tofu"}}
        self.closed = False
        _FakeClient.instances.append(self)

    def connect(self):
        return self

    def session_info(self):
        return {"authenticated": True, "server_fingerprint": "k1:0f0f", "trust_source": "tofu"}

    def close(self):
        self.closed = True


class TestSecure13Connect(unittest.TestCase):
    def setUp(self):
        _FakeClient.instances.clear()
        self._env = os.environ.pop("LORE_RPC_SERVER_PK", None)
        p = patch("cynober_client.CynoberClient", _FakeClient)
        p.start()
        self.addCleanup(p.stop)
        s = patch("cynober_client_config.apply_server_secrets")
        s.start()
        self.addCleanup(s.stop)

    def tearDown(self):
        if self._env is not None:
            os.environ["LORE_RPC_SERVER_PK"] = self._env

    def test_pin_i_prompt_trafiaja_do_klienta(self):
        prompt = MagicMock(return_value=True)
        c = otworz_klienta_rpc("10.0.0.5", 9000, server_pk=PK.upper(), trust_prompt=prompt)
        self.assertEqual((c.host, c.port, c.server_pk), ("10.0.0.5", 9000, PK))
        self.assertIs(c.trust_prompt, prompt)

    def test_pin_z_env(self):
        os.environ["LORE_RPC_SERVER_PK"] = "ab" * 16
        try:
            c = otworz_klienta_rpc("10.0.0.5", 9000)
        finally:
            os.environ.pop("LORE_RPC_SERVER_PK", None)
        self.assertEqual(c.server_pk, "ab" * 16)

    def test_bez_pinu_klient_dostaje_none(self):
        c = otworz_klienta_rpc("10.0.0.5", 9000)
        self.assertIsNone(c.server_pk)
        self.assertIsNone(c.trust_prompt)

    def test_zaufaj_serwerowi_zwraca_pk_i_zamyka(self):
        info = zaufaj_serwerowi("10.0.0.5", 9000, trust_prompt=lambda *_: True)
        self.assertEqual(info["server_pk"], PK)
        self.assertEqual(info["trust_source"], "tofu")
        self.assertTrue(_FakeClient.instances[-1].closed)

    def test_odmowa_zaufania_daje_czytelny_blad(self):
        from cynober_client import CynoberClientError

        class _Odmowa(_FakeClient):
            def connect(self):
                raise CynoberClientError("Nieznany serwer 10.0.0.5:9000 (k1:0f0f). Nie zaufano.")

        with patch("cynober_client.CynoberClient", _Odmowa):
            with self.assertRaises(LoreBackendError) as ctx:
                otworz_klienta_rpc("10.0.0.5", 9000, trust_prompt=lambda *_: False)
        self.assertIn("odcisk", str(ctx.exception))


class TestServerPk(unittest.TestCase):
    def test_formaty(self):
        self.assertEqual(_resolve_server_pk("AB" * 32), "ab" * 32)
        self.assertEqual(_resolve_server_pk("cd" * 16), "cd" * 16)
        self.assertIsNone(_resolve_server_pk(""))
        with self.assertRaises(LoreBackendError):
            _resolve_server_pk("k1:0f0f-1234")

    def test_opisy_bledow(self):
        zmiana = _opis_bledu_polaczenia("h", 1, Exception("Klucz serwera h:1 się zmienił."))
        self.assertIn("zapomnij h:1", zmiana)
        inny = _opis_bledu_polaczenia("h", 1, Exception("node_id 3c46 ma już inny klucz"))
        self.assertIn("zapomnij h:1", inny)
        stary = _opis_bledu_polaczenia("h", 1, Exception("Serwer odrzucił połączenie"))
        self.assertIn("9.0.0", stary)


if __name__ == "__main__":
    unittest.main()
