"""SQLite connection management (stdlib sqlite3).

Status: NOT IMPLEMENTED — owner: Wassim, ticket SYS-05.

Path from Settings.db_path. Single worker; WAL mode; schema for sessions, runs,
run_events, scenarios. Stores session/run records only — not a normalized copy
of the logistics world.
"""
