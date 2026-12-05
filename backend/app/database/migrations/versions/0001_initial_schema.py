"""Initial ATLAS-50 18-table schema baseline.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-05
"""

from alembic import op

from app.database import models  # noqa: F401
from app.database.session import Base

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
