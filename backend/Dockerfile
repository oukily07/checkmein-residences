# --- Image de déploiement Railway : backend FastAPI + OCR torch (CPU) ---
FROM python:3.13-slim

# Python en non-buffered : les logs arrivent en temps réel dans Railway.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 0. Libs système pour OpenCV headless. ``cv2`` lie ``libgthread-2.0.so.0``
#    (glib), absent de ``python:*-slim`` → ``import cv2`` lève ImportError au
#    démarrage de l'app. ``libglib2.0-0`` fournit ces deux .so ; la variante
#    headless n'a pas besoin de libGL.
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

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

# 4. Port d'écoute. Railway injecte $PORT — start.sh fait l'interpolation
#    (${PORT:-8000}), puisque ni l'exec form du CMD ni une startCommand sans
#    opérateur shell ne l'interpolent.
EXPOSE 8000

# Lancer via start.sh pour que $PORT soit bien interpolé.
CMD ["sh", "/app/start.sh"]
