from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Missing config file: {path}")
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config file must contain a mapping: {path}")
    return data


def load_config() -> dict[str, Any]:
    profile = _load_yaml(CONFIG_DIR / "profile.yaml")
    searches = _load_yaml(CONFIG_DIR / "searches.yaml")
    companies = _load_yaml(CONFIG_DIR / "companies.yaml")

    profile.setdefault("scoring", {})
    profile["scoring"].setdefault("alert_threshold", 70)
    profile["scoring"].setdefault("strong_threshold", 85)
    profile["scoring"].setdefault("llm_top_n", 40)
    profile["scoring"].setdefault("llm_weight", 0.7)
    profile["scoring"].setdefault("first_run_limit", 10)
    profile.setdefault("max_experience_years", 99)
    profile.setdefault("remote_ok", True)
    profile.setdefault("max_age_days", 7)

    searches.setdefault("searches", [])
    searches.setdefault("max_searches", 18)
    searches.setdefault("max_pages", 1)
    searches.setdefault("sources", {})
    for key in ("ats", "naukri", "foundit", "shine"):
        searches["sources"].setdefault(key, True)

    for key in ("greenhouse", "lever", "ashby", "smartrecruiters", "workday"):
        companies.setdefault(key, [])

    return {"profile": profile, "searches": searches, "companies": companies}
