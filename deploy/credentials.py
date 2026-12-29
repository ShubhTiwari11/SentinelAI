"""Generate private, installation-specific Compose credentials once."""

import os
import secrets
from pathlib import Path

path = Path(".env")
current = path.read_text().splitlines() if path.exists() else []
os.umask(0o077)
with path.open("a") as file:
    for key in ("SENTINEL_DB_PASSWORD", "SENTINEL_GRAFANA_PASSWORD"):
        if not any(line.startswith(key + "=") for line in current):
            file.write(f"\n{key}={secrets.token_hex(24)}\n")
