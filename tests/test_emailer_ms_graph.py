"""EmailerMsGraph passes its constructor arguments through to MSAL."""

import pytest

from nscomponents import emailer_ms_graph
from nscomponents.emailer_ms_graph import DEFAULT_AUTHORITY, EmailerMsGraph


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
