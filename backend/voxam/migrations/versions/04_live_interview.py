from voxam.schema import apply_sql

revision = "voxam_04"
down_revision = 'voxam_03'
branch_labels = None
depends_on = None


def upgrade():
    apply_sql('V4__live_interview.sql')


def downgrade():
    raise RuntimeError("Voxam database downgrades require restoring a backup.")
