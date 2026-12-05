"""/api/v2: the canonical multi-tenant API contract (docs/adr/0008-api-versioning.md).

Routes are generated from `catalog.ENDPOINTS`. Unimplemented routes answer 501 NOT_IMPLEMENTED
with their ticket and owner. With TRACE_FEATURE_API_V2 off they answer 503 DISABLED. They
never return fake data.
"""
