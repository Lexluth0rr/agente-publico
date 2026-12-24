FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8080

WORKDIR /app

# Solo código de vitrina y servidor (sin datos sensibles ni montajes del host)
COPY vitrina ./vitrina
COPY cache_store.py tutor_core.py server.py ./

# Usuario sin privilegios
RUN useradd -m -u 10001 tutoruser && mkdir -p /app/.data && chown -R tutoruser:tutoruser /app
USER tutoruser

EXPOSE 8080
CMD ["python3", "server.py"]
