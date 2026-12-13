from voxam.schema import apply_sql

revision = "voxam_10"
down_revision = 'voxam_09'
branch_labels = None
depends_on = None


def upgrade():
    apply_sql('V10__attempt_start_time.sql')


def downgrade():
    raise RuntimeError("Voxam database downgrades require restoring a backup.")
