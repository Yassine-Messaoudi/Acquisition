"""phase 4 delivery operations

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-04 13:56:58.154468
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('backup_runs',
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('filename', sa.String(length=300), nullable=False),
    sa.Column('size_bytes', sa.BigInteger(), nullable=True),
    sa.Column('sha256', sa.String(length=64), nullable=True),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('details', sa.Text(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("kind in ('backup','restore_check')", name='backup_kind'),
    sa.CheckConstraint("status in ('ok','failed')", name='backup_status'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('export_jobs',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('requested_by', sa.UUID(), nullable=True),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('filename', sa.String(length=200), nullable=True),
    sa.Column('content_type', sa.String(length=80), nullable=True),
    sa.Column('content', sa.LargeBinary(), nullable=True),
    sa.Column('sha256', sa.String(length=64), nullable=True),
    sa.Column('size_bytes', sa.Integer(), nullable=True),
    sa.Column('row_counts', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("kind in ('full_json','prospects_csv','suppressions_csv','ledger_csv')", name='export_kind'),
    sa.CheckConstraint("status in ('queued','running','done','failed','expired')", name='export_status'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_export_jobs_workspace_id'), 'export_jobs', ['workspace_id'], unique=False)
    op.create_index('ix_export_ready', 'export_jobs', ['status', 'created_at'], unique=False)
    op.create_table('retention_policies',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('data_class', sa.String(length=40), nullable=False),
    sa.Column('keep_days', sa.Integer(), nullable=True),
    sa.Column('basis', sa.Text(), nullable=True),
    sa.Column('updated_by', sa.UUID(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('keep_days IS NULL OR keep_days >= 1', name='retention_keep_days'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workspace_id', 'data_class')
    )
    op.create_index(op.f('ix_retention_policies_workspace_id'), 'retention_policies', ['workspace_id'], unique=False)
    op.create_table('retention_runs',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('trigger', sa.String(length=20), nullable=False),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('actor', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_retention_runs_workspace_id'), 'retention_runs', ['workspace_id'], unique=False)
    op.create_table('care_plans',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('duties', sa.Text(), nullable=False),
    sa.Column('response_expectation', sa.Text(), nullable=False),
    sa.Column('included_minutes', sa.Integer(), nullable=False),
    sa.Column('exclusions', sa.Text(), nullable=False),
    sa.Column('cadence', sa.String(length=20), nullable=False),
    sa.Column('price', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('starts_on', sa.Date(), nullable=False),
    sa.Column('renewal_terms', sa.Text(), nullable=False),
    sa.Column('cancellation_terms', sa.Text(), nullable=False),
    sa.Column('subscriptions_owner', sa.Text(), nullable=False),
    sa.Column('agreement_evidence', sa.Text(), nullable=True),
    sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ends_on', sa.Date(), nullable=True),
    sa.Column('cancel_reason', sa.Text(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('is_fixture', sa.Boolean(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("cadence in ('monthly','quarterly','yearly')", name='care_cadence'),
    sa.CheckConstraint("status in ('draft','active','cancelled')", name='care_status'),
    sa.CheckConstraint('price >= 0 AND included_minutes >= 0', name='care_nonneg'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_care_plans_project_id'), 'care_plans', ['project_id'], unique=False)
    op.create_index(op.f('ix_care_plans_workspace_id'), 'care_plans', ['workspace_id'], unique=False)
    op.create_table('change_requests',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('est_hours', sa.Numeric(precision=8, scale=2), nullable=False),
    sa.Column('price', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('decision_method', sa.String(length=30), nullable=True),
    sa.Column('decision_evidence', sa.Text(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('is_fixture', sa.Boolean(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("status in ('proposed','accepted','declined','withdrawn')", name='cr_status'),
    sa.CheckConstraint('price >= 0 AND est_hours >= 0', name='cr_nonneg'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'number')
    )
    op.create_index(op.f('ix_change_requests_project_id'), 'change_requests', ['project_id'], unique=False)
    op.create_index(op.f('ix_change_requests_workspace_id'), 'change_requests', ['workspace_id'], unique=False)
    op.create_table('content_items',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('label', sa.String(length=300), nullable=False),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('required', sa.Boolean(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('due_on', sa.Date(), nullable=True),
    sa.Column('received_on', sa.Date(), nullable=True),
    sa.Column('use_basis', sa.String(length=30), nullable=True),
    sa.Column('use_basis_note', sa.Text(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("kind in ('business_details','text','image','logo','access','other')", name='content_kind'),
    sa.CheckConstraint("status in ('requested','received','accepted','not_needed')", name='content_status'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_content_items_project_id'), 'content_items', ['project_id'], unique=False)
    op.create_index(op.f('ix_content_items_workspace_id'), 'content_items', ['workspace_id'], unique=False)
    op.create_table('handovers',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('domain_owner', sa.Text(), nullable=True),
    sa.Column('hosting_owner', sa.Text(), nullable=True),
    sa.Column('access_confirmed', sa.Boolean(), nullable=False),
    sa.Column('backup_location', sa.Text(), nullable=True),
    sa.Column('guide_delivered', sa.Boolean(), nullable=False),
    sa.Column('care_decision', sa.String(length=20), nullable=False),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_by', sa.UUID(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("care_decision in ('undecided','care_plan','none')", name='handover_care'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id')
    )
    op.create_index(op.f('ix_handovers_workspace_id'), 'handovers', ['workspace_id'], unique=False)
    op.create_table('work_timers',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('opportunity_id', sa.UUID(), nullable=True),
    sa.Column('project_id', sa.UUID(), nullable=True),
    sa.Column('category', sa.String(length=30), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('running_since', sa.DateTime(timezone=True), nullable=True),
    sa.Column('accumulated_seconds', sa.Integer(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['opportunity_id'], ['opportunities.id'], ),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id')
    )
    op.create_index(op.f('ix_work_timers_workspace_id'), 'work_timers', ['workspace_id'], unique=False)
    op.create_table('revision_rounds',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('round_no', sa.Integer(), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('requested_on', sa.Date(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('within_allowance', sa.Boolean(), nullable=False),
    sa.Column('change_request_id', sa.UUID(), nullable=True),
    sa.Column('overage_reason', sa.Text(), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("status in ('open','done')", name='revision_status'),
    sa.ForeignKeyConstraint(['change_request_id'], ['change_requests.id'], ),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'round_no')
    )
    op.create_index(op.f('ix_revision_rounds_project_id'), 'revision_rounds', ['project_id'], unique=False)
    op.create_index(op.f('ix_revision_rounds_workspace_id'), 'revision_rounds', ['workspace_id'], unique=False)
    op.create_table('care_overage_decisions',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('care_plan_id', sa.UUID(), nullable=False),
    sa.Column('period_start', sa.Date(), nullable=False),
    sa.Column('over_minutes', sa.Integer(), nullable=False),
    sa.Column('decision', sa.String(length=20), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('invoice_id', sa.UUID(), nullable=True),
    sa.Column('decided_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("decision in ('bill_separately','absorbed','scope_change')", name='care_overage_decision'),
    sa.ForeignKeyConstraint(['care_plan_id'], ['care_plans.id'], ),
    sa.ForeignKeyConstraint(['invoice_id'], ['invoices.id'], ),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('care_plan_id', 'period_start')
    )
    op.create_index(op.f('ix_care_overage_decisions_care_plan_id'), 'care_overage_decisions', ['care_plan_id'], unique=False)
    op.create_index(op.f('ix_care_overage_decisions_workspace_id'), 'care_overage_decisions', ['workspace_id'], unique=False)
    op.add_column('expenses', sa.Column('category', sa.String(length=30), server_default='other', nullable=False))
    op.add_column('expenses', sa.Column('evidence_note', sa.Text(), nullable=True))
    op.add_column('invoices', sa.Column('care_plan_id', sa.UUID(), nullable=True))
    op.add_column('invoices', sa.Column('change_request_id', sa.UUID(), nullable=True))
    op.add_column('invoices', sa.Column('period_start', sa.Date(), nullable=True))
    op.add_column('invoices', sa.Column('period_end', sa.Date(), nullable=True))
    op.add_column('invoices', sa.Column('void_reason', sa.Text(), nullable=True))
    op.add_column('invoices', sa.Column('voided_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f('ix_invoices_care_plan_id'), 'invoices', ['care_plan_id'], unique=False)
    op.create_index('uq_invoice_care_period', 'invoices', ['care_plan_id', 'period_start'], unique=True, postgresql_where=sa.text("kind = 'care' AND status <> 'void'"))
    op.create_foreign_key('fk_invoices_change_request', 'invoices', 'change_requests', ['change_request_id'], ['id'])
    op.create_foreign_key('fk_invoices_care_plan', 'invoices', 'care_plans', ['care_plan_id'], ['id'])
    op.add_column('opportunities', sa.Column('erased_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('opportunities', sa.Column('erasure_reason', sa.Text(), nullable=True))
    op.add_column('payment_entries', sa.Column('reversed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('payment_entries', sa.Column('reversed_by', sa.UUID(), nullable=True))
    op.add_column('payment_entries', sa.Column('reversal_reason', sa.Text(), nullable=True))
    op.add_column('projects', sa.Column('content_override_reason', sa.Text(), nullable=True))
    op.add_column('projects', sa.Column('client_accepted_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('projects', sa.Column('client_acceptance_method', sa.String(length=30), nullable=True))
    op.add_column('projects', sa.Column('client_acceptance_evidence', sa.Text(), nullable=True))
    op.add_column('tasks', sa.Column('status_reason', sa.Text(), nullable=True))
    op.create_check_constraint('invoice_kind', 'invoices', "kind in ('deposit','balance','other','change','care','care_extra')")
    op.create_check_constraint('expense_has_subject', 'expenses', 'project_id IS NOT NULL OR opportunity_id IS NOT NULL')
    op.create_check_constraint('task_status', 'tasks', "status in ('todo','doing','done','not_applicable')")
    # ### end Alembic commands ###


def downgrade() -> None:
    op.drop_constraint('task_status', 'tasks', type_='check')
    op.drop_constraint('expense_has_subject', 'expenses', type_='check')
    op.drop_constraint('invoice_kind', 'invoices', type_='check')
    op.drop_column('tasks', 'status_reason')
    op.drop_column('projects', 'client_acceptance_evidence')
    op.drop_column('projects', 'client_acceptance_method')
    op.drop_column('projects', 'client_accepted_at')
    op.drop_column('projects', 'content_override_reason')
    op.drop_column('payment_entries', 'reversal_reason')
    op.drop_column('payment_entries', 'reversed_by')
    op.drop_column('payment_entries', 'reversed_at')
    op.drop_column('opportunities', 'erasure_reason')
    op.drop_column('opportunities', 'erased_at')
    op.drop_constraint('fk_invoices_care_plan', 'invoices', type_='foreignkey')
    op.drop_constraint('fk_invoices_change_request', 'invoices', type_='foreignkey')
    op.drop_index('uq_invoice_care_period', table_name='invoices', postgresql_where=sa.text("kind = 'care' AND status <> 'void'"))
    op.drop_index(op.f('ix_invoices_care_plan_id'), table_name='invoices')
    op.drop_column('invoices', 'voided_at')
    op.drop_column('invoices', 'void_reason')
    op.drop_column('invoices', 'period_end')
    op.drop_column('invoices', 'period_start')
    op.drop_column('invoices', 'change_request_id')
    op.drop_column('invoices', 'care_plan_id')
    op.drop_column('expenses', 'evidence_note')
    op.drop_column('expenses', 'category')
    op.drop_index(op.f('ix_care_overage_decisions_workspace_id'), table_name='care_overage_decisions')
    op.drop_index(op.f('ix_care_overage_decisions_care_plan_id'), table_name='care_overage_decisions')
    op.drop_table('care_overage_decisions')
    op.drop_index(op.f('ix_revision_rounds_workspace_id'), table_name='revision_rounds')
    op.drop_index(op.f('ix_revision_rounds_project_id'), table_name='revision_rounds')
    op.drop_table('revision_rounds')
    op.drop_index(op.f('ix_work_timers_workspace_id'), table_name='work_timers')
    op.drop_table('work_timers')
    op.drop_index(op.f('ix_handovers_workspace_id'), table_name='handovers')
    op.drop_table('handovers')
    op.drop_index(op.f('ix_content_items_workspace_id'), table_name='content_items')
    op.drop_index(op.f('ix_content_items_project_id'), table_name='content_items')
    op.drop_table('content_items')
    op.drop_index(op.f('ix_change_requests_workspace_id'), table_name='change_requests')
    op.drop_index(op.f('ix_change_requests_project_id'), table_name='change_requests')
    op.drop_table('change_requests')
    op.drop_index(op.f('ix_care_plans_workspace_id'), table_name='care_plans')
    op.drop_index(op.f('ix_care_plans_project_id'), table_name='care_plans')
    op.drop_table('care_plans')
    op.drop_index(op.f('ix_retention_runs_workspace_id'), table_name='retention_runs')
    op.drop_table('retention_runs')
    op.drop_index(op.f('ix_retention_policies_workspace_id'), table_name='retention_policies')
    op.drop_table('retention_policies')
    op.drop_index('ix_export_ready', table_name='export_jobs')
    op.drop_index(op.f('ix_export_jobs_workspace_id'), table_name='export_jobs')
    op.drop_table('export_jobs')
    op.drop_table('backup_runs')
    # ### end Alembic commands ###
