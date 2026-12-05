"""TEN-05 unit tests: CSV rows -> record dicts. No database."""

from __future__ import annotations

import pytest

from app.imports.csv_records import CsvError, parse


def test_rows_become_records_with_types_nesting_and_lists():
    content = (
        "\ufeffid,type,site_id,capacity.pallets,cost_per_km_minor,note,leg_ids,flag,empty\n"
        "T-07,REEFER,HUB-N,18,120,null,L-12;L-30,true,\n"
        "\n"
    )
    assert parse(content) == [
        {
            "id": "T-07",
            "type": "REEFER",
            "site_id": "HUB-N",
            "capacity": {"pallets": 18},
            "cost_per_km_minor": 120,
            "note": None,
            "leg_ids": ["L-12", "L-30"],
            "flag": True,
        }
    ]


def test_json_cells_and_decimals():
    rows = parse('origin,destination,distance_km,extra\nHUB-N,HUB-S,100.5,"{""a"": 1}"\n')
    assert rows == [
        {"origin": "HUB-N", "destination": "HUB-S", "distance_km": 100.5, "extra": {"a": 1}}
    ]


def test_an_empty_file_is_refused():
    with pytest.raises(CsvError):
        parse("")
