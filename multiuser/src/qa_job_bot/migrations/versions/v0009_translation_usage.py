from alembic import op

revision = "0009_translation_usage"
down_revision = "0008_posting_tasks"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("usage_events", "usage_reservations"):
        op.alter_column(table, "task_id", nullable=True)


def downgrade():
    for table in ("usage_events", "usage_reservations"):
        op.alter_column(table, "task_id", nullable=False)
