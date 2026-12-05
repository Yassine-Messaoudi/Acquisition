"""contact log (calls, visits, messages outside email) and do-not-contact

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-05
"""
from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('opportunities', sa.Column('do_not_contact_at', sa.DateTime(timezone=True), nullable=True))
    op.create_table('contact_logs',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('opportunity_id', sa.UUID(), nullable=False),
    sa.Column('contact_id', sa.UUID(), nullable=True),
    sa.Column('channel', sa.String(length=20), nullable=False),
    sa.Column('direction', sa.String(length=10), nullable=False),
    sa.Column('outcome', sa.String(length=20), nullable=False),
    sa.Column('spoke_with', sa.String(length=200), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('happened_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('follow_up_on', sa.Date(), nullable=True),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('is_fixture', sa.Boolean(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("channel in ('phone','visit','sms','whatsapp','social','other')", name='contact_log_channel'),
    sa.CheckConstraint("direction in ('outbound','inbound')", name='contact_log_direction'),
    sa.CheckConstraint("outcome in ('no_answer','left_message','call_back','interested','not_interested',"
                       "'do_not_contact','other')", name='contact_log_outcome'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.ForeignKeyConstraint(['opportunity_id'], ['opportunities.id'], ),
    sa.ForeignKeyConstraint(['contact_id'], ['contacts.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_contact_log_opp', 'contact_logs', ['opportunity_id', 'happened_at'], unique=False)
    op.create_index(op.f('ix_contact_logs_workspace_id'), 'contact_logs', ['workspace_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_contact_logs_workspace_id'), table_name='contact_logs')
    op.drop_index('ix_contact_log_opp', table_name='contact_logs')
    op.drop_table('contact_logs')
    op.drop_column('opportunities', 'do_not_contact_at')
