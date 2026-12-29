"""Command line: build an edition, validate the config, or test-fetch sources.

python -m dailybrief build [--data site/data] [--force]
python -m dailybrief validate [--config config.yaml]
python -m dailybrief check-sources [--since GIT_REF] [--ids heise tagesschau]
python -m dailybrief export-config [--out site]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

from .config import CONFIG_PATH, SCHEMA_PATH, ConfigError, load_config, problems
from .edition import AllSourcesFailed, build
from .feeds import fetch_source
from .http import FetchError, HttpClient

EXIT_ALL_FAILED = 2
EXIT_INVALID_CONFIG = 3


def git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def commit_info() -> tuple[str, str | None]:
    """The commit of config.yaml in use, and a link to it on GitHub when running in Actions."""
    sha = os.environ.get("GITHUB_SHA") or git("rev-parse", "HEAD") or "uncommitted"
    repo, server = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    url = f"{server}/{repo}/blob/{sha}/config.yaml" if repo and sha != "uncommitted" else None
    return sha[:12], url


def github_output(**values: str) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.writelines(f"{k}={v}\n" for k, v in values.items())


def summary(markdown: str) -> None:
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write(markdown + "\n")


def cmd_build(args) -> int:
    config = load_config(args.config)
    commit, url = commit_info()
    client = HttpClient(config["http"])
    try:
        result = build(
            config, Path(args.data), client, datetime.now(UTC), force=args.force, commit=commit, config_url=url
        )
    except AllSourcesFailed as exc:
        print(f"::error::Every source failed, no edition published. {exc}")
        summary(f"### No edition\nEvery source failed:\n\n{exc}")
        github_output(changed="false")
        return EXIT_ALL_FAILED
    print(f"Edition {result}.")
    github_output(changed=str(result != "exists").lower(), result=result)
    return 0


def cmd_validate(args) -> int:
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    found = problems(config)
    for problem in found:
        print(f"::error file=config.yaml::{problem}")
    print("config.yaml is valid." if not found else f"{len(found)} problem(s) in config.yaml.")
    return EXIT_INVALID_CONFIG if found else 0


def changed_sources(config: dict, since: str | None) -> list[dict]:
    """Sources that are new or edited compared with config.yaml at git ref `since`."""
    old_text = git("show", f"{since}:config.yaml") if since else None
    if not old_text:
        return [s for s in config["sources"] if s["enabled"]]
    old = {s["id"]: s for s in (yaml.safe_load(old_text) or {}).get("sources", [])}
    return [s for s in config["sources"] if s["enabled"] and old.get(s["id"]) != s]


def cmd_check_sources(args) -> int:
    config = load_config(args.config)
    sources = [s for s in config["sources"] if s["id"] in args.ids] if args.ids else changed_sources(config, args.since)
    if not sources:
        print("No new or changed sources to check.")
        return 0
    client = HttpClient(config["http"])
    windows = {s["id"]: s["window_hours"] for s in config["sections"]}
    now = datetime.now(UTC)
    rows = ["| Source | Result |", "|---|---|"]
    failures = 0
    for source in sources:
        try:
            items = fetch_source(client, source, now, windows[source["section"]], 200)
            dated = [i.published for i in items if i.published]
            newest = max(dated).isoformat(timespec="minutes") if dated else "no dates"
            result = f"OK: {len(items)} items, newest {newest}" if items else "Warning: feed is empty"
            failures += not items
        except (FetchError, ValueError) as exc:
            result = f"FAILED: {exc}"
            failures += 1
            print(
                f"::warning file=config.yaml::Source '{source['id']}' failed: {exc}. It will be skipped until it works."
            )
        rows.append(f"| {source['name']} (`{source['id']}`) | {result} |")
        print(f"{source['id']}: {result}")
    summary("### Source test-fetch\n\n" + "\n".join(rows))
    return 1 if failures and args.strict else 0


def cmd_export_config(args) -> int:
    """Publish the config as JSON (plus the schema) for the Sources & method and settings pages."""
    config = load_config(args.config)
    commit, url = commit_info()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    repo = os.environ.get("GITHUB_REPOSITORY")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    branch = os.environ.get("GITHUB_REF_NAME") or "main"
    edit_url = f"{server}/{repo}/edit/{branch}/config.yaml" if repo else None
    payload = {"commit": commit, "config_url": url, "edit_url": edit_url, "repository": repo, "config": config}
    (out / "config.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    shutil.copyfile(SCHEMA_PATH, out / "config.schema.json")
    print(f"Wrote {out / 'config.json'} and {out / 'config.schema.json'}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dailybrief", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", default=str(CONFIG_PATH), help="path to config.yaml")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="build today's edition")
    p_build.add_argument("--data", default="site/data", help="data directory (the data branch checkout)")
    p_build.add_argument("--force", action="store_true", help="rebuild today's edition even if it exists")
    p_build.set_defaults(func=cmd_build)

    p_val = sub.add_parser("validate", help="validate config.yaml against the schema")
    p_val.set_defaults(func=cmd_validate)

    p_chk = sub.add_parser("check-sources", help="test-fetch new or changed sources")
    p_chk.add_argument("--since", help="git ref to compare config.yaml with")
    p_chk.add_argument("--ids", nargs="*", help="check these source ids instead")
    p_chk.add_argument("--strict", action="store_true", help="exit with 1 if a source fails")
    p_chk.set_defaults(func=cmd_check_sources)

    p_exp = sub.add_parser("export-config", help="write config.json and the schema for the website")
    p_exp.add_argument("--out", default="site", help="website directory")
    p_exp.set_defaults(func=cmd_export_config)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ConfigError as exc:
        for problem in exc.problems:
            print(f"::error file=config.yaml::{problem}")
        return EXIT_INVALID_CONFIG


if __name__ == "__main__":
    sys.exit(main())
