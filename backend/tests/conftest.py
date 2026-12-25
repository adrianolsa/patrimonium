import os
from pathlib import Path

os.environ.setdefault("AUTH_MODE", "local")
os.environ.setdefault("SECRET_KEY", "teste-local")
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://patrimonium:patrimonium_local@localhost:5432/patrimonium",
)
os.environ.setdefault("UPLOAD_DIR", str(Path("/tmp/patrimonium-uploads")))
