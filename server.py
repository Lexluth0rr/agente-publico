from __future__ import annotations

import json
import os
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cache_store import PersistentCache
from tutor_core import ask_tutor, list_vitrina

ROOT = Path(__file__).resolve().parent
VITRINA = ROOT / "vitrina"

RATE_WINDOW_SEC = 60
RATE_MAX_REQ = 12
rate_buckets: dict[str, deque[float]] = defaultdict(deque)
cache = PersistentCache(ROOT / '.data' / 'cache.json', ttl_sec=86400)

HTML_PAGE = """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Tutor IA Abierto</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 760px; margin: 2rem auto; padding: 0 1rem; line-height: 1.5; }
    textarea { width: 100%; min-height: 90px; padding: 0.75rem; font-size: 1rem; }
    button { padding: 0.65rem 1.1rem; font-size: 1rem; cursor: pointer; margin-top: 0.5rem; }
    .card { border: 1px solid #ddd; border-radius: 10px; padding: 1rem; margin-top: 1rem; background: #fafafa; }
    .muted { color: #555; font-size: 0.9rem; }
  </style>
</head>
<body>
  <h1>Tutor IA para entender la tecnología</h1>
  <p class="muted">Modo solo lectura: nadie puede modificar el código fuente ni ejecutar comandos en el servidor.</p>
  <form id="f">
    <textarea id="q" placeholder="Ej. ¿Qué es una API y qué hace vitrina/app.py?"></textarea>
    <button type="submit">Preguntar</button>
  </form>
  <div id="out" class="card" hidden></div>
  <script>
    const f = document.getElementById("f");
    const q = document.getElementById("q");
    const out = document.getElementById("out");
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const pregunta = q.value.trim();
      if (!pregunta) return;
      out.hidden = false;
      out.textContent = "Pensando...";
      const res = await fetch("/api/preguntar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pregunta })
      });
      const data = await res.json();
      if (!res.ok) {
        out.textContent = data.error || "Error";
        return;
      }
      const chips = (data.conceptos_clave || []).join(" · ");
      out.innerHTML = `
        <p>${data.respuesta || ""}</p>
        ${chips ? `<p class="muted"><strong>Conceptos:</strong> ${chips}</p>` : ""}
        ${data.origen ? `<p class="muted"><strong>Origen:</strong> ${data.origen}</p>` : ""}
        ${data.siguiente_pregunta ? `<p class="muted"><strong>Siguiente idea:</strong> ${data.siguiente_pregunta}</p>` : ""}
      `;
    });
  </script>
</body>
</html>
"""


def allow_ip(ip: str) -> bool:
    now = time.monotonic()
    q = rate_buckets[ip]
    while q and now - q[0] > RATE_WINDOW_SEC:
        q.popleft()
    if len(q) >= RATE_MAX_REQ:
        return False
    q.append(now)
    return True


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/":
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if self.path == "/api/vitrina":
            self._send_json(200, {"archivos": list_vitrina(VITRINA)})
            return
        self._send_json(404, {"error": "No encontrado"})

    def do_POST(self) -> None:
        if self.path != "/api/preguntar":
            self._send_json(404, {"error": "No encontrado"})
            return
        ip = self.client_address[0] if self.client_address else "unknown"
        if not allow_ip(ip):
            self._send_json(429, {"error": "Demasiadas consultas por minuto. Inténtalo en un momento."})
            return
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 4000:
            self._send_json(400, {"error": "Pregunta inválida o demasiado larga."})
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._send_json(400, {"error": "JSON inválido."})
            return
        pregunta = str(body.get("pregunta") or "").strip()
        if not pregunta:
            self._send_json(400, {"error": "Escribe una pregunta."})
            return

        cached = cache.get(pregunta)
        if cached:
            cached["origen"] = "cache"
            self._send_json(200, cached)
            return

        result, origen = ask_tutor(VITRINA, pregunta)
        if origen.startswith("llm:"):
            cache.set(pregunta, result)
        result["origen"] = origen
        self._send_json(200, result)

    def log_message(self, fmt: str, *args) -> None:
        return


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Tutor IA escuchando en http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
