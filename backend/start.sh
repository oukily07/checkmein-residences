#!/bin/sh
# Point d'entrée du conteneur Railway.
#
# Railpack exécute la startCommand SANS passer par un shell quand elle ne
# contient aucun opérateur shell (&&, ;, ...) — du coup ``${PORT:-8000}``
# n'était pas interpolé et uvicorn recevait le littéral ``${PORT:-8000}``
# comme port. En passant par ce script sh, l'interpolation fonctionne.
set -e
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
