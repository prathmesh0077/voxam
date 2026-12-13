from voxam.schema import apply_sql

revision = "voxam_09"
down_revision = 'voxam_08'
branch_labels = None
depends_on = None


def upgrade():
    apply_sql('V9__evaluation_question_limit.sql')


def downgrade():
    raise RuntimeError("Voxam database downgrades require restoring a backup.")
