#!/bin/sh
# Waits for the database, applies migrations and syncs permission codes,
# then runs the container command (gunicorn by default).
set -e

echo "Waiting for the database..."
python - <<'EOF'
import os, sys, time
from sqlalchemy import create_engine, text

uri = os.environ.get("DATABASE_URI")
if not uri:
    sys.exit("DATABASE_URI is not set")
engine = create_engine(uri)
for attempt in range(30):
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        print("Database is ready.")
        break
    except Exception as exc:
        print(f"  not ready yet ({exc.__class__.__name__}), retrying...")
        time.sleep(2)
else:
    sys.exit("Database did not become ready in time")
EOF

if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    echo "Applying database migrations..."
    flask db upgrade
    echo "Syncing permission codes..."
    flask sync-permissions
fi

exec "$@"
