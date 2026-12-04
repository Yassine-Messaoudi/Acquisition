"""website checks

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-04 15:27:47.205018
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('website_checks',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('location_id', sa.UUID(), nullable=False),
    sa.Column('url', sa.Text(), nullable=False),
    sa.Column('host', sa.String(length=255), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('requested_by', sa.UUID(), nullable=True),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('result', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("status in ('queued','running','done','failed')", name='website_check_status'),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_website_check_host', 'website_checks', ['workspace_id', 'host', 'created_at'], unique=False)
    op.create_index('ix_website_check_ready', 'website_checks', ['status', 'created_at'], unique=False)
    op.create_index(op.f('ix_website_checks_location_id'), 'website_checks', ['location_id'], unique=False)
    op.create_index(op.f('ix_website_checks_workspace_id'), 'website_checks', ['workspace_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_website_checks_workspace_id'), table_name='website_checks')
    op.drop_index(op.f('ix_website_checks_location_id'), table_name='website_checks')
    op.drop_index('ix_website_check_ready', table_name='website_checks')
    op.drop_index('ix_website_check_host', table_name='website_checks')
    op.drop_table('website_checks')
