"""Keep application imports and session tests away from the operator's state."""

import os
import secrets


# The app initializes the database at import time, before fixtures run.
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["OPENBALANCER_JWT_SECRET"] = secrets.token_hex(32)
os.environ["CORS_ORIGINS"] = "[]"

# Never export test traffic to a developer’s configured collector.
os.environ.pop("OTEL_EXPORTER_OTLP_ENDPOINT", None)
