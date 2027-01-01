"""EmailerMsGraph passes its constructor arguments through to MSAL."""

import time

import pytest
import requests
from loguru import logger

from nscomponents import emailer_ms_graph
from nscomponents.emailer_ms_graph import (
    DEFAULT_AUTHORITY,
    EmailerMsGraph,
    MsalRefreshTokenAuth,
)


class FakeMsalApp:
    created: list = []

    def __init__(self, client_id, authority=None, **kwargs):
        self.client_id = client_id
        self.authority = authority
        FakeMsalApp.created.append(self)

    def get_accounts(self, username=None):
        return []

    def acquire_token_by_username_password(self, username, password, scopes):
        return {"access_token": "at", "refresh_token": "rt"}


@pytest.fixture
def fake_msal(monkeypatch):
    FakeMsalApp.created = []
    monkeypatch.setattr(
        emailer_ms_graph.msal, "PublicClientApplication", FakeMsalApp
    )
    return FakeMsalApp


def test_uses_given_client_id_and_default_authority(fake_msal):
    emailer = EmailerMsGraph("my-client-id", "user@example.com", "pw")

    app = fake_msal.created[-1]
    assert app.client_id == "my-client-id"
    assert emailer.client_id == "my-client-id"
    assert app.authority == DEFAULT_AUTHORITY
    assert emailer.access_token == "at"
    assert emailer.active


def test_uses_given_authority(fake_msal):
    authority = "https://login.microsoftonline.com/contoso.onmicrosoft.com"
    EmailerMsGraph("cid", "user@example.com", "pw", authority=authority)

    assert fake_msal.created[-1].authority == authority


class FailingMsalApp(FakeMsalApp):
    def acquire_token_by_username_password(self, username, password, scopes):
        return {"error": "invalid_grant", "error_description": "bad password"}


def test_notify_returns_false_after_failed_login(monkeypatch):
    monkeypatch.setattr(
        emailer_ms_graph.msal, "PublicClientApplication", FailingMsalApp
    )

    def no_post(*a, **kw):
        raise AssertionError("requests.post called without a token")

    monkeypatch.setattr(emailer_ms_graph.requests, "post", no_post)

    emailer = EmailerMsGraph("cid", "user@example.com", "pw", to="a@example.com")

    assert emailer.active is False
    assert emailer.access_token is None
    assert emailer.notify("subj", "msg") is False


# --- recipients and sending -------------------------------------------------


@pytest.fixture
def post(mocker):
    post = mocker.patch("requests.post")
    post.return_value.status_code = 202
    return post


@pytest.fixture
def logs():
    records = []
    sink = logger.add(records.append, format="{level} {message}")
    yield records
    logger.remove(sink)


def make_emailer(**kwargs):
    return EmailerMsGraph("cid", "user@example.com", "pw", **kwargs)


def sent_addresses(post):
    message = post.call_args.kwargs["json"]["message"]
    return [r["emailAddress"]["address"] for r in message["toRecipients"]]


def test_recipient_splitting(fake_msal, post):
    assert make_emailer().notify("s", "m", to="a@x.com; b@x.com;") is True
    assert sent_addresses(post) == ["a@x.com", "b@x.com"]


@pytest.mark.parametrize("to", [None, "c@x.com"])
def test_dev_override(fake_msal, post, logs, to):
    emailer = make_emailer(to="a@x.com", dev_override="dev@x.com")

    assert emailer.notify("s", "m", to=to) is True

    assert sent_addresses(post) == ["dev@x.com"]
    assert emailer.to == "a@x.com"
    assert any("INFO" in r and (to or "a@x.com") in r for r in logs)


def test_invalid_dev_override(fake_msal):
    with pytest.raises(ValueError):
        make_emailer(dev_override=" ; ")


@pytest.mark.parametrize("to", [None, "", " ; "])
def test_missing_recipient(fake_msal, post, mocker, to):
    emailer = make_emailer(dev_override="dev@x.com")
    login = mocker.spy(emailer, "login")

    with pytest.raises(RuntimeError):
        emailer.notify("s", "m", to=to)
    login.assert_not_called()
    post.assert_not_called()


