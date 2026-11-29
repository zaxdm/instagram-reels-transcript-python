# Instagram Reels Transcript with Python

Get Instagram Reels transcripts with Python, extract the spoken opening hooks, and export the results to CSV, JSON or a Markdown report. Use a public profile, a list of reel URLs, or several profiles to compare what creators in your niche say in their opening seconds.

These scripts use [Instagram Reels Transcript Scraper on Apify](https://apify.com/zait_dioses/instagram-reels-transcript-scraper), built by Zait Dioses. The Actor handles scraping and transcription; Python starts the run and saves its dataset. No Instagram password or cookies are needed.

## Requirements

- Python 3.10 or later on Windows, Linux or macOS.
- A free Apify account and an API token.
- Internet access when running the Actor. Installation also needs access to PyPI.

Download or clone this repository, then open a terminal in its directory. A virtual environment is recommended.

## Install in three steps

1. [Create a free Apify account](https://apify.com/). The free plan includes $5 in monthly credits.
2. Copy your API token from [Apify Console → Settings → Integrations](https://console.apify.com/settings/integrations). Copy `.env.example` to `.env` beside the scripts and fill in `APIFY_TOKEN=your_token`. You can also set the `APIFY_TOKEN` environment variable; it takes precedence over `.env`. Keep the token private.
3. Install the two dependencies:

   ```console
   pip install -r requirements.txt
   ```

## Transcribe Reels to CSV or JSON

Replace `example_creator` with a real public username. The account and reel links used throughout this README are fictional placeholders.

```console
python transcribe_reels.py --profile example_creator --max 10
```

This saves `reels.csv` in the current directory. Each row keeps the Actor's fields: `transcript`, `hook`, `transcriptStatus`, `transcriptLanguage`, `caption`, `hashtags`, `ownerUsername`, `timestamp`, `playCount`, `likeCount`, `commentCount`, `durationSeconds` and `url`, when available. Other returned fields are kept too. Nested CSV values, such as hashtag lists, are JSON strings. JSON preserves the original structure.

Export a date range, multiple profiles, or direct reel URLs:

```console
python transcribe_reels.py --profile example_creator --profile another_public_username --max 20 --since 2026-11-01 --summary --out reels.json
python transcribe_reels.py --url https://www.instagram.com/reel/EXAMPLE_REEL_01/ --url https://www.instagram.com/reel/EXAMPLE_REEL_02/ --out selected.csv
```

`--max` defaults to 10 and accepts 1–500 reels **per profile**. It does not limit explicit URLs. `--since` accepts `YYYY-MM-DD`. `--summary` requests the paid `aiSummary`, `aiTopics` and `aiTone` fields, plus any other analysis fields returned by the Actor. Without it, AI analysis is off.

Illustrative console output (the amount is an example, not a live quote):

```text
Saved 2 reels to reels.csv; 2 with a transcript.
Charged events: reel-transcript x 2. Estimated Actor charge: $0.0120 USD (list price; paid plans get a discount). The upstream Instagram scraper and platform usage are billed separately.
```

Example dataset row, shortened for readability:

```json
{
  "ownerUsername": "example_creator",
  "hook": "Tu primer segundo está espantando clientes.",
  "transcript": "Tu primer segundo está espantando clientes. Si empiezas presentándote, tardas demasiado en explicar qué ofreces. Abre con el problema que resuelves, muestra un ejemplo y termina con una sola invitación.",
  "transcriptStatus": "ok",
  "playCount": 48000,
  "likeCount": 2400,
  "commentCount": 96
}
```

See [two complete fictional rows](examples/sample-output.json). No examples contain a real person's data.

## Find competitor hooks in your niche

```console
python competitor_hooks.py example_creator another_public_username --max 25
python competitor_hooks.py example_creator --max 10 --out reports/hooks.md
```

The script fetches the latest N reels per profile, sorts them by plays, and writes `hooks-report.md` by default. It includes every returned reel in a table, followed by up to ten available hooks from the most viewed reels. It uses no AI summaries.

Example report, using the same fictional data:

| Hook | Plays | Likes | Engagement rate | Link |
| --- | ---: | ---: | ---: | --- |
| Tu primer segundo está espantando clientes. | 48,000 | 2,400 | 5.20% | [Reel](https://www.instagram.com/reel/EXAMPLE_REEL_01/) |
| No necesitas publicar todos los días. | 12,500 | 625 | 5.20% | [Reel](https://www.instagram.com/reel/EXAMPLE_REEL_02/) |

Engagement rate means `(likes + comments) / plays x 100`, not engagement per follower. Missing counts or zero plays produce `—`. High views can suggest patterns to test; they do not establish that the hook caused the result. Study the structure and write your own opening.

See the [complete sample report](examples/hooks-report.md).

## Defaults and missing transcripts

Both scripts skip pinned posts to focus on recent reels, detect the spoken language automatically, and allow transcription when speech is mixed with licensed music (`skipLicensedMusic: false`). Timestamp segments are off, and the transcription duration limit is 10 minutes per reel. The hook covers roughly the first three seconds; a whole segment can extend beyond that.

A reel can return metadata without speech or a successful transcript. Check `transcriptStatus`: for example, `ok`, `no_speech`, `skipped_too_long` or `error: …`. Private or unavailable reels may be absent. The printed count is the number of dataset rows, not the number requested. Missing hooks are shown as `—` in the report.

Use `--help` with either script for all CLI options. Output files are replaced when the same path is reused. If charged events or prices are unavailable, the script links to the run in Apify Console without estimating a charge.

## No-code: n8n workflow

Prefer automation without Python? [`n8n/reels-transcripts-to-google-sheets.json`](n8n/reels-transcripts-to-google-sheets.json) is a ready-made n8n workflow: every Monday it transcribes the latest Reels of the accounts you choose and adds one row per reel (hook, transcript, plays, likes, comments) to Google Sheets, updating rows instead of duplicating them. Import it in n8n (**⋯ → Import from file**), add your Apify token as a **Bearer Auth** credential and pick your sheet. It uses a plain HTTP Request node, so it also works on n8n Cloud.

## Cost and free credits

The Actor charges **$0.006 per delivered transcript**, including the hook and the first two minutes of audio. Apify's upstream Instagram Reel Scraper is billed separately at approximately **$0.0026 per reel**. That makes a typical short, transcribed reel about **$0.0086**, before other platform usage.

Apify's free plan provides **$5 per month**. A practical estimate is **around 500 short reels**, without AI summaries: `500 x ($0.006 + $0.0026) = $4.30`. This is a credit allowance, not unlimited free transcription. Other account usage, platform charges and rate changes affect how far it goes.

Each started minute beyond two minutes adds $0.003. An optional successful AI summary adds $0.003 per reel. Metadata-only rows, such as reels with no speech, cost $0.001 from this Actor. Failed downloads or transcriptions have no Actor event charge; upstream billing still follows its own rules.

The console estimates the Actor charge from refreshed `chargedEventCounts` and the Actor's latest pay-per-event prices at the FREE tier (list price; paid plans get a discount). It waits up to about ten seconds for delayed event counts when rows were returned. `usageTotalUsd` is platform usage, not the Actor event charge. The upstream scraper and platform usage are billed separately. Check the [Actor's current pricing and input options](https://apify.com/zait_dioses/instagram-reels-transcript-scraper) and your Apify billing before larger runs. Actor ID: `V328gLzbNWeG8F8FG`.

## Offline checks

```console
python -m py_compile transcribe_reels.py competitor_hooks.py
python -m unittest discover -s tests -v
python transcribe_reels.py --help
python competitor_hooks.py --help
```

The tests mock Apify and never start paid runs. A live run still needs your token and an installed `apify-client`.

## License

[MIT](LICENSE), © 2026 Zait Dioses.

## En español

Para transcribir Reels de Instagram con Python, crea una cuenta gratis en Apify, copia tu token a `.env` e instala `pip install -r requirements.txt`.

```console
python transcribe_reels.py --profile tu_usuario --max 10 --out reels.csv
python competitor_hooks.py tu_competidor otro_competidor --max 25
```

El segundo comando guarda los ganchos ordenados por reproducciones en `hooks-report.md`. Los USD 5 mensuales del plan gratuito alcanzan para unos 500 reels cortos sin resúmenes, según los costos y el uso de la cuenta. [Abre el Actor en Apify](https://apify.com/zait_dioses/instagram-reels-transcript-scraper) para probarlo o revisar sus opciones.
