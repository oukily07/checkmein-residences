#!/bin/bash
# Copy useful files from hotelcheck_deployment_ready to checkmein-residences
set -e

SRC="/Users/ilyassoukessou/Downloads/hotelcheck_deployment_ready"
DST="/Users/ilyassoukessou/Downloads/checkmein-residences"

EXCLUDES=(
  --exclude='.git'
  --exclude='__pycache__'
  --exclude='*.pyc'
  --exclude='*.pyo'
  --exclude='.venv'
  --exclude='venv'
  --exclude='env'
  --exclude='.DS_Store'
  --exclude='node_modules'
  --exclude='.next'
  --exclude='*.zip'
  --exclude='.env'
  --exclude='.env.*'
)

echo "--- Copying backend/ ---"
mkdir -p "$DST/backend"
rsync -a --delete "${EXCLUDES[@]}" "$SRC/backend/" "$DST/backend/"

echo "--- Copying frontend/ ---"
mkdir -p "$DST/frontend"
rsync -a --delete "${EXCLUDES[@]}" "$SRC/frontend/" "$DST/frontend/"

echo "--- Copying root configs ---"
for f in README.md .gitignore .python-version .nvmrc .prettierrc .eslintrc.json; do
  [ -f "$SRC/$f" ] && cp "$SRC/$f" "$DST/$f" 2>/dev/null || true
done

# Remove legacy QR code page from frontend
rm -rf "$DST/frontend/app/dashboard/qr" 2>/dev/null || true

# Remove the rename script (one-time tool, will redo properly)
rm -f "$DST/backend/scripts/rename_hotel_to_residence.py" 2>/dev/null || true

# Remove hotel-specific root docs
for f in \
  AGENT_BRIEF.md checklist_deploiement.md FIX_INSTRUCTIONS.md fix_trigger.py \
  LIVE_CAPTURE_SPEC.md NEXT_STEPS_2.md pivot_salamanca.md \
  rapport_revue_technique_v1.md RENTAL_CLIENT_ADAPTATION_1.md \
  report_deploiement.md report_latence.md report_securite.md setup_demo.py \
  reponses_client_salamanca.md UI_GUIDLINES.MD \
  "Comprendre notre client.pdf" "Fonctionnement du système.pdf" \
; do
  rm -f "$DST/$f" 2>/dev/null || true
done

echo ""
echo "✅ Project copied to $DST ($(du -sh "$DST" | cut -f1))"
echo ""
echo "Next: cd $DST && git init && git add -A && git commit -m 'init'"
