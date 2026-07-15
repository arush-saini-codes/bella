let isRecording = false;
let currentNotes = [];
let selectedNoteId = null;

// Wait for pywebview bridge to be ready
window.addEventListener('pywebviewready', function() {
    initApp();
});

async function initApp() {
    // Check initial connection
    await checkConnection();
    
    // Load config
    const configStr = await window.pywebview.api.get_config();
    const config = JSON.parse(configStr);
    document.getElementById('setting-local-url').value = config.local_url || '';
    document.getElementById('setting-funnel-url').value = config.funnel_url || '';
    document.getElementById('setting-device-id').value = config.device_id || '';

    // Load initial chat history
    await loadHistory();
    
    // Setup chat input listeners
    const chatInput = document.getElementById('chat-input');
    const btnSend = document.getElementById('btn-send');
    const btnMic = document.getElementById('btn-mic');

    // Both send and mic buttons are visible next to each other

    chatInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendChatMessage();
        }
    });
}

// ---------------------------------------------------------
// Navigation & Modals
// ---------------------------------------------------------

function showPanel(name) {
    document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
    document.getElementById(`panel-${name}`).classList.add('active');
    
    document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
    document.querySelector(`[data-panel="${name}"]`).classList.add('active');
    
    if (name === 'memories') loadMemories();
    if (name === 'notes') loadNotes();
    if (name === 'settings') loadServerStats();
    if (name === 'files') loadFiles();
    if (name === 'hardware') loadHardware();
    if (name === 'email') loadEmailsInitial();
    if (name === 'live' && typeof openBellaLive === 'function') openBellaLive();
}

function switchTab(name) {
    showPanel(name);
}

function showModal(id) {
    document.getElementById(id).classList.add('active');
}

function closeModal(id) {
    document.getElementById(id).classList.remove('active');
}

// ---------------------------------------------------------
// Status
// ---------------------------------------------------------

async function checkConnection() {
    const resStr = await window.pywebview.api.is_connected();
    const res = JSON.parse(resStr);
    updateStatusIndicator(res.connected, res.url, res.version);
}

function updateStatusIndicator(connected, url, version) {
    const dot = document.getElementById('status-dot');
    const text = document.getElementById('status-text');
    
    if (connected) {
        dot.classList.add('connected');
        const mode = url && url.includes('192.168') ? 'Local' : 'Funnel';
        text.textContent = `${mode} · v${version}`;
    } else {
        dot.classList.remove('connected');
        text.textContent = 'Disconnected';
    }
}

// ---------------------------------------------------------
// Chat
// ---------------------------------------------------------

async function loadHistory() {
    const resStr = await window.pywebview.api.get_history(50);
    const res = JSON.parse(resStr);
    
    const messagesDiv = document.getElementById('chat-messages');
    messagesDiv.innerHTML = ''; // clear
    
    if (res.history) {
        res.history.forEach(msg => {
            if (msg.role === 'user') {
                addUserMessage(msg.content, { timestamp: msg.timestamp });
            } else {
                addBellaMessage(msg.content, msg.provider, false, null, msg.timestamp);
            }
        });
    }
    scrollToBottom();
}

async function sendChatMessage() {
    const input = document.getElementById('chat-input');
    const text = input.value.trim();
    if (!text) return;

    input.value = '';
    // trigger input event to toggle buttons back
    input.dispatchEvent(new Event('input'));

    addUserMessage(text, {});
    showTypingIndicator();

    try {
        const resultJson = await window.pywebview.api.send_message(text, false);
        const result = JSON.parse(resultJson);
        
        hideTypingIndicator();
        
        if (result.error) {
            showError(result.error);
        } else {
            addBellaMessage(result.response, result.provider, result.searched, result.persisted);
        }
    } catch (err) {
        hideTypingIndicator();
        showError("Bridge error: " + err.message);
    }
}

function addUserMessage(text, options = {}) {
    const div = document.createElement('div');
    div.className = 'message user';
    
    const bubble = document.createElement('div');
    bubble.className = 'bubble';
    bubble.textContent = text;
    
    const meta = document.createElement('div');
    meta.className = 'meta';
    
    let metaParts = [];
    if (options.voice) metaParts.push('🎤');
    metaParts.push(formatTime(options.timestamp));
    meta.textContent = metaParts.join(' · ');
    
    div.appendChild(bubble);
    div.appendChild(meta);
    document.getElementById('chat-messages').appendChild(div);
    scrollToBottom();
}

function addBellaMessage(text, provider, searched, persisted, timestamp) {
    const div = document.createElement('div');
    div.className = 'message bella';
    
    const bubble = document.createElement('div');
    bubble.className = 'bubble';
    bubble.textContent = text;
    
    const meta = document.createElement('div');
    meta.className = 'meta';
    
    let metaParts = [];
    if (searched) metaParts.push('🔍');
    if (persisted) metaParts.push('💾');
    if (provider) metaParts.push(provider);
    metaParts.push(formatTime(timestamp));
    meta.textContent = metaParts.join(' · ');
    
    div.appendChild(bubble);
    div.appendChild(meta);
    document.getElementById('chat-messages').appendChild(div);
    scrollToBottom();
}

function showError(errText) {
    const div = document.createElement('div');
    div.className = 'message bella'; // render errors on left
    
    const bubble = document.createElement('div');
    bubble.className = 'bubble';
    bubble.style.backgroundColor = 'var(--bg-tertiary)';
    bubble.style.color = 'var(--error)';
    bubble.style.border = '1px solid var(--error)';
    bubble.textContent = `⚠️ Error: ${errText}`;
    
    div.appendChild(bubble);
    document.getElementById('chat-messages').appendChild(div);
    scrollToBottom();
}

function showTypingIndicator(text = "") {
    const div = document.createElement('div');
    div.className = 'typing-indicator';
    div.id = 'typing-indicator';
    div.innerHTML = '<span></span><span></span><span></span>';
    
    if (text) {
        const lbl = document.createElement('div');
        lbl.textContent = text;
        lbl.style.color = 'var(--text-secondary)';
        lbl.style.fontSize = '12px';
        lbl.style.marginLeft = '8px';
        div.appendChild(lbl);
    }
    
    document.getElementById('chat-messages').appendChild(div);
    scrollToBottom();
}

