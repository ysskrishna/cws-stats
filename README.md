# Chrome Web Store Stats

[![CI](https://github.com/ysskrishna/cws-stats/actions/workflows/ci.yml/badge.svg)](https://github.com/ysskrishna/cws-stats/actions/workflows/ci.yml)
[![GitHub release](https://img.shields.io/github/v/release/ysskrishna/cws-stats)](https://github.com/ysskrishna/cws-stats/releases)
[![GitHub Marketplace](https://img.shields.io/badge/Marketplace-Chrome%20Web%20Store%20Stats-blue?logo=github)](https://github.com/marketplace/actions/chrome-web-store-stats)
[![PyPI](https://img.shields.io/pypi/v/cws-stats)](https://pypi.org/project/cws-stats/)
[![PyPI Downloads](https://static.pepy.tech/personalized-badge/cws-stats?period=total&units=INTERNATIONAL_SYSTEM&left_color=GREY&right_color=BLUE&left_text=downloads)](https://pepy.tech/projects/cws-stats)
[![Context7](https://img.shields.io/badge/Context7-docs-18181B)](https://context7.com/ysskrishna/cws-stats)
[![Ask DeepWiki](https://img.shields.io/badge/DeepWiki-ask-18181B)](https://deepwiki.com/ysskrishna/cws-stats)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](https://github.com/ysskrishna/cws-stats/blob/main/LICENSE)
[![Author site](https://img.shields.io/badge/author-ysskrishna.space-informational)](https://ysskrishna.space)

Snapshot Chrome Web Store users and ratings daily into a CSV with an embeddable SVG trend chart. GitHub Action and CLI.

The Chrome Web Store dashboard has a habit of freezing or jumping around (user counts stuck for days, "22K → 16K", "285 → 5000", rating count suddenly 0). The only history you get is what *you* recorded. `cws-stats` records one row per extension per UTC day from the public store page, for your extensions and your competitors', **flags the days that look like store counter glitches instead of silently trusting them**, and redraws a chart you can drop into a README.

![example chart](https://raw.githubusercontent.com/ysskrishna/cws-stats/main/docs/example.svg)

<sub>Illustrative data. The red circles are rows flagged as glitches; they are left out of the line.</sub>

## Features

- **Daily CSV history**: users, rating, rating count, version and last-updated date, one row per extension per UTC day. A second run on the same day changes nothing
- **Glitch flags**: sudden drops, counts falling to 0 and missing ratings are flagged, not trusted; a drop that stays stable is accepted as real
- **Embeddable SVG chart**: follows the viewer's light or dark mode, no external services
- **GitHub Action and CLI**: schedule it in any repo, or run it on your machine
- **Any extension**: pass ids or store URLs, yours or a competitor's
- **Zero dependencies**: only the Python standard library, Python 3.9+, nothing to host

## Installation

As a GitHub Action, no install step is needed: use `ysskrishna/cws-stats@v1` (see [Usage](#usage)). The action runs with the runner's `python3`.

For the CLI:

```bash
pip install cws-stats
```

Or run it without installing:

```bash
pipx run cws-stats --help
```

## Usage

### GitHub Action

Also listed on the [GitHub Marketplace](https://github.com/marketplace/actions/chrome-web-store-stats).

```yaml
# .github/workflows/cws-stats.yml
name: Chrome Web Store stats
on:
  schedule:
    - cron: "17 3 * * *"   # daily; pick an odd minute
  workflow_dispatch:

permissions:
  contents: write           # only needed for commit: "true"

jobs:
  stats:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: ysskrishna/cws-stats@v1
        id: cws
        with:
          extension-ids: |
            ddkjiahejlhfcafbddmgiahcphecmpfh
            https://chromewebstore.google.com/detail/grammarly/kbfnbcaeplbcioakkpcpgfkobkghlhen
          commit: "true"
      - name: Tell me about glitches
        if: steps.cws.outputs.glitch-count != '0'
        run: echo "Possible CWS glitch → ${{ steps.cws.outputs.glitches }}"
```

Then embed the chart anywhere in your repo:

```markdown
![Chrome Web Store stats](cws-stats/cws-stats.svg)
```

The chart follows the viewer's light/dark mode (`theme: auto`). History lives in `cws-stats/cws-stats.csv`, so `git log` is your audit trail.

#### Without auto-commit

Leave `commit` at `false` and use your own step (a PR, a different branch, an artifact upload…). The outputs tell you whether anything changed:

```yaml
      - uses: ysskrishna/cws-stats@v1
        id: cws
        with:
          extension-ids: ddkjiahejlhfcafbddmgiahcphecmpfh
      - if: steps.cws.outputs.changed == 'true'
        uses: actions/upload-artifact@v4
        with:
          name: cws-stats
          path: cws-stats/
```

### Inputs

| Input | Default | Description |
|---|---|---|
| `extension-ids` | **required** | Extension ids or Chrome Web Store URLs, separated by commas, spaces or newlines. |
| `csv-path` | `cws-stats/cws-stats.csv` | CSV to append to (created if missing). |
| `chart` | `true` | Set to `false` to skip drawing the SVG. |
| `svg-path` | `cws-stats/cws-stats.svg` | SVG trend chart to (re)write. |
| `glitch-threshold` | `50` | Percent drop vs. the last good row that is flagged as a glitch. |
| `glitch-confirm-days` | `3` | A flagged drop that stays at a stable level this many days in a row is accepted as real (`level_shift`). |
| `days` | `90` | Days shown in the chart. |
| `theme` | `auto` | `auto`, `light` or `dark`. |
| `title` | `Chrome Web Store stats` | Chart title. |
| `language` | `en` | Store language for the request (the HTML fallback parser expects `en`). |
| `update-existing` | `false` | Replace today's row if it exists. By default a second run on the same UTC date changes nothing. |
| `fail-on-error` | `false` | Fail the step if any extension could not be fetched (the others are still recorded). |
| `fail-on-glitch` | `false` | Fail the step (after writing/committing) if a glitch was flagged. |
| `commit` | `false` | Commit and push the CSV/SVG when they changed. Needs `contents: write` and a prior `actions/checkout`. |
| `commit-message` | `chore: update Chrome Web Store stats` | Commit message. |
| `commit-user-name` | `github-actions[bot]` | Commit author name. |
| `commit-user-email` | `41898282+github-actions[bot]@users.noreply.github.com` | Commit author email. |

### Outputs

| Output | Description |
|---|---|
| `changed` | `true` if the CSV or SVG content changed. |
| `rows-added` | Rows added or replaced in the CSV. |
| `glitches` | Comma-separated `extensionId:flag` list for this run (empty if none). |
| `glitch-count` | Number of glitch flags raised in this run. |
| `errors` | JSON array of `{extension_id, error}` for extensions that could not be fetched. |
| `error-count` | Number of extensions that could not be fetched. |
| `summary` | JSON array: `id, name, status, users, rating, rating_count, flags` per extension. |
| `csv-path` | Path of the CSV. |
| `svg-path` | Path of the SVG (empty if `chart` is `false`). |
| `committed` | `true` if a commit was pushed. |

Each run also writes a table to the job summary and raises `::warning` annotations for glitches and fetch failures. The action needs `python3` ≥ 3.9 on the runner (every GitHub-hosted runner has it) and installs nothing.

### CSV format

One row per (UTC date, extension). Running the same day twice never duplicates a row.

```csv
date,extension_id,name,users,users_text,rating,rating_count,version,last_updated,flags
2026-12-12,ddkjiahejlhfcafbddmgiahcphecmpfh,uBlock Origin Lite,23000000,23M,4.4924,3952,2026.1210.1510,2026-12-10,
```

| Column | Meaning |
|---|---|
| `users` | User count as an integer. Chrome Web Store shows **rounded buckets** (e.g. `23M`, `70K`), so day-to-day changes are coarse for big extensions. `<100` is stored as `99` (upper-bound approximation). |
| `users_text` | The label as the store prints it (`23M`, `10,000+`, `<100`…). |
| `rating` / `rating_count` | Average rating (up to 4 decimals) and number of ratings. |
| `version` / `last_updated` | Version string and last-updated date (ISO). |
| `flags` | Flags for the row joined by a vertical bar; empty for a normal row. |

### Glitch detection

A new row is compared with the **last non-glitch row of the same extension**, so one bad day never poisons the next comparison. Rows are always written (nothing is hidden) but flagged:

| Flag | When |
|---|---|
| `users_drop` | users fell by more than `glitch-threshold` % |
| `users_zero` | users became 0 after being > 0 |
| `rating_count_zero` | rating count became 0 after being > 0 |
| `rating_count_drop` | rating count fell by more than the threshold (only when the previous count was ≥ 10) |
| `rating_missing` | rating disappeared while ratings still exist |
| `level_shift` | *informational:* a flagged drop stayed at a stable level (±10 %) for `glitch-confirm-days` days, so it is treated as real and becomes the new baseline |

Glitches never fail the run (unless you set `fail-on-glitch`); they show up in the CSV, the `glitches` output, a `::warning` annotation and as hollow red markers in the chart. The first row of an extension is never flagged (no baseline), and a single failing page never stops the others.

### CLI

```bash
cws-stats fetch ddkjiahejlhfcafbddmgiahcphecmpfh   # print JSON, write nothing
cws-stats run ddkjiahejlhfcafbddmgiahcphecmpfh kbfnbcaeplbcioakkpcpgfkobkghlhen --csv stats.csv --svg stats.svg --threshold 50
cws-stats chart --csv stats.csv --svg stats.svg --theme dark
cws-stats parse saved-page.html --id ddkjiahejlhfcafbddmgiahcphecmpfh   # offline parser check
```

Exit codes: `0` ok · `1` fetch error with `--fail-on-error` · `2` bad usage/ids · `3` glitch with `--fail-on-glitch`. Run `cws-stats run --help` for all options (`--date` for backfills, `--delay`, `--retries`, `--timeout`…).

### How parsing works

1. **Embedded JSON first.** Item pages carry an `AF_initDataCallback({key: 'ds:0', …})` payload with the exact rating, rating count and users bucket as numbers (language-independent). The parser validates its shape and that the id matches the requested one.
2. **Rendered HTML fallback.** If that payload is missing or malformed it falls back to the visible English text (`23M users`, `4K ratings`, `10,000+`, `<100`). Here the rating count is only as precise as the store prints it (e.g. `3.6K`).
3. Version and last-updated come from the "Details" section; removed or unknown ids are reported as "not found" instead of writing garbage rows.

Requests use a descriptive User-Agent, a 1 s pause between extensions and retry with back-off on 429/5xx and network errors. Once a day is plenty.

### Limits

* This reads the **public store page**; it is not an official API and the markup can change (the parser fails loudly with a "please open an issue" message rather than recording wrong numbers). It is not affiliated with Google. Respect the store's terms and keep the request rate low.
* It records what the *public page* shows. For your own extensions the developer dashboard has more (installs by country, impressions). This tool is for the public numbers and for competitors.

### Similar projects

Partial overlaps you may prefer depending on your needs:

* Inline per-repo workflow scripts, e.g. [zay002/OnlyCCFA](https://github.com/zay002/OnlyCCFA/blob/master/.github/workflows/track-cws-users.yaml) (daily users to JSON + SVG with a custom Node script; not a reusable action, no glitch handling).
* [petasittek/chrome-web-store-stats](https://github.com/petasittek/chrome-web-store-stats) (Docker + cron, e-mail/StatsD reports), [Xatta-Trone/extension-stats-scrapper](https://github.com/Xatta-Trone/extension-stats-scrapper) (JSON/PDF via Actions), [shapito27/cws-tracker](https://github.com/shapito27/cws-tracker) (a browser extension with local history).
* One-shot fetch libraries without history: [chrome-webstore-stats](https://www.npmjs.com/package/chrome-webstore-stats) (npm), [chrome-extension-info](https://pypi.org/project/chrome-extension-info/) (PyPI).
* Hosted datasets and dashboards: [Extension Tracker](https://extensiontracker.com/data/) (free weekly dumps of the whole store), [chrome-stats.com](https://chrome-stats.com/chrome/raw-data) and others (paid exports).

`cws-stats` is the small, self-hosted option: your own repo as the database, no accounts, no servers.

## Development

```bash
git clone https://github.com/ysskrishna/cws-stats.git
cd cws-stats
python -W error -m unittest discover -s tests -v   # stdlib only, no network
uv build                                           # sdist + wheel in dist/
```

Fixtures in `tests/fixtures/` are trimmed copies of real store pages saved on 2026-12-12. See [AGENTS.md](AGENTS.md) for the architecture and release steps.

## Project links

- [Package on PyPI](https://pypi.org/project/cws-stats/)
- [Source on GitHub](https://github.com/ysskrishna/cws-stats)
- [Issue tracker](https://github.com/ysskrishna/cws-stats/issues)
- [Security policy](.github/SECURITY.md)

## Built and maintained by

Chrome Web Store Stats is built and maintained by:

| | Name | GitHub | Role |
|---|------|--------|------|
| <img src="https://github.com/ysskrishna.png?size=120" width="60" height="60" alt="Y. Siva Sai Krishna"> | **Y. Siva Sai Krishna** | [@ysskrishna](https://github.com/ysskrishna) | Creator |

## Changelog

See [CHANGELOG](CHANGELOG.md) for release history.

## Support

If you find this tool helpful:

- ⭐ Star the repository
- 🐛 [Report issues](https://github.com/ysskrishna/cws-stats/issues)
- 🔀 Submit pull requests
- 💝 [Sponsor on GitHub](https://github.com/sponsors/ysskrishna)

## License

MIT © [Y. Siva Sai Krishna](https://github.com/ysskrishna) - see [LICENSE](LICENSE) for details.

---

<p align="left">
  <a href="https://github.com/ysskrishna">Author's GitHub</a> •
  <a href="https://linkedin.com/in/ysskrishna">Author's LinkedIn</a> •
  <a href="https://ysskrishna.space">Author's site</a> •
  <a href="https://pypi.org/project/cws-stats/">Package on PyPI</a> •
  <a href="https://github.com/ysskrishna/cws-stats/issues">Report Issues</a>
</p>
