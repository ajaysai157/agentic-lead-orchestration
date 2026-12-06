"""Shared FastAPI dependencies."""

from backend.core.security import enforce_rate_limit, verify_admin_api_key
from backend.database import get_db

__all__ = ["get_db", "verify_admin_api_key", "enforce_rate_limit"]
