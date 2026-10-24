"""Add safe request structure diagnostics and configured recipient field."""

from alembic import op
import sqlalchemy as sa


revision = "0003_diagnostics"
down_revision = "0002_generic_provider"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("routes", sa.Column("recipient_field", sa.String(100), nullable=True))
    op.add_column("request_logs", sa.Column("response_check", sa.String(40), nullable=True))
    op.add_column("request_logs", sa.Column("request_shape", sa.JSON(), nullable=True))
    op.add_column("request_logs", sa.Column("outbound_shape", sa.JSON(), nullable=True))
    op.add_column("request_logs", sa.Column("missing_fields", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("request_logs", "missing_fields")
    op.drop_column("request_logs", "outbound_shape")
    op.drop_column("request_logs", "request_shape")
    op.drop_column("request_logs", "response_check")
    op.drop_column("routes", "recipient_field")
