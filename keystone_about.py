"""
Who built this, shown on every interface (assistant, dashboard, README).

The credit line naming Jon Culp stays off unless KEYSTONE_CREDIT=1 is set,
so it only appears once he has said it's fine to name him publicly.
"""
import os

TITLE = "KEYSTONE · an independent working prototype"
LINES = [
    "A data, AI and automation workflow for a custom-machine builder,",
    "modeled on the kind of work SDC Automation does.",
    "Designed and built from scratch by Umesh Chandra Bandla, December 2026.",
]
DISCLAIMER = "Synthetic data only. Not affiliated with or endorsed by SDC."
CREDIT = "Workflow inspired by a conversation with Jon Culp, Senior Director of Data, AI & Automation."


def credit_enabled() -> bool:
    return os.getenv("KEYSTONE_CREDIT", "") == "1"


def lines() -> list[str]:
    """Every line of the banner, in order."""
    return [TITLE, *LINES, *([CREDIT] if credit_enabled() else []), DISCLAIMER]
