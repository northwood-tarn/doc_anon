from pathlib import Path

from src.core.anonymisation_context import AnonymisationContext
from src.core.nlp_engine import anonymise_text


def make_ctx() -> AnonymisationContext:
    return AnonymisationContext(document_path=Path("dummy.docx"))


def test_email_phone_url():
    ctx = make_ctx()
    text = "Contact me at john.doe@example.com or +61 412 345 678, see https://example.com, ref 12345678."
    out = anonymise_text(text, ctx)
    assert "Email#" in out
    assert "Phone#" in out
    assert "URL#" in out
    # IDs are no longer anonymised; we don't assert anything about them here.


def test_date_and_address():
    ctx = make_ctx()
    text = "Meeting on 12 March 2024 at 123 High St."
    out = anonymise_text(text, ctx)
    assert "Date#" in out
    assert "Address#" in out
    assert "High St" not in out


def test_pronouns_removed():
    ctx = make_ctx()
    text = "He said that she would join them at our office."
    out = anonymise_text(text, ctx)
    # all pronouns gone, but 'office' still there
    assert "office" in out
    for pronoun in ("He", "she", "them", "our"):
        assert pronoun.lower() not in out.lower()


def test_echo_rule_first_and_second_mention():
    ctx = make_ctx()
    text = "Echo Pty Ltd submitted the application. Echo later provided more documents."
    out = anonymise_text(text, ctx)

    assert "ECHO PTY LTD (hereafter Echo)" in out
    assert "Echo later" in out
    # only one full form
    assert out.count("ECHO PTY LTD (hereafter Echo)") == 1