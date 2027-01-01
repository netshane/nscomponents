"""Live SES send tests.

uv run --env-file .env pytest -m externaldependencies -k smtp -rs

Requires SMTP_HOST, SMTP_USERNAME, SMTP_PASSWORD and SMTP_FROM.  SMTP_TO is
optional and defaults to the SES mailbox simulator.
"""

import os

import pytest

from nscomponents import SmtpNotifier

pytestmark = pytest.mark.externaldependencies

REQUIRED = ["SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM"]


def make_notifier(**kwargs):
    missing = [name for name in REQUIRED if not os.getenv(name)]
    if missing:
        pytest.skip(f"Missing environment variables: {', '.join(missing)}")

    args = {
        "host": os.environ["SMTP_HOST"],
        "from_address": os.environ["SMTP_FROM"],
        "username": os.environ["SMTP_USERNAME"],
        "password": os.environ["SMTP_PASSWORD"],
        "to": os.getenv("SMTP_TO") or "success@simulator.amazonses.com",
    }
    args.update(kwargs)
    return SmtpNotifier(**args)


@pytest.mark.parametrize("security", ["starttls", "ssl"])
def test_send(security):
    notifier = make_notifier(security=security)
    assert notifier.notify(f"SmtpNotifier live test ({security})", "test") is True


def test_wrong_password():
    notifier = make_notifier(password="not-the-password")
    assert notifier.notify("SmtpNotifier live test", "test") is False