function hideTypingIndicator() {
    const el = document.getElementById('typing-indicator');
    if (el) el.remove();
}

function scrollToBottom() {
    const msgs = document.getElementById('chat-messages');
    msgs.scrollTop = msgs.scrollHeight;
}

function formatTime(isoString) {
    const date = isoString ? new Date(isoString) : new Date();
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

// ---------------------------------------------------------
// Voice
// ---------------------------------------------------------

let chatMediaRecorder = null;
let chatAudioChunks = [];
let isChatRecording = false;

async function toggleChatRecording() {
    const btnMic = document.getElementById('btn-mic');
    
    if (!isChatRecording) {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            chatMediaRecorder = new MediaRecorder(stream);
            chatAudioChunks = [];
            
            chatMediaRecorder.ondataavailable = e => {
                if (e.data.size > 0) chatAudioChunks.push(e.data);
            };
            
            chatMediaRecorder.onstop = async () => {
                const audioBlob = new Blob(chatAudioChunks, { type: 'audio/webm' });
                stream.getTracks().forEach(track => track.stop());
                
                const reader = new FileReader();
                reader.readAsDataURL(audioBlob);
                reader.onloadend = async () => {
                    const base64data = reader.result;
                    showTypingIndicator("Transcribing...");
                    try {
                        const resStr = await window.pywebview.api.send_chat_audio_webm(base64data);
                        hideTypingIndicator();
                        const res = JSON.parse(resStr);
                        if (res.error) {
                            showError(res.error);
                        } else {
                            addUserMessage(res.transcript || "🎤 (Voice)", { voice: true });
                            if (res.bella_response) {
                                addBellaMessage(res.bella_response, res.provider, res.searched, res.persisted);
                            }
                        }
                    } catch (err) {
                        hideTypingIndicator();
                        showError("Bridge error: " + err.message);
                    }
                };
            };
            
            chatMediaRecorder.start();
            isChatRecording = true;
            btnMic.classList.add('recording');
        } catch (err) {
            showError("Could not access microphone: " + err.message);
        }
    } else {
        if (chatMediaRecorder && chatMediaRecorder.state !== 'inactive') {
            chatMediaRecorder.stop();
        }
        isChatRecording = false;
        btnMic.classList.remove('recording');
    }
}

function toggleRecording() {
    toggleChatRecording();
}

// ---------------------------------------------------------
// Memories
// ---------------------------------------------------------

let rawMemories = [];

async function loadMemories() {
    const resStr = await window.pywebview.api.get_memories();
    const res = JSON.parse(resStr);
    
    if (res.error) {
        document.getElementById('memories-content').innerHTML = `<div class="empty-state">Error: ${res.error}</div>`;
        return;
    }
    
    // Server returns {"memories": [...], "count": N}
    rawMemories = res.memories || [];
    filterMemories();
}

function filterMemories() {
    const q = document.getElementById('memories-search').value.toLowerCase();
    const content = document.getElementById('memories-content');
    
    if (rawMemories.length === 0) {
        content.innerHTML = `<div class="empty-state">No memories yet. Chat with Bella to build her knowledge.</div>`;
        return;
    }
    
    // Group by entity
    const grouped = {};
    rawMemories.forEach(m => {
        if (!q || JSON.stringify(m).toLowerCase().includes(q)) {
            const e = m.entity || 'unknown';
            if (!grouped[e]) grouped[e] = [];
            grouped[e].push(m);
        }
    });
    
    const entities = Object.keys(grouped).sort();
    
    if (entities.length === 0) {
        content.innerHTML = `<div class="empty-state">No matches found for "${q}".</div>`;
        return;
    }
    
    content.innerHTML = '';
    entities.forEach(entity => {
        const groupDiv = document.createElement('div');
        groupDiv.className = 'entity-group';
        
        const header = document.createElement('div');
        header.className = 'entity-header';
        header.textContent = entity;
        groupDiv.appendChild(header);
        
        const card = document.createElement('div');
        card.className = 'entity-card';
        
        grouped[entity].forEach(fact => {
            const row = document.createElement('div');
            row.className = 'fact-row';
            
            const attr = document.createElement('div');
            attr.className = 'fact-attr';
            attr.textContent = fact.attribute || fact.key || '';
            
            const val = document.createElement('div');
            val.className = 'fact-value';
            val.textContent = fact.value || '';
            
            const updated = document.createElement('div');
            updated.className = 'fact-updated';
            const dateStr = fact.updated_at || fact.timestamp || '';
            if (dateStr) {
                updated.textContent = 'Updated: ' + (dateStr.split('T')[0]);
            }
            
            row.appendChild(attr);
            row.appendChild(val);
            row.appendChild(updated);
            card.appendChild(row);
        });
        
        groupDiv.appendChild(card);
        content.appendChild(groupDiv);
    });
}

// ---------------------------------------------------------
// Notes
// ---------------------------------------------------------

async function loadNotes() {
    const resStr = await window.pywebview.api.get_notes();
    const res = JSON.parse(resStr);
    
    if (res.error) {
        document.getElementById('notes-list').innerHTML = `<div style="padding:16px;color:var(--error)">${res.error}</div>`;
        return;
    }
    
    currentNotes = res.notes || res || [];
    renderNoteList();
}

function renderNoteList() {
    const list = document.getElementById('notes-list');
    list.innerHTML = '';
    
    currentNotes.forEach((note, idx) => {
        const id = note.id || idx;
        const div = document.createElement('div');
        div.className = `note-item ${id === selectedNoteId ? 'selected' : ''}`;
        div.onclick = () => selectNote(id);
        
        const title = document.createElement('div');
        title.className = 'note-item-title';
        title.textContent = note.title || 'Untitled';
        
        const date = document.createElement('div');
        date.className = 'note-item-date';
        const dStr = note.created_at || note.created || '';
        date.textContent = dStr.split('T')[0];
        
        div.appendChild(title);
        div.appendChild(date);
        list.appendChild(div);
    });
}

