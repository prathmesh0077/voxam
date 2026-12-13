from voxam.schema import apply_sql

revision = "voxam_06"
down_revision = 'voxam_05'
branch_labels = None
depends_on = None


def upgrade():
    apply_sql('V6__optional_class_section.sql')


def downgrade():
    raise RuntimeError("Voxam database downgrades require restoring a backup.")
