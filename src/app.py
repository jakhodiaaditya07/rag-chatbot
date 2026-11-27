import os
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.rag_engine import RAGEngine, extract_text_from_bytes

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv('DB_PATH', BASE_DIR / 'data' / 'rag_index.db'))
SAMPLE_DIR = BASE_DIR / 'data' / 'sample_docs'
PUBLIC_DIR = BASE_DIR / 'public'


class TextIngestRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    content: str = Field(..., min_length=10)


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=4, ge=1, le=10)
    provider: str = Field(default='auto')
    api_key: str | None = Field(default=None)


def create_app(db_path: str | Path | None = None, seed_samples: bool = True) -> FastAPI:
    engine = RAGEngine(db_path or DB_PATH)
    if seed_samples:
        engine.seed_sample_docs(SAMPLE_DIR)

    app = FastAPI(title='NovaRAG Chatbot', version='1.0.0')
    app.state.rag = engine

    @app.get('/api/health')
    def health():
        docs = app.state.rag.list_documents()
        return {
            'status': 'ok',
            'documents': len(docs),
            'total_chunks': sum(d['chunk_count'] for d in docs),
        }

    @app.get('/api/documents')
    def list_documents():
        return {'documents': app.state.rag.list_documents()}

    @app.post('/api/documents/upload', status_code=201)
    async def upload_document(file: UploadFile = File(...)):
        if not file.filename:
            raise HTTPException(status_code=400, detail='Filename is required.')
        raw = await file.read()
        if not raw:
            raise HTTPException(status_code=400, detail='Uploaded file is empty.')
        try:
            text = extract_text_from_bytes(file.filename, raw)
            doc = app.state.rag.ingest_text(title=file.filename, text=text, source_type='upload')
            return {'document': doc}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post('/api/documents/text', status_code=201)
    def ingest_raw_text(payload: TextIngestRequest):
        try:
            doc = app.state.rag.ingest_text(title=payload.title, text=payload.content, source_type='note')
            return {'document': doc}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete('/api/documents/{doc_id}')
    def delete_document(doc_id: int):
        if not app.state.rag.delete_document(doc_id):
            raise HTTPException(status_code=404, detail='Document not found.')
        return {'deleted': True, 'id': doc_id}

    @app.get('/api/chat/history')
    def get_chat_history():
        return {'messages': app.state.rag.get_history()}

    @app.delete('/api/chat/history')
    def clear_chat_history():
        app.state.rag.clear_history()
        return {'cleared': True}

    @app.post('/api/chat')
    def chat(payload: ChatRequest):
        try:
            return app.state.rag.answer_query(
                query=payload.query,
                top_k=payload.top_k,
                provider=payload.provider,
                api_key=payload.api_key,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    if PUBLIC_DIR.exists():
        app.mount('/static', StaticFiles(directory=str(PUBLIC_DIR)), name='static')

        @app.get('/')
        def serve_index():
            return FileResponse(PUBLIC_DIR / 'index.html')

    return app


app = create_app()
