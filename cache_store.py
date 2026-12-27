from __future__ import annotations

import json
import re
import time
import unicodedata
from pathlib import Path

SEED_ANSWERS: dict[str, dict] = {
    "que es una api": {
        "respuesta": (
            "Una API es como el camarero entre tu pantalla y un programa: recibe una petición "
            "(por ejemplo, pedir el estado del servidor) y devuelve una respuesta ordenada."
        ),
        "conceptos_clave": ["API", "Petición/Respuesta", "Contrato"],
        "archivos_revisados": ["vitrina/app.py"],
        "siguiente_pregunta": "¿Qué hace /health?",
    },
    "que hace health": {
        "respuesta": (
            "La ruta /health en vitrina/app.py responde '200 OK' con el JSON {\"status\": \"ok\"}. "
            "Sirve para comprobar rápido que el servicio está vivo sin exponer datos internos."
        ),
        "conceptos_clave": ["HTTP 200", "JSON", "Healthcheck"],
        "archivos_revisados": ["vitrina/app.py"],
        "siguiente_pregunta": "¿Por qué es útil el error 404?",
    },
    "por que es util el error 404": {
        "respuesta": (
            "Un código 404 indica que la ruta pedida no existe. Ayuda a detectar enlaces rotos "
            "y evita que el servidor devuelva información interna por error."
        ),
        "conceptos_clave": ["HTTP 404", "Seguridad", "Rutas"],
        "archivos_revisados": ["vitrina/http_basico.py", "vitrina/app.py"],
        "siguiente_pregunta": "¿Qué hace /health?",
    },
    "que es la privacidad en este servidor": {
        "respuesta": (
            "Este servidor funciona en modo solo lectura: nadie puede cambiar archivos ni ejecutar "
            "comandos. Tampoco guarda contraseñas ni registra tu IP completa en los logs."
        ),
        "conceptos_clave": ["Solo lectura", "Privacidad", "Logs mínimos"],
        "archivos_revisados": ["vitrina/privacidad.md"],
        "siguiente_pregunta": "¿Qué es una API?",
    },
}

ALIASES: dict[str, str] = {
    "que es un api": "que es una api",
    "que es api": "que es una api",
    "que es una interfaz api": "que es una api",
    "que devuelve health": "que hace health",
    "que devuelve health en vitrina app py": "que hace health",
    "que hace la ruta health": "que hace health",
    "para que sirve health": "que hace health",
    "que es un 404": "por que es util el error 404",
    "para que sirve el 404": "por que es util el error 404",
    "como funciona la privacidad": "que es la privacidad en este servidor",
    "es seguro este servidor": "que es la privacidad en este servidor",
}


def normalize_question(q: str) -> str:
    s = unicodedata.normalize("NFKD", q.lower().strip())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[¿?¡!.,:;/\"'()\[\]{}\-_]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _resolve_key(question: str, nivel: str = "basico") -> str:
    base = normalize_question(question)
    canonical = ALIASES.get(base, base)
    if nivel == "basico":
        return canonical
    return f"{nivel}::{canonical}"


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
            except (OSError, json.JSONDecodeError):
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

    def get(self, question: str, nivel: str = "basico") -> dict | None:
        key = _resolve_key(question, nivel)
        item = self.entries.get(key)
        if not item and nivel != "basico":
            item = self.entries.get(_resolve_key(question, "basico"))
        if not item:
            return None
        if key not in SEED_ANSWERS and (time.time() - float(item.get("ts", 0))) > self.ttl_sec:
            del self.entries[key]
            return None
        return dict(item["payload"])

    def set(self, question: str, payload: dict, nivel: str = "basico") -> None:
        key = _resolve_key(question, nivel)
        if not key:
            return
        self.entries[key] = {"ts": time.time(), "payload": dict(payload)}
        if len(self.entries) > self.max_entries:
            removable = [k for k in self.entries if k not in SEED_ANSWERS]
            removable.sort(key=lambda k: float(self.entries[k].get("ts", 0)))
            for k in removable[: max(0, len(self.entries) - self.max_entries)]:
                del self.entries[k]
        self._save()
