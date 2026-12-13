from voxam.schema import apply_sql

revision = "voxam_08"
down_revision = 'voxam_07'
branch_labels = None
depends_on = None


def upgrade():
    apply_sql('V8__project_deletion_and_exam_backoff.sql')


def downgrade():
    raise RuntimeError("Voxam database downgrades require restoring a backup.")
