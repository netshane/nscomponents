from __future__ import annotations
from ._optional import require

Client = require("twilio.rest", "twilio", "TwilioNotifier").Client


class TwilioNotifier:
    def __init__(
        self,
        account_sid: str,
        auth_token: str,
        messaging_service_sid: str,
        to: str | None = None,
    ):
        self.account_sid = account_sid
        self.__auth_token = auth_token

        self.messaging_service_sid = messaging_service_sid
        self.client = Client(account_sid, auth_token)

        self.to = to

    def notify(self, msg: str, to: str | None = None) -> bool:
        if to is None:
            to = self.to

        if to is None:
            raise ValueError("To send a message with Twilio a 'To' must be provided")

        # TODO - normalize to with phonelib

        # this sends the actual message
        self.client.messages.create(
            to=to, messaging_service_sid=self.messaging_service_sid, body=msg
        )

        return True