function selectNote(id) {
    selectedNoteId = id;
    renderNoteList();
    
    const note = currentNotes.find((n, i) => (n.id || i) === id);
    if (note) {
        document.getElementById('note-title').value = note.title || '';
        document.getElementById('note-body').value = note.body || note.content || '';
        document.getElementById('note-status').textContent = '';

        // Show sub-tabs for existing notes
        document.getElementById('note-subtabs').classList.add('visible');

        // Populate transcript pane
        const transcriptEl = document.getElementById('note-transcript-display');
        const transcript = note.transcript || '';
        if (transcript.trim()) {
            transcriptEl.textContent = transcript;
            transcriptEl.classList.remove('note-empty-text');
        } else {
            transcriptEl.innerHTML = '<span class="note-empty-text">No transcription available — this note was created manually.</span>';
        }

        // Populate summary pane
        const summaryEl = document.getElementById('note-summary-display');
        const summary = note.summary || '';
        if (summary.trim()) {
            summaryEl.textContent = summary;
            summaryEl.classList.remove('note-empty-text');
        } else {
            summaryEl.innerHTML = '<span class="note-empty-text">No summary available.</span>';
        }

        // Reset to editor sub-tab
        switchNoteSubtab('editor');
    }
}

function newNote() {
    selectedNoteId = null;
    renderNoteList();
    document.getElementById('note-title').value = '';
    document.getElementById('note-body').value = '';
    document.getElementById('note-title').focus();
    document.getElementById('note-status').textContent = 'New note — type and Save';

    // Hide sub-tabs for new notes — just show the plain editor
    document.getElementById('note-subtabs').classList.remove('visible');
    switchNoteSubtab('editor');
}

function switchNoteSubtab(name) {
    // Update tab buttons
    document.querySelectorAll('.note-subtab').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.subtab === name);
    });
    // Update content panes
    document.querySelectorAll('.note-subtab-content').forEach(pane => {
        pane.classList.remove('active');
    });
    document.getElementById(`subtab-${name}`).classList.add('active');
}

async function saveNote() {
    const title = document.getElementById('note-title').value.trim();
    const body = document.getElementById('note-body').value.trim();
    const status = document.getElementById('note-status');
    
    if (!title) {
        status.textContent = '⚠️ Title is required';
        return;
    }
    
    status.textContent = 'Saving...';
    let resStr;
    
    if (selectedNoteId !== null) {
        resStr = await window.pywebview.api.update_note(selectedNoteId, title, body);
    } else {
        resStr = await window.pywebview.api.create_note(title, body);
    }
    
    const res = JSON.parse(resStr);
    if (res.error) {
        status.textContent = `⚠️ ${res.error}`;
    } else {
        status.textContent = '✓ Saved';
        if (selectedNoteId === null && res.id) {
            selectedNoteId = res.id;
        }
        await loadNotes();
    }
}

function showDeleteModal() {
    if (selectedNoteId !== null) {
        showModal('delete-note-modal');
    }
}

async function confirmDeleteNote() {
    closeModal('delete-note-modal');
    if (selectedNoteId === null) return;
    
    const status = document.getElementById('note-status');
    status.textContent = 'Deleting...';
    
    const resStr = await window.pywebview.api.delete_note(selectedNoteId);
    const res = JSON.parse(resStr);
    
    if (res.error) {
        status.textContent = `⚠️ ${res.error}`;
    } else {
        selectedNoteId = null;
        document.getElementById('note-title').value = '';
        document.getElementById('note-body').value = '';
        status.textContent = '';
        await loadNotes();
    }
}

// ---------------------------------------------------------
// Settings
// ---------------------------------------------------------

async function saveSettings() {
    const local = document.getElementById('setting-local-url').value.trim();
    const funnel = document.getElementById('setting-funnel-url').value.trim();
    const devId = document.getElementById('setting-device-id').value.trim();
    
    const resStr = await window.pywebview.api.save_settings(local, funnel, devId);
    document.getElementById('settings-status').textContent = '✅ Saved';
    document.getElementById('settings-status').style.color = 'var(--success)';
    
    setTimeout(() => {
        document.getElementById('settings-status').textContent = '';
    }, 3000);
    
    // Reconnect with new URLs
    testConnection();
}

async function testConnection() {
    const status = document.getElementById('settings-status');
    status.textContent = 'Testing...';
    status.style.color = 'var(--text-secondary)';
    
    const resStr = await window.pywebview.api.connect();
    const res = JSON.parse(resStr);
    
    if (res.connected) {
        status.textContent = `✅ Connected via ${res.mode}`;
        status.style.color = 'var(--success)';
        updateStatusIndicator(true, res.url, res.version);
    } else {
        status.textContent = `❌ Could not reach server`;
        status.style.color = 'var(--error)';
        updateStatusIndicator(false, null, null);
    }
}

async function loadServerStats() {
    const resStr = await window.pywebview.api.get_server_stats();
    const data = JSON.parse(resStr);
    
    if (data.error) {
        ['version','uptime','cpu','ram','disk','devices'].forEach(id => {
            document.getElementById(`stat-${id}`).textContent = '—';
        });
        return;
    }
    
    const sys = data.system || {};
    document.getElementById('stat-version').textContent = data.version || '—';
    document.getElementById('stat-uptime').textContent = data.uptime_human || '—';
    document.getElementById('stat-cpu').textContent = sys.cpu_percent !== undefined ? `${sys.cpu_percent}%` : '—';
    document.getElementById('stat-ram').textContent = sys.ram_used_pct !== undefined ? `${sys.ram_used_pct}%` : '—';
    document.getElementById('stat-disk').textContent = sys.disk_used_pct !== undefined ? `${sys.disk_used_pct}%` : '—';
    document.getElementById('stat-devices').textContent = data.registered_devices || '—';
}

