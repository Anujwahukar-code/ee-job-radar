#!/usr/bin/env python3
"""One-shot LLM probe. Useful for checking API keys without waiting for a real job."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402

from src.config import ROOT, load_config  # noqa: E402
from src.llm import LLMClient  # noqa: E402
from src.models import Job  # noqa: E402


def main() -> None:
    load_dotenv(ROOT / ".env")
    config = load_config()
    profile = config["profile"]

    client = LLMClient(ROOT / "state" / "llm_cache.json")
    if not client.enabled:
        print("No LLM keys configured; keyword-only mode is active.")
        return

    print(
        "Providers in order:",
        ", ".join(f"{p['name']}({p['model']})" for p in client.providers),
    )

    job = Job(
        source="probe",
        source_id="probe-1",
        title="Embedded Firmware Engineer",
        company="Probe Systems",
        location="Bengaluru, India",
        url="https://example.com/probe",
        description=(
            "Embedded C, STM32, FreeRTOS, UART, SPI, I2C, CAN, GPIO, ADC, PWM. "
            "1-3 years of experience. Debugging with oscilloscope and logic analyzer."
        ),
        posted_at="1 day ago",
    )

    result = client.rerank(job, profile)
    if not result:
        print("LLM probe FAILED for every configured provider. See the warnings above.")
        print("Keyword-only scoring still works, so alerts are not blocked.")
        return

    print("LLM probe OK:", result)


if __name__ == "__main__":
    main()
