import pytest

from neuroverse.redaction import redact_secrets


@pytest.mark.parametrize(
    "text,hidden",
    [
        ("https://user:hunter2@example.com/simple", "hunter2"),
        ("git+https://token123@github.com/o/r.git", "token123"),
        ("api_key=abcdef123456", "abcdef123456"),
        ("PASSWORD: s3cret!", "s3cret"),
        ("some_token = xyz789", "xyz789"),
    ],
)
def test_secrets_are_masked(text, hidden):
    assert hidden not in redact_secrets(text)


def test_plain_text_is_untouched():
    assert redact_secrets(">=1.0,<2") == ">=1.0,<2"
