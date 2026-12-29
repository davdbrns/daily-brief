"""Load config.yaml and validate it against config.schema.json plus a few cross-field rules."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.yaml"
SCHEMA_PATH = ROOT / "config.schema.json"


class ConfigError(ValueError):
    """Raised with every problem found, one per line."""

    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def problems(config: object) -> list[str]:
    """Return a readable list of everything wrong with a config, or an empty list."""
    validator = jsonschema.Draft202012Validator(load_schema())
    found = [
        f"{'/'.join(str(p) for p in error.absolute_path) or '(root)'}: {error.message}"
        for error in sorted(validator.iter_errors(config), key=lambda e: list(e.absolute_path))
    ]
    if found:
        return found  # cross-field checks assume the basic shape is right

    section_ids = [s["id"] for s in config["sections"]]
    source_ids = [s["id"] for s in config["sources"]]
    for kind, ids in (("section", section_ids), ("source", source_ids)):
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            found.append(f"{kind}s: duplicate id {', '.join(dupes)}")
    for i, source in enumerate(config["sources"]):
        if source["section"] not in section_ids:
            found.append(f"sources/{i}: section '{source['section']}' is not defined in sections")
    rising = config["papers"]["rising"]
    if rising["min_age_days"] >= rising["max_age_days"]:
        found.append("papers/rising: min_age_days must be smaller than max_age_days")
    overlap = set(map(str.lower, config["keywords"]["boosted"])) & set(map(str.lower, config["keywords"]["muted"]))
    if overlap:
        found.append(f"keywords: {', '.join(sorted(overlap))} is both boosted and muted")
    return found


def load_config(path: Path = CONFIG_PATH) -> dict:
    config = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    found = problems(config)
    if found:
        raise ConfigError(found)
    return config