function showClearHistoryModal() {
    showModal('clear-history-modal');
}

async function confirmClearHistory() {
    closeModal('clear-history-modal');
    
    const resStr = await window.pywebview.api.clear_history();
    const res = JSON.parse(resStr);
    
    if (res.error) {
        alert("Failed to clear history: " + res.error);
    } else {
        document.getElementById('chat-messages').innerHTML = '';
        alert("Chat history cleared.");
    }
}

// ---------------------------------------------------------
// Files
// ---------------------------------------------------------

async function loadFiles() {
    const result = JSON.parse(await window.pywebview.api.get_files());
    const container = document.getElementById('files-list');

    if (result.error) {
        container.innerHTML = `<div class="empty-state">Error: ${result.error}</div>`;
        return;
    }

    if (result.count === 0) {
        container.innerHTML = `<div class="empty-state">No files yet. Upload one to get started.</div>`;
        return;
    }

    container.innerHTML = result.files.map(f => `
        <div class="file-item">
            <div class="file-info">
                <span class="file-name">${f.filename}</span>
                <span class="file-size">${formatFileSize(f.size)}</span>
            </div>
            <div class="file-actions">
                <button class="file-btn download" onclick="downloadFile('${f.filename}')">Download</button>
                <button class="file-btn delete" onclick="deleteFile('${f.filename}')">Delete</button>
            </div>
        </div>
    `).join('');
}

function formatFileSize(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
    if (bytes < 1073741824) return (bytes / 1048576).toFixed(1) + ' MB';
    return (bytes / 1073741824).toFixed(1) + ' GB';
}

async function uploadFile() {
    const result = JSON.parse(await window.pywebview.api.upload_file());
    if (result.error) {
        console.error('Upload failed:', result.error);
        return;
    }
    loadFiles();
}

async function downloadFile(filename) {
    const result = JSON.parse(await window.pywebview.api.download_file(filename));
    if (result.error) {
        console.error('Download failed:', result.error);
    }
}

async function deleteFile(filename) {
    if (!confirm(`Delete ${filename}?`)) return;
    const result = JSON.parse(await window.pywebview.api.delete_file(filename));
    if (result.error) {
        console.error('Delete failed:', result.error);
        return;
    }
    loadFiles();
}

// ---------------------------------------------------------
// Note Voice Mic
// ---------------------------------------------------------

let noteMediaRecorder = null;
let noteAudioChunks = [];
let isNoteRecording = false;

async function toggleNoteRecording() {
    const btnMic = document.getElementById('btn-note-mic');
    const status = document.getElementById('note-status');
    
    if (!isNoteRecording) {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            noteMediaRecorder = new MediaRecorder(stream);
            noteAudioChunks = [];
            
            noteMediaRecorder.ondataavailable = e => {
                if (e.data.size > 0) noteAudioChunks.push(e.data);
            };
            
            noteMediaRecorder.onstop = async () => {
                const audioBlob = new Blob(noteAudioChunks, { type: 'audio/webm' });
                stream.getTracks().forEach(track => track.stop());
                
                status.textContent = 'Transcribing & creating note...';
                
                const reader = new FileReader();
                reader.readAsDataURL(audioBlob);
                reader.onloadend = async () => {
                    const base64data = reader.result;
                    try {
                        const resStr = await window.pywebview.api.send_note_audio_webm(base64data);
                        const res = JSON.parse(resStr);
                        if (res.error) {
                            status.textContent = "⚠️ Error: " + res.error;
                        } else {
                            status.textContent = '✓ Note created from voice';
                            await loadNotes();
                            if (res.id !== undefined) {
                                selectNote(res.id);
                            } else if (currentNotes.length > 0) {
                                selectNote(currentNotes[0].id);
                            }
                        }
                    } catch (err) {
                        status.textContent = "⚠️ Bridge error: " + err.message;
                    }
                };
            };
            
            noteMediaRecorder.start();
            isNoteRecording = true;
            btnMic.classList.add('recording');
            status.textContent = 'Recording voice note... Click mic again to stop.';
        } catch (err) {
            status.textContent = "⚠️ Could not access microphone: " + err.message;
        }
    } else {
        if (noteMediaRecorder && noteMediaRecorder.state !== 'inactive') {
            noteMediaRecorder.stop();
        }
        isNoteRecording = false;
        btnMic.classList.remove('recording');
    }
}

// ---------------------------------------------------------
// Hardware Tab
// ---------------------------------------------------------

