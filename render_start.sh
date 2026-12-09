#!/usr/bin/env bash
# Start command for Render (see render.yaml).
#
# A free Render instance starts with an empty disk every time it boots, so
# this builds the SQLite database from the team's shared (Supabase) data,
# trains the CO2 model, and then serves the app with gunicorn.
set -euo pipefail
export FLASK_APP=run

flask db upgrade

# Each step may fail (no SHARED_DATABASE_URL, or data already here); the app
# still starts, and both steps can be repeated from Settings and Prediction.
flask data pull-shared || echo "Shared data was not loaded; starting with the data already here."
flask model train || echo "The model was not trained; train it from the Prediction page."

exec gunicorn run:app --bind "0.0.0.0:${PORT:-10000}" --workers 1 --threads 4 --timeout 300
