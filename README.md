# NovaRAG — Document Knowledge Base Chatbot

A full-stack **Retrieval-Augmented Generation (RAG)** chatbot built with **Python (FastAPI + SQLite + pypdf)** and a dark-mode **HTML/CSS/JavaScript** web interface.

## Features

- **Document Ingestion**: Upload `.pdf`, `.txt`, `.md`, `.csv`, `.json`, or code files via drag-and-drop, or paste text notes directly.
- **Overlapping Chunking & SQLite Index**: Paragraph-aware overlapping chunker stored in `data/rag_index.db`.
- **Hybrid BM25 + TF-IDF Cosine Retrieval**: Ranks top-K passages with relevance confidence scores.
- **3 Answer Modes**:
  - **Local Extractive (Default, Free, No API Key)**: Synthesizes grounded answers directly from retrieved chunks with `[1]`, `[2]` citations.
  - **Google Gemini** (`gemini-2.0-flash`) or **OpenAI** (`gpt-4o-mini`) via API key in `.env` or UI.
- **One-Click Launch & GitHub Push**: Double-click `run-chatbot.bat` to start locally or `push-to-github.bat` to push to GitHub.

## Run Locally

Double-click **`run-chatbot.bat`**, or run in PowerShell:

```powershell
pip install -r requirements.txt
uvicorn src.app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`.

## Run Tests

```powershell
python -m unittest discover -s tests
```

## Push to GitHub

Double-click **`push-to-github.bat`** inside the project folder. It installs Git / GitHub CLI (`gh`) if missing, signs you in, commits all project files, creates your GitHub repository, and pushes automatically.
