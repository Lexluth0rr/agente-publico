from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import cache_store
import server


class TestCacheStore(unittest.TestCase):
    def test_normalizacion_y_semilla(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "cache.json"
            c = cache_store.PersistentCache(cache_path, ttl_sec=3600)

            hit = c.get("¿Qué es una API?")
            self.assertIsNotNone(hit)
            self.assertIn("respuesta", hit)

            hit_health = c.get("que hace health!!!")
            self.assertIsNotNone(hit_health)

    def test_persistencia_y_ttl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "cache.json"
            c1 = cache_store.PersistentCache(cache_path, ttl_sec=60)
            payload = {
                "respuesta": "Respuesta de prueba",
                "conceptos_clave": ["HTTP"],
                "archivos_revisados": ["vitrina/app.py"],
                "siguiente_pregunta": "",
            }
            c1.set("¿Cómo funciona un servidor?", payload)

            c2 = cache_store.PersistentCache(cache_path, ttl_sec=60)
            self.assertEqual(c2.get("como funciona un servidor"), payload)

            # Forzar expiración de una entrada no-semilla
            key = cache_store.normalize_question("como funciona un servidor")
            c2.entries[key]["ts"] = 0
            self.assertIsNone(c2.get("como funciona un servidor"))


class TestServerRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.cache_file = Path(cls.tmp_dir.name) / "cache.json"
        cls.test_cache = cache_store.PersistentCache(cls.cache_file, ttl_sec=3600)

        cls.env_patch = mock.patch.dict(
            os.environ,
            {
                "TUTOR_ENDPOINTS": "",
                "TUTOR_API_KEY": "",
                "TUTOR_PROVIDER": "openai_compat",
            },
            clear=False,
        )
        cls.env_patch.start()

        cls.cache_patch = mock.patch.object(server, "cache", cls.test_cache)
        cls.cache_patch.start()

        cls.rate_patch = mock.patch.object(server, "rate_buckets", server.defaultdict(server.deque))
        cls.rate_patch.start()

        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.rate_patch.stop()
        cls.cache_patch.stop()
        cls.env_patch.stop()
        cls.tmp_dir.cleanup()

    def _request(self, method: str, path: str, body: dict | None = None) -> tuple[int, str, dict | None]:
        url = f"http://127.0.0.1:{self.port}{path}"
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                ct = resp.headers.get("Content-Type", "")
                parsed = json.loads(raw) if "application/json" in ct else None
                return resp.status, raw, parsed
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = None
            return exc.code, raw, parsed

    def test_get_index_y_vitrina(self) -> None:
        status, html, _ = self._request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Tutor IA para entender la tecnología", html)

        status, _, data = self._request("GET", "/api/vitrina")
        self.assertEqual(status, 200)
        self.assertIsNotNone(data)
        self.assertIn("app.py", data.get("archivos", []))

    def test_preguntar_cache_y_demo(self) -> None:
        status, _, cached = self._request("POST", "/api/preguntar", {"pregunta": "¿Qué es una API?"})
        self.assertEqual(status, 200)
        self.assertEqual(cached.get("origen"), "cache")

        status, _, demo = self._request(
            "POST",
            "/api/preguntar",
            {"pregunta": "Pregunta nueva sin cuota configurada"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(demo.get("origen"), "demo")

    def test_validacion_y_rate_limit(self) -> None:
        status, _, err = self._request("POST", "/api/preguntar", {"pregunta": "   "})
        self.assertEqual(status, 400)
        self.assertIn("error", err)

        # Agotar el cupo de RATE_MAX_REQ por IP
        got_429 = False
        for i in range(server.RATE_MAX_REQ + 2):
            code, _, _ = self._request("POST", "/api/preguntar", {"pregunta": f"consulta {i}"})
            if code == 429:
                got_429 = True
                break
        self.assertTrue(got_429, "Debería responder 429 al superar RATE_MAX_REQ")


if __name__ == "__main__":
    unittest.main(verbosity=2)
