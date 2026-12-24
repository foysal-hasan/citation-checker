"""Citation checker: drafts, their sources and each citation, visible only to their organization."""

from alembic import op

revision = "citation_checker_01"
down_revision = "0001"

TABLES = ("citation_checker_checks", "citation_checker_sources", "citation_checker_citations")


def upgrade() -> None:
    op.execute("""
    CREATE TABLE citation_checker_checks (
        id uuid PRIMARY KEY DEFAULT uuidv7(),
        org_id uuid NOT NULL REFERENCES organizations ON DELETE CASCADE,
        title text NOT NULL,
        draft text NOT NULL,
        units int NOT NULL,
        status text NOT NULL DEFAULT 'working' CHECK (status IN ('working', 'ready', 'failed')),
        error text,
        wants_ai boolean NOT NULL,
        ai_status text NOT NULL DEFAULT 'none' CHECK (ai_status IN ('none', 'working', 'ready', 'failed')),
        ai_run int NOT NULL DEFAULT 0,
        ai_error text,
        created_by text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX ON citation_checker_checks (org_id, id DESC);
    CREATE TABLE citation_checker_sources (
        org_id uuid NOT NULL REFERENCES organizations ON DELETE CASCADE,
        check_id uuid NOT NULL REFERENCES citation_checker_checks ON DELETE CASCADE,
        key text NOT NULL,
        body text NOT NULL,
        PRIMARY KEY (check_id, key)
    );
    CREATE INDEX ON citation_checker_sources (org_id);
    CREATE TABLE citation_checker_citations (
        org_id uuid NOT NULL REFERENCES organizations ON DELETE CASCADE,
        check_id uuid NOT NULL REFERENCES citation_checker_checks ON DELETE CASCADE,
        position int NOT NULL,
        claim text NOT NULL,
        key text NOT NULL,
        verdict text NOT NULL CHECK (verdict IN
            ('supported', 'partial', 'unsupported', 'needs-review', 'missing-source', 'not-judged')),
        passages jsonb NOT NULL,
        missing_numbers text[] NOT NULL,
        quotes text[] NOT NULL DEFAULT '{}',
        rejected_quotes text[] NOT NULL DEFAULT '{}',
        explanation text NOT NULL DEFAULT '',
        warnings text[] NOT NULL,
        PRIMARY KEY (check_id, position)
    );
    CREATE INDEX ON citation_checker_citations (org_id);
    """)
    for table in TABLES:
        op.execute(f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY own_organization ON {table} TO app
            USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
            WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
        """)


def downgrade() -> None:
    op.execute(f"DROP TABLE {', '.join(reversed(TABLES))}")
