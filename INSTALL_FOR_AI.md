# INSTALL_FOR_AI

This file is written for another AI agent or automation assistant that needs to install and run this repository with minimal ambiguity.

## Goal

Run a cross-platform desktop GUI tool that:

- opens Xiaohongshu in a real Chromium browser
- lets the human user log in manually
- captures search-related headers
- fetches the top note titles for a keyword
- runs repeated monitoring on a timer

## Repository entrypoint

- Main GUI program: `main.py`
- Python dependency file: `requirements.txt`

## Runtime requirements

- Python `3.10+`
- Network access
- Ability to install Playwright Chromium
- GUI desktop environment available

## Important safety note

Do not upload or commit local runtime data.

Sensitive/generated files are stored in:

- `data/storage_state.json`
- `data/captured_headers.json`
- `data/xhs_titles.csv`
- `data/xhs_titles.jsonl`

Those files are intentionally excluded by `.gitignore`.

## Install on Windows

Use these commands:

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
py -m playwright install chromium
py main.py
```

## Install on macOS

Use these commands:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
python main.py
```

## Human operating steps after launch

1. Click `1. 登录并保存会话`
2. Wait for the browser window to open
3. Ask the human to manually log in to Xiaohongshu
4. After login is complete, ask the human to confirm in the GUI dialog
5. Click `2. 抓请求头`
6. Click `3. 单次抓取标题` to verify extraction works
7. Click `4. 开始定时抓取` for recurring collection

## Output files

Generated output will be written to:

- `data/storage_state.json`
- `data/captured_headers.json`
- `data/xhs_titles.csv`
- `data/xhs_titles.jsonl`

## Validation

Minimum validation commands:

```bash
python -m compileall main.py
python -c "import main; print('ok')"
```

If using Windows and `python` points to a different interpreter, prefer:

```powershell
py -m compileall main.py
py -c "import main; print('ok')"
```

## Expected behavior

- The tool should open a desktop window built with Tkinter.
- Clicking the login button should open a real Chromium browser.
- Search results should populate the on-screen table after a successful fetch.
- Monitoring should append results to CSV and JSONL files over time.
