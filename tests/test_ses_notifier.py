import pytest
from botocore.exceptions import NoCredentialsError
from botocore.stub import Stubber
from loguru import logger

from nscomponents import SesNotifier


@pytest.fixture(autouse=True)
def isolate_aws(monkeypatch, tmp_path):
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "config"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "credentials"))


def make_notifier(**kwargs):
    args = {
        "from_address": "from@example.com",
        "region_name": "us-east-1",
        "aws_access_key_id": "testing",
        "aws_secret_access_key": "testing",
        "to": "to@example.com",
    }
    args.update(kwargs)
    return SesNotifier(**args)


def client_of(notifier):
    return notifier._SesNotifier__client


def expected(recipients, subject="subject", body_type="Text"):
    return {
        "FromEmailAddress": "from@example.com",
        "Destination": {"ToAddresses": recipients},
        "Content": {
            "Simple": {
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {body_type: {"Data": "body", "Charset": "UTF-8"}},
            }
        },
    }


@pytest.fixture
def logs():
    records = []
    sink = logger.add(records.append, format="{level} {message}")
    yield records
    logger.remove(sink)


def send(notifier, params, *args, **kwargs):
    with Stubber(client_of(notifier)) as stub:
        stub.add_response("send_email", {"MessageId": "1"}, params)
        assert notifier.notify(*args, **kwargs) is True
        stub.assert_no_pending_responses()


@pytest.mark.parametrize("is_html, body_type", [(False, "Text"), (True, "Html")])
def test_request_shape(is_html, body_type):
    send(
        make_notifier(),
        expected(["to@example.com"], body_type=body_type),
        "subject",
        "body",
        is_html=is_html,
    )


def test_recipient_splitting():
    send(
        make_notifier(),
        expected(["a@x.com", "b@x.com"]),
        "subject",
        "body",
        to=" a@x.com; b@x.com;",
    )


def test_subject_newlines():
    send(
        make_notifier(),
        expected(["to@example.com"], subject="one two three"),
        "one\r\ntwo\nthree",
        "body",
    )


def test_dev_override(logs):
    notifier = make_notifier(dev_override="dev@example.com")

    send(notifier, expected(["dev@example.com"]), "subject", "body")

    assert notifier.to == "to@example.com"
    assert any("INFO" in r and "to@example.com" in r for r in logs)


def test_missing_recipient():
    notifier = make_notifier(to=None, dev_override="dev@example.com")
    with Stubber(client_of(notifier)):
        with pytest.raises(RuntimeError):
            notifier.notify("subject", "body")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"from_address": ""},
        {"aws_access_key_id": None},
        {"aws_secret_access_key": None},
        {
            "aws_access_key_id": None,
            "aws_secret_access_key": None,
            "aws_session_token": "token",
        },
        {"aws_profile": "some-profile"},
        {"dev_override": " ; "},
    ],
)
def test_invalid_arguments(kwargs):
    with pytest.raises(ValueError):
        make_notifier(**kwargs)


def test_client_error(logs):
    notifier = make_notifier(aws_secret_access_key="s3cret")
    with Stubber(client_of(notifier)) as stub:
        stub.add_client_error("send_email", "MessageRejected", "not verified")
        assert notifier.notify("subject", "body") is False
    assert any("ERROR" in r and "not verified" in r for r in logs)
    assert not any("s3cret" in r for r in logs)


def test_missing_credentials(mocker, logs):
    notifier = make_notifier()
    mocker.patch.object(
        client_of(notifier), "send_email", side_effect=NoCredentialsError()
    )
    assert notifier.notify("subject", "body") is False
    assert any("ERROR" in r for r in logs)


def test_client_config():
    config = client_of(make_notifier(timeout=5)).meta.config
    assert config.connect_timeout == 5
    assert config.read_timeout == 5
    assert config.retries["total_max_attempts"] == 1
