from __future__ import annotations

import datetime as dt
import json
import os
import signal
import sys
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
cache = PersistentCache(ROOT / ".data" / "cache.json", ttl_sec=86400)

MANIFEST = {
    "name": "Tutor IA Abierto",
    "short_name": "Tutor IA",
    "start_url": "/",
    "display": "standalone",
    "background_color": "#0f1115",
    "theme_color": "#0f1115",
    "lang": "es",
}

HTML_PAGE = """<!doctype html>
<html lang="es" dir="ltr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="theme-color" content="#0f1115" />
  <link rel="manifest" href="/manifest.json" />
  <title>Tutor IA Abierto</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #0f1115;
      --surface: #181b22;
      --border: #2e3440;
      --text: #f3f4f6;
      --muted: #b5bcc8;
      --accent: #38bdf8;
      --accent-text: #0b0e13;
      --focus: #facc15;
      --fs: 16px;
    }
    :root[data-theme="light"] {
      color-scheme: light;
      --bg: #f8fafc;
      --surface: #ffffff;
      --border: #475569;
      --text: #0f172a;
      --muted: #334155;
      --accent: #0369a1;
      --accent-text: #ffffff;
      --focus: #b45309;
    }
    * { box-sizing: border-box; }
    body {
      font-family: system-ui, -apple-system, sans-serif;
      font-size: var(--fs);
      background: var(--bg);
      color: var(--text);
      max-width: 820px;
      margin: 0 auto;
      padding: 1.25rem 1rem 2.5rem;
      line-height: 1.55;
    }
    .skip-link {
      position: absolute;
      left: -9999px;
      top: 0;
      background: var(--focus);
      color: #000;
      font-weight: 700;
      padding: 0.6rem 1rem;
      z-index: 100;
      border-radius: 0 0 8px 0;
    }
    .skip-link:focus { left: 0; }
    .a11y-bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.5rem;
      justify-content: flex-end;
      margin-bottom: 0.75rem;
    }
    .a11y-bar select { width: auto; padding: 0.4rem 0.6rem; font-size: 0.9rem; }
    .a11y-bar button {
      margin-top: 0;
      padding: 0.4rem 0.7rem;
      font-size: 0.9rem;
    }
    h1 { font-size: clamp(1.45rem, 3.8vw, 1.9rem); margin: 0 0 0.35rem; }
    h2 { font-size: 1.1rem; margin: 1.25rem 0 0.4rem; }
    label { display: block; font-weight: 600; margin-bottom: 0.25rem; }
    .row { display: flex; flex-wrap: wrap; gap: 0.75rem; margin-bottom: 0.75rem; }
    .field { flex: 1 1 200px; }
    select, textarea {
      width: 100%;
      padding: 0.6rem 0.75rem;
      font: inherit;
      color: var(--text);
      background: var(--surface);
      border: 2px solid var(--border);
      border-radius: 8px;
    }
    textarea { min-height: 76px; resize: vertical; }
    button {
      font: inherit;
      font-weight: 600;
      padding: 0.6rem 1.1rem;
      border-radius: 8px;
      border: 2px solid var(--accent);
      background: var(--accent);
      color: var(--accent-text);
      cursor: pointer;
      margin-top: 0.45rem;
    }
    button:disabled { opacity: 0.6; cursor: not-allowed; }
    .secondary {
      background: var(--surface);
      color: var(--text);
      border-color: var(--border);
    }
    .secondary:hover:not(:disabled) { border-color: var(--accent); }
    .quick-list { display: flex; flex-wrap: wrap; gap: 0.45rem; margin: 0.35rem 0 0.9rem; }
    .quick-btn { font-size: 0.88rem; padding: 0.4rem 0.7rem; margin-top: 0; }
    :is(button, textarea, select, a):focus-visible {
      outline: 3px solid var(--focus);
      outline-offset: 2px;
    }
    .card {
      border: 2px solid var(--border);
      border-radius: 10px;
      padding: 1rem 1.15rem;
      margin-top: 1rem;
      background: var(--surface);
    }
    .actions { display: flex; flex-wrap: wrap; gap: 0.5rem; align-items: center; margin-top: 0.5rem; }
    .muted { color: var(--muted); font-size: 0.9rem; margin: 0.25rem 0; }
    ul { padding-inline-start: 1.2rem; margin: 0.4rem 0 0; }
    li { margin-bottom: 0.35rem; }
    @media (prefers-reduced-motion: reduce) {
      * { scroll-behavior: auto !important; transition: none !important; }
    }
  </style>
</head>
<body>
  <a class="skip-link" href="#q" id="skip-link">Saltar a la pregunta</a>

  <header class="a11y-bar" aria-label="Opciones de accesibilidad">
    <label for="lang" class="muted" style="margin:0;">Idioma</label>
    <select id="lang" aria-label="Idioma / Language">
      <option value="es">Español (ES)</option>
      <option value="en">English (EN)</option>
      <option value="fr">Français (FR)</option>
      <option value="pt">Português (PT)</option>
      <option value="ar">العربية (AR)</option>
    </select>
    <button type="button" id="fs-dec" class="secondary" aria-label="Reducir texto">A-</button>
    <button type="button" id="fs-inc" class="secondary" aria-label="Aumentar texto">A+</button>
    <button type="button" id="theme-btn" class="secondary">Modo claro</button>
  </header>

  <main>
    <h1 id="t-title">Tutor IA para entender la tecnología</h1>
    <p id="t-sub" class="muted">Modo solo lectura: nadie puede modificar el código fuente ni ejecutar comandos en el servidor.</p>

    <section aria-labelledby="quick-title">
      <p id="quick-title" class="muted">Preguntas rápidas:</p>
      <div class="quick-list">
        <button type="button" class="quick-btn secondary" data-q="¿Qué es una API?">¿Qué es una API?</button>
        <button type="button" class="quick-btn secondary" data-q="¿Qué hace /health?">¿Qué hace /health?</button>
        <button type="button" class="quick-btn secondary" data-q="¿Por qué es útil el error 404?">¿Para qué sirve el 404?</button>
        <button type="button" class="quick-btn secondary" data-q="¿Cómo funciona la privacidad?">¿Es seguro este servidor?</button>
      </div>
    </section>

    <form id="f">
      <div class="row">
        <div class="field">
          <label for="nivel" id="t-nivel">Nivel de explicación</label>
          <select id="nivel">
            <option value="basico" id="t-basico">Básico (cotidiano, sin código)</option>
            <option value="tecnico" id="t-tecnico">Técnico (con conceptos clave)</option>
          </select>
        </div>
        <div class="field">
          <label for="tema" id="t-tema">Tema de vitrina</label>
          <select id="tema">
            <option value="" id="t-todos">Todos los archivos</option>
          </select>
        </div>
      </div>

      <label for="q" id="t-q-label">Escribe tu pregunta</label>
      <textarea id="q" aria-describedby="q-hint" placeholder="Ej. ¿Qué es una API y qué hace vitrina/app.py?"></textarea>
      <p id="q-hint" class="muted">Pulsa Enter para enviar o Shift + Enter para hacer un salto de línea.</p>
      <button id="btn" type="submit">Preguntar</button>
    </form>

    <div id="out" class="card" role="status" aria-live="polite" hidden></div>

    <div id="copy-wrap" class="actions" hidden>
      <button id="copy-btn" type="button" class="secondary">Copiar explicación</button>
      <button id="speak-btn" type="button" class="secondary">Escuchar</button>
      <span id="copy-status" class="muted" role="status" aria-live="polite"></span>
    </div>

    <section id="history-sec" hidden aria-labelledby="history-title">
      <h2 id="history-title">Historial de esta sesión</h2>
      <ul id="history-list"></ul>
    </section>
  </main>

  <script>
    const I18N = {
      es: {
        dir: "ltr", speech: "es-ES",
        skip: "Saltar a la pregunta",
        title: "Tutor IA para entender la tecnología",
        sub: "Modo solo lectura: nadie puede modificar el código fuente ni ejecutar comandos en el servidor.",
        quick: "Preguntas rápidas:",
        nivel: "Nivel de explicación",
        basico: "Básico (cotidiano, sin código)",
        tecnico: "Técnico (con conceptos clave)",
        tema: "Tema de vitrina",
        todos: "Todos los archivos",
        qLabel: "Escribe tu pregunta",
        qPh: "Ej. ¿Qué es una API y qué hace vitrina/app.py?",
        qHint: "Pulsa Enter para enviar o Shift + Enter para hacer un salto de línea.",
        btn: "Preguntar",
        thinking: "Pensando...",
        copy: "Copiar explicación",
        copied: " Explicación copiada.",
        speak: "Escuchar",
        stop: "Detener",
        history: "Historial de esta sesión",
        light: "Modo claro",
        dark: "Modo oscuro"
      },
      en: {
        dir: "ltr", speech: "en-GB",
        skip: "Skip to question",
        title: "AI Tutor to understand technology",
        sub: "Read-only mode: nobody can modify source code or run commands on the server.",
        quick: "Quick questions:",
        nivel: "Explanation level",
        basico: "Basic (everyday, no code)",
        tecnico: "Technical (key concepts)",
        tema: "Showcase topic",
        todos: "All files",
        qLabel: "Write your question",
        qPh: "E.g. What is an API and what does vitrina/app.py do?",
        qHint: "Press Enter to send or Shift + Enter for a new line.",
        btn: "Ask",
        thinking: "Thinking...",
        copy: "Copy explanation",
        copied: " Explanation copied.",
        speak: "Listen",
        stop: "Stop",
        history: "Session history",
        light: "Light mode",
        dark: "Dark mode"
      },
      fr: {
        dir: "ltr", speech: "fr-FR",
        skip: "Aller à la question",
        title: "Tuteur IA pour comprendre la technologie",
        sub: "Mode lecture seule : personne ne peut modifier le code ni exécuter de commandes.",
        quick: "Questions rapides :",
        nivel: "Niveau d'explication",
        basico: "Basique (quotidien, sans code)",
        tecnico: "Technique (concepts clés)",
        tema: "Sujet de vitrine",
        todos: "Tous les fichiers",
        qLabel: "Écrivez votre question",
        qPh: "Ex. Qu'est-ce qu'une API ?",
        qHint: "Appuyez sur Entrée pour envoyer ou Maj + Entrée pour une nouvelle ligne.",
        btn: "Demander",
        thinking: "Réflexion...",
        copy: "Copier l'explication",
        copied: " Explication copiée.",
        speak: "Écouter",
        stop: "Arrêter",
        history: "Historique de la session",
        light: "Mode clair",
        dark: "Mode sombre"
      },
      pt: {
        dir: "ltr", speech: "pt-PT",
        skip: "Ir para a pergunta",
        title: "Tutor IA para entender a tecnologia",
        sub: "Modo só de leitura: ninguém pode alterar o código nem executar comandos.",
        quick: "Perguntas rápidas:",
        nivel: "Nível de explicação",
        basico: "Básico (cotidiano, sem código)",
        tecnico: "Técnico (conceitos-chave)",
        tema: "Tema de vitrine",
        todos: "Todos os arquivos",
        qLabel: "Escreva sua pergunta",
        qPh: "Ex. O que é uma API?",
        qHint: "Pressione Enter para enviar ou Shift + Enter para nova linha.",
        btn: "Perguntar",
        thinking: "Pensando...",
        copy: "Copiar explicação",
        copied: " Explicação copiada.",
        speak: "Ouvir",
        stop: "Parar",
        history: "Histórico desta sessão",
        light: "Modo claro",
        dark: "Modo escuro"
      },
      ar: {
        dir: "rtl", speech: "ar-SA",
        skip: "انتقل إلى السؤال",
        title: "معلم الذكاء الاصطناعي لفهم التكنولوجيا",
        sub: "وضع القراءة فقط: لا يمكن لأحد تعديل الكود أو تنفيذ الأوامر على الخادم.",
        quick: "أسئلة سريعة:",
        nivel: "مستوى الشرح",
        basico: "أساسي (يومي بدون برمجة)",
        tecnico: "تقني (المفاهيم الأساسية)",
        tema: "موضوع العرض",
        todos: "جميع الملفات",
        qLabel: "اكتب سؤالك",
        qPh: "مثال: ما هي واجهة برمجة التطبيقات (API)؟",
        qHint: "اضغط Enter للإرسال أو Shift + Enter لسطر جديد.",
        btn: "اسأل",
        thinking: "جاري التفكير...",
        copy: "نسخ الشرح",
        copied: " تم نسخ الشرح.",
        speak: "استمع",
        stop: "إيقاف",
        history: "سجل هذه الجلسة",
        light: "الوضع الفاتح",
        dark: "الوضع الداكن"
      }
    };

    const html = document.documentElement;
    const langSel = document.getElementById("lang");
    const fsDec = document.getElementById("fs-dec");
    const fsInc = document.getElementById("fs-inc");
    const themeBtn = document.getElementById("theme-btn");
    const f = document.getElementById("f");
    const q = document.getElementById("q");
    const nivel = document.getElementById("nivel");
    const tema = document.getElementById("tema");
    const btn = document.getElementById("btn");
    const out = document.getElementById("out");
    const copyWrap = document.getElementById("copy-wrap");
    const copyBtn = document.getElementById("copy-btn");
    const speakBtn = document.getElementById("speak-btn");
    const copyStatus = document.getElementById("copy-status");
    const historySec = document.getElementById("history-sec");
    const historyList = document.getElementById("history-list");
    const quickBtns = document.querySelectorAll(".quick-btn");

    const HISTORY_KEY = "tutor_ia_history_v1";
    let currentLang = "es";
    let currentFs = 16;
    let lastRespuesta = "";

    function applyLang(code) {
      const t = I18N[code] || I18N.es;
      currentLang = code;
      html.lang = code;
      html.dir = t.dir;
      document.getElementById("skip-link").textContent = t.skip;
      document.getElementById("t-title").textContent = t.title;
      document.getElementById("t-sub").textContent = t.sub;
      document.getElementById("quick-title").textContent = t.quick;
      document.getElementById("t-nivel").textContent = t.nivel;
      document.getElementById("t-basico").textContent = t.basico;
      document.getElementById("t-tecnico").textContent = t.tecnico;
      document.getElementById("t-tema").textContent = t.tema;
      document.getElementById("t-todos").textContent = t.todos;
      document.getElementById("t-q-label").textContent = t.qLabel;
      q.placeholder = t.qPh;
      document.getElementById("q-hint").textContent = t.qHint;
      btn.textContent = t.btn;
      copyBtn.textContent = t.copy;
      speakBtn.textContent = t.speak;
      document.getElementById("history-title").textContent = t.history;
      const isLight = html.getAttribute("data-theme") === "light";
      themeBtn.textContent = isLight ? t.dark : t.light;
    }

    langSel.addEventListener("change", () => applyLang(langSel.value));

    fsDec.addEventListener("click", () => {
      currentFs = Math.max(13, currentFs - 2);
      html.style.setProperty("--fs", currentFs + "px");
    });
    fsInc.addEventListener("click", () => {
      currentFs = Math.min(24, currentFs + 2);
      html.style.setProperty("--fs", currentFs + "px");
    });

    themeBtn.addEventListener("click", () => {
      const isLight = html.getAttribute("data-theme") === "light";
      if (isLight) html.removeAttribute("data-theme");
      else html.setAttribute("data-theme", "light");
      applyLang(currentLang);
    });

    async function loadVitrina() {
      try {
        const res = await fetch("/api/vitrina");
        if (!res.ok) return;
        const data = await res.json();
        (data.archivos || []).forEach((file) => {
          const opt = document.createElement("option");
          opt.value = file;
          opt.textContent = file;
          tema.appendChild(opt);
        });
      } catch (_) {}
    }

    function addMetaLine(label, value) {
      if (!value) return;
      const p = document.createElement("p");
      p.className = "muted";
      const strong = document.createElement("strong");
      strong.textContent = label + ": ";
      p.appendChild(strong);
      p.appendChild(document.createTextNode(value));
      out.appendChild(p);
    }

    function setBusy(isBusy) {
      btn.disabled = isBusy;
      quickBtns.forEach((b) => { b.disabled = isBusy; });
      if (isBusy) btn.setAttribute("aria-busy", "true");
      else btn.removeAttribute("aria-busy");
    }

    function readHistory() {
      try { return JSON.parse(sessionStorage.getItem(HISTORY_KEY) || "[]"); }
      catch (_) { return []; }
    }

    function saveHistory(pregunta, respuesta) {
      const items = readHistory().filter((it) => it.q !== pregunta);
      items.unshift({ q: pregunta, a: respuesta });
      sessionStorage.setItem(HISTORY_KEY, JSON.stringify(items.slice(0, 5)));
      renderHistory();
    }

    function renderHistory() {
      const items = readHistory();
      historyList.textContent = "";
      if (!items.length) { historySec.hidden = true; return; }
      historySec.hidden = false;
      items.forEach((it) => {
        const li = document.createElement("li");
        const b = document.createElement("button");
        b.type = "button";
        b.className = "secondary quick-btn";
        b.textContent = it.q;
        b.addEventListener("click", () => { q.value = it.q; f.requestSubmit(); });
        li.appendChild(b);
        historyList.appendChild(li);
      });
    }

    quickBtns.forEach((b) => {
      b.addEventListener("click", () => { q.value = b.dataset.q || ""; f.requestSubmit(); });
    });

    copyBtn.addEventListener("click", async () => {
      if (!lastRespuesta) return;
      const t = I18N[currentLang] || I18N.es;
      try {
        await navigator.clipboard.writeText(lastRespuesta);
        copyStatus.textContent = t.copied;
      } catch (_) {
        copyStatus.textContent = " Error";
      }
    });

    speakBtn.addEventListener("click", () => {
      const t = I18N[currentLang] || I18N.es;
      if (!("speechSynthesis" in window) || !lastRespuesta) return;
      if (window.speechSynthesis.speaking) {
        window.speechSynthesis.cancel();
        speakBtn.textContent = t.speak;
        return;
      }
      const utter = new SpeechSynthesisUtterance(lastRespuesta);
      utter.lang = t.speech;
      utter.onend = () => { speakBtn.textContent = t.speak; };
      speakBtn.textContent = t.stop;
      window.speechSynthesis.speak(utter);
    });

    q.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); f.requestSubmit(); }
    });

    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const t = I18N[currentLang] || I18N.es;
      const pregunta = q.value.trim();
      if (!pregunta) {
        out.hidden = false;
        out.textContent = t.qLabel;
        q.focus();
        return;
      }

      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      setBusy(true);
      copyWrap.hidden = true;
      copyStatus.textContent = "";
      out.hidden = false;
      out.textContent = t.thinking;

      try {
        const res = await fetch("/api/preguntar", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            pregunta,
            nivel: nivel.value,
            tema: tema.value,
            idioma: currentLang
          })
        });
        const data = await res.json();
        if (!res.ok) {
          out.textContent = data.error || "Error";
          return;
        }
        lastRespuesta = data.respuesta || "";
        out.textContent = "";
        const main = document.createElement("p");
        main.textContent = lastRespuesta;
        out.appendChild(main);

        const chips = (data.conceptos_clave || []).join(" · ");
        const archivos = (data.archivos_revisados || []).join(", ");
        addMetaLine("Conceptos", chips);
        addMetaLine("Archivos revisados", archivos);
        addMetaLine("Origen", data.origen || "");
        addMetaLine("Siguiente idea", data.siguiente_pregunta || "");

        copyWrap.hidden = !lastRespuesta;
        if (lastRespuesta) saveHistory(pregunta, lastRespuesta);
      } catch (_) {
        out.textContent = "Error de conexión.";
      } finally {
        setBusy(false);
      }
    });

    if (window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
      html.setAttribute("data-theme", "light");
    }
    applyLang("es");
    loadVitrina();
    renderHistory();
  </script>
</body>
</html>
"""


