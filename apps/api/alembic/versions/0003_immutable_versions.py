"""Database-level immutability for saved planning scenarios, proposal content and quote calculations.

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE FUNCTION caw_reject_scenario_update() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      RAISE EXCEPTION 'revenue scenarios are immutable; save a new version that supersedes this one'
        USING ERRCODE = 'restrict_violation';
    END $$;
    CREATE TRIGGER revenue_scenarios_immutable BEFORE UPDATE ON revenue_scenarios
      FOR EACH ROW EXECUTE FUNCTION caw_reject_scenario_update();

    CREATE FUNCTION caw_guard_proposal_content() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.snapshot IS DISTINCT FROM OLD.snapshot OR NEW.rendered_html IS DISTINCT FROM OLD.rendered_html
         OR NEW.content_hash IS DISTINCT FROM OLD.content_hash OR NEW.total IS DISTINCT FROM OLD.total
         OR NEW.deposit_amount IS DISTINCT FROM OLD.deposit_amount OR NEW.version_no IS DISTINCT FROM OLD.version_no
         OR NEW.currency IS DISTINCT FROM OLD.currency OR NEW.quote_version_id IS DISTINCT FROM OLD.quote_version_id THEN
        RAISE EXCEPTION 'proposal content is immutable; create a new proposal version' USING ERRCODE = 'restrict_violation';
      END IF;
      RETURN NEW;
    END $$;
    CREATE TRIGGER proposals_content_immutable BEFORE UPDATE ON proposals
      FOR EACH ROW EXECUTE FUNCTION caw_guard_proposal_content();

    CREATE FUNCTION caw_guard_quote_calc() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.inputs IS DISTINCT FROM OLD.inputs OR NEW.breakdown IS DISTINCT FROM OLD.breakdown
         OR NEW.final_price IS DISTINCT FROM OLD.final_price OR NEW.price_floor IS DISTINCT FROM OLD.price_floor
         OR NEW.calc_version IS DISTINCT FROM OLD.calc_version THEN
        RAISE EXCEPTION 'quote calculations are immutable; calculate a new quote version' USING ERRCODE = 'restrict_violation';
      END IF;
      RETURN NEW;
    END $$;
    CREATE TRIGGER quote_versions_calc_immutable BEFORE UPDATE ON quote_versions
      FOR EACH ROW EXECUTE FUNCTION caw_guard_quote_calc();
    """)


def downgrade() -> None:
    op.execute("""
    DROP TRIGGER IF EXISTS quote_versions_calc_immutable ON quote_versions;
    DROP FUNCTION IF EXISTS caw_guard_quote_calc();
    DROP TRIGGER IF EXISTS proposals_content_immutable ON proposals;
    DROP FUNCTION IF EXISTS caw_guard_proposal_content();
    DROP TRIGGER IF EXISTS revenue_scenarios_immutable ON revenue_scenarios;
    DROP FUNCTION IF EXISTS caw_reject_scenario_update();
    """)
