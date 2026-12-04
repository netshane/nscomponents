from __future__ import annotations
from loguru import logger

from ._optional import require

requests = require("requests", "slack", "SlackNotifier")

# https://api.slack.com/messaging/webhooks
#
# You will need to create a slack app and then create an incoming webhook


class SlackNotifier:
    def __init__(self, webook_url: str):
        self.url = webook_url

    def notify(self, msg: str) -> bool:
        payload = {"text": msg}

        r = requests.post(self.url, json=payload)

        if r.status_code != 200:
            logger.error("failed to post message to slack incoming webhook")
            return False

        return True
