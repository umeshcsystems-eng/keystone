"""The "independent prototype" banner shown on every interface (assistant, dashboard, README)."""

TITLE = "KEYSTONE · an independent working prototype"
LINES = [
    "A data, AI and automation workflow for a custom-machine builder,",
    "modeled on the kind of work SDC Automation does.",
    "Designed and built from scratch by Umesh Chandra Bandla, December 2026.",
]
DISCLAIMER = "Synthetic data only. Not affiliated with or endorsed by SDC."


def lines() -> list[str]:
    """Every line of the banner, in order."""
    return [TITLE, *LINES, DISCLAIMER]
