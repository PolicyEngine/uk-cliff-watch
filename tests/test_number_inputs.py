"""Check that inputs are numbers, in requests and in the model's household."""

import copy
import json
import math
import threading
from http.client import HTTPConnection
from http.server import HTTPServer

import pytest
from policyengine_uk.tax_benefit_system import system

from api import calculate, households, regions, series
from api._shared import parse_series_options
from uk_cliff_watch import calculator
from uk_cliff_watch.dev_server import DevApiHandler
from uk_cliff_watch.number_inputs import (
    NumberInputError,
    parse_number_text,
    read_number_inputs,
)

HOUSEHOLD = {
    "people": {
        "abc": {
            "age": {"2026": 40},
            "employment_income": {"2026": "1200", "2027": None},
            "is_disabled_for_benefits": {"2026": True},
        }
    },
    "households": {
        "home": {
            "members": ["abc"],
            "region": {"2026": "LONDON"},
            "council_tax_band": {"2026": "D"},
        }
    },
    "axes": [[{"name": "employment_income", "min": 0, "max": 9, "count": 2}]],
}

REQUEST = {
    "region": "LONDON",
    "earned_income": 12000,
    "year": 2026,
    "rent_annual": 9000,
    "childcare_expenses_annual": 1200,
    "savings": 500,
    "partner_earnings": 4000,
    "pension_income": 300,
    "self_employment_income": 200,
    "other_unearned_income": 100,
    "people": [
        {"kind": "adult", "age": 35, "is_carer": True, "care_hours": 40},
        {"kind": "adult", "age": 36, "is_carer": True, "care_hours": 37},
        {"kind": "child", "age": 4},
    ],
}
# A top above the shortest range the app will draw, so it reaches the model.
SERIES = {"min_earned_income": 3000, "max_earned_income": 120000, "step": 1000}
ROUTES = {
    "calculate": calculate.handler,
    "series": series.handler,
    "regions": regions.handler,
    "households": households.handler,
}
NOT_NUMBERS = ["abc", "12 apples", "1,200", "nan", "Infinity", "", ["1200"]]


# Reading text


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("1200", 1200),
        (" 12.5 ", 12.5),
        ("-3", -3),
        (".5", 0.5),
        ("1e3", 1000.0),
        ("Infinity", math.inf),
        ("12." + "0" * 97, 12.0),
    ],
)
def test_parse_number_text_reads_one_written_number(text, number):
    assert parse_number_text(text) == number


@pytest.mark.parametrize(
    "text",
    ["", " ", "abc", "12 apples", "1,200", "1_000", "nan", "1e999", "1\n"]
    + ["1" * 101, "\u0661"],
)
def test_parse_number_text_refuses_other_text(text):
    assert parse_number_text(text) is None


def test_read_number_inputs_replaces_number_text_only():
    given = copy.deepcopy(HOUSEHOLD)

    result = read_number_inputs(given, system)

    expected = copy.deepcopy(HOUSEHOLD)
    expected["people"]["abc"]["employment_income"]["2026"] = 1200
    assert result == expected
    assert given == HOUSEHOLD


@pytest.mark.parametrize(
    "household",
    [
        {"people": {"you": {"age": {"2026": "abc"}}}},
        {"people": {"you": {"age": {"2025": 1, "2026": "abc"}}}},
        {"people": {"you": {"age": "abc"}}},
        {"people": {"you": {"age": {"2026": ["abc"]}}}},
        {"people": {"you": {"unknown": {"2026": "abc"}}}},
        {"people": {"region": {"age": {"2026": "abc"}}}},
        {"people": "abc"},
        {"person": {"age": {"2026": "abc"}}},
        {"age": {"2026": "abc"}},
        {"age": "abc"},
    ],
)
def test_read_number_inputs_refuses_text_wherever_it_is(household):
    with pytest.raises(NumberInputError, match="must be a number") as error:
        read_number_inputs(household, system)
    assert "abc" not in str(error.value)


@pytest.mark.parametrize(
    "value", ["person", "Earnings ($)", "3", 3, None, ["abc"], {"a": "abc"}]
)
def test_an_axis_field_the_model_does_not_read_is_left_alone(value):
    axis = {"name": "employment_income", "min": 0, "max": 9, "count": 2}
    household = {"axes": [[axis | {"target": value}]]}
    given = copy.deepcopy(household)

    assert read_number_inputs(household, system) == given
    assert household == given


@pytest.mark.parametrize("field", ["min", "max", "count", "index"])
def test_text_in_an_axis_number_field_must_write_a_number(field):
    axis = {
        "name": "employment_income",
        "period": "2026",
        "min": 0,
        "max": 9,
        "count": 2,
    }

    result = read_number_inputs({"axes": [[axis | {field: "3"}]]}, system)

    assert result == {"axes": [[axis | {field: 3}]]}
    for refused in ("abc", ["abc"], {"2026": "abc"}):
        with pytest.raises(NumberInputError) as error:
            read_number_inputs({"axes": [[axis | {field: refused}]]}, system)
        assert "abc" not in str(error.value)


