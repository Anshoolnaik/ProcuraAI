"""Import every model so Base.metadata is complete (used by Alembic and tests)."""
from app.models.organization import Organization
from app.models.user import User

__all__ = ["Organization", "User"]