async function loadHardware() {
    const container = document.getElementById('hardware-content');
    container.innerHTML = '<div class="empty-state">Loading hardware stats...</div>';
    
    try {
        const statsResStr = await window.pywebview.api.get_server_stats();
        const statsData = JSON.parse(statsResStr);
        
        const devResStr = await window.pywebview.api.get_devices();
        const devData = JSON.parse(devResStr);
        
        if (statsData.error) {
            container.innerHTML = `<div class="empty-state">Error loading server stats: ${statsData.error}</div>`;
            return;
        }
        
        // Extract server fields
        const serverName = statsData.server_name || statsData.name || 'Bella Cloud Server';
        const version = statsData.version || '—';
        const uptime = statsData.uptime_human || (statsData.uptime ? `${(statsData.uptime/3600).toFixed(1)} hrs` : '—');
        const regDevices = statsData.registered_devices !== undefined ? statsData.registered_devices : (Array.isArray(devData) ? devData.length : (devData.devices ? devData.devices.length : '—'));
        const totalHeartbeats = statsData.total_heartbeats !== undefined ? statsData.total_heartbeats : '—';
        const totalNotes = statsData.total_notes !== undefined ? statsData.total_notes : '—';
        const dbSize = statsData.database_size || statsData.db_size_human || statsData.db_size || '—';
        const hostname = statsData.hostname || statsData.host || 'arush-saini-vivobook-asuslaptop-x515ja-x515ja.tailcec657.ts.net';
        
        let html = `
            <div class="cloud-server-card">
                <div class="cloud-server-header">
                    <h3>☁️ ${serverName}</h3>
                    <span class="badge running"><span class="badge-dot"></span> Running</span>
                </div>
                <div class="hardware-grid">
                    <div class="hardware-stat">
                        <span class="stat-label">HOSTNAME</span>
                        <span class="stat-value" style="font-size: 14px; word-break: break-all;">${hostname}</span>
                    </div>
                    <div class="hardware-stat">
                        <span class="stat-label">VERSION</span>
                        <span class="stat-value">${version}</span>
                    </div>
                    <div class="hardware-stat">
                        <span class="stat-label">UPTIME</span>
                        <span class="stat-value">${uptime}</span>
                    </div>
                    <div class="hardware-stat">
                        <span class="stat-label">REGISTERED DEVICES</span>
                        <span class="stat-value">${regDevices}</span>
                    </div>
                    <div class="hardware-stat">
                        <span class="stat-label">TOTAL HEARTBEATS</span>
                        <span class="stat-value">${totalHeartbeats}</span>
                    </div>
                    <div class="hardware-stat">
                        <span class="stat-label">TOTAL NOTES</span>
                        <span class="stat-value">${totalNotes}</span>
                    </div>
                    <div class="hardware-stat">
                        <span class="stat-label">DATABASE SIZE</span>
                        <span class="stat-value">${dbSize}</span>
                    </div>
                </div>
            </div>
            
            <div class="devices-section-title">📱 Registered Devices</div>
            <div class="devices-grid" id="devices-cards-grid">
                <div class="empty-state" style="grid-column: 1 / -1; padding: 20px;">Loading device statistics...</div>
            </div>
            
            <div class="hardware-footer">More features coming in Phase 9+</div>
        `;
        
        container.innerHTML = html;
        
        // Process devices
        const deviceList = Array.isArray(devData) ? devData : (devData.devices || []);
        const grid = document.getElementById('devices-cards-grid');
        
        if (deviceList.length === 0 && !devData.error) {
            grid.innerHTML = '<div class="empty-state" style="grid-column: 1 / -1;">No registered devices found.</div>';
            return;
        } else if (devData.error) {
            grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1; color: var(--error);">Error loading devices: ${devData.error}</div>`;
            return;
        }
        
        // Fetch stats for each device
        const deviceCardsHtml = await Promise.all(deviceList.map(async (d) => {
            const devId = d.device_id || d.id || d.name || 'unknown';
            const ip = d.ip_address || d.ip || '—';
            const lastSeen = d.last_seen || d.updated_at || null;
            
            // Check online (within 60 sec)
            let online = false;
            if (d.status === 'online' || d.is_online === true) {
                online = true;
            } else if (lastSeen) {
                const now = Date.now();
                let ts = NaN;
                if (typeof lastSeen === 'number') {
                    ts = lastSeen > 10000000000 ? lastSeen : lastSeen * 1000;
                } else if (typeof lastSeen === 'string') {
                    ts = Date.parse(lastSeen);
                }
                if (!isNaN(ts)) {
                    const diffSec = (now - ts) / 1000;
                    if (diffSec >= -5 && diffSec <= 60) online = true;
                }
            }
            
            // Fetch individual device stats
            let devHeartbeats = d.total_heartbeats !== undefined ? d.total_heartbeats : '—';
            let devUptime = d.uptime_hours !== undefined ? `${d.uptime_hours} hrs` : '—';
            let devFirstSeen = d.first_seen ? formatDateTime(d.first_seen) : '—';
            
            try {
                const devStatsStr = await window.pywebview.api.get_device_stats(devId);
                const devStats = JSON.parse(devStatsStr);
                if (!devStats.error) {
                    if (devStats.total_heartbeats !== undefined) devHeartbeats = devStats.total_heartbeats;
                    else if (devStats.heartbeats !== undefined) devHeartbeats = devStats.heartbeats;
                    
                    if (devStats.uptime_hours !== undefined) devUptime = `${devStats.uptime_hours} hrs`;
                    else if (devStats.uptime !== undefined) {
                        devUptime = typeof devStats.uptime === 'number' ? `${(devStats.uptime/3600).toFixed(1)} hrs` : devStats.uptime;
                    }
                    
                    if (devStats.first_seen) devFirstSeen = formatDateTime(devStats.first_seen);
                }
            } catch (e) {
                console.warn(`Could not load stats for device ${devId}`, e);
            }
            
            const lastSeenFormatted = lastSeen ? formatDateTime(lastSeen) : 'Never';
            
            return `
                <div class="device-card">
                    <div class="device-header">
                        <div class="device-title">
                            <span class="device-status-dot ${online ? 'online' : ''}" title="${online ? 'Online (<60s)' : 'Offline'}"></span>
                            ${devId}
                        </div>
                        <span class="stat-label" style="margin: 0;">${online ? 'ONLINE' : 'OFFLINE'}</span>
                    </div>
                    <div class="device-stats-grid">
                        <div class="hardware-stat">
                            <span class="stat-label">IP ADDRESS</span>
                            <span class="stat-value" style="font-size: 14px;">${ip}</span>
                        </div>
                        <div class="hardware-stat">
                            <span class="stat-label">LAST SEEN</span>
                            <span class="stat-value" style="font-size: 13px;">${lastSeenFormatted}</span>
                        </div>
                        <div class="hardware-stat">
                            <span class="stat-label">HEARTBEATS</span>
                            <span class="stat-value">${devHeartbeats}</span>
                        </div>
                        <div class="hardware-stat">
                            <span class="stat-label">UPTIME</span>
                            <span class="stat-value">${devUptime}</span>
                        </div>
                        <div class="hardware-stat" style="grid-column: 1 / -1;">
                            <span class="stat-label">FIRST SEEN</span>
                            <span class="stat-value" style="font-size: 13px;">${devFirstSeen}</span>
                        </div>
                    </div>
                </div>
            `;
        }));
        
        grid.innerHTML = deviceCardsHtml.join('');
    } catch (err) {
        container.innerHTML = `<div class="empty-state" style="color: var(--error);">Error loading hardware info: ${err.message}</div>`;
    }
}

