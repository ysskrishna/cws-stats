# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- Removed CLAUDE.md, which only pointed at AGENTS.md, so Claude Code loads the repository rules.

## [1.0.2] - 2026-12-22

### Added

- Add Context7 and DeepWiki documentation badges to the README.

## [1.0.1] - 2026-12-15

### Changed

- Use the product title in the README

## [1.0.0] - 2026-12-13

### Added

- Fetch Chrome Web Store item pages by id or URL (one or many) and parse users, rating, rating count, version and last-updated date
- Idempotent daily CSV: one row per UTC date per extension, so a second run on the same day changes nothing
- Glitch detection (users drop, users to 0, rating count to 0 or a big drop, missing rating), with a `level_shift` flag when a drop stays stable for `glitch-confirm-days` days
- Dependency-free SVG trend chart with light, dark and auto themes
- Composite GitHub Action (`ysskrishna/cws-stats@v1`) with outputs, a job summary, warning annotations and optional auto-commit
- `cws-stats` CLI with `run`, `fetch`, `chart` and `parse` commands
- Zero runtime dependencies, Python 3.9+

[Unreleased]: https://github.com/ysskrishna/cws-stats/compare/v1.0.2...HEAD
[1.0.2]: https://github.com/ysskrishna/cws-stats/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/ysskrishna/cws-stats/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/ysskrishna/cws-stats/releases/tag/v1.0.0
