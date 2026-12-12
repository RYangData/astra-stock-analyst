"""Persistence layer — SQLite + typed repositories."""

from store.db import NotFoundError, connect, init_db

__all__ = ["connect", "init_db", "NotFoundError"]
