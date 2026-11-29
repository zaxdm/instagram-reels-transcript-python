"""Transcribe public Instagram Reels with Apify and export CSV or JSON."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ACTOR = "zait_dioses/instagram-reels-transcript-scraper"
TOKEN_URL = "https://console.apify.com/settings/integrations"
Reel = dict[str, Any]


def profile_name(value: str) -> str:
    """Accept a username, optionally prefixed with @."""
    value = value.strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_.]{1,30}", value):
        raise argparse.ArgumentTypeError("Use an Instagram username, e.g. example_creator.")
    return value


def reel_url(value: str) -> str:
    parsed = urlparse(value)
    if (
        parsed.scheme != "https"
        or parsed.netloc not in {"instagram.com", "www.instagram.com"}
        or not re.fullmatch(r"/reel/[A-Za-z0-9_-]+/?", parsed.path)
    ):
        raise argparse.ArgumentTypeError("Use https://www.instagram.com/reel/SHORTCODE/.")
    return value


def reel_limit(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--max must be an integer from 1 to 500.") from exc
    if not 1 <= number <= 500:
        raise argparse.ArgumentTypeError("--max must be between 1 and 500 per profile.")
    return number


def iso_date(value: str) -> str:
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError
        date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--since must be a valid date: YYYY-MM-DD.") from exc
    return value


def get_token() -> str:
    """An environment token takes precedence over the .env next to this script."""
    token = os.environ.get("APIFY_TOKEN", "").strip()
    env_path = Path(__file__).with_name(".env")
    if not token and env_path.is_file():
        try:
            from dotenv import dotenv_values
        except ImportError as exc:
            raise RuntimeError("To read .env, run: pip install -r requirements.txt") from exc
        token = str(dotenv_values(env_path).get("APIFY_TOKEN") or "").strip()
    if not token:
        raise RuntimeError(
            "APIFY_TOKEN is missing. Create a free Apify account at https://apify.com, "
            f"copy your API token from {TOKEN_URL}, then set APIFY_TOKEN in your "
            "environment or copy .env.example to .env next to the scripts and fill it in."
        )
    return token


def build_input(
    profiles: list[str],
    urls: list[str],
    maximum: int = 10,
    since: str | None = None,
    summary: bool = False,
) -> dict[str, Any]:
    run_input: dict[str, Any] = {
        "transcribe": True,
        "language": "auto",
        "skipLicensedMusic": False,
        "includeSegments": False,
        "maxTranscriptMinutesPerReel": 10,
        "aiSummary": summary,
        "aiSummaryLanguage": "same",
    }
    if profiles:
        run_input.update(
            profiles=list(dict.fromkeys(profiles)),
            maxReelsPerProfile=maximum,
            skipPinnedPosts=True,
        )
    if urls:
        run_input["reelUrls"] = list(dict.fromkeys(urls))
    if since:
        run_input["onlyPostsNewerThan"] = since
    return run_input


def run_actor(run_input: dict[str, Any], token: str) -> tuple[list[Reel], dict[str, Any]]:
    try:
        from apify_client import ApifyClient
    except ImportError as exc:
        raise RuntimeError("Missing apify-client. Run: pip install -r requirements.txt") from exc
    client = ApifyClient(token)
    run = client.actor(ACTOR).call(run_input=run_input)
    if not run or run.get("status") != "SUCCEEDED":
        status = run.get("status", "unknown") if run else "no run returned"
        raise RuntimeError(f"Actor run did not succeed ({status}). Check the run in Apify Console.")
    dataset_id = run.get("defaultDatasetId")
    if not dataset_id:
        raise RuntimeError("The completed Actor run has no defaultDatasetId.")
    return list(client.dataset(dataset_id).iterate_items()), run


def save_items(items: list[Reel], path: Path) -> None:
    """Keep all Actor fields; encode nested CSV values as JSON."""
    if path.suffix.lower() not in {".csv", ".json"}:
        raise ValueError("--out must end in .csv or .json.")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".json":
        path.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return
    fields = list(dict.fromkeys(key for item in items for key in item))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        if fields:
            writer.writeheader()
        for item in items:
            writer.writerow({
                key: json.dumps(value, ensure_ascii=False)
                if isinstance(value, (dict, list)) else value
                for key, value in item.items()
            })


def print_summary(items: list[Reel], run: dict[str, Any], path: Path) -> None:
    transcribed = sum(
        item.get("transcriptStatus") == "ok" and bool(item.get("transcript"))
        for item in items
    )
    print(f"Saved {len(items)} reels to {path}; {transcribed} with a transcript.")
    cost = run.get("usageTotalUsd")
    if isinstance(cost, (int, float)) and not isinstance(cost, bool):
        print(f"Actor run cost: ${cost:.4f} USD (upstream scraper charges may be separate).")
    else:
        print("Run cost was not returned; check Billing in Apify Console.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", action="append", default=[], type=profile_name,
                        help="Public username; repeat for multiple profiles.")
    parser.add_argument("--url", action="append", default=[], type=reel_url,
                        help="Public reel URL; repeat for multiple reels.")
    parser.add_argument("--max", type=reel_limit, default=10, metavar="N",
                        help="Latest reels per profile, 1-500 (default: 10).")
    parser.add_argument("--since", type=iso_date, help="Only posts newer than YYYY-MM-DD.")
    parser.add_argument("--summary", action="store_true", help="Add paid AI summaries, topics and tone.")
    parser.add_argument("--out", type=Path, default=Path("reels.csv"), help="Output .csv or .json (default: reels.csv).")
    args = parser.parse_args(argv)
    if not args.profile and not args.url:
        parser.error("Provide at least one --profile or --url.")
    if args.out.suffix.lower() not in {".csv", ".json"}:
        parser.error("--out must end in .csv or .json.")
    try:
        token = get_token()
        items, run = run_actor(build_input(args.profile, args.url, args.max, args.since, args.summary), token)
        save_items(items, args.out)
        print_summary(items, run, args.out)
    except Exception as exc:
        # SDK errors can contain request details. Never echo the API token.
        message = str(exc)
        if "token" in locals() and token:
            message = message.replace(token, "[redacted]")
        print(f"Error: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
