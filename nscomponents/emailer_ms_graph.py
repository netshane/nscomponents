from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable

from loguru import logger

from ._optional import require
from ._recipients import check_override, resolve_recipients

requests = require("requests", "msgraph", "EmailerMsGraph")
msal = require("msal", "msgraph", "EmailerMsGraph")

DEFAULT_AUTHORITY = "https://login.microsoftonline.com/organizations"
HTTP_TIMEOUT = 30
# refresh slightly early so a token can't expire while a request is in flight
EXPIRY_MARGIN = timedelta(seconds=60)


class MsalRefreshTokenAuth:
    """Get Graph access tokens from an OAuth refresh token."""

    def __init__(
        self,
        client_id: str,
        refresh_token: str,
        client_secret: str | None = None,
        name: str | None = None,
        authority: str = DEFAULT_AUTHORITY,
        update_refresh_token: Callable[[str, str | None, str], None] | None = None,
    ):
        """
        Args:
            client_id: Azure AD application (client) ID.
            refresh_token: refresh token issued to ``client_id``.
            client_secret: only for confidential client applications.
            name: label passed back to ``update_refresh_token``.
            authority: MSAL authority URL.
            update_refresh_token: called as ``(refresh_token, name, client_id)``
                after each refresh, so the caller can persist the new token.
        """
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.authority = authority
        self.name = name
        self.access_token: str | None = None
        self.expires_on = datetime.min
        self.update_refresh_token = update_refresh_token

        self.token_endpoint = self.__get_token_endpoint()

    def __get_token_endpoint(self) -> str:
        url = f"{self.authority}/.well-known/openid-configuration"
        r = requests.get(url, timeout=HTTP_TIMEOUT)
        if r.status_code != 200:
            raise RuntimeError(
                f"Failed to get token endpoint:  {r.status_code}.  Invalid authority {self.authority}"
            )
        return r.json()["token_endpoint"]

    def get_access_token(self) -> str:
        if self.access_token is not None:
            if datetime.now() < self.expires_on - EXPIRY_MARGIN:
                return self.access_token

        params = {
            "client_id": self.client_id,
            "refresh_token": self.refresh_token,
            "grant_type": "refresh_token",
        }
        if self.client_secret is not None:
            params["client_secret"] = self.client_secret

        r = requests.post(self.token_endpoint, data=params, timeout=HTTP_TIMEOUT)
        if r.status_code != 200:
            raise RuntimeError(
                f"Failed to msal refresh token login:  {r.status_code}.  {r.text}"
            )

        j = r.json()
        self.access_token = j["access_token"]
        # the server doesn't have to issue a new refresh token
        self.refresh_token = j.get("refresh_token") or self.refresh_token
        # v1 endpoints return expires_on (epoch), v2 return expires_in (seconds)
        if "expires_on" in j:
            self.expires_on = datetime.fromtimestamp(int(j["expires_on"]))
        else:
            self.expires_on = datetime.now() + timedelta(
                seconds=int(j.get("expires_in", 0))
            )

        if self.update_refresh_token is not None:
            self.update_refresh_token(self.refresh_token, self.name, self.client_id)

        return self.access_token


class EmailerMsGraph:
    def __init__(
        self,
        client_id: str,
        account_name: str | None = None,
        account_password: str | None = None,
        to: str | None = None,
        authority: str = DEFAULT_AUTHORITY,
        *,
        client_secret: str | None = None,
        refresh_token_auth: MsalRefreshTokenAuth | None = None,
        dev_override: str | None = None,
    ):
        """
        Provide ``account_name`` and ``account_password``, or
        ``refresh_token_auth`` (which is used if both are given).

        Args:
            client_id: Azure AD application (client) ID used for MSAL auth.
            account_name: mailbox user principal name to send as.
            account_password: password for ``account_name``.
            to: default recipient(s), ``;`` separated, when ``notify`` isn't
                given any.
            authority: MSAL authority URL, e.g.
                ``https://login.microsoftonline.com/<tenant>``. Defaults to the
                multi-tenant ``organizations`` endpoint.
            client_secret: use a confidential client application.
            refresh_token_auth: authenticate with a refresh token instead.
            dev_override: when set, send all mail to these address(es).
        """
        if refresh_token_auth is None and (
            account_name is None or account_password is None
        ):
            raise ValueError(
                "Provide account_name and account_password, or refresh_token_auth"
            )

        self.account = account_name
        self.__password = account_password
        self.AUTHORITY = authority

        self.client_id = client_id
        self.client_secret = client_secret
        self.SCOPE = ["Mail.Send", "Mail.ReadWrite"]
        self.active = True
        self.access_token: str | None = None
        self.refresh_token: str | None = None

        self.to = to
        self.dev_override = check_override(dev_override)

        self.refresh_token_auth = refresh_token_auth
        self.msal_app = None
        if refresh_token_auth is None:
            if client_secret is None:
                self.msal_app = msal.PublicClientApplication(
                    self.client_id, authority=self.AUTHORITY
                )
            else:
                self.msal_app = msal.ConfidentialClientApplication(
                    self.client_id,
                    authority=self.AUTHORITY,
                    client_credential=client_secret,
                )

        self.login()

    def login(self) -> bool:
        """Get a current access token. Returns False (and logs) on failure."""
        try:
            self.access_token = self.__acquire_token()
        except Exception as e:
            logger.error(f"Failed to login to email provider:  {e}")
            self.access_token = None
            self.active = False
            return False

        self.active = True
        return True

    def __acquire_token(self) -> str:
        if self.refresh_token_auth is not None:
            return self.refresh_token_auth.get_access_token()

        accounts = self.msal_app.get_accounts(username=self.account)
        if len(accounts) > 0:
            # returns None, or an error dict, when the cache can't supply one
            token = self.msal_app.acquire_token_silent(self.SCOPE, account=accounts[0])
            if token and "access_token" in token:
                return token["access_token"]

        result = self.msal_app.acquire_token_by_username_password(
            self.account, self.__password, scopes=self.SCOPE
        )
        if "access_token" not in result:
            raise RuntimeError(
                result.get("error_description") or result.get("error") or result
            )
        self.refresh_token = result.get("refresh_token")
        return result["access_token"]

    def notify(
        self,
        subject: str,
        msg: str,
        to: str | None = None,
        is_html: bool = False,
    ) -> bool:
        # https://docs.microsoft.com/en-us/graph/api/user-sendmail?view=graph-rest-1.0&tabs=http
        # resolve first, so a missing recipient fails without network access
        recipients = resolve_recipients(to, self.to, self.dev_override)

        # tokens expire, so get a current one for every send
        if not self.login():
            logger.error(f"Email not sent ({subject!r}): not logged in")
            return False

        message = {
            "message": {
                "subject": subject,
                "body": {
                    "contentType": "Text" if not is_html else "HTML",
                    "content": msg,
                },
                "toRecipients": [{"emailAddress": {"address": a}} for a in recipients],
            },
            "saveToSentItems": True,
        }

        endpoint = "https://graph.microsoft.com/v1.0/me/sendMail"
        headers = {"Authorization": f"Bearer {self.access_token}"}

        try:
            r = requests.post(
                endpoint, headers=headers, json=message, timeout=HTTP_TIMEOUT
            )
        except requests.RequestException as e:
            logger.error(f"Failed to send email ({subject!r}):  {e}")
            return False

        if r.status_code != 202:
            logger.error(
                f"Failed to send email ({subject!r}):  {r.status_code}.  {r.text}"
            )
            return False
        return True
