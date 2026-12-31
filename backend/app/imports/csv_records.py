"""CSV -> network record dicts (TEN-05). One CSV file holds one kind of record; each row is
one record and each column one field of the WorldSnapshotV2 item:

    id,type,site_id,capacity.pallets,cost_per_km_minor,available_from,available_until
    T-07,REEFER,HUB-N,18,120,0,1440

* a dotted column (`capacity.pallets`) fills a nested object;
* a list column (`leg_ids`, `shipment_ids`) takes values separated by `;` (`L-12;L-30`);
* an empty cell is left out (the model's default applies), `null` is an explicit null;
* numbers, `true`/`false` and JSON (`{...}`, `[...]`) are converted; everything else is text.
Problems in the values are reported by the snapshot validation, row by row, never raised here.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any

MAX_ROWS = 5000
LIST_FIELDS = frozenset({"leg_ids", "shipment_ids"})


class CsvError(ValueError):
    """The file itself is unusable (no header, too many rows)."""


def _value(column: str, raw: str) -> Any:
    text = raw.strip()
    if column.split(".")[-1] in LIST_FIELDS:
        return [part.strip() for part in text.split(";") if part.strip()]
    if text == "null":
        return None
    if text in ("true", "false"):
        return text == "true"
    if text[:1] in "[{":
        try:
            return json.loads(text)
        except ValueError:
            return text
    for cast in (int, float):
        try:
            return cast(text)
        except ValueError:
            pass
    return text


def parse(content: str) -> list[dict[str, Any]]:
    reader = csv.reader(io.StringIO(content.lstrip("\ufeff")))
    header = next(reader, None)
    if not header or not any(h.strip() for h in header):
        raise CsvError("the CSV file has no header row")
    columns = [h.strip() for h in header]
    records: list[dict[str, Any]] = []
    for line, row in enumerate(reader, start=2):
        if not any(cell.strip() for cell in row):
            continue
        if len(records) >= MAX_ROWS:
            raise CsvError(f"more than {MAX_ROWS} rows")
        record: dict[str, Any] = {}
        for column, cell in zip(columns, row, strict=False):
            if not column or cell.strip() == "":
                continue
            target, *path = column.split(".")
            if path:
                node = record.setdefault(target, {})
                for key in path[:-1]:
                    node = node.setdefault(key, {})
                node[path[-1]] = _value(column, cell)
            else:
                record[target] = _value(column, cell)
        if len(row) > len(columns):
            record["__extra_cells__"] = line  # surfaces as a schema issue (unknown field)
        records.append(record)
    return records
