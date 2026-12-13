from voxam.schema import apply_sql

revision = "voxam_05"
down_revision = 'voxam_04'
branch_labels = None
depends_on = None


def upgrade():
    apply_sql('V5__private_projects_and_evaluation_stop.sql')


def downgrade():
    raise RuntimeError("Voxam database downgrades require restoring a backup.")
