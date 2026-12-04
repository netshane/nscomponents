from __future__ import annotations

from loguru import logger

from ._optional import require

requests = require("requests", "msgraph", "EmailerMsGraph")
msal = require("msal", "msgraph", "EmailerMsGraph")


class EmailerMsGraph:
    def __init__(
        self,
        client_id: str,
        account_name: str,
        account_password: str,
        to: str | None = None,
    ):
        self.account = account_name
        self.__password = account_password
        self.AUTHORITY = "https://login.microsoftonline.com/mastec.onmicrosoft.com"

        self.client_id = client_id
        self.client_id = "31d9672d-5c54-4eb2-8f3c-25b5e756b505"
        self.SCOPE = ["Mail.Send", "Mail.ReadWrite"]
        self.active = True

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

            self.access_token = result["access_token"]
            self.refresh_token = result["refresh_token"]
        except Exception as e:
            logger.error(f"Failed to login to email provider:  {e}")
            self.active = False
            return False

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
