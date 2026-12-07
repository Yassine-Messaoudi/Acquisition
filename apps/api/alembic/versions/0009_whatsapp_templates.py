"""WhatsApp message templates, example-site link on prospects, mobile number and opening hours on locations

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('locations', sa.Column('mobile', sa.String(length=60), nullable=True))
    op.add_column('locations', sa.Column('opening_hours', sa.Text(), nullable=True))
    op.add_column('opportunities', sa.Column('example_link', sa.String(length=500), nullable=True))

    op.create_table(
        'message_templates',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('workspace_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('workspaces.id'), nullable=False, index=True),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('channel', sa.String(length=20), nullable=False, server_default='whatsapp'),
        sa.Column('language', sa.String(length=2), nullable=False),
        sa.Column('step', sa.String(length=20), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('sort', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("language in ('en','fr','de')", name='message_template_language'),
        sa.CheckConstraint("step in ('first','follow_up')", name='message_template_step'),
        sa.CheckConstraint("channel in ('whatsapp')", name='message_template_channel'),
    )


def downgrade() -> None:
    op.drop_table('message_templates')
    op.drop_column('opportunities', 'example_link')
    op.drop_column('locations', 'opening_hours')
    op.drop_column('locations', 'mobile')