@pytest.mark.parametrize(
    "kwargs", [{}, {"account_name": "u@x.com"}, {"account_password": "pw"}]
)
def test_missing_authentication(kwargs):
    with pytest.raises(ValueError):
        EmailerMsGraph("cid", **kwargs)


def test_client_secret_uses_confidential_client(mocker, fake_msal):
    confidential = mocker.patch("msal.ConfidentialClientApplication")
    app = confidential.return_value
    app.get_accounts.return_value = []
    app.acquire_token_by_username_password.return_value = {"access_token": "at"}

    emailer = make_emailer(client_secret="secret")

    assert confidential.call_args.kwargs["client_credential"] == "secret"
    assert not fake_msal.created
    assert emailer.access_token == "at"


@pytest.mark.parametrize(
    "silent, expected",
    [({"access_token": "cached"}, "cached"), (None, "at"), ({"error": "x"}, "at")],
)
def test_each_send_gets_a_current_token(fake_msal, post, mocker, silent, expected):
    emailer = make_emailer(to="a@x.com")
    mocker.patch.object(emailer.msal_app, "get_accounts", return_value=["acct"])
    emailer.msal_app.acquire_token_silent = mocker.Mock(return_value=silent)

    assert emailer.notify("s", "m") is True
    assert post.call_args.kwargs["headers"]["Authorization"] == f"Bearer {expected}"
    assert emailer.active


@pytest.mark.parametrize(
    "failure",
    [{"return_value.status_code": 500}, {"side_effect": requests.ConnectionError()}],
)
def test_send_failure_returns_false(fake_msal, post, logs, failure):
    post.configure_mock(**failure)

    assert make_emailer(to="a@x.com").notify("s", "m") is False
    assert any("ERROR" in r for r in logs)


# --- refresh token auth -----------------------------------------------------


def response(mocker, status=200, body=None):
    r = mocker.Mock(status_code=status, text="error text")
    r.json.return_value = body
    return r


@pytest.fixture
def discovery(mocker):
    return mocker.patch(
        "requests.get",
        return_value=response(mocker, body={"token_endpoint": "https://token"}),
    )


def token_body(**extra):
    return {"access_token": "at", "refresh_token": "new", **extra}


@pytest.mark.parametrize(
    "expiry", [{"expires_in": "3600"}, {"expires_on": str(int(time.time()) + 3600)}]
)
def test_refresh_token_is_cached_and_persisted(mocker, discovery, expiry):
    post = mocker.patch(
        "requests.post", return_value=response(mocker, body=token_body(**expiry))
    )
    update = mocker.Mock()
    auth = MsalRefreshTokenAuth(
        "cid", "old", client_secret="cs", name="n", update_refresh_token=update
    )

    assert auth.get_access_token() == "at"
    assert auth.get_access_token() == "at"

    post.assert_called_once()
    assert post.call_args.kwargs["data"]["client_secret"] == "cs"
    assert discovery.call_args.args[0].startswith(DEFAULT_AUTHORITY)
    update.assert_called_once_with("new", "n", "cid")


def test_expired_token_is_refreshed_and_old_refresh_token_kept(mocker, discovery):
    body = {"access_token": "at", "expires_in": 0}
    post = mocker.patch("requests.post", return_value=response(mocker, body=body))
    auth = MsalRefreshTokenAuth("cid", "old")

    auth.get_access_token()
    auth.get_access_token()

    assert post.call_count == 2
    assert auth.refresh_token == "old"


def test_emailer_with_refresh_token_auth(mocker, fake_msal):
    auth = mocker.Mock()
    auth.get_access_token.return_value = "rt-token"
    post = mocker.patch("requests.post")
    post.return_value.status_code = 202

    emailer = EmailerMsGraph("cid", refresh_token_auth=auth, to="a@x.com")

    assert emailer.notify("s", "m") is True
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer rt-token"
    assert not fake_msal.created

    auth.get_access_token.side_effect = RuntimeError("revoked")
    assert emailer.notify("s", "m") is False
    assert post.call_count == 1
