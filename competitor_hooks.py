"""Rank competitors' latest public Instagram Reels by plays and report their hooks."""

from __future__ import annotations

import argparse
import html
import math
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from transcribe_reels import (
    Reel, build_input, get_token, print_summary, profile_name, reel_limit, run_actor,
)


def metric(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if math.isfinite(value) and value >= 0:
            return float(value)
    return None


def cell(value: Any) -> str:
    """Escape text so captions cannot break Markdown tables or inject HTML."""
    text = html.escape(str(value or ""), quote=False)
    for character in ("\\", "|", "[", "]", "*", "_", "`"):
        text = text.replace(character, "\\" + character)
    return " ".join(text.split()) or "—"


def reel_link(item: Reel) -> str:
    url = str(item.get("url") or "")
    parsed = urlparse(url)
    if (
        parsed.scheme == "https"
        and parsed.netloc in {"www.instagram.com", "instagram.com"}
        and not any(char in url for char in "\r\n <>\\()")
    ):
        return f"[Reel]({url})"
    return "—"


def format_count(value: Any) -> str:
    number = metric(value)
    return f"{number:,.0f}" if number is not None else "—"


def engagement(item: Reel) -> str:
    plays = metric(item.get("playCount"))
    likes = metric(item.get("likeCount"))
    comments = metric(item.get("commentCount"))
    if plays is None or plays == 0 or likes is None or comments is None:
        return "—"
    return f"{(likes + comments) / plays * 100:.2f}%"


def render_report(items: list[Reel], profiles: list[str]) -> str:
    ranked = sorted(items, key=lambda item: metric(item.get("playCount")) or 0, reverse=True)
    lines = [
        "# Instagram Reels hooks report", "",
        f"Profiles: {', '.join(cell('@' + profile) for profile in profiles)}", "",
        f"Reels returned: {len(items)}. Sorted by plays, highest first.", "",
        "Engagement rate = (likes + comments) / plays × 100. Missing counts or zero plays show —.",
        "Hooks are the spoken opening (roughly three seconds). A missing hook shows —.",
        "Play counts describe this sample; they do not prove that a hook caused its performance.", "",
        "| Hook | Plays | Likes | Engagement rate | Link |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for item in ranked:
        lines.append(
            f"| {cell(item.get('hook'))} | {format_count(item.get('playCount'))} "
            f"| {format_count(item.get('likeCount'))} | {engagement(item)} | {reel_link(item)} |"
        )
    lines.extend(["", "## Top 10 hooks by plays", ""])
    hooks = [item for item in ranked if str(item.get("hook") or "").strip()][:10]
    if not hooks:
        lines.append("No spoken hooks were returned. Check transcriptStatus in the Actor dataset.")
    for index, item in enumerate(hooks, 1):
        lines.append(
            f"{index}. {cell(item['hook'])} — {format_count(item.get('playCount'))} plays "
            f"({reel_link(item)})"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profiles", nargs="+", type=profile_name, help="One or more public usernames.")
    parser.add_argument("--max", type=reel_limit, default=10, metavar="N",
                        help="Latest reels per profile, 1-500 (default: 10).")
    parser.add_argument("--out", type=Path, default=Path("hooks-report.md"),
                        help="Markdown output path (default: hooks-report.md).")
    args = parser.parse_args(argv)
    if args.out.suffix.lower() != ".md":
        parser.error("--out must end in .md.")
    try:
        token = get_token()
        profiles = list(dict.fromkeys(args.profiles))
        items, charge_summary = run_actor(build_input(profiles, [], args.max), token)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(render_report(items, profiles), encoding="utf-8")
        print_summary(items, charge_summary, args.out)
    except Exception as exc:
        message = str(exc)
        if "token" in locals() and token:
            message = message.replace(token, "[redacted]")
        print(f"Error: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
