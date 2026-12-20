# 📝 MegaNote

<img src="meganote.jpg" alt="drawing" width="200"/>

MegaNote is a utility that syncs handwritten notes from your Supernote device and extracts text using advanced LLMs (Large Language Models).

## ✨ Features

- **🧠 Local First AI**: Use your computer to get your work done, no cloud provider in your way. No data privacy concerns.
- **🔄 Sync from Supernote**: Automatically sync your .note files from a Supernote device over WiFi
- **📊 Text Extraction**: Convert handwritten notes to text using state-of-the-art LLMs
- **📝 Obsidian Integration**: Sync your processed notes directly to your Obsidian vault
- **💻 Command-line Interface**: Simple command-line tools for automation and control

## ⚠️ Warning ⚠️
- In order for this tool to work, you need to set your Supernote device to allow [access over WiFi](https://support.supernote.com/en_US/Tools-Features/wi-fi-transfer) when you want to sync notes.

## 🧰 Requirements

- Hardware and Software Requirements
   - Supernote device (A5X, A6X, A6X Pro, or A6X Pro 2)
   - Default extraction uses the DeepSeek API (`deepseek-flash`), so no GPU is required
      - For local extraction, use `--image-llm-model gemma3:12b` (requires ~16GB RAM/VRAM) or `gemma3:4b` (~8GB VRAM)
- `uv` (Ultraviolet) package manager
- Network connectivity between your computer and Supernote


### Cost 💸 
- Default configuration uses the DeepSeek API and bills per token.
   - Ollama models can be run locally for free (e.g. `--image-llm-model gemma3:12b`).

## 🚀 Installation

1. Clone this repository:
   ```
   git clone https://github.com/paradise-runner/meganote.git
   cd meganote
   ```

2. Install UV package installer (recommended over pip):
   ```
   curl -sSf https://install.ultraviolet.rs | sh
   ```

3. Install Ollama (if you want to use local models):
   ```
   # For MacOS
   brew install ollama/tap/ollama
   ```
   ```
   # For Linux
   curl -sSfL https://ollama.com/download.sh | sh
   ```
   ```
   # For Windows
   # Download the installer from https://ollama.com/download
   ```

4. Install dependencies using UV:
   ```
   uv sync
   ```

5. Configure your LLM API access:

   **For DeepSeek (default):**
   ```
   export DEEPSEEK_API_KEY=...
   # or store it in llm's key store:
   uv run llm keys set deepseek
   ```

   **For Ollama models:**
   ```
   # Ensure Ollama is installed (https://ollama.com/)
   # Pull models you want to use
   ollama pull gemma3:12b
   ```

## 🔍 Usage

### Basic Usage

To sync new notes from your Supernote and extract text:

```
uv run main.py --operation sync --supernote-ip 192.168.1.139 --supernote-port 8089
```

### 🛠️ Command-Line Options

The tool offers several command-line options for different operations:

- `--operation`: Specify the operation to perform:
  - `sync`: Sync files from Supernote and extract text
  - `pull`: Only sync files from the Supernote (no processing)
  - `extract`: Extract text from images
  - `test-img`: Test LLM image evaluation
  - `watch`: Continuously monitor for Supernote and sync when available
  - `note-to-png`: Convert .note files to PNG format
- `--fresh-data`: Fetch fresh data directly from your Supernote device (legacy option)
- `--file`: Specify a single file to process (useful for testing)
- `--supernote-ip`: Specify your Supernote's IP address (default: 192.168.1.139)
- `--supernote-port`: Specify your Supernote's port number (default: 8089)
- `--image-llm-model`: Specify the LLM model for text extraction (default: deepseek-flash)
- `--ignore-dirs`: Comma-separated list of directories to ignore (default: "Work")
- `--delay-hours`: Hours to wait between sync operations in watch mode (default: 1.0)
- `--check-interval`: Seconds between checking for Supernote availability in watch mode (default: 60)
- `--obsidian-path`: Sync notes into this Obsidian vault (also auto-exports after `sync` and `watch`)
- `--obsidian-folder`: Folder inside the Obsidian vault (default: "Supernote")

### 📋 Common Usage Examples

**Sync new notes and extract text:**
```
uv run main.py --operation sync
```

**Sync notes from a specific Supernote IP address:**
```
uv run main.py --operation sync --supernote-ip 192.168.0.123
```

**Only pull files from the Supernote (without processing):**
```
uv run main.py --operation pull
```

**Extract text from existing local data (no fresh sync):**
```
uv run main.py --operation extract
```

**Test LLM image evaluation with a specific file:**
```
uv run main.py --operation test-img --file my_note.png
```

**Watch for Supernote device and automatically sync:**
```
uv run main.py --operation watch --delay-hours 2 --check-interval 120
```

**Convert .note files to PNG format:**
```
uv run main.py --operation note-to-png
```

**Sync notes to an Obsidian vault (converts .txt files to markdown):**
```
uv run main.py --operation obsidian --obsidian-path /path/to/obsidian/vault
```

**Sync notes to a custom folder in an Obsidian vault:**
```
uv run main.py --operation obsidian --obsidian-path /path/to/obsidian/vault --obsidian-folder "My Supernote Notes"
```

Output files will be stored in the following directories:
- 📂 Raw files from Supernote: `data/`
- 🖼️ Extracted images: `images/`
- 📄 Processed text notes: `notes/`

## Open Source AI Model Ranking at Text Extraction
### Prompt: 
`extract the handwriting and correct spelling`
| Model Name | Text Extraction Quality |
|-----------|-------------------------|
| gemini-2.5-pro-exp-03-25 | 100% |
| gemma3:12b | 94.46% |
| gemma3:4b | 94.02% |
| llama3.2-vision:11b | 4.35% |
| openrouter/qwen/qwen2.5-vl-32b-instruct:free | 61.83% |
| openrouter/qwen/qwen2.5-vl-72b-instruct:free | 100% |
