import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from src.app import create_app
from src.rag_engine import chunk_text


class TestRagChatbot(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self.tmp_dir.name) / 'test_rag.db'
        self.app = create_app(db_path=self.db_path, seed_samples=True)
        self.client = TestClient(self.app)

    def tearDown(self):
        try:
            self.tmp_dir.cleanup()
        except Exception:
            pass

    def test_chunk_text_respects_size_and_overlap(self):
        sample = ' '.join([f'sentence{i}.' for i in range(120)])
        chunks = chunk_text(sample, chunk_size=220, overlap=40)
        self.assertGreater(len(chunks), 2)
        self.assertTrue(all(len(c) <= 260 for c in chunks))

    def test_health_and_seeded_documents(self):
        res = self.client.get('/api/health')
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body['status'], 'ok')
        self.assertGreaterEqual(body['documents'], 2)

    def test_text_ingest_chat_with_citations_and_delete(self):
        add_res = self.client.post(
            '/api/documents/text',
            json={
                'title': 'Capstone Viva Notes',
                'content': 'The NovaRAG chatbot uses hybrid BM25 and TF-IDF cosine similarity for document retrieval with SQLite persistence.',
            },
        )
        self.assertEqual(add_res.status_code, 201)
        doc_id = add_res.json()['document']['id']

        chat_res = self.client.post(
            '/api/chat',
            json={
                'query': 'How does NovaRAG retrieve documents?',
                'top_k': 3,
                'provider': 'local',
            },
        )
        self.assertEqual(chat_res.status_code, 200)
        chat_body = chat_res.json()
        self.assertEqual(chat_body['provider'], 'local')
        self.assertGreaterEqual(len(chat_body['citations']), 1)
        self.assertIn('BM25', chat_body['answer'])

        del_res = self.client.delete(f'/api/documents/{doc_id}')
        self.assertEqual(del_res.status_code, 200)
        self.assertTrue(del_res.json()['deleted'])


if __name__ == '__main__':
    unittest.main()
