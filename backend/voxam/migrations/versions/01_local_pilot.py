from voxam.schema import apply_sql

revision = "voxam_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    apply_sql('V1__local_pilot.sql')


def downgrade():
    raise RuntimeError("Voxam database downgrades require restoring a backup.")
