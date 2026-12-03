"""Server-Sent Events helpers for GET /api/runs/{id}/events.

Status: PLACEHOLDER (SYS-05, Wassim). To implement:
* format `id: <seq>\\nevent: <type>\\ndata: <RunEvent JSON>\\n\\n`
* replay events with seq > Last-Event-ID, then stream new ones; heartbeat comments
* stop after a terminal RunStatus
Polling (`after_seq`) is the first fallback and must stay available.
"""
