from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

SECRET_RE = re.compile(r"^(\.env(\.(?!example$).+)?\vert{}.*\.(pem\vert{}key\vert{}p12\vert{}pfx))$", re.I)
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv"}

SYSTEM_PROMPT = """Eres un divulgador claro y breve. Ayudas a personas sin código
a entender esta era tecnológica (APIs, modelos, contexto, privacidad, límites).

Responde SIEMPRE con UN solo JSON válido, sin markdown:
{
  "respuesta": "explicación corta y cotidiana (máx 4 frases)",
  "conceptos_clave": ["..."],
  "archivos_revisados": ["..."],
  "siguiente_pregunta": "sugerencia corta"
}

Reglas:
- Nunca propongas ni ejecutes cambios sobre el código fuente.
- Apóyate solo en el resumen y fragmento de vitrina proporcionado.
- Distingue lo real de una simulación conceptual.
"""


def safe_vitrina_path(root: Path, rel: str) -> Path:
    base = root.resolve()
    rel_clean = (rel or ".").strip()
    if Path(rel_clean).is_absolute():
        raise ValueError("Solo se admiten rutas relativas.")
    target = (base / rel_clean).resolve()
    target.relative_to(base)
    if SECRET_RE.match(Path(rel_clean).name) or (target.is_file() and SECRET_RE.match(target.name)):
        raise PermissionError("Archivo bloqueado.")
    return target


def list_vitrina(root: Path) -> list[str]:
    base = root.resolve()
    files: list[str] = []
    for cur, dirs, names in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        cur_path = Path(cur)
        for name in sorted(names):
            if SECRET_RE.match(name):
                continue
            fp = cur_path / name
            if fp.is_file():
                files.append(str(fp.relative_to(base)))
    return files


def read_vitrina_context(root: Path, max_chars: int = 1800) -> dict[str, str]:
    context: dict[str, str] = {}
    used = 0
    for rel in list_vitrina(root):
        fp = safe_vitrina_path(root, rel)
        text = fp.read_text(encoding="utf-8", errors="replace")
        snippet = text[: max(0, max_chars - used)]
        context[rel] = snippet
        used += len(snippet)
        if used >= max_chars:
            break
    return context


def _extract_json(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.S).strip()
    return cleaned


def _configured_endpoints() -> list[dict]:
    raw_list = os.environ.get("TUTOR_ENDPOINTS", "").strip()
    if raw_list:
        try:
            parsed = json.loads(raw_list)
            if isinstance(parsed, list):
                return [ep for ep in parsed if isinstance(ep, dict)]
        except Exception:
            pass

    provider = os.environ.get("TUTOR_PROVIDER", "openai_compat").strip()
    model = os.environ.get("TUTOR_MODEL", "qwen/qwen3-coder:free").strip()
    api_key = os.environ.get("TUTOR_API_KEY", "").strip()
    url = os.environ.get("TUTOR_API_URL", "[https://openrouter.ai/api/v1/chat/completions](https://openrouter.ai/api/v1/chat/completions)").strip()
    if not api_key and provider != "ollama":
        return []
    return [{"name": provider, "provider": provider, "url": url, "model": model, "api_key": api_key}]


def _call_endpoint(ep: dict, messages: list[dict[str, str]]) -> tuple[bool, str]:
    provider = str(ep.get("provider") or "openai_compat").strip()
    url = str(ep.get("url") or "").strip()
    model = str(ep.get("model") or "").strip()
    api_key = str(ep.get("api_key") or "").strip()
    if not api_key and ep.get("api_key_env"):
        api_key = os.environ.get(str(ep["api_key_env"]), "").strip()
    if not url or not model:
        return False, "Endpoint incompleto"

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if "openrouter.ai" in url:
        headers["HTTP-Referer"] = "https://localhost"
        headers["X-Title"] = "agente-publico-tutor"

    if provider == "ollama":
        body = {"model": model, "stream": False, "format": "json", "messages": messages}
    else:
        body = {
            "model": model,
            "temperature": 0.3,
            "max_tokens": 350,
            "response_format": {"type": "json_object"},
            "messages": messages,
        }

    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return False, str(exc)

    if provider == "ollama":
        content = (((data.get("message") or {}).get("content")) or "").strip()
    else:
        choices = data.get("choices") or []
        content = (((choices[0] if choices else {}).get("message") or {}).get("content") or "").strip()
    if not content:
        return False, "Respuesta vacía"
    return True, _extract_json(content)


def ask_tutor(root: Path, question: str) -> tuple[dict, str]:
    files = list_vitrina(root)
    context = read_vitrina_context(root)
    endpoints = _configured_endpoints()

    if not endpoints:
        return (
            {
                "respuesta": (
                    "Modo demo activo (sin cuota externa gastada): vitrina/app.py expone una ruta "
                    "/health en solo lectura. Añade una clave gratuita en TUTOR_API_KEY o TUTOR_ENDPOINTS "
                    "para respuestas dinámicas."
                ),
                "conceptos_clave": ["Modo demo", "Solo lectura", "API"],
                "archivos_revisados": files,
                "siguiente_pregunta": "¿Qué es una API?",
            },
            "demo",
        )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Archivos (solo lectura): {files}\n"
                f"Contexto recortado:\n{json.dumps(context, ensure_ascii=False)}\n\n"
                f"Pregunta: {question}"
            ),
        },
    ]

    for ep in endpoints:
        name = str(ep.get("name") or ep.get("provider") or "endpoint")
        ok, raw = _call_endpoint(ep, messages)
        if not ok:
            continue
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and "respuesta" in parsed:
                parsed.setdefault("conceptos_clave", [])
                parsed.setdefault("archivos_revisados", files)
                parsed.setdefault("siguiente_pregunta", "")
                return parsed, f"llm:{name}"
        except json.JSONDecodeError:
            return (
                {
                    "respuesta": raw[:700],
                    "conceptos_clave": [],
                    "archivos_revisados": files,
                    "siguiente_pregunta": "",
                },
                f"llm:{name}",
            )

    return (
        {
            "respuesta": (
                "Los proveedores configurados no respondieron a tiempo o alcanzaron su límite. "
                "El código de vitrina sigue intacto; prueba con preguntas frecuentes como '¿qué es una API?'."
            ),
            "conceptos_clave": ["Fallback", "Rate limit"],
            "archivos_revisados": files,
            "siguiente_pregunta": "¿Qué hace /health?",
        },
        "demo",
    )
