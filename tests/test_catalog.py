import json

import pytest

from grocery_nl.tools.ah import search_ah
from grocery_nl.tools.vomar import search_vomar

FIXTURE = [
    {"n": "ah", "u": "https://ah.example/p/", "c": "AH", "d": [
        {"n": "AH Halfvolle melk", "l": "a/1", "p": 1.39, "s": "1 l"},
        {"n": "Campina Halfvolle melk", "l": "b/2", "p": 1.45, "s": "1 l"},
        {"n": "AH Kipfilet", "l": "c/3", "p": 6.99, "s": "500 g"},
    ]},
    {"n": "vomar", "u": "https://vomar.example/p/", "c": "Vomar", "d": [
        {"n": "Arla melk hv 1lt", "l": "x/1", "p": 1.79, "s": "1L"},
    ]},
]


@pytest.fixture
def snapshot(tmp_path):
    path = tmp_path / "supermarkets.json"
    path.write_text(json.dumps(FIXTURE), encoding="utf-8")
    return path


def test_finds_all_query_tokens(snapshot):
    result = search_ah("halfvolle melk", path=snapshot)
    assert len(result["matches"]) == 2
    assert result["note"] is None


def test_brand_is_preferred(snapshot):
    result = search_ah("halfvolle melk", brand="Campina", path=snapshot)
    assert result["matches"][0]["name"] == "Campina Halfvolle melk"
    assert result["matches"][0]["brand_match"] is True


def test_unknown_brand_falls_back_with_note(snapshot):
    result = search_ah("halfvolle melk", brand="Hak", path=snapshot)
    assert result["matches"]
    assert "No product matched brand" in result["note"]


def test_unit_price_is_attached(snapshot):
    first = search_ah("halfvolle melk", path=snapshot)["matches"][0]
    assert first["unit_price"]["per_unit"] == 1.39
    assert first["unit_price"]["label"] == "€/L"


def test_missing_product_returns_empty(snapshot):
    assert search_vomar("kipfilet", path=snapshot)["matches"] == []


def test_empty_query_is_rejected(snapshot):
    with pytest.raises(ValueError):
        search_ah("   ", path=snapshot)
