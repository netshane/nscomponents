from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

from . import nslogging
from . import nscredentials
from .settings_base import SettingsBase
from .smtp_notifier import SmtpNotifier

# Components whose dependencies ship as optional extras. They are imported on
# first attribute access (PEP 562), so `import nscomponents` never pulls in
# twilio, msal, requests, or sqlalchemy.
_LAZY = {
    "TwilioNotifier": ".twilio_notifier",
    "EmailerMsGraph": ".emailer_ms_graph",
    "MsalRefreshTokenAuth": ".emailer_ms_graph",
    "SesNotifier": ".ses_notifier",
    "SlackNotifier": ".slack_notifier",
    "KeyValuePair": ".key_value_pair",
    "SqlKeyValuePair": ".key_value_pair",
}

if TYPE_CHECKING:
    from .emailer_ms_graph import EmailerMsGraph, MsalRefreshTokenAuth
    from .key_value_pair import KeyValuePair, SqlKeyValuePair
    from .ses_notifier import SesNotifier
    from .slack_notifier import SlackNotifier
    from .twilio_notifier import TwilioNotifier


def __getattr__(name: str) -> Any:
    if name in _LAZY:
        module = importlib.import_module(_LAZY[name], __name__)
        value = getattr(module, name)
        globals()[name] = value  # cache so later lookups skip __getattr__
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# Lazy names are deliberately left out: `from nscomponents import *` would
# otherwise import every component and fail when an extra isn't installed.
__all__ = [
    "nscredentials",
    "nslogging",
    "SettingsBase",
    "SmtpNotifier",
]