def _log_event(status: int, path: str, origen: str = "") -> None:
    entry = {
        "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "status": status,
        "path": path,
    }
    if origen:
        entry["origen"] = origen
    print(json.dumps(entry, ensure_ascii=False), flush=True)


def allow_ip(ip: str) -> bool:
    now = time.monotonic()
    for key in list(rate_buckets.keys()):
        bucket = rate_buckets[key]
        while bucket and now - bucket[0] > RATE_WINDOW_SEC:
            bucket.popleft()
        if not bucket and key != ip:
            del rate_buckets[key]

    q = rate_buckets[ip]
    if len(q) >= RATE_MAX_REQ:
        return False
    q.append(now)
    return True


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, payload: dict, origen: str = "") -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
        _log_event(code, self.path, origen)

    def do_HEAD(self) -> None:
        if self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            return
        self.send_response(404)
        self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/":
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            _log_event(200, self.path)
            return
        if self.path == "/health":
            self._send_json(200, {"status": "ok"})
            return
        if self.path == "/manifest.json":
            self._send_json(200, MANIFEST)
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
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Cabecera Content-Length inválida."})
            return
        if length <= 0 or length > 4000:
            self._send_json(400, {"error": "Pregunta inválida o demasiado larga."})
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "JSON inválido."})
            return

        pregunta = str(body.get("pregunta") or "").strip()
        nivel = str(body.get("nivel") or "basico").strip().lower()
        if nivel not in ("basico", "tecnico"):
            nivel = "basico"
        tema = str(body.get("tema") or "").strip()
        idioma = str(body.get("idioma") or "es").strip().lower()
        if idioma not in ("es", "en", "fr", "pt", "ar"):
            idioma = "es"

        if not pregunta:
            self._send_json(400, {"error": "Escribe una pregunta."})
            return

        if idioma == "es":
            cached = cache.get(pregunta, nivel=nivel)
            if cached:
                cached["origen"] = "cache"
                self._send_json(200, cached, origen="cache")
                return

        pregunta_ctx = pregunta
        if tema:
            pregunta_ctx = f"[Tema: {tema}] {pregunta_ctx}"
        if nivel == "tecnico":
            pregunta_ctx = f"[Nivel técnico] {pregunta_ctx}"
        if idioma != "es":
            pregunta_ctx = f"[Responder en idioma: {idioma}] {pregunta_ctx}"

        result, origen = ask_tutor(VITRINA, pregunta_ctx)
        if idioma == "es" and origen.startswith("llm:"):
            cache.set(pregunta, result, nivel=nivel)
        result["origen"] = origen
        self._send_json(200, result, origen=origen)

    def log_message(self, fmt: str, *args) -> None:
        return


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    server = ThreadingHTTPServer((host, port), Handler)

    def _shutdown(_signum: int, _frame) -> None:
        _log_event(0, "shutdown", "sigterm")
        server.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    print(f"Tutor IA escuchando en http://{host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
