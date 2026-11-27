# Retrieval-Augmented Generation (RAG) Overview

Retrieval-Augmented Generation (RAG) combines information retrieval with text generation so a chatbot answers questions using your own documents instead of relying purely on memorized model weights.

## Core Pipeline Stages
1. Document Ingestion: Load PDF, Markdown, CSV, JSON, or plain text files and extract clean text.
2. Chunking: Split long documents into overlapping chunks (for example 550 characters with 100-character overlap) so context across sentence boundaries is preserved.
3. Indexing & Retrieval: Score chunks against the user query using lexical BM25 and TF-IDF cosine similarity to retrieve the top-K most relevant passages.
4. Grounded Generation & Citations: Pass the retrieved chunks into an LLM (Gemini or OpenAI) or synthesize an extractive answer directly from the top passages with explicit source citations.

## Benefits of RAG
- Reduces hallucinations by anchoring answers in verified documents.
- Allows instant knowledge updates without retraining a model.
- Provides transparent source attribution so users can verify every claim.
