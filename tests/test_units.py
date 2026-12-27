import pytest

from grocery_nl.tools.units import calculate_unit_price, parse_amount


@pytest.mark.parametrize(
    "amount,total,kind",
    [
        ("1 l", 1.0, "litre"),
        ("1,5 l", 1.5, "litre"),
        ("330ML", 0.33, "litre"),
        ("1lt", 1.0, "litre"),
        ("400 g", 0.4, "kilogram"),
        ("1 kg", 1.0, "kilogram"),
        ("20 stuks", 20, "piece"),
        ("2 x 35g", 0.07, "kilogram"),
        ("ca. 100 g", 0.1, "kilogram"),
    ],
)
def test_parse_amount(amount, total, kind):
    size = parse_amount(amount)
    assert size.total == pytest.approx(total)
    assert size.kind == kind


def test_unit_price_per_litre():
    assert calculate_unit_price(1.39, "1 l").per_unit == 1.39
    assert calculate_unit_price(2.69, "330ML").per_unit == 8.15


def test_approximate_weight_is_flagged():
    result = calculate_unit_price(3.39, "ca. 100 g")
    assert result.label == "€/kg"
    assert result.approximate is True


@pytest.mark.parametrize("amount", ["", "onbekend", "5 xyz", "0 l"])
def test_rejects_bad_amounts(amount):
    with pytest.raises(ValueError):
        calculate_unit_price(1.0, amount)


def test_rejects_non_positive_price():
    with pytest.raises(ValueError):
        calculate_unit_price(0, "1 l")
