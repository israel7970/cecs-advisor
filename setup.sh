#!/usr/bin/env bash
set -e
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
if command -v ollama >/dev/null 2>&1; then
  ollama pull llama3.2:3b
else
  echo "Install Ollama from https://ollama.com, then run: ollama pull llama3.2:3b"
fi
echo "Setup complete. Run: source .venv/bin/activate && PYTHONPATH=. streamlit run src/app.py"
