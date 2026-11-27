const state = {
  documents: [],
  messages: [],
};

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function showToast(message, type = 'info') {
  const box = document.getElementById('toastContainer');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.textContent = message;
  box.appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

async function apiJson(url, options = {}) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || data.error || `Request failed (${res.status})`);
  }
  return data;
}

async function refreshHealthAndDocs() {
  const [health, docsPayload] = await Promise.all([
    apiJson('/api/health'),
    apiJson('/api/documents'),
  ]);
  document.getElementById('healthDot').className = 'dot ok';
  document.getElementById('healthText').textContent =
    `${health.documents} docs • ${health.total_chunks} chunks indexed`;
  state.documents = docsPayload.documents;
  renderDocuments();
}

function renderDocuments() {
  document.getElementById('docCountBadge').textContent = String(state.documents.length);
  const list = document.getElementById('docList');
  if (state.documents.length === 0) {
    list.innerHTML = '<p class="muted">No documents indexed yet.</p>';
    return;
  }

  list.innerHTML = state.documents
    .map(
      (doc) => `
      <div class="doc-item">
        <div class="doc-info">
          <div class="doc-title" title="${escapeHtml(doc.title)}">${escapeHtml(doc.title)}</div>
          <div class="doc-meta">${doc.chunk_count} chunks • ${doc.source_type}</div>
        </div>
        <button type="button" class="btn btn-danger delete-doc-btn" data-doc-id="${doc.id}">Del</button>
      </div>
    `
    )
    .join('');
}

function renderMessages() {
  const container = document.getElementById('chatMessages');
  const welcome = document.getElementById('welcomeCard');

  if (state.messages.length === 0) {
    container.innerHTML = '';
    container.appendChild(welcome);
    welcome.classList.remove('hidden');
    return;
  }

  welcome.classList.add('hidden');
  container.innerHTML = state.messages
    .map((msg) => {
      const citationsHtml =
        msg.role === 'assistant' && msg.citations && msg.citations.length > 0
          ? `
          <details class="citations-box">
            <summary>View ${msg.citations.length} Cited Source(s) • mode: ${escapeHtml(msg.provider || 'local')}</summary>
            <div class="citation-list">
              ${msg.citations
                .map(
                  (c) => `
                <div class="citation-card">
                  <div class="citation-head">
                    <span>[${c.source_number}] ${escapeHtml(c.document_title)} (chunk #${c.chunk_index})</span>
                    <span>${c.confidence}% match</span>
                  </div>
                  <div class="muted">${escapeHtml(c.snippet)}</div>
                </div>
              `
                )
                .join('')}
            </div>
          </details>
        `
          : '';

      return `
        <div class="msg-row ${msg.role}">
          <div class="msg-bubble">${escapeHtml(msg.content)}</div>
          ${citationsHtml}
        </div>
      `;
    })
    .join('');

  container.scrollTop = container.scrollHeight;
}

async function loadHistory() {
  const data = await apiJson('/api/chat/history');
  state.messages = data.messages;
  renderMessages();
}

async function uploadFile(file) {
  if (!file) return;
  const form = new FormData();
  form.append('file', file);
  try {
    const res = await apiJson('/api/documents/upload', { method: 'POST', body: form });
    showToast(`Indexed "${res.document.title}" (${res.document.chunk_count} chunks).`, 'success');
    await refreshHealthAndDocs();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function sendQuery(queryText) {
  const clean = queryText.trim();
  if (!clean) return;

  const sendBtn = document.getElementById('sendBtn');
  const input = document.getElementById('queryInput');
  sendBtn.disabled = true;
  sendBtn.textContent = 'Thinking...';

  state.messages.push({ role: 'user', content: clean, citations: [] });
  renderMessages();
  input.value = '';

  try {
    const provider = document.getElementById('providerSelect').value;
    const apiKey = document.getElementById('apiKeyInput').value.trim() || null;
    const topK = Number(document.getElementById('topKRange').value);

    const data = await apiJson('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        query: clean,
        top_k: topK,
        provider,
        api_key: apiKey,
      }),
    });

    state.messages.push({
      role: 'assistant',
      content: data.answer,
      citations: data.citations,
      provider: data.provider,
    });
    renderMessages();
  } catch (err) {
    showToast(err.message, 'error');
  } finally {
    sendBtn.disabled = false;
    sendBtn.textContent = 'Send';
  }
}

function bindEvents() {
  const fileInput = document.getElementById('fileInput');
  const dropZone = document.getElementById('dropZone');

  document.getElementById('chooseFileBtn').addEventListener('click', () => fileInput.click());
  fileInput.addEventListener('change', (e) => {
    if (e.target.files[0]) {
      uploadFile(e.target.files[0]);
      fileInput.value = '';
    }
  });

  dropZone.addEventListener('dragover', (e) => {
    e.preventDefault();
    dropZone.classList.add('dragover');
  });
  dropZone.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));
  dropZone.addEventListener('drop', (e) => {
    e.preventDefault();
    dropZone.classList.remove('dragover');
    if (e.dataTransfer.files[0]) uploadFile(e.dataTransfer.files[0]);
  });

  document.getElementById('docList').addEventListener('click', async (e) => {
    const btn = e.target.closest('.delete-doc-btn');
    if (!btn) return;
    try {
      await apiJson(`/api/documents/${btn.dataset.docId}`, { method: 'DELETE' });
      showToast('Document removed from index.', 'success');
      await refreshHealthAndDocs();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  document.getElementById('topKRange').addEventListener('input', (e) => {
    document.getElementById('topKValue').textContent = e.target.value;
  });

  document.getElementById('providerSelect').addEventListener('change', (e) => {
    const wrap = document.getElementById('apiKeyWrap');
    if (e.target.value === 'local') wrap.classList.add('hidden');
    else wrap.classList.remove('hidden');
  });

  document.getElementById('chatForm').addEventListener('submit', (e) => {
    e.preventDefault();
    sendQuery(document.getElementById('queryInput').value);
  });

  document.getElementById('queryInput').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendQuery(e.target.value);
    }
  });

  document.getElementById('promptChips').addEventListener('click', (e) => {
    const chip = e.target.closest('.chip');
    if (chip) sendQuery(chip.dataset.prompt);
  });

  document.getElementById('clearChatBtn').addEventListener('click', async () => {
    await apiJson('/api/chat/history', { method: 'DELETE' });
    state.messages = [];
    renderMessages();
    showToast('Chat cleared.');
  });

  document.getElementById('openNoteModalBtn').addEventListener('click', () => {
    document.getElementById('noteModalBackdrop').classList.remove('hidden');
  });
  document.getElementById('closeNoteModalBtn').addEventListener('click', () => {
    document.getElementById('noteModalBackdrop').classList.add('hidden');
  });

  document.getElementById('noteForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const title = document.getElementById('noteTitle').value.trim();
      const content = document.getElementById('noteContent').value.trim();
      const res = await apiJson('/api/documents/text', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, content }),
      });
      document.getElementById('noteForm').reset();
      document.getElementById('noteModalBackdrop').classList.add('hidden');
      showToast(`Indexed "${res.document.title}" (${res.document.chunk_count} chunks).`, 'success');
      await refreshHealthAndDocs();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });
}

async function init() {
  bindEvents();
  await Promise.all([refreshHealthAndDocs(), loadHistory()]);
}

init();
