# Contribuir

1. Haz un fork y trabaja en una rama nueva.
2. Mantén la regla de **solo lectura** para `vitrina/`: no añadas endpoints que escriban archivos ni ejecuten comandos arbitrarios.
3. Verifica la sintaxis antes de abrir un PR:
   `python3 -m py_compile cache_store.py tutor_core.py server.py vitrina/app.py`
4. No incluyas claves API, tokens ni archivos `.env` en commits.