function formatDateTime(val) {
    if (!val) return '—';
    const date = new Date(val);
    if (isNaN(date.getTime())) return String(val);
    return date.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

// ---------------------------------------------------------
// Email Tab
// ---------------------------------------------------------

let allEmails = [];
let currentEmailFilter = 'All';
let emailSyncedOnce = false;

async function loadEmailsInitial() {
    if (!emailSyncedOnce) {
        await refreshEmails();
    } else {
        await loadEmailList();
    }
}

async function refreshEmails() {
    const btn = document.getElementById('btn-refresh-emails');
    const container = document.getElementById('email-list');
    if (btn) {
        btn.disabled = true;
        btn.textContent = '↻ Syncing...';
    }
    container.innerHTML = '<div class="empty-state">Syncing thapar (15)...</div>';
    
    try {
        await window.pywebview.api.sync_email("thapar", 15);
        container.innerHTML = '<div class="empty-state">Syncing personal (10)...</div>';
        await window.pywebview.api.sync_email("personal", 10);
    } catch (e) {
        console.error("Sync error:", e);
    }
    
    emailSyncedOnce = true;
    if (btn) {
        btn.disabled = false;
        btn.textContent = '↻ Refresh';
    }
    await loadEmailList();
}

async function loadEmailList() {
    const container = document.getElementById('email-list');
    container.innerHTML = '<div class="empty-state">Loading emails...</div>';
    try {
        const resStr = await window.pywebview.api.get_email_list(50);
        const res = JSON.parse(resStr);
        if (res.error) {
            container.innerHTML = `<div class="empty-state" style="color: var(--error);">Error: ${res.error}</div>`;
            return;
        }
        allEmails = res.emails || (Array.isArray(res) ? res : []);
        renderEmails();
    } catch (err) {
        container.innerHTML = `<div class="empty-state" style="color: var(--error);">Error loading emails: ${err.message}</div>`;
    }
}

function filterEmails(filterName) {
    currentEmailFilter = filterName;
    document.querySelectorAll('.email-filters .filter-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.filter === filterName);
    });
    renderEmails();
}

function formatRelativeTime(dateStr) {
    if (!dateStr) return '';
    const date = new Date(dateStr);
    if (isNaN(date.getTime())) return String(dateStr);
    const now = new Date();
    const diffMin = Math.round((now - date) / (1000 * 60));
    if (diffMin < 1) return 'just now';
    if (diffMin < 60) return `${diffMin}m ago`;
    const diffHours = Math.round(diffMin / 60);
    if (diffHours < 24) return `${diffHours}h ago`;
    const diffDays = Math.round(diffHours / 24);
    if (diffDays === 1) return 'yesterday';
    if (diffDays < 7) return `${diffDays}d ago`;
    return date.toLocaleDateString([], { month: 'short', day: 'numeric' });
}

function renderEmails() {
    const container = document.getElementById('email-list');
    if (!container) return;
    
    let filtered = allEmails.filter(email => {
        if (currentEmailFilter === 'All') return true;
        if (currentEmailFilter === 'Needs Reply') {
            return (email.category && email.category.toLowerCase() === 'needs_reply') || email.needs_reply === true;
        }
        if (currentEmailFilter === 'Thapar') {
            return email.account && email.account.toLowerCase() === 'thapar';
        }
        if (currentEmailFilter === 'Personal') {
            return email.account && email.account.toLowerCase() === 'personal';
        }
        return true;
    });

    if (filtered.length === 0) {
        container.innerHTML = `<div class="empty-state">No emails matching filter "${currentEmailFilter}".</div>`;
        return;
    }

    container.innerHTML = filtered.map(email => {
        const acc = (email.account || 'personal').toLowerCase();
        const accDotClass = acc.includes('thapar') ? 'thapar' : 'personal';
        const accLabel = acc.includes('thapar') ? 'thapar' : 'personal';
        const relTime = formatRelativeTime(email.date || email.timestamp || email.received_at);
        
        const sender = email.sender || email.from || 'Unknown Sender';
        const subject = email.subject || '(No Subject)';
        const purpose = email.purpose ? `<div class="email-purpose">${email.purpose}</div>` : '';
        
        const followupText = email.follow_up || email.followup || '';
        const followupHtml = (followupText && followupText !== 'No action needed') ? `<div class="email-followup">📌 ${followupText}</div>` : '';
        
        const cat = (email.category || 'informational').toLowerCase();
        let catClass = 'informational';
        if (cat === 'important') catClass = 'important';
        else if (cat === 'needs_reply') catClass = 'needs_reply';
        else if (cat === 'promotional') catClass = 'promotional';
        else if (cat === 'spam') catClass = 'spam';
        
        return `
            <div class="email-card" onclick="openEmailDetail('${email.id}')">
                <div class="email-card-top">
                    <span class="email-account-badge">
                        <span class="account-dot ${accDotClass}"></span> ${accLabel}
                    </span>
                    <span class="email-time">${relTime}</span>
                </div>
                <div class="email-sender">${sender}</div>
                <div class="email-subject">${subject}</div>
                ${purpose}
                ${followupHtml}
                <div class="email-card-bottom">
                    <span class="category-chip ${catClass}">${email.category || 'Informational'}</span>
                </div>
            </div>
        `;
    }).join('');
}

