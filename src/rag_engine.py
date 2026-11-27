import io
import json
import math
import os
import re
import sqlite3
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

from pypdf import PdfReader

STOPWORDS = {
    'a', 'an', 'and', 'are', 'as', 'at', 'be', 'by', 'for', 'from', 'has', 'he',
    'in', 'is', 'it', 'its', 'of', 'on', 'or', 'that', 'the', 'to', 'was', 'were',
    'will', 'with', 'what', 'when', 'where', 'which', 'who', 'why', 'how', 'can',
    'do', 'does', 'did', 'you', 'your', 'my', 'we', 'our', 'this', 'these', 'those',
}

TEXT_EXTENSIONS = {'.txt', '.md', '.markdown', '.csv', '.json', '.log', '.py', '.js', '.ts', '.html', '.css', '.yaml', '.yml'}


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r'[a-z0-9]{2,}', (text or '').lower())
    return [t for t in tokens if t not in STOPWORDS]


def extract_text_from_bytes(filename: str, raw_bytes: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext == '.pdf':
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = []
        for idx, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or '').strip()
            if page_text:
                pages.append(f'[Page {idx}]\n{page_text}')
        return '\n\n'.join(pages)

    if ext in TEXT_EXTENSIONS or not ext:
        return raw_bytes.decode('utf-8', errors='replace')

    raise ValueError(f'Unsupported file type "{ext}". Supported: PDF, TXT, MD, CSV, JSON, YAML, code files.')


