from voxam.schema import apply_sql

revision = "voxam_02"
down_revision = 'voxam_01'
branch_labels = None
depends_on = None


def upgrade():
    apply_sql('V2__account_avatars.sql')


def downgrade():
    raise RuntimeError("Voxam database downgrades require restoring a backup.")
