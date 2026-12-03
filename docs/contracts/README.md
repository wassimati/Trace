# Contracts

| Path | What it is | Edited by hand? |
|---|---|---|
| `openapi.json` | OpenAPI exported from the FastAPI app (all routes, incl. planned ones returning 501) | No — `make contracts` |
| `examples/*.json` | Illustrative request/response payloads | Yes |
| `examples/manifest.json` | Maps each example to the Pydantic model that validates it | Yes (add new examples here) |
| `../../web/src/mocks/fixtures/` | Copies of the examples for frontend mock mode | No — generated |
| `../../web/src/api/generated/openapi.ts` | TypeScript types generated from `openapi.json` | No — generated |

**Examples are illustrative.** Results carry `origin: "FIXTURE"`; numeric values come
from the playbook's hand calculations of the mini fixture and are **not measured** by the
engine. `dependency_edge_multi.json` references `L-18`, which is not in the fixture — it
only demonstrates parallel constraints.

Commands:

```bash
make contracts        # export OpenAPI, validate + copy examples, regenerate TS types
make contracts-check  # fail if any generated artefact is out of date (CI runs this)
```

Procedure for changing a contract: [../api-contracts.md](../api-contracts.md#changing-a-contract).
