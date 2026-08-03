# --- Image de déploiement Railway : backend FastAPI + OCR torch (CPU) ---
FROM python:3.13-slim

# Python en non-buffered : les logs arrivent en temps réel dans Railway.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 1. torch CPU épinglé sur la wheel CPU-only de l'index officiel.
#    Sans ce pin, pip prendrait le torch 2.13.0 de PyPI — bundle CUDA ~2 Go,
#    inutile en CPU-only et risqué dans un conteneur 2 Go de RAM.
#    ``2.9.1+cpu`` n'existe que sur cet index : pip ne peut pas se tromper.
RUN pip install "torch==2.9.1+cpu" --extra-index-url https://download.pytorch.org/whl/cpu

# 2. Reste des dépendances. torch déjà installé → requirements.txt ne le
#    re-télécharge pas (le --extra-index-url y est conservé sans effet).
COPY requirements.txt .
RUN pip install -r requirements.txt

# 3. Code applicatif — le .dockerignore exclut .env (secrets), tests, .git.
COPY . .

# 4. Port d'écoute. Railway injecte $PORT (voir railway.json : uvicorn l'utilise).
EXPOSE 8000

# Fallback si railway.json n'est pas pris en compte (l'exec form ne peut pas
# interpoler $PORT — railway.json fait l'interpolation).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
