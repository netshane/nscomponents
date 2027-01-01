import os

import pytest

from nscomponents import SesNotifier

"""
Run this with the following command

SES_FROM=<verified address> uv run pytest -m externaldependencies -k ses_notifier -rs
"""


@pytest.mark.externaldependencies
def test_send_live():
    from_address = os.environ.get("SES_FROM")
    if not from_address:
        pytest.skip("SES_FROM is not set")

    notifier = SesNotifier(
        from_address,
        region_name=os.environ.get("SES_REGION"),
        to=os.environ.get("SES_TO", "success@simulator.amazonses.com"),
    )

    assert notifier.notify("nscomponents live test", "SesNotifier test") is True
