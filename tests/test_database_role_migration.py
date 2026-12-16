"""Guard against embedding credentials and granting schema-creation rights."""
import re
import pytest
from pathlib import Path

MIGRATION = Path(__file__).resolve().parents[1] / 'supabase/migrations/0001_testpilot_schema.sql'


def test_migration_does_not_set_a_role_password():
    sql = MIGRATION.read_text()
    if re.search(r'\b(?:ALTER|CREATE)\s+(?:ROLE|USER)\b[^;]*\bPASSWORD\b', sql, re.I | re.S):
        pytest.fail('Migration must not set role passwords', pytrace=False)


def test_app_role_has_only_explicit_runtime_grants():
    sql = MIGRATION.read_text()
    assert not re.search(r'GRANT\s+CREATE\s+ON\s+SCHEMA\s+public\s+TO\s+testpilot_app', sql, re.I)
    assert not re.search(r'ALTER\s+DEFAULT\s+PRIVILEGES', sql, re.I)
    assert re.search(r'GRANT\s+SELECT,\s*INSERT,\s*UPDATE,\s*DELETE\s+ON\s+users,\s*api_keys,\s*subscriptions,\s*usage_logs,\s*failure_analyses\s+TO\s+testpilot_app', sql, re.I)