async function openEmailDetail(emailId) {
    showModal('email-detail-modal');
    const headerEl = document.getElementById('email-modal-header');
    const bodyEl = document.getElementById('email-modal-body');
    
    headerEl.innerHTML = '<div style="color: var(--text-secondary);">Loading email...</div>';
    bodyEl.textContent = '';
    
    try {
        const resStr = await window.pywebview.api.get_email(emailId);
        const email = JSON.parse(resStr);
        if (email.error) {
            headerEl.innerHTML = `<div style="color: var(--error);">Error: ${email.error}</div>`;
            return;
        }
        
        const sender = email.sender || email.from || 'Unknown Sender';
        const subject = email.subject || '(No Subject)';
        const dateStr = email.date || email.timestamp || '';
        const formattedDate = dateStr ? formatDateTime(dateStr) : '';
        
        headerEl.innerHTML = `
            <h3 style="font-size: 18px; color: var(--text-primary); margin-bottom: 8px;">${subject}</h3>
            <div style="font-size: 14px; font-weight: bold; color: var(--accent);">${sender}</div>
            <div style="font-size: 12px; color: var(--text-dim); margin-top: 4px;">${formattedDate}</div>
        `;
        
        bodyEl.textContent = email.body || email.content || email.snippet || '(No Content)';
    } catch (e) {
        headerEl.innerHTML = `<div style="color: var(--error);">Failed to load email: ${e.message}</div>`;
    }
}

// ==========================================================================
// BELLA LIVE — CONTINUOUS VOICE CONVERSATION MODE
// ==========================================================================

let liveState = 'IDLE'; // IDLE | START_SESSION | LISTENING | SENDING | SPEAKING
let liveSessionId = null;
let isLiveSidebarOpen = false;
let liveRecognition = null;
let liveAudio = null;

function toggleBellaLive() {
    if (isLiveSidebarOpen) {
        closeBellaLive();
    } else {
        openBellaLive();
    }
}

function openBellaLive() {
    isLiveSidebarOpen = true;
    const sidebar = document.getElementById('bella-live-sidebar');
    if (sidebar) sidebar.classList.add('open');
    const toggleBtn = document.getElementById('live-toggle-btn');
    if (toggleBtn) toggleBtn.classList.add('active');

    // If session was paused while sidebar was closed, resume recognition
    if (liveState === 'LISTENING' || liveState === 'SPEAKING') {
        startLiveRecognition();
    }
}

function closeBellaLive() {
    isLiveSidebarOpen = false;
    const sidebar = document.getElementById('bella-live-sidebar');
    if (sidebar) sidebar.classList.remove('open');
    const toggleBtn = document.getElementById('live-toggle-btn');
    if (toggleBtn) toggleBtn.classList.remove('active');

    // Pause recognition and audio when sidebar closes without ending session
    if (liveRecognition) {
        try { liveRecognition.stop(); } catch (e) {}
    }
    if (liveAudio && !liveAudio.paused) {
        try { liveAudio.pause(); } catch (e) {}
    }
}

function updateLiveState(newState) {
    liveState = newState;
    const dotEl = document.getElementById('live-status-dot');
    const textEl = document.getElementById('live-status-text');
    const actionBtn = document.getElementById('live-action-btn');
    const btnIcon = document.getElementById('live-btn-icon');
    const btnText = document.getElementById('live-btn-text');
    const partialEl = document.getElementById('live-partial-transcript');

    if (!dotEl || !textEl || !actionBtn) return;

    dotEl.className = 'live-status-dot';

    if (newState === 'IDLE') {
        dotEl.classList.add('idle');
        textEl.textContent = 'Idle';
        actionBtn.className = 'live-action-btn start';
        btnIcon.textContent = '▶';
        btnText.textContent = 'Start Live Session';
        if (partialEl) partialEl.textContent = 'Click Start below to begin voice conversation...';
    } else if (newState === 'START_SESSION') {
        dotEl.classList.add('thinking');
        textEl.textContent = 'Connecting...';
        actionBtn.className = 'live-action-btn stop';
        btnIcon.textContent = '■';
        btnText.textContent = 'Stop Live Session';
        if (partialEl) partialEl.textContent = 'Starting session with Bella...';
    } else if (newState === 'LISTENING') {
        dotEl.classList.add('listening');
        textEl.textContent = 'Listening...';
        actionBtn.className = 'live-action-btn stop';
        btnIcon.textContent = '■';
        btnText.textContent = 'Stop Live Session';
        if (partialEl) partialEl.textContent = 'Speak now...';
    } else if (newState === 'SENDING') {
        dotEl.classList.add('thinking');
        textEl.textContent = 'Thinking...';
        actionBtn.className = 'live-action-btn stop';
        btnIcon.textContent = '■';
        btnText.textContent = 'Stop Live Session';
        if (partialEl) partialEl.textContent = 'Processing speech...';
    } else if (newState === 'SPEAKING') {
        dotEl.classList.add('speaking');
        textEl.textContent = 'Speaking...';
        actionBtn.className = 'live-action-btn stop';
        btnIcon.textContent = '■';
        btnText.textContent = 'Stop Live Session';
        if (partialEl) partialEl.textContent = 'Bella is speaking... (speak to interrupt)';
    }
}

function appendLiveMessage(role, text) {
    const messagesEl = document.getElementById('live-messages');
    if (!messagesEl || !text) return;

    const rowEl = document.createElement('div');
    rowEl.className = `live-msg-row ${role}`;

    const bubbleEl = document.createElement('div');
    bubbleEl.className = 'live-bubble';
    bubbleEl.textContent = text;

    rowEl.appendChild(bubbleEl);
    messagesEl.appendChild(rowEl);
    messagesEl.scrollTop = messagesEl.scrollHeight;
}

async function toggleLiveSessionState() {
    if (liveState === 'IDLE') {
        await startLiveSession();
    } else {
        await stopLiveSession();
    }
}

async function startLiveSession() {
    updateLiveState('START_SESSION');

    // Check Speech Recognition capability
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const fallbackArea = document.getElementById('live-fallback-area');

    if (!SpeechRec) {
        if (fallbackArea) fallbackArea.style.display = 'flex';
        const partialEl = document.getElementById('live-partial-transcript');
        if (partialEl) partialEl.textContent = 'Speech recognition not available — use text input below.';
    }

    try {
        const resStr = await window.pywebview.api.live_start('desktop_live');
        const data = JSON.parse(resStr);

        if (data.error) {
            appendLiveMessage('bella', `Error: Couldn't reach Bella (${data.error})`);
            updateLiveState('IDLE');
            return;
        }

        liveSessionId = data.session_id || 'live_' + Date.now();

        if (data.message) {
            appendLiveMessage('bella', data.message);
        }

        updateLiveState('LISTENING');

        if (SpeechRec) {
            if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
                try {
                    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                    stream.getTracks().forEach(track => track.stop());
                } catch (e) {
                    console.error('Microphone permission request via getUserMedia failed:', e);
                }
            }
            initLiveRecognition(SpeechRec);
            startLiveRecognition();
        }
    } catch (e) {
        appendLiveMessage('bella', "Couldn't reach Bella. Please check server connection.");
        updateLiveState('IDLE');
    }
}

