"""Offline contract checks; no API token, network or paid runs required."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import competitor_hooks as hooks
import transcribe_reels as transcribe

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = json.loads((ROOT / "examples" / "sample-output.json").read_text(encoding="utf-8"))


class ScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory(prefix=".test-", dir=ROOT)
        self.addCleanup(self.directory.cleanup)
        self.output = Path(self.directory.name)
        self.client = MagicMock()
        self.client.actor.return_value.call.return_value = {
            "id": "fake-run", "status": "SUCCEEDED", "defaultDatasetId": "fake-dataset",
            "usageTotalUsd": 0.0001,
        }
        self.client.run.return_value.get.return_value = {"chargedEventCounts": {"reel-transcript": 2}}
        self.client.actor.return_value.get.return_value = {"pricingInfos": [{
            "pricingModel": "PAY_PER_EVENT",
            "pricingPerEvent": {"actorChargeEvents": {"reel-transcript": {"eventPriceUsd": 0.006}}},
        }]}
        # A new iterator is needed for each dataset read.
        self.client.dataset.return_value.iterate_items.side_effect = lambda: iter(SAMPLE)
        self.factory = MagicMock(return_value=self.client)
        fake_sdk = SimpleNamespace(ApifyClient=self.factory)
        self.addCleanup(patch.stopall)
        patch.dict(sys.modules, {"apify_client": fake_sdk}).start()
        patch.dict(os.environ, {"APIFY_TOKEN": "offline-test-token"}).start()

    def call_cli(self, function, argv: list[str]) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = function(argv)
        return result, stdout.getvalue(), stderr.getvalue()

    def test_transcribe_csv_and_actor_input(self) -> None:
        output = self.output / "reels.csv"
        result, stdout, stderr = self.call_cli(transcribe.main, [
            "--profile", "@example_creator", "--profile", "example_creator",
            "--url", SAMPLE[0]["url"], "--max", "25", "--since", "2026-11-01",
            "--summary", "--out", str(output),
        ])
        self.assertEqual(result, 0, stderr)
        self.factory.assert_called_once_with("offline-test-token")
        self.assertEqual(self.client.actor.call_count, 2)
        self.client.actor.assert_called_with(transcribe.ACTOR)
        self.client.run.assert_called_once_with("fake-run")
        payload = self.client.actor.return_value.call.call_args.kwargs["run_input"]
        self.assertEqual(payload, {
            "profiles": ["example_creator"], "reelUrls": [SAMPLE[0]["url"]],
            "maxReelsPerProfile": 25, "onlyPostsNewerThan": "2026-11-01",
            "skipPinnedPosts": True, "transcribe": True, "language": "auto",
            "skipLicensedMusic": False, "includeSegments": False,
            "maxTranscriptMinutesPerReel": 10, "aiSummary": True, "aiSummaryLanguage": "same",
        })
        self.client.dataset.assert_called_once_with("fake-dataset")
        with output.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["transcript"], SAMPLE[0]["transcript"])
        self.assertEqual(json.loads(rows[0]["hashtags"]), SAMPLE[0]["hashtags"])
        self.assertIn("2 with a transcript", stdout)
        self.assertIn("$0.0120 USD", stdout)
        self.assertNotIn("$0.0001", stdout)

    def test_url_only_json_preserves_all_fields(self) -> None:
        output = self.output / "nested" / "reels.json"
        result, _, stderr = self.call_cli(transcribe.main, ["--url", SAMPLE[0]["url"], "--out", str(output)])
        self.assertEqual(result, 0, stderr)
        self.assertEqual(json.loads(output.read_text(encoding="utf-8")), SAMPLE)
        payload = self.client.actor.return_value.call.call_args.kwargs["run_input"]
        self.assertNotIn("profiles", payload)
        self.assertNotIn("maxReelsPerProfile", payload)
        self.assertFalse(payload["aiSummary"])

    def test_hooks_cli_ranks_by_plays(self) -> None:
        self.client.dataset.return_value.iterate_items.side_effect = lambda: iter(reversed(SAMPLE))
        output = self.output / "hooks.md"
        result, stdout, stderr = self.call_cli(hooks.main, ["example_creator", "second_creator", "--max", "12", "--out", str(output)])
        self.assertEqual(result, 0, stderr)
        self.assertIn("Estimated Actor charge: $0.0120 USD", stdout)
        self.assertNotIn("$0.0001", stdout)
        report = output.read_text(encoding="utf-8")
        self.assertLess(report.index(SAMPLE[0]["hook"]), report.index(SAMPLE[1]["hook"]))
        self.assertEqual(report.count("5.20%"), 2)
        self.assertIn("## Top 10 hooks by plays", report)
        payload = self.client.actor.return_value.call.call_args.kwargs["run_input"]
        self.assertEqual(payload["profiles"], ["example_creator", "second_creator"])
        self.assertEqual(payload["maxReelsPerProfile"], 12)
        self.assertFalse(payload["aiSummary"])

    def test_report_example_matches_sample_data(self) -> None:
        expected = (
            "> Fictional example only. @example_creator, all metrics and reel URLs are invented. "
            "The URLs are placeholders, not live examples.\n\n"
            + hooks.render_report(SAMPLE, ["example_creator"])
        )
        actual = (ROOT / "examples" / "hooks-report.md").read_text(encoding="utf-8")
        self.assertEqual(actual, expected)

    def test_csv_keeps_union_of_fields_and_multiline_text(self) -> None:
        output = self.output / "mixed.csv"
        transcribe.save_items([
            {"hook": "Una coma, una línea\ny otra", "extra": {"a": 1}},
            {"transcriptStatus": "no_speech", "hook": None},
        ], output)
        with output.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(rows[0]["hook"], "Una coma, una línea\ny otra")
        self.assertEqual(json.loads(rows[0]["extra"]), {"a": 1})
        self.assertEqual(rows[1]["transcriptStatus"], "no_speech")

    def test_empty_exports(self) -> None:
        transcribe.save_items([], self.output / "empty.json")
        transcribe.save_items([], self.output / "empty.csv")
        self.assertEqual(json.loads((self.output / "empty.json").read_text()), [])
        self.assertIn("No spoken hooks", hooks.render_report([], ["example_creator"]))

    def test_zero_missing_counts_and_markdown_escaping(self) -> None:
        self.assertEqual(hooks.engagement({"playCount": 0, "likeCount": 1, "commentCount": 0}), "—")
        self.assertEqual(hooks.engagement({"playCount": 100, "likeCount": 1}), "—")
        self.assertEqual(hooks.engagement({"playCount": 100, "likeCount": 0, "commentCount": 0}), "0.00%")
        report = hooks.render_report([
            {"hook": "a | b\n<script>", "playCount": 1, "url": "javascript:alert(1)"},
            {"hook": None, "playCount": 0},
        ], ["example_creator"])
        self.assertIn("a \\| b &lt;script&gt;", report)
        self.assertNotIn("javascript:", report)
        self.assertNotIn("\n2. ", report.split("## Top 10 hooks by plays")[1])

    def test_top_ten_excludes_missing_hooks(self) -> None:
        items = [{"hook": f"hook {number}", "playCount": number} for number in range(12)]
        items.append({"hook": None, "playCount": 1000})
        top = hooks.render_report(items, []).split("## Top 10 hooks by plays")[1]
        self.assertIn("1. hook 11", top)
        self.assertIn("10. hook 2", top)
        self.assertNotIn("11. ", top)

    def test_unsuccessful_run_does_not_export(self) -> None:
        self.client.actor.return_value.call.return_value = {"status": "FAILED"}
        output = self.output / "failed.json"
        result, _, stderr = self.call_cli(transcribe.main, ["--profile", "example_creator", "--out", str(output)])
        self.assertEqual(result, 1)
        self.assertIn("FAILED", stderr)
        self.assertFalse(output.exists())
        self.client.dataset.assert_not_called()

    def test_missing_dataset_is_clear(self) -> None:
        self.client.actor.return_value.call.return_value = {"status": "SUCCEEDED"}
        with self.assertRaisesRegex(RuntimeError, "defaultDatasetId"):
            transcribe.run_actor({}, "offline-test-token")

    def test_missing_token_both_clis(self) -> None:
        with patch.dict(os.environ, {}, clear=True), patch.object(transcribe, "__file__", str(self.output / "transcribe_reels.py")):
            for function, arguments in [
                (transcribe.main, ["--profile", "example_creator"]),
                (hooks.main, ["example_creator"]),
            ]:
                result, _, stderr = self.call_cli(function, arguments)
                self.assertEqual(result, 1)
                self.assertIn("APIFY_TOKEN is missing", stderr)
                self.assertIn(transcribe.TOKEN_URL, stderr)
        self.factory.assert_not_called()

    def test_env_file_and_environment_precedence(self) -> None:
        (self.output / ".env").write_text("APIFY_TOKEN=from-file\n", encoding="utf-8")
        with patch.object(transcribe, "__file__", str(self.output / "transcribe_reels.py")):
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(transcribe.get_token(), "from-file")
            self.assertEqual(transcribe.get_token(), "offline-test-token")

    def test_invalid_args_never_call_api(self) -> None:
        for function, arguments in [
            (transcribe.main, []),
            (transcribe.main, ["--profile", "example_creator", "--max", "0"]),
            (transcribe.main, ["--profile", "example_creator", "--since", "2026-02-30"]),
            (transcribe.main, ["--profile", "example_creator", "--out", "result.txt"]),
            (transcribe.main, ["--url", "https://instagram.com.evil.test/reel/a/"]),
            (hooks.main, ["example_creator", "--max", "501"]),
            (hooks.main, ["example_creator", "--out", "result.json"]),
        ]:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                function(arguments)
            self.assertEqual(caught.exception.code, 2)
        self.factory.assert_not_called()

    def test_missing_cost_and_transcript_count(self) -> None:
        self.client.run.return_value.get.side_effect = RuntimeError("unavailable")
        charge_summary = transcribe.actor_charge_summary(
            self.client, transcribe.ACTOR, "fake-run", has_items=True,
        )
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            transcribe.print_summary([SAMPLE[0], {"transcriptStatus": "no_speech", "transcript": None}], charge_summary, Path("reels.csv"))
        self.assertIn("1 with a transcript", stdout.getvalue())
        self.assertIn("Charged events unavailable", stdout.getvalue())
        self.assertIn("https://console.apify.com/actors/runs/fake-run", stdout.getvalue())

    def test_errors_redact_token(self) -> None:
        self.client.actor.return_value.call.side_effect = RuntimeError("failure offline-test-token")
        for function, arguments in [
            (transcribe.main, ["--profile", "example_creator"]),
            (hooks.main, ["example_creator"]),
        ]:
            result, _, stderr = self.call_cli(function, arguments)
            self.assertEqual(result, 1)
            self.assertNotIn("offline-test-token", stderr)
            self.assertIn("[redacted]", stderr)


if __name__ == "__main__":
    unittest.main()
