import pytest

from flighty.tips.titles import EN_DASH, is_gone, is_mistake, price_in


@pytest.mark.parametrize(
    "title",
    [
        "ERROR FARE: New York to Auckland",
        "Is this a mistake fare? Business class to Asia",
        "Pricing error: Los Angeles to Tokyo $210 roundtrip",
        "Mistake-fare: Los Angeles to Tokyo",
        "Fare glitch: Los Angeles to Tokyo",
        "Mispriced business class to Seoul",
    ],
)
def test_the_wordings_of_a_mistake_fare_are_recognised(title):
    assert is_mistake(title)


def test_a_sale_is_no_mistake():
    assert not is_mistake("Delta fare sale to Europe")


@pytest.mark.parametrize(
    "title",
    [
        "DEAL GONE: Boston to Bergen $410",
        f"[FARE GONE] American {EN_DASH} $520: Los Angeles {EN_DASH} Tokyo",
        "[Expired] Los Angeles to Tokyo",
        "[DEAD] Los Angeles to Tokyo",
        "This fare is no longer available",
    ],
)
def test_the_wordings_of_a_deal_that_is_over_are_recognised(title):
    assert is_gone(title)


def test_a_deal_that_sells_fast_is_not_over():
    assert not is_gone("Going fast: Los Angeles to Tokyo")


@pytest.mark.parametrize(
    ("title", "price"),
    [
        ("San Diego to Lima for $1,250", 1250.0),
        ("Save $200: Los Angeles to Paris from $399", 399.0),
        ("$100 off: Los Angeles to Paris now $399", 399.0),
        ("Toronto to Lisbon for only $389 CAD roundtrip", None),
        ("Paris to Los Angeles for only €198", None),
        ("Vienna to Toronto from 350€", None),
        ("SAN to Lima from 250 dollars", None),
        ("SAN to Lima for US$250", 250.0),
        ("SAN to Lima for 250 USD", 250.0),
    ],
)
def test_the_price_is_the_first_dollar_amount_that_is_no_saving(title, price):
    assert price_in(title, "USD") == price


def test_a_price_in_another_currency_is_read_when_that_is_the_currency_in_use():
    assert price_in("Vienna to Toronto from 350€", "EUR") == 350.0
    assert price_in("Toronto to Lisbon for C$389", "CAD") == 389.0
