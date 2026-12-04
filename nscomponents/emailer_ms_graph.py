from __future__ import annotations

from loguru import logger

from ._optional import require

requests = require("requests", "msgraph", "EmailerMsGraph")
msal = require("msal", "msgraph", "EmailerMsGraph")

DEFAULT_AUTHORITY = "https://login.microsoftonline.com/organizations"


class EmailerMsGraph:
    def __init__(
        self,
        client_id: str,
        account_name: str,
        account_password: str,
        to: str | None = None,
        authority: str = DEFAULT_AUTHORITY,
    ):
        """
        Args:
            client_id: Azure AD application (client) ID used for MSAL auth.
            account_name: mailbox user principal name to send as.
            account_password: password for ``account_name``.
            to: default recipient when ``notify`` isn't given one.
            authority: MSAL authority URL, e.g.
                ``https://login.microsoftonline.com/<tenant>``. Defaults to the
                multi-tenant ``organizations`` endpoint.
        """
        self.account = account_name
        self.__password = account_password
        self.AUTHORITY = authority

        self.client_id = client_id
        self.SCOPE = ["Mail.Send", "Mail.ReadWrite"]
        self.active = True
        self.access_token: str | None = None
        self.refresh_token: str | None = None

        self.to = to

        self.msal_app = msal.PublicClientApplication(
            self.client_id,
            authority=self.AUTHORITY,
            # client_credential=CLIENT_SECRET
        )
        if self.msal_app is None:
            raise RuntimeError(
                "EmailNotifier failed to load:  failed to create MSAL public client application for sending email."
            )

        self.login()

    def login(self):
        # TODO - if this fails to load, log an error but continue to run.  Need to wrap entire with exception catcher
        # TODO - redo this to utilize refresh_tokens instead of username and password
        try:
            accounts = self.msal_app.get_accounts(username=self.account)
            if len(accounts) > 0:
                token = self.msal_app.acquire_token_silent(
                    self.SCOPE, account=accounts[0]
                )
                if token is not None:
                    self.access_token = token["access_token"]
                    return

            result = self.msal_app.acquire_token_by_username_password(
                self.account, self.__password, scopes=self.SCOPE
            )

            if "access_token" not in result:
                raise RuntimeError(
                    result.get("error_description") or result.get("error") or result
                )
            self.access_token = result["access_token"]
            self.refresh_token = result.get("refresh_token")
        except Exception as e:
            logger.error(f"Failed to login to email provider:  {e}")
            self.active = False
            return False

        self.active = True
        return True

    def notify(
        self,
        subject: str,
        msg: str,
        to: str | None = None,
        is_html: bool = False,
    ) -> bool:
        # https://docs.microsoft.com/en-us/graph/api/user-sendmail?view=graph-rest-1.0&tabs=http
        # self.login()

        if not self.active or self.access_token is None:
            logger.error(
                f"Email not sent ({subject!r}): not logged in to email provider"
            )
            return False

        if to is None:
            to = self.to

        message = {
            "message": {
                "subject": subject,
                "body": {
                    "contentType": "Text" if not is_html else "HTML",
                    "content": msg,
                },
                "toRecipients": [{"emailAddress": {"address": to}}],
            },
            "saveToSentItems": True,
        }

        endpoint = "https://graph.microsoft.com/v1.0/me/sendMail"
        headers = {"Authorization": f"Bearer {self.access_token}"}

        r = requests.post(endpoint, headers=headers, json=message)
        if r.status_code == 202:
            return True
        else:
            # todo - need to log this somehow...
            return False
