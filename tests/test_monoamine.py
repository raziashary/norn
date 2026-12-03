import dataclasses
import math

import pytest

from norn.contracts.errors import NornError
from norn.features import monoamine as m


def test_the_word_list_is_frozen_and_its_digest_is_recomputed() -> None:
    assert m._digest() == m.LEXICON_SHA256


def test_known_texts_give_hand_computed_values() -> None:
    # two urgency words (saturated), no polarity, no relational word: 1 + .5 + 0 + .2 = 1.7
    p = m.proxy("This is urgent, the server is in an emergency")
    assert (p.ne, p.da, p.ht, p.state) == (1.0, 0.0, 0.0, "OBSERVED")
    assert m.gain(p) == pytest.approx(1.7)
    # one positive word and one relational word: da .5, ht .5 -> 1 + 0 + .15 + .1 = 1.25
    q = m.proxy("My family said I succeeded")
    assert (q.ne, q.da, q.ht) == (0.0, 0.5, 0.5)
    assert m.gain(q) == pytest.approx(1.25)
    # a negative outcome counts as magnitude: one negative, saturated social context
    r = m.proxy("The team and my friend: the build failed")
    assert r.da == -0.5 and r.ht == 1.0
    assert m.gain(r) == pytest.approx(1.0 + 0.3 * 0.5)


def test_indonesian_and_phrases_are_read_without_a_language_flag() -> None:
    p = m.proxy("Darurat, server harus diperbaiki sekarang juga")
    assert p.ne == 1.0 and m.gain(p) == pytest.approx(1.7)
    q = m.proxy("Terima kasih tim, kita berhasil")
    assert q.ht == 1.0 and q.da == 0.5


def test_no_match_is_missing_not_a_zero_measurement() -> None:
    p = m.proxy("Rotate the staging certificate after the maintenance window")
    assert p.state == "NO_SIGNAL"
    assert m.gain(p) == 1.0
    assert m.priority("Rotate the staging certificate").proxy.state == "NO_SIGNAL"


def test_exclamation_marks_and_capitals_do_not_create_a_signal() -> None:
    assert m.proxy("Update the index!!!!! NOW NOW").ne == 1.0  # the word 'now' is in the list
    assert m.proxy("Update the index!!!!!").state == "NO_SIGNAL"


def test_gain_is_bounded_for_every_proxy_corner() -> None:
    for ne in (0.0, 1.0):
        for da in (-1.0, 0.0, 1.0):
            for ht in (0.0, 1.0):
                g = m.gain(m.Proxy(ne, da, ht, "OBSERVED"))
                assert 1.0 <= g <= 2.0 and math.isfinite(g)
    assert m.gain(m.Proxy(1.0, 1.0, 0.0, "OBSERVED")) == pytest.approx(2.0)


@pytest.mark.parametrize(
    "bad",
    [
        (float("nan"), 0.0, 0.0),
        (float("inf"), 0.0, 0.0),
        (1.5, 0.0, 0.0),
        (0.0, -1.5, 0.0),
        (0.0, 0.0, -0.1),
        (1, 0.0, 0.0),
    ],
)
def test_nonfinite_or_out_of_range_proxies_are_rejected(bad: tuple[float, float, float]) -> None:
    with pytest.raises(NornError):
        m.Proxy(*bad, "OBSERVED")


def test_text_input_is_validated() -> None:
    for bad in ("", "x" * (m.MAX_TEXT + 1), None, b"urgent"):
        with pytest.raises(NornError, match="MONOAMINE_TEXT"):
            m.proxy(bad)  # type: ignore[arg-type]


def test_priority_cannot_change_eligibility_or_exceed_its_bound() -> None:
    p = m.priority("urgent emergency now")
    assert p.changes_eligibility is False and p.proxy.status == m.STATUS
    with pytest.raises(NornError, match="SALIENCE_CANNOT_CHANGE_ELIGIBILITY"):
        dataclasses.replace(p, changes_eligibility=True)
    with pytest.raises(NornError, match="GAIN_OUT_OF_RANGE"):
        dataclasses.replace(p, gain=2.5)
    with pytest.raises(NornError, match="GAIN_NOT_FINITE"):
        dataclasses.replace(p, gain=float("nan"))


def test_the_result_is_reproducible() -> None:
    text = "Segera: the deadline failed, tim kita panik"
    assert m.priority(text) == m.priority(text)
