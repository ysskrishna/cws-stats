# AGENTS.md

Operating manual for AI agents working in this repository.

## Scope

`cws-stats` records Chrome Web Store users, rating and rating count once a day into a CSV, flags store counter glitches, and draws an SVG trend chart. It ships as a PyPI package with a `cws-stats` CLI and as a composite GitHub Action (`ysskrishna/cws-stats@v1`).

## Stack

- **Runtime:** Python 3.9+, standard library only (zero runtime dependencies)
- **Build:** setuptools (`pyproject.toml`), built with `uv build`
- **Tests:** `unittest`, offline, fixtures in `tests/fixtures/` (trimmed copies of real store pages)
- **CI:** GitHub Actions on `pull_request` and `push` to `main`: tests on Python 3.9 and 3.14, build and clean-venv install, and an action self-test (`uses: ./`)

## Architecture

| Module | Role |
|--------|------|
| `src/cws_stats/fetch.py` | Fetch an item page with urllib; retries on 429/5xx, network errors and truncated bodies; 404 and the empty-title redirect mean "not found" |
| `src/cws_stats/parser.py` | Parse the embedded `ds:0` JSON first, then fall back to the rendered English HTML |
| `src/cws_stats/store.py` | Idempotent CSV (one row per UTC date per extension) and glitch flags |
| `src/cws_stats/chart.py` | Dependency-free SVG chart (light, dark, auto) |
| `src/cws_stats/cli.py` | `run`, `fetch`, `chart`, `parse`; GitHub outputs, annotations and job summary |
| `action.yml` | Composite action; inputs reach the shell only through `env:`, and it calls the CLI from `src/` |

## Checks

| Command | Purpose |
|---------|---------|
| `python -W error -m unittest discover -s tests -v` | Full test suite (no network) |
| `uv build` | Build sdist and wheel into `dist/` |
| `uvx twine check --strict dist/*` | Check package metadata |

Full checkpoint before merge:

```bash
python -W error -m unittest discover -s tests && uv build && uvx twine check --strict dist/*
```

## Always

- Keep the package on the standard library only and working on Python 3.9.
- Keep `action.yml`, the CLI outputs and the README inputs/outputs tables in sync (`tests/test_action.py` checks this).
- Keep the `action.yml` description under 125 characters (GitHub Marketplace limit).
- Never interpolate `${{ inputs.* }}` inside a `run:` block; pass inputs through `env:`.
- Never write a row from a page that failed to parse; report an error instead.
- Match existing code style and keep diffs minimal.

## Ask first

- Adding a runtime dependency.
- Changing the CSV columns or their meaning.
- Publishing to PyPI or changing the package name.

## Never

- Commit secrets, tokens, `.env` files or `dist/`.
- Hit the live store from unit tests.

## Releases

When the owner asks to ship a release:

1. Bump `version` in `pyproject.toml` and `__version__` in `src/cws_stats/__init__.py` (a test checks they match).
2. Move `[Unreleased]` entries in `CHANGELOG.md` to a new `## [x.y.z] - YYYY-MM-DD` section and add its footer link.
3. Run the full checkpoint locally.
4. Merge to `main`.
5. Tag `vX.Y.Z` and push it. `.github/workflows/publish.yml` builds, publishes to PyPI with trusted publishing (environment `pypi`) and creates the GitHub Release from the changelog. Then move the `v1` tag to the new release.

Do not create tags or GitHub releases unless the owner asks.
