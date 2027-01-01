from __future__ import annotations

from loguru import logger

from ._optional import require
from ._recipients import check_override, resolve_recipients

boto3 = require("boto3", "ses", "SesNotifier")

from botocore.config import Config  # noqa: E402
from botocore.exceptions import BotoCoreError, ClientError  # noqa: E402


class SesNotifier:
    """Send email directly through Amazon SES using the AWS SDK."""

    def __init__(
        self,
        from_address: str,
        region_name: str | None = None,
        aws_profile: str | None = None,
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
        aws_session_token: str | None = None,
        timeout: float = 30,
        to: str | None = None,
        dev_override: str | None = None,
    ):
        if not from_address:
            raise ValueError("SesNotifier requires a from_address")
        if bool(aws_access_key_id) != bool(aws_secret_access_key):
            raise ValueError(
                "Provide both aws_access_key_id and aws_secret_access_key, or neither"
            )
        if aws_session_token and not aws_access_key_id:
            raise ValueError("aws_session_token requires the access key pair")
        if aws_profile and aws_access_key_id:
            raise ValueError("Provide aws_profile or access keys, not both")

        self.from_address = from_address
        self.timeout = timeout
        self.to = to
        self.dev_override = check_override(dev_override)

        session = boto3.Session(
            profile_name=aws_profile,
            region_name=region_name,
            aws_access_key_id=aws_access_key_id,
            aws_secret_access_key=aws_secret_access_key,
            aws_session_token=aws_session_token,
        )
        # a single attempt, so a retry can never send a duplicate
        self.__client = session.client(
            "sesv2",
            config=Config(
                connect_timeout=timeout,
                read_timeout=timeout,
                retries={"total_max_attempts": 1},
            ),
        )

    def notify(
        self, subject: str, msg: str, to: str | None = None, is_html: bool = False
    ) -> bool:
        recipients = resolve_recipients(to, self.to, self.dev_override)
        try:
            self.__client.send_email(
                FromEmailAddress=self.from_address,
                Destination={"ToAddresses": recipients},
                Content={
                    "Simple": {
                        "Subject": {
                            "Data": " ".join(subject.splitlines()),
                            "Charset": "UTF-8",
                        },
                        "Body": {
                            "Html" if is_html else "Text": {
                                "Data": msg,
                                "Charset": "UTF-8",
                            }
                        },
                    }
                },
            )
        except (ClientError, BotoCoreError) as e:
            logger.error(f"Failed to send email via SES:  {e}")
            return False
        return True
