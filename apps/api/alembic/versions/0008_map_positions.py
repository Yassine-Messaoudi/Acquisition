"""map positions and OpenStreetMap references on locations

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-05
"""
from alembic import op
import sqlalchemy as sa

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('locations', sa.Column('latitude', sa.Numeric(9, 6), nullable=True))
    op.add_column('locations', sa.Column('longitude', sa.Numeric(9, 6), nullable=True))
    op.add_column('locations', sa.Column('osm_ref', sa.String(length=40), nullable=True))
    op.create_index('uq_location_osm_ref', 'locations', ['workspace_id', 'osm_ref'], unique=True,
                    postgresql_where=sa.text('osm_ref IS NOT NULL'))


def downgrade() -> None:
    op.drop_index('uq_location_osm_ref', table_name='locations')
    op.drop_column('locations', 'osm_ref')
    op.drop_column('locations', 'longitude')
    op.drop_column('locations', 'latitude')
