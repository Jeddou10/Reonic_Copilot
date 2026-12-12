"""Normalizer: the spoken forms from docs/data/TRANSCRIPT_DIGESTS.md. No data files, no network."""
import pytest

from copilot.fusion.normalize import (
    find_numbers,
    norm_id,
    number_candidates,
    parse_bool,
    parse_date,
    parse_number,
    parse_spelled_id,
    quote_in,
)


@pytest.mark.parametrize(
    "text, unit, year, expected",
    [
        ("Seven forty. To their back wall.", "m", False, 7.4),
        ("one ninety-two high at the frame", "cm", False, 192),
        ("two oh two", "m", False, 2.02),
        ("Sixty-six hundred", "kWh", False, 6600),
        ("That's a hundred and sixty litres, I think.", "l", False, 160),
        ("Three sixty.", "m", False, 3.6),
        ("Two fifty-four. Okay.", "m", False, 2.54),
        ("One eighty-five.", "cm", False, 185),
        ("fifty-nine", None, True, 1959),
        ("twenty-four kilowatts", "kW", False, 24),
        ("48,213", "kWh", False, 48213),
        ("7,40", "m", False, 7.4),
        ("One point six metres.", "m", False, 1.6),
        ("two thousand five hundred kilowatt hours", "kWh", False, 2500),
        (28, "deg", False, 28),
    ],
)
def test_parse_number(text, unit, year, expected):
    value, _, err = parse_number(text, unit, year=year)
    assert err is None
    assert value == pytest.approx(expected)


def test_several_numbers_are_refused_not_guessed():
    value, _, err = parse_number("Ten, twelve metres?", "m")
    assert value is None and "several numbers" in err


def test_commas_and_words_separate_mentions():
    texts = [m.text for m in find_numbers("Thirty-five hundred. No, thirty, two thousand five hundred kilowatt hours.")]
    assert texts == ["thirty five hundred", "thirty", "two thousand five hundred"]


def test_number_candidates_cover_both_readings():
    assert {7.4, 740.0} <= number_candidates("Seven forty.")
    assert 1958.0 in number_candidates("Fifty-eight, fifty-nine.", year=True)


@pytest.mark.parametrize(
    "text, primary, alternative",
    [
        ("One E S Y, one one six one, two zero four nine three seven.", "1ESY1161204937", "IESY1161204937"),
        ("The meter number is one, I, T, R, zero zero five seven, two one four eight, six nine.", "1ITR0057214869", "IITR0057214869"),
        ("One E B Z, zero one zero four, four seven two, three one eight.", "1EBZ0104472318", None),
        # real segments: a sentence end and a possessive must not leak into the id
        ("And the attic one. One E M H, zero zero one five, eight eight two three zero six.", "1EMH0015882306", None),
        ("And your mother's. One E B Z, zero one zero four, four seven two, three one eight. Photo.", "1EBZ0104472318", None),
        ("Main meter... one E S Y, one one six one, eight four two, nine zero seven.", "1ESY1161842907", None),
    ],
)
def test_spelled_ids(text, primary, alternative):
    value, alts = parse_spelled_id(text)
    assert value == primary
    if alternative:
        assert alternative in alts


def test_dates():
    assert parse_date("Seventeenth of March, nineteen sixty-six.") == "1966-03-17"
    assert parse_date("Eleventh of February, nineteen forty-six.") == "1946-02-11"
    assert parse_date("17.03.1966") == "1966-03-17"
    assert parse_date("sometime in spring") is None


def test_quote_check_ignores_case_whitespace_and_curly_quotes():
    assert quote_in("they’re  beaver tails", "They're beaver tails, I think.")
    assert not quote_in("they are beaver tails", "They're beaver tails, I think.")


def test_small_helpers():
    assert norm_id("1 ESY-1161.204937") == "1ESY1161204937"
    assert parse_bool("yes") is True and parse_bool("nein") is False and parse_bool("maybe") is None


def test_spelled_id_with_a_spelling_alphabet_word():
    """s-002: "One, L, O, like Otto, G, ..." is 1LOG..., and Otto confirms only an O."""
    text = "Let me read the number. One, L, O, like Otto, G, zero zero six five, zero one three, three seven seven."
    assert parse_spelled_id(text)[0] == "1LOG0065013377"
    assert parse_spelled_id("L as in Ludwig, one two three four")[0] == "L1234"
    assert parse_spelled_id("B, like Otto, one two three four five")[0] == "12345"
    assert parse_spelled_id("one E S, like seven two three four five")[0] != "1ES2345"  # seven is a digit
