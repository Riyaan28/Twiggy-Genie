"""Deterministic B2 Hinglish acceptance coverage."""

from app.agent.lexicon import detect_language, normalize, reply_style
from app.agent.nodes.respond import names_preserved
from app.agent.policies.decisions import confirmation, sniff


def test_hinglish_order_slots_and_style() -> None:
    result = sniff("bhai ek veg thali bhej do, mirchi kam under 300")
    assert result["language"] == "hinglish"
    assert result["quantity"] == 1
    assert result["diet"] == "veg"
    assert result["budget"] == 300
    assert result["order"] is True
    assert reply_style("bhai ek thali chahiye") == "hi_latn"


def test_devanagari_digits_and_language_hint() -> None:
    assert normalize("मुझे २ dosa चाहिए") == "मुझे 2 dosa चाहिए"
    assert sniff("मुझे दो पनीर बिरयानी चाहिए", "hi")["quantity"] == 2
    assert detect_language("order dosa", "hinglish") == "hinglish"
    assert reply_style("मुझे खाना चाहिए") == "hi_deva"


def test_hinglish_confirmation_is_strict() -> None:
    assert confirmation("haan") == "approve"
    assert confirmation("haan kar do") == "approve"
    assert confirmation("haan but make it two") == "modify"


def test_names_must_remain_verbatim() -> None:
    facts = {"options": [{"name": "Paneer Butter Masala"}]}
    assert names_preserved("Try Paneer Butter Masala", facts)
    assert not names_preserved("Try Paneer Butter", facts)
