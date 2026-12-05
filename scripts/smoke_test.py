#!/usr/bin/env python3
"""Offline smoke test for config loading, filtering, and keyword scoring."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import load_config  # noqa: E402
from src.filter import hard_filter, keyword_score  # noqa: E402
from src.models import Job  # noqa: E402


def main() -> None:
    config = load_config()
    profile = config["profile"]

    good = Job(
        source="test",
        source_id="1",
        title="Embedded Firmware Engineer",
        company="Acme Systems",
        location="Bengaluru",
        url="https://example.com/job/1",
        description=(
            "Embedded C, STM32, FreeRTOS, UART, SPI, I2C, CAN, GPIO, ADC, PWM. "
            "1-3 years of experience. PCB debugging with oscilloscope."
        ),
        posted_at="1 day ago",
    )
    bad = Job(
        source="test",
        source_id="2",
        title="Senior Sales Manager",
        company="Acme Systems",
        location="Delhi",
        url="https://example.com/job/2",
        description="Sales leadership, 10+ years.",
        posted_at="30 days ago",
    )

    print("good passes filter:", hard_filter(good, profile))
    print("good score:", keyword_score(good, profile))
    print("bad passes filter:", hard_filter(bad, profile))
    print("bad score:", keyword_score(bad, profile))


if __name__ == "__main__":
    main()
