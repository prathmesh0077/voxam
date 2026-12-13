from voxam.schema import apply_sql

revision = "voxam_11"
down_revision = 'voxam_10'
branch_labels = None
depends_on = None


def upgrade():
    apply_sql('V11__rubric_presets.sql')


def downgrade():
    raise RuntimeError("Voxam database downgrades require restoring a backup.")