async function stopLiveSession() {
    const sessionIdToClose = liveSessionId;
    liveSessionId = null;

    if (liveRecognition) {
        try { liveRecognition.stop(); } catch (e) {}
    }
    if (liveAudio) {
        try { liveAudio.pause(); } catch (e) {}
        liveAudio = null;
    }

    updateLiveState('IDLE');

    if (sessionIdToClose) {
        try {
            await window.pywebview.api.live_end(sessionIdToClose);
        } catch (e) {
            console.error('Error ending live session:', e);
        }
    }
}

function initLiveRecognition(SpeechRec) {
    if (liveRecognition) return;

    liveRecognition = new SpeechRec();
    liveRecognition.continuous = true;
    liveRecognition.interimResults = true;

    liveRecognition.onresult = (event) => {
        let interimTranscript = '';
        let finalTranscript = '';

        for (let i = event.resultIndex; i < event.results.length; ++i) {
            if (event.results[i].isFinal) {
                finalTranscript += event.results[i][0].transcript;
            } else {
                interimTranscript += event.results[i][0].transcript;
            }
        }

        const currentSpeech = (finalTranscript || interimTranscript).trim();

        // Barge-in check during SPEAKING state
        if (liveState === 'SPEAKING' && currentSpeech.length > 1) {
            if (liveAudio && !liveAudio.paused) {
                try { liveAudio.pause(); liveAudio.currentTime = 0; } catch (e) {}
            }
        }

        if (liveState === 'LISTENING' || liveState === 'SPEAKING') {
            const partialEl = document.getElementById('live-partial-transcript');
            if (partialEl && interimTranscript) {
                partialEl.textContent = interimTranscript;
            }
        }

        if (finalTranscript.trim().length > 0) {
            try { liveRecognition.stop(); } catch (e) {}
            appendLiveMessage('user', finalTranscript.trim());
            const partialEl = document.getElementById('live-partial-transcript');
            if (partialEl) partialEl.textContent = '';
            sendLiveTurn(finalTranscript.trim());
        }
    };

    liveRecognition.onend = () => {
        // Automatically restart recognition if session is active and sidebar is open
        if ((liveState === 'LISTENING' || liveState === 'SPEAKING') && isLiveSidebarOpen) {
            setTimeout(() => {
                startLiveRecognition();
            }, 100);
        }
    };

    liveRecognition.onerror = (event) => {
        if (event.error === 'no-speech') return;
        console.error('Live recognition error:', event.error, event.message || '');
        if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
            const fallbackArea = document.getElementById('live-fallback-area');
            if (fallbackArea) fallbackArea.style.display = 'flex';
            const partialEl = document.getElementById('live-partial-transcript');
            if (partialEl) partialEl.textContent = 'Mic access denied — use text input below.';
        }
    };
}

function startLiveRecognition() {
    if (!liveRecognition || !isLiveSidebarOpen) return;
    try {
        liveRecognition.start();
    } catch (e) {
        console.error('Live recognition start failed:', e);
    }
}

async function sendLiveTurn(text) {
    if (!text || !liveSessionId) return;

    updateLiveState('SENDING');

    try {
        const resStr = await window.pywebview.api.live_talk(text, liveSessionId);
        const data = JSON.parse(resStr);

        if (data.error) {
            appendLiveMessage('bella', `Couldn't reach Bella (${data.error}).`);
            updateLiveState('LISTENING');
            startLiveRecognition();
            return;
        }

        if (data.response) {
            appendLiveMessage('bella', data.response);
        }

        if (data.tts_url) {
            updateLiveState('SPEAKING');
            startLiveRecognition(); // Keep running during speaking for barge-in support

            const baseStr = await window.pywebview.api.get_base_url();
            const baseData = JSON.parse(baseStr);
            const baseUrl = baseData.base_url || '';
            const audioUrl = baseUrl + data.tts_url;

            if (liveAudio) {
                try { liveAudio.pause(); } catch (e) {}
            }
            liveAudio = new Audio(audioUrl);
            liveAudio.onended = () => {
                if (liveState === 'SPEAKING') {
                    updateLiveState('LISTENING');
                    startLiveRecognition();
                }
            };
            liveAudio.onerror = () => {
                if (liveState === 'SPEAKING') {
                    updateLiveState('LISTENING');
                    startLiveRecognition();
                }
            };
            liveAudio.play().catch(e => {
                if (liveState === 'SPEAKING') {
                    updateLiveState('LISTENING');
                    startLiveRecognition();
                }
            });
        } else {
            updateLiveState('LISTENING');
            startLiveRecognition();
        }
    } catch (e) {
        appendLiveMessage('bella', "Couldn't reach Bella. Retrying on next input.");
        updateLiveState('LISTENING');
        startLiveRecognition();
    }
}

function handleLiveFallbackKey(event) {
    if (event.key === 'Enter') {
        sendLiveFallbackMessage();
    }
}

function sendLiveFallbackMessage() {
    const inputEl = document.getElementById('live-fallback-input');
    if (!inputEl) return;
    const text = inputEl.value.trim();
    if (!text) return;

    inputEl.value = '';
    if (liveState === 'IDLE') {
        startLiveSession().then(() => {
            appendLiveMessage('user', text);
            sendLiveTurn(text);
        });
    } else {
        appendLiveMessage('user', text);
        sendLiveTurn(text);
    }
}


