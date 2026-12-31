"""Cross-cutting platform code: typed errors, ids and correlation, feature flags, PostgreSQL access.

Importing this package must not require the optional `platform` dependency group; only
`app.platform.db` does (SQLAlchemy + psycopg).
"""
