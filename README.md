# 📝 MegaNote

<img src="meganote.jpg" alt="drawing" width="200"/>

MegaNote syncs handwritten notes from your Supernote device over WiFi, converts them to images, extracts text with LLMs, and exports markdown to Obsidian.

## ✨ Features

- **Sync from Supernote**: Pull `.note` files over WiFi and convert all pages to PNG
- **Incremental state**: Manifest tracks note checksums, conversion status, extraction cache, and vault exports, so unchanged notes are not re-downloaded, re-converted, or re-extracted
- **Text extraction**: State-of-the-art vision LLMs with concurrency, per-provider rate limiting, retries honoring `Retry-After`, and token/cost summaries
- **Golden evaluation**: CER/WER scoring on a committed dataset with offline baselines and a CI regression gate
- **Obsidian integration**: Folder-preserving markdown export with front-matter, unchanged detection, and conflict copies instead of clobbering edits
- **CLI + diagnostics**: Real subcommands, TOML config file, `--data-dir`, `--dry-run`, `--force`, `--max-cost`, and `meganote doctor`

## ⚠️ Warning

- To sync from the device, enable WiFi transfer on the Supernote (Tools → Wi-Fi transfer).
- The default model is `deepseek-flash`, which sends note images to the DeepSeek API. For local-only extraction use `--image-llm-model gemma3:12b` with Ollama.

## 🧰 Requirements

- Supernote device (A5X, A6X, A6X Pro, or A6X Pro 2)
- `uv` package manager
- Network connectivity between your computer and Supernote
- A DeepSeek API key (default), or a local Ollama install (e.g. `gemma3:12b`, ~16GB RAM/VRAM)

### Cost 💸

- Default `deepseek-flash` bills per token; runs print tokens and estimated cost, and `--max-cost USD` stops extraction when the estimate reaches the limit.
- Local Ollama models are free (`--image-llm-model gemma3:12b`).

## 🚀 Installation

```bash
git clone https://github.com/paradise-runner/meganote.git
cd meganote
uv sync
```

Configure LLM access:

```bash
# DeepSeek (default)
export DEEPSEEK_API_KEY=...
# or store it in llm's key store:
uv run llm keys set deepseek

# Local Ollama alternative
ollama pull gemma3:12b
```

You can also install the CLI: `uv tool install .` then run `meganote ...`.

## 🔍 Usage

```bash
uv run meganote doctor                       # check folders, model key, device reachability
uv run meganote sync                         # pull + convert + extract
uv run meganote sync --obsidian-path ~/vault # also export markdown to Obsidian
uv run meganote pull                         # pull + convert only
uv run meganote extract --dry-run            # preview local extraction
uv run meganote extract --max-cost 0.05      # cap estimated spend
uv run meganote note-to-png
uv run meganote obsidian --obsidian-path ~/vault --obsidian-folder Supernote
uv run meganote watch --delay-hours 2 --check-interval 120
uv run meganote eval --offline               # score committed baselines (no API call)
uv run meganote eval --save-baseline         # live eval and update golden baselines
```

Common flags on subcommands:

- `--data-dir DIR`: base directory for `data/`, `images/`, `notes/`, and default state file
- `--config FILE`: TOML config file (defaults to `meganote.toml` in the current directory)
- `--image-llm-model MODEL`: extraction model (default `deepseek-flash`)
- `--state-file FILE`: manifest path (default `.meganote_state.json` under data dir/cwd)
- `--force`: bypass download/extraction caches and re-process
- `--dry-run`: log planned work without writing files or calling models
- `--max-cost USD`: stop extraction once estimated cost reaches the limit
- `--workers N`: concurrent extraction workers (default 4; `--max-cost` forces serial)
- `--ignore-dirs "Work,Private"`, `--supernote-ip`, `--supernote-port`
- `--obsidian-path`, `--obsidian-folder`
- `--verbose`, `--quiet`

Example `meganote.toml`:

```toml
image_llm_model = "deepseek-flash"
data_folder = "data"
ignore_dirs = ["Work"]
max_workers = 4
obsidian_path = "/Users/me/vault"
obsidian_folder = "Supernote"
```

Output directories: raw notes in `data/`, page images in `images/`, extracted text in `notes/`, state in `.meganote_state.json`.

### Incremental behavior

The manifest tracks device metadata/checksums, converted page status, per-page image hashes with model+prompt for extraction cache, and vault export hashes. Deleted notes are pruned from local folders; `--force` rebuilds.

### Obsidian export

Generated markdown lives under the configured vault folder with front-matter:

```markdown
---
source: Sub/20250325_174628.note
page: 0
model: deepseek-flash
extracted: 2026-12-20T12:00:00+00:00
---
```

Unchanged files are skipped. If a generated file was edited in Obsidian, MegaNote leaves it untouched and writes `note.conflict-<hash>.md` with the new generated copy.

## Evaluation

Golden dataset lives in `golden/` (`cases.json`, images, expected text) and is scored with normalized character error rate (CER) and word error rate (WER):

```bash
uv run meganote eval --offline          # committed baselines, used in CI
uv run meganote eval                    # live model run
uv run meganote eval --max-cer 0.05 --max-wer 0.05
```

Thresholds default to 15% CER/WER; the command exits non-zero if any case exceeds them. Reference extraction prompt: `extract text from the handwriting and only return the text`.

| Model | Golden cases | CER | WER |
|-------|--------------|-----|-----|
| deepseek-flash (1214) | 3/3 | 0.0% | 0.0% |

Add real notes under `golden/<case>/` and register them in `golden/cases.json` to expand coverage.

## Development

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run pytest
uv run meganote eval --offline
```

Note: `uv run main.py ...` remains as a compatibility shim for `meganote`.
