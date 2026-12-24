from __future__ import annotations

import json
import re
import unicodedata
import time
from pathlib import Path

SEED_ANSWERS: dict[str, dict] = {
    "que es una api": {
        "respuesta": (
            "Una API es como el camarero entre tu pantalla y un programa: recibe una petición "
            "(por ejemplo, pedir el estado de salud del servidor) y devuelve una respuesta ordenada."
        ),
        "conceptos_clave": ["API", "Petición/Respuesta", "Contrato"],
        "archivos_revisados": ["vitrina/app.py"],
        "siguiente_pregunta": "¿Qué devuelve /health en vitrina/app.py?",
    },
    "que hace health": {
        "respuesta": (
            "La ruta /health en vitrina/app.py responde '200 OK' con el JSON {\"status\": \"ok\"}. "
            "Sirve para comprobar rápido que el servicio está vivo sin exponer datos internos."
        ),
        "conceptos_clave": ["HTTP 200", "JSON", "Healthcheck"],
        "archivos_revisados": ["vitrina/app.py"],
        "siguiente_pregunta": "¿Por qué es útil tener un 404 para rutas que no existen?",
    },
}


def normalize_question(q: str) -> str:
    s = unicodedata.normalize("NFKD", q.lower().strip())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[¿?¡!.,:;]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


class PersistentCache:
    def __init__(self, path: Path, ttl_sec: int = 86400, max_entries: int = 500) -> None:
        self.path = path
        self.ttl_sec = ttl_sec
        self.max_entries = max_entries
        self.entries: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self.entries = raw
            except Exception:
                self.entries = {}
        now = time.time()
        for k, v in SEED_ANSWERS.items():
            if k not in self.entries:
                self.entries[k] = {"ts": now, "payload": dict(v)}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.entries, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def get(self, question: str) -> dict | None:
        key = normalize_question(question)
        item = self.entries.get(key)
        if not item:
            return None
        if key not in SEED_ANSWERS and (time.time() - float(item.get("ts", 0))) > self.ttl_sec:
            del self.entries[key]
            return None
        return dict(item["payload"])

    def set(self, question: str, payload: dict) -> None:
        key = normalize_question(question)
        if not key:
            return
        self.entries[key] = {"ts": time.time(), "payload": dict(payload)}
        if len(self.entries) > self.max_entries:
            removable = [k for k in self.entries if k not in SEED_ANSWERS]
            removable.sort(key=lambda k: float(self.entries[k].get("ts", 0)))
            for k in removable[: max(0, len(self.entries) - self.max_entries)]:
                del self.entries[k]
        self._save()
