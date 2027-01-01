import smtplib
import ssl

import pytest
from loguru import logger

from nscomponents import SmtpNotifier


def make_notifier(**kwargs):
    args = {
        "host": "smtp.example.com",
        "from_address": "from@example.com",
        "username": "user",
        "password": "s3cret",
        "to": "to@example.com",
    }
    args.update(kwargs)
    return SmtpNotifier(**args)


def mock_connection(mocker, name):
    cls = mocker.patch(f"smtplib.{name}")
    conn = cls.return_value
    conn.__enter__.return_value = conn
    conn.__exit__.return_value = False
    conn.send_message.return_value = {}
    return cls, conn


@pytest.fixture
def smtp(mocker):
    return mock_connection(mocker, "SMTP")


@pytest.fixture
def logs():
    records = []
    sink = logger.add(records.append, format="{level} {message}")
    yield records
    logger.remove(sink)


def sent_message(conn):
    return conn.send_message.call_args.args[0]


@pytest.mark.parametrize("security, port", [("starttls", 587), ("ssl", 465)])
def test_default_port(security, port):
    assert make_notifier(security=security).port == port


def test_explicit_port():
    assert make_notifier(port=2587).port == 2587


@pytest.mark.parametrize(
    "kwargs",
    [
        {"host": ""},
        {"from_address": ""},
        {"security": "none"},
        {"security": "tls"},
        {"username": None},
        {"password": None},
    ],
)
def test_invalid_arguments(kwargs):
    with pytest.raises(ValueError):
        make_notifier(**kwargs)


def test_constructor_does_not_connect(smtp):
    make_notifier()
    smtp[0].assert_not_called()


def test_starttls_before_login(smtp):
    cls, conn = smtp
    context = ssl.create_default_context()

    assert make_notifier(ssl_context=context).notify("subject", "body") is True

    cls.assert_called_once_with("smtp.example.com", 587, timeout=30)
    assert [c[0] for c in conn.method_calls] == ["starttls", "login", "send_message"]
    conn.starttls.assert_called_once_with(context=context)
    conn.login.assert_called_once_with("user", "s3cret")


def test_default_context_verifies_certificates():
    context = make_notifier().ssl_context
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname


def test_ssl_mode(mocker, smtp):
    cls, conn = mock_connection(mocker, "SMTP_SSL")
    notifier = make_notifier(security="ssl")

    assert notifier.notify("subject", "body") is True

    cls.assert_called_once_with(
        "smtp.example.com", 465, timeout=30, context=notifier.ssl_context
    )
    conn.starttls.assert_not_called()
    smtp[0].assert_not_called()


def test_no_login_without_credentials(smtp):
    make_notifier(username=None, password=None).notify("subject", "body")
    smtp[1].login.assert_not_called()


def test_recipient_splitting(smtp):
    make_notifier().notify("subject", "body", to=" a@example.com; b@example.com;; ")
    assert sent_message(smtp[1])["To"] == "a@example.com, b@example.com"


def test_default_recipient(smtp):
    make_notifier().notify("subject", "body")
    message = sent_message(smtp[1])
    assert message["To"] == "to@example.com"
    assert message["From"] == "from@example.com"


@pytest.mark.parametrize("to", [None, "", " ; "])
def test_missing_recipient(smtp, to):
    with pytest.raises(RuntimeError):
        make_notifier(to=None).notify("subject", "body", to=to)
    smtp[0].assert_not_called()


@pytest.mark.parametrize(
    "is_html, content_type", [(False, "text/plain"), (True, "text/html")]
)
def test_content_type(smtp, is_html, content_type):
    make_notifier().notify("subject", "body", is_html=is_html)
    assert sent_message(smtp[1]).get_content_type() == content_type


def test_subject_newlines(smtp):
    make_notifier().notify("one\r\nBcc: x@example.com\ntwo\rthree", "body")
    message = sent_message(smtp[1])
    assert message["Subject"] == "one Bcc: x@example.com two three"
    assert message["Bcc"] is None


def test_partial_rejection(smtp, logs):
    smtp[1].send_message.return_value = {"b@example.com": (550, b"rejected")}

    result = make_notifier().notify("subject", "body", to="a@x.com;b@example.com")

    assert result is True
    assert any("WARNING" in r and "b@example.com" in r for r in logs)


@pytest.mark.parametrize(
    "method, error",
    [
        ("send_message", smtplib.SMTPRecipientsRefused({})),
        ("login", smtplib.SMTPAuthenticationError(535, b"bad credentials")),
        ("starttls", smtplib.SMTPNotSupportedError("STARTTLS not supported")),
        ("starttls", ssl.SSLCertVerificationError("certificate verify failed")),
    ],
)
def test_failures_return_false(smtp, logs, method, error):
    conn = smtp[1]
    getattr(conn, method).side_effect = error

    assert make_notifier().notify("subject", "body") is False

    if method == "starttls":
        conn.login.assert_not_called()
        conn.send_message.assert_not_called()
    assert any("ERROR" in r for r in logs)
    assert not any("s3cret" in r for r in logs)


def test_connection_error(smtp):
    smtp[0].side_effect = ConnectionRefusedError()
    assert make_notifier().notify("subject", "body") is False


def test_error_closing_after_send(smtp):
    smtp[1].__exit__.side_effect = smtplib.SMTPResponseException(421, b"closing")
    assert make_notifier().notify("subject", "body") is True


@pytest.mark.parametrize("to", [None, "other@example.com"])
def test_dev_override(smtp, logs, to):
    notifier = make_notifier(dev_override="dev@example.com")

    assert notifier.notify("subject", "body", to=to) is True

    assert sent_message(smtp[1])["To"] == "dev@example.com"
    assert notifier.to == "to@example.com"
    intended = to or "to@example.com"
    assert any(
        "INFO" in r and intended in r and "dev@example.com" in r for r in logs
    )


@pytest.mark.parametrize("dev_override", [None, ""])
def test_dev_override_off(smtp, dev_override):
    make_notifier(dev_override=dev_override).notify("subject", "body")
    assert sent_message(smtp[1])["To"] == "to@example.com"


def test_dev_override_without_addresses():
    with pytest.raises(ValueError):
        make_notifier(dev_override=" ; ")


def test_multiple_dev_override_addresses(smtp):
    make_notifier(dev_override="a@x.com; b@x.com;").notify("subject", "body")
    assert sent_message(smtp[1])["To"] == "a@x.com, b@x.com"


def test_dev_override_missing_recipient(smtp):
    notifier = make_notifier(to=None, dev_override="dev@example.com")
    with pytest.raises(RuntimeError):
        notifier.notify("subject", "body")
    smtp[0].assert_not_called()
