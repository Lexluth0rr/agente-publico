cat <<'FIN' > /home/krdonut/agente-publico/README.md
# Agente-Público (Tutor IA)

Servidor web ligero en Python (librería estándar, sin `npm`) para explicar tecnología a personas que no programan.

## Características
- **Solo lectura:** no modifica archivos ni ejecuta comandos del sistema.
- **Accesible (WCAG):** navegación por teclado, etiquetas `<label>`, `aria-live="polite"`, botón para copiar y modo oscuro de alto contraste.
- **Caché persistente:** responde al instante a preguntas frecuentes desde `cache_store.py`.
- **Límite de uso:** máximo 12 peticiones por minuto por IP con limpieza automática de memoria.
- **Listo para contenedor:** expone `GET /health` y `HEAD /health`, y soporta cierre limpio con `SIGTERM`.

## Ejecutar en local
```bash
python3 server.py