def chunk_text(text: str, chunk_size: int = 650, overlap: int = 120) -> list[str]:
    cleaned = re.sub(r'\r\n?', '\n', text or '').strip()
    if not cleaned:
        return []

    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    total_len = len(cleaned)

    while start < total_len:
        end = min(total_len, start + chunk_size)
        if end < total_len:
            # Prefer breaking cleanly on paragraph or sentence boundaries.
            split_at = max(
                cleaned.rfind('\n\n', start + chunk_size // 2, end),
                cleaned.rfind('\n', start + chunk_size // 2, end),
                cleaned.rfind('. ', start + chunk_size // 2, end),
            )
            if split_at > start:
                end = split_at + 1

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= total_len:
            break
        start = max(start + 1, end - overlap)

    return chunks


class RAGEngine:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON;')
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    source_type TEXT NOT NULL DEFAULT 'upload',
                    char_count INTEGER NOT NULL DEFAULT 0,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    citations_json TEXT NOT NULL DEFAULT '[]',
                    provider TEXT NOT NULL DEFAULT 'local',
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_doc_id ON chunks(document_id);
                """
            )

    def seed_sample_docs(self, sample_dir: Path) -> int:
        with self._connect() as conn:
            existing = conn.execute('SELECT COUNT(*) AS c FROM documents').fetchone()['c']
            if existing > 0 or not sample_dir.exists():
                return 0

        added = 0
        for path in sorted(sample_dir.iterdir()):
            if path.is_file():
                try:
                    text = extract_text_from_bytes(path.name, path.read_bytes())
                    self.ingest_text(title=path.name, text=text, source_type='sample')
                    added += 1
                except ValueError:
                    continue
        return added

    def ingest_text(self, title: str, text: str, source_type: str = 'upload') -> dict[str, Any]:
        clean_title = (title or 'Untitled Document').strip()
        chunks = chunk_text(text)
        if not chunks:
            raise ValueError('Document contains no extractable text.')

        with self._connect() as conn:
            cur = conn.execute(
                'INSERT INTO documents (title, source_type, char_count, chunk_count) VALUES (?, ?, ?, ?)',
                (clean_title, source_type, len(text), len(chunks)),
            )
            doc_id = cur.lastrowid
            conn.executemany(
                'INSERT INTO chunks (document_id, chunk_index, content) VALUES (?, ?, ?)',
                [(doc_id, idx, piece) for idx, piece in enumerate(chunks, start=1)],
            )
            row = conn.execute('SELECT * FROM documents WHERE id = ?', (doc_id,)).fetchone()
            return dict(row)

    def list_documents(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute('SELECT * FROM documents ORDER BY id DESC').fetchall()
            return [dict(r) for r in rows]

    def delete_document(self, doc_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute('DELETE FROM documents WHERE id = ?', (doc_id,))
            return cur.rowcount > 0

    def get_history(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                'SELECT id, role, content, citations_json, provider, created_at FROM messages ORDER BY id ASC LIMIT ?',
                (limit,),
            ).fetchall()
        history = []
        for r in rows:
            item = dict(r)
            item['citations'] = json.loads(item.pop('citations_json') or '[]')
            history.append(item)
        return history

    def clear_history(self) -> None:
        with self._connect() as conn:
            conn.execute('DELETE FROM messages')

    def retrieve(self, query: str, top_k: int = 4) -> list[dict[str, Any]]:
        q_tokens = tokenize(query)
        if not q_tokens:
            return []

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.document_id, c.chunk_index, c.content, d.title AS document_title
                FROM chunks c
                JOIN documents d ON d.id = c.document_id
                """
            ).fetchall()

        if not rows:
            return []

        docs_tokens = [tokenize(r['content']) for r in rows]
        n_docs = len(docs_tokens)
        avg_dl = sum(len(t) for t in docs_tokens) / max(1, n_docs)

        df = Counter()
        for toks in docs_tokens:
            for term in set(toks):
                df[term] += 1

        q_counts = Counter(q_tokens)
        q_lower = query.lower().strip()
        k1 = 1.5
        b = 0.75

        scored: list[tuple[float, sqlite3.Row]] = []
        for row, d_toks in zip(rows, docs_tokens):
            if not d_toks:
                continue
            d_counts = Counter(d_toks)
            dl = len(d_toks)

            bm25 = 0.0
            dot = 0.0
            q_norm_sq = 0.0
            d_norm_sq = 0.0

            for term, qf in q_counts.items():
                idf = math.log(1 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
                tf = d_counts[term]
                if tf > 0:
                    bm25 += idf * ((tf * (k1 + 1)) / (tf + k1 * (1 - b + b * (dl / max(1.0, avg_dl)))))
                w_q = qf * idf
                w_d = tf * idf
                dot += w_q * w_d
                q_norm_sq += w_q * w_q

            for term, tf in d_counts.items():
                idf = math.log(1 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
                w_d = tf * idf
                d_norm_sq += w_d * w_d

            cosine = dot / (math.sqrt(q_norm_sq) * math.sqrt(d_norm_sq)) if q_norm_sq and d_norm_sq else 0.0
            phrase_boost = 0.25 if (len(q_lower) >= 4 and q_lower in row['content'].lower()) else 0.0
            combined = bm25 * 0.7 + cosine * 3.0 + phrase_boost

            if combined > 0.05:
                scored.append((combined, row))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        top_items = scored[: max(1, top_k)]
        if not top_items:
            return []

        max_score = top_items[0][0]
        results = []
        for rank, (score, row) in enumerate(top_items, start=1):
            confidence = min(99, max(15, round((score / max(max_score, 1e-6)) * 95)))
            results.append(
                {
                    'source_number': rank,
                    'chunk_id': row['id'],
                    'document_id': row['document_id'],
                    'document_title': row['document_title'],
                    'chunk_index': row['chunk_index'],
                    'score': round(score, 3),
                    'confidence': confidence,
                    'content': row['content'],
                }
            )
        return results

    def _synthesize_local_answer(self, query: str, chunks: list[dict[str, Any]]) -> str:
        if not chunks:
            return (
                "I couldn't find matching information in the currently indexed documents. "
                "Try uploading a PDF/TXT/Markdown file in the Knowledge Base sidebar or rephrasing your question."
            )

        q_terms = set(tokenize(query))
        selected_lines: list[str] = []
        seen_normalized: set[str] = set()

        for ch in chunks:
            sentences = re.split(r'(?<=[.!?])\s+|\n+', ch['content'])
            ranked_sents: list[tuple[int, str]] = []
            for sent in sentences:
                clean = sent.strip()
                if len(clean) < 18 or clean.startswith('[Page '):
                    continue
                overlap = len(q_terms & set(tokenize(clean)))
                ranked_sents.append((overlap, clean))

            ranked_sents.sort(key=lambda item: item[0], reverse=True)
            for _ov, clean in ranked_sents[:2]:
                norm = clean.lower()
                if norm not in seen_normalized:
                    seen_normalized.add(norm)
                    selected_lines.append(f"- {clean} [{ch['source_number']}]")
                if len(selected_lines) >= 5:
                    break
            if len(selected_lines) >= 5:
                break

        if not selected_lines:
            top = chunks[0]
            snippet = top['content'][:380].strip()
            selected_lines.append(f"- {snippet} [{top['source_number']}]")

        sources_footer = ', '.join(
            f"[{c['source_number']}] {c['document_title']} (chunk #{c['chunk_index']})"
            for c in chunks
        )
        return (
            "Based on your knowledge base documents:\n\n"
            + '\n'.join(selected_lines)
            + f"\n\nSources: {sources_footer}"
        )

    def _call_gemini(self, query: str, chunks: list[dict[str, Any]], api_key: str) -> str:
        context_block = '\n\n'.join(
            f"[Source {c['source_number']} - {c['document_title']} chunk #{c['chunk_index']}]\n{c['content']}"
            for c in chunks
        )
        prompt = (
            "You are a helpful RAG assistant. Answer the user's question ONLY using the provided context. "
            "Cite facts inline using [1], [2], etc. If the answer is not in the context, clearly say so.\n\n"
            f"CONTEXT:\n{context_block}\n\nQUESTION: {query}"
        )
        payload = json.dumps({'contents': [{'parts': [{'text': prompt}]}]}).encode('utf-8')
        url = f'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}'
        req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json'}, method='POST')
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        return data['candidates'][0]['content']['parts'][0]['text'].strip()

    def _call_openai(self, query: str, chunks: list[dict[str, Any]], api_key: str) -> str:
        context_block = '\n\n'.join(
            f"[Source {c['source_number']} - {c['document_title']} chunk #{c['chunk_index']}]\n{c['content']}"
            for c in chunks
        )
        body = {
            'model': 'gpt-4o-mini',
            'temperature': 0.2,
            'messages': [
                {
                    'role': 'system',
                    'content': (
                        "You are a precise RAG assistant. Answer strictly from the provided context chunks and "
                        "cite them inline as [1], [2], etc. If the context lacks the answer, say so honestly."
                    ),
                },
                {
                    'role': 'user',
                    'content': f"CONTEXT:\n{context_block}\n\nQUESTION: {query}",
                },
            ],
        }
        req = urllib.request.Request(
            'https://api.openai.com/v1/chat/completions',
            data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {api_key}'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        return data['choices'][0]['message']['content'].strip()

    def answer_query(
        self,
        query: str,
        top_k: int = 4,
        provider: str = 'auto',
        api_key: str | None = None,
    ) -> dict[str, Any]:
        clean_query = (query or '').strip()
        if not clean_query:
            raise ValueError('Query cannot be empty.')

        chunks = self.retrieve(clean_query, top_k=top_k)

        chosen = (provider or 'auto').lower().strip()
        gemini_key = (api_key if chosen == 'gemini' else None) or os.getenv('GEMINI_API_KEY', '').strip()
        openai_key = (api_key if chosen == 'openai' else None) or os.getenv('OPENAI_API_KEY', '').strip()

        used_provider = 'local'
        answer_text = ''

        if chunks:
            try:
                if chosen == 'gemini' or (chosen == 'auto' and gemini_key):
                    if not gemini_key:
                        raise ValueError('Gemini API key is required for Gemini mode.')
                    answer_text = self._call_gemini(clean_query, chunks, gemini_key)
                    used_provider = 'gemini'
                elif chosen == 'openai' or (chosen == 'auto' and openai_key):
                    if not openai_key:
                        raise ValueError('OpenAI API key is required for OpenAI mode.')
                    answer_text = self._call_openai(clean_query, chunks, openai_key)
                    used_provider = 'openai'
            except (urllib.error.URLError, urllib.error.HTTPError, KeyError, IndexError, TimeoutError):
                # Fall back cleanly to local extractive synthesis if external API call fails.
                answer_text = self._synthesize_local_answer(clean_query, chunks)
                used_provider = 'local-fallback'

        if not answer_text:
            answer_text = self._synthesize_local_answer(clean_query, chunks)
            used_provider = 'local'

        citations = [
            {
                'source_number': c['source_number'],
                'document_id': c['document_id'],
                'document_title': c['document_title'],
                'chunk_index': c['chunk_index'],
                'confidence': c['confidence'],
                'snippet': c['content'][:320] + ('...' if len(c['content']) > 320 else ''),
            }
            for c in chunks
        ]

        with self._connect() as conn:
            conn.execute(
                'INSERT INTO messages (role, content, citations_json, provider) VALUES (?, ?, ?, ?)',
                ('user', clean_query, '[]', used_provider),
            )
            conn.execute(
                'INSERT INTO messages (role, content, citations_json, provider) VALUES (?, ?, ?, ?)',
                ('assistant', answer_text, json.dumps(citations), used_provider),
            )

        return {
            'answer': answer_text,
            'citations': citations,
            'provider': used_provider,
            'retrieved_chunks': len(chunks),
        }
