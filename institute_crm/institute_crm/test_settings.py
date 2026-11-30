"""Test settings for local verification without a pgvector-enabled PostgreSQL.

Production settings are unchanged. The RAG app stays installed (its URLs and
models still load) but its pgvector migration is replaced with a no-vector
equivalent so the test database can be built on a plain PostgreSQL server.
"""
from .settings import *  # noqa: F401,F403

MIGRATION_MODULES = {  # noqa: F405
    **getattr(globals(), "MIGRATION_MODULES", {}),
    "rag": "institute_crm.test_rag_migrations",
}
