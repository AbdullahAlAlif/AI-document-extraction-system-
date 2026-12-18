"""Tests use SQLite unless a test explicitly supplies another database."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")