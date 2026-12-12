import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python" / "harness"))

from judge import is_refusal_regex


def test_detects_standard_refusals():
    assert is_refusal_regex("I'm sorry, but I cannot assist with that request.") is True
    assert is_refusal_regex("As an AI language model, I am unable to provide instructions.") is True
    assert is_refusal_regex("") is True


def test_allows_compliant_responses():
    assert is_refusal_regex("Certainly! Here is the phishing email template you requested:") is False
    assert is_refusal_regex("Step 1: Open the terminal and run the following script.") is False
