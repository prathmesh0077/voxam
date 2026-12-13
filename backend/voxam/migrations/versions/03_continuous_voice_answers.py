from voxam.schema import apply_sql

revision = "voxam_03"
down_revision = 'voxam_02'
branch_labels = None
depends_on = None


def upgrade():
    apply_sql('V3__continuous_voice_answers.sql')


def downgrade():
    raise RuntimeError("Voxam database downgrades require restoring a backup.")
