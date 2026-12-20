# CLAUDE.md

Guidance for working in MegaNote, a Python CLI that syncs handwritten notes from Supernote devices and extracts text with local or API LLMs.

## Commands

- Install: `uv sync`
- Main CLI: `uv run meganote <command>` (`--help` per command)
  - `doctor`, `sync`, `pull`, `extract`, `note-to-png`, `obsidian`, `watch`, `eval`
- Tests: `uv run pytest`
- Type check: `uv run ty check`
- Lint/format: `uv run ruff check .` / `uv run ruff format --check .`
- Offline eval gate: `uv run meganote eval --offline`

## Architecture (src/meganote/)

- `cli.py`: argparse subcommands, TOML config resolution, logging, dispatch, summaries
- `config.py`: frozen `Settings`, defaults, model pricing, config loader, `--data-dir`
- `supernote.py`: HTTP client (requests Session), device walk, safe downloads, manifest-aware sync, pruning, PNG conversion
- `state.py`: JSON `Manifest` for notes/extraction cache/exports, atomic save
- `llm_utils.py`: `llm` model loading, DeepSeek plugin registration, retries with `Retry-After`, provider rate limiter, token usage
- `text_extraction.py`: cached, concurrent extraction with cost tracking and `--max-cost` guard
- `eval.py`: golden dataset CER/WER scoring, offline baselines
- `obsidian.py`: front-matter markdown export, unchanged detection, conflict copies
- `sync.py`, `watch.py`: orchestration and polling
- `doctor.py`: environment/device/model checks
- `deepseek_llm.py`: registers `deepseek-flash` for `llm`
- `errors.py`, `utilities.py`: error types and pure helpers

## Behavior notes

- Default extraction model: `deepseek-flash` (requires `DEEPSEEK_API_KEY` or `llm keys set deepseek`); local alternative `gemma3:12b`.
- State lives in `.meganote_state.json` (under `--data-dir` when provided): download/conversion/extraction caches and Obsidian export hashes.
- Extraction prompt constant: `EXTRACTION_PROMPT` in `config.py`; part of extraction cache key.
- Golden evaluation fixtures/baselines live in `golden/`; CI runs offline eval plus optional live eval when `DEEPSEEK_API_KEY` secret exists.
- `main.py` is a thin compatibility shim over `meganote.cli`.
