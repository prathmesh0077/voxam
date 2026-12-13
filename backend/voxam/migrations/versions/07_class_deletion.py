from voxam.schema import apply_sql

revision = "voxam_07"
down_revision = 'voxam_06'
branch_labels = None
depends_on = None


def upgrade():
    apply_sql('V7__class_deletion.sql')


def downgrade():
    raise RuntimeError("Voxam database downgrades require restoring a backup.")
