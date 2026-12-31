#!/bin/sh
# Starts the hosted demo: its own Postgres, with the history moved up to yesterday, then the app.
set -e
pg_ctl -w -l /tmp/postgres.log start
python -m clearwise.sim.hosted_demo shift
exec uvicorn clearwise.main:app --host 0.0.0.0 --port "${PORT:-8000}" \
  --proxy-headers --forwarded-allow-ips '*'
