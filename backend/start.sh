#!/bin/sh
# Point d'entrée du conteneur Railway.
#
# Railpack exécute la startCommand SANS passer par un shell quand elle ne
# contient aucun opérateur shell (&&, ;, ...) — du coup ``${PORT:-8000}``
# n'était pas interpolé et uvicorn recevait le littéral ``${PORT:-8000}``
# comme port. En passant par ce script sh, l'interpolation fonctionne.
set -e

# NNPACK ne s'initialise pas sur le vCPU Railway (hardware non supporté) et
# torch émet un flood de warnings "Could not initialize NNPACK!" dès l'import.
# Bénins — torch retombe sur ses kernels CPU (MKL-DNN/ATen), l'inférence
# fonctionne pareil — mais bruyants et inquiétants dans les logs. Niveau ERROR :
# on garde les VRAIES erreurs c10, on masque les warnings.
export TORCH_CPP_LOG_LEVEL=ERROR

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
