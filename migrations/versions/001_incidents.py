import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "001"
down_revision = None


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "incidents",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("cluster", sa.String, nullable=False, index=True),
        sa.Column("at", sa.Integer, nullable=False, index=True),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("resolved", sa.Integer),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("embedding", Vector(512).with_variant(sa.LargeBinary(), "sqlite"), nullable=False),
    )
    op.create_table(
        "signals",
        sa.Column("name", sa.String, primary_key=True),
        sa.Column("data", sa.JSON, nullable=False),
    )


def downgrade():
    op.drop_table("signals")
    op.drop_table("incidents")
