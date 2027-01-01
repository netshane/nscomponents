"""Recipient handling shared by the email notifiers."""

from __future__ import annotations

from loguru import logger


def split_addresses(value: str | None) -> list[str]:
    return [a.strip() for a in (value or "").split(";") if a.strip()]


def check_override(dev_override: str | None) -> str | None:
    if dev_override is None or dev_override == "":
        return None
    # never fall back to the real recipients on a malformed override
    if not split_addresses(dev_override):
        raise ValueError(f"dev_override contains no addresses:  {dev_override!r}")
    return dev_override


def resolve_recipients(
    to: str | None, default_to: str | None, dev_override: str | None
) -> list[str]:
    recipients = split_addresses(default_to if to is None else to)
    if not recipients:
        raise RuntimeError("No 'to' address provided cannot send email")

    if dev_override:
        override = split_addresses(dev_override)
        logger.info(
            f"dev_override:  intended recipients {', '.join(recipients)}, "
            f"sending to {', '.join(override)}"
        )
        return override
    return recipients