# Requests. The model is a stand-in that keeps the household it is given.


@pytest.fixture
def households_given(monkeypatch):
    given = []

    class StandIn:
        def __init__(self, situation):
            given.append(situation)
            raise RuntimeError("reached the model")

    monkeypatch.setattr(calculator, "_load_simulation", lambda: StandIn)
    return given


@pytest.fixture(params=["deployed", "dev server"])
def post(request):
    servers = {}

    def send(route, payload):
        handler = ROUTES[route] if request.param == "deployed" else DevApiHandler
        if handler not in servers:
            servers[handler] = HTTPServer(("127.0.0.1", 0), handler)
            serve = servers[handler].serve_forever
            threading.Thread(target=serve, daemon=True).start()
        server = servers[handler]
        connection = HTTPConnection(*server.server_address, timeout=60)
        connection.request("POST", f"/api/{route}", json.dumps(payload))
        response = connection.getresponse()
        body = json.loads(response.read())
        connection.close()
        return response.status, body

    yield send
    for server in servers.values():
        server.shutdown()
        server.server_close()


def places(route):
    """Every place in a request that holds a number."""
    request = REQUEST | SERIES if route == "series" else REQUEST
    for name, value in request.items():
        if isinstance(value, int):
            yield request, (name,)
    for index, person in enumerate(request["people"]):
        for name, value in person.items():
            if type(value) is int:
                yield request, ("people", index, name)


def written(place):
    """How an error names a place: `savings`, or `people[1].age`."""
    if len(place) == 1:
        return place[0]
    people, index, name = place
    return f"{people}[{index}].{name}"


def with_value(request, place, value):
    changed = copy.deepcopy(request)
    record = changed
    for key in place[:-1]:
        record = record[key]
    record[place[-1]] = value
    return changed


def value_at(request, place):
    for key in place:
        request = request[key]
    return request


@pytest.mark.parametrize("route", ROUTES)
def test_number_text_reaches_the_model_as_the_number(
    route, post, households_given
):
    for request, place in places(route):
        text = str(value_at(request, place))
        for payload in (request, with_value(request, place, text)):
            status, body = post(route, payload)
            assert (status, body["error"]) == (
                500,
                "Calculation failed: reached the model",
            )
        plain, from_text = households_given[-2:]
        assert plain == from_text, place


def test_number_text_is_read_as_the_number():
    """Also the values that a route replaces before it uses the model."""
    plain = calculator.household_input_from_dict(REQUEST)
    assert (plain.earned_income, plain.people[1].age) == (12000, 36)
    for request, place in places("calculate"):
        text = str(value_at(request, place))
        changed = with_value(request, place, text)
        assert calculator.household_input_from_dict(changed) == plain, place

    texts = {name: str(value) for name, value in SERIES.items()}
    assert parse_series_options(texts) == parse_series_options(SERIES) == SERIES


@pytest.mark.parametrize("route", ROUTES)
def test_other_text_is_a_400_that_names_the_input(
    route, post, households_given
):
    for request, place in places(route):
        for value in NOT_NUMBERS:
            status, body = post(route, with_value(request, place, value))
            assert (status, body) == (
                400,
                {"error": f"`{written(place)}` must be a number."},
            ), (place, value)
    assert households_given == []


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, 10**400])
def test_a_number_must_be_finite(value):
    with pytest.raises(NumberInputError, match="`savings` must be a number"):
        calculator.household_input_from_dict(REQUEST | {"savings": value})


def test_a_missing_or_null_amount_is_zero():
    given = {"region": "LONDON", "people": [{"age": 35}]}
    payload = calculator.household_input_from_dict(given | {"savings": None})

    assert payload == calculator.household_input_from_dict(given)
    assert payload.savings == payload.earned_income == 0
    assert payload.people[0].care_hours == 0


@pytest.mark.parametrize(
    "calculation",
    [calculator.calculate_household, calculator.calculate_income_series],
)
def test_the_model_gets_no_text_where_a_number_belongs(
    calculation, households_given, monkeypatch
):
    """The last check, for a household this app builds itself."""
    build = calculator._build_situation

    def build_with_text(*args, **kwargs):
        situation = build(*args, **kwargs)
        situation["people"]["adult_1"]["age"] = {2026: "abc"}
        return situation

    monkeypatch.setattr(calculator, "_build_situation", build_with_text)

    with pytest.raises(NumberInputError, match="people/adult_1/age/2026"):
        calculation(calculator.household_input_from_dict(REQUEST))
    assert households_given == []
