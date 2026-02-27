"""QuantClaw — FastAPI Web Dashboard
Localhost-only secured web interface.
"""

import asyncio
import os
import time
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from quantclaw import QuantClaw

app = FastAPI(title="QuantClaw", version="1.0.0", docs_url=None, redoc_url=None)

# CORS — localhost only
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# Initialize QuantClaw once
qc = QuantClaw()


class ChatRequest(BaseModel):
    message: str
    session_id: str = "web-default"
    enable_web: bool = False
    enable_code: bool = False


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    return DASHBOARD_HTML


@app.post("/api/chat")
async def chat(req: ChatRequest):
    try:
        result = await qc.ask(
            req.message,
            session_id=req.session_id,
            enable_web=req.enable_web,
            enable_code=req.enable_code,
        )
        return result
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@app.get("/api/status")
async def status():
    return qc.status()


@app.get("/api/memories")
async def memories(query: str = "", limit: int = 10):
    if query:
        return qc.memory.recall(query, limit=limit)
    return qc.memory.get_learnings(limit=limit)


@app.delete("/api/memory/clear")
async def clear_memory():
    qc.memory.clear_conversation()
    return {"status": "cleared"}


# ─── Embedded Web Dashboard ───────────────────────
DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>QuantClaw — Quantum AI</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

  :root {
    --bg: #0a0b0f;
    --surface: #111318;
    --surface2: #1a1d24;
    --border: #252830;
    --accent: #6366f1;
    --accent2: #8b5cf6;
    --green: #22c55e;
    --red: #ef4444;
    --yellow: #eab308;
    --blue: #3b82f6;
    --cyan: #06b6d4;
    --text: #e2e8f0;
    --muted: #64748b;
    --r: 12px;
  }

  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: 'Inter', sans-serif; background: var(--bg); color: var(--text); height: 100vh; display: flex; flex-direction: column; }

  /* Header */
  header {
    display: flex; align-items: center; gap: 12px; padding: 16px 24px;
    background: var(--surface); border-bottom: 1px solid var(--border);
    box-shadow: 0 1px 20px rgba(99,102,241,0.1);
  }
  .logo { font-size: 22px; font-weight: 700; background: linear-gradient(135deg, #6366f1, #8b5cf6, #06b6d4); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
  .badge { font-size: 11px; background: rgba(99,102,241,0.15); color: var(--accent); padding: 3px 8px; border-radius: 20px; border: 1px solid rgba(99,102,241,0.3); }
  .header-right { margin-left: auto; display: flex; gap: 12px; align-items: center; }
  .toggle-btn { display: flex; align-items: center; gap: 6px; font-size: 13px; padding: 6px 12px; border-radius: 8px; border: 1px solid var(--border); background: var(--surface2); color: var(--muted); cursor: pointer; transition: all 0.2s; }
  .toggle-btn.active { border-color: var(--accent); color: var(--accent); background: rgba(99,102,241,0.1); }
  .toggle-btn:hover { border-color: var(--accent); }

  /* Layout */
  .main { display: flex; flex: 1; overflow: hidden; }

  /* Sidebar */
  .sidebar { width: 260px; background: var(--surface); border-right: 1px solid var(--border); display: flex; flex-direction: column; padding: 16px; gap: 12px; overflow-y: auto; }
  .sidebar-title { font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 1px; color: var(--muted); margin-bottom: 4px; }

  .agent-card { padding: 10px 12px; border-radius: 8px; border: 1px solid var(--border); display: flex; align-items: center; gap: 10px; font-size: 13px; transition: all 0.2s; }
  .agent-card:hover { border-color: var(--accent); background: rgba(99,102,241,0.05); }
  .agent-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
  .agent-info { display: flex; flex-direction: column; }
  .agent-name { font-weight: 600; font-size: 13px; }
  .agent-role { font-size: 11px; color: var(--muted); }

  .stat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .stat-box { background: var(--surface2); border: 1px solid var(--border); border-radius: 8px; padding: 10px; text-align: center; }
  .stat-val { font-size: 20px; font-weight: 700; background: linear-gradient(135deg, var(--accent), var(--cyan)); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
  .stat-label { font-size: 10px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.5px; margin-top: 2px; }

  /* Chat area */
  .chat-area { flex: 1; display: flex; flex-direction: column; overflow: hidden; }
  .messages { flex: 1; overflow-y: auto; padding: 24px; display: flex; flex-direction: column; gap: 20px; }
  .messages::-webkit-scrollbar { width: 4px; }
  .messages::-webkit-scrollbar-track { background: transparent; }
  .messages::-webkit-scrollbar-thumb { background: var(--border); border-radius: 2px; }

  /* Messages */
  .msg { display: flex; flex-direction: column; gap: 6px; max-width: 85%; }
  .msg.user { align-self: flex-end; align-items: flex-end; }
  .msg.assistant { align-self: flex-start; align-items: flex-start; }

  .msg-bubble {
    padding: 14px 18px; border-radius: var(--r); font-size: 14px; line-height: 1.65;
    white-space: pre-wrap; word-break: break-word;
  }
  .msg.user .msg-bubble { background: linear-gradient(135deg, var(--accent), var(--accent2)); color: white; border-bottom-right-radius: 4px; }
  .msg.assistant .msg-bubble { background: var(--surface); border: 1px solid var(--border); border-bottom-left-radius: 4px; }

  .msg-meta { display: flex; gap: 8px; align-items: center; }
  .meta-tag { font-size: 11px; color: var(--muted); }
  .agent-pill { font-size: 10px; padding: 2px 7px; border-radius: 10px; font-weight: 500; }
  .quality-bar { height: 3px; border-radius: 2px; width: 60px; background: var(--border); overflow: hidden; }
  .quality-fill { height: 100%; background: linear-gradient(90deg, var(--red), var(--yellow), var(--green)); border-radius: 2px; transition: width 0.5s ease; }

  /* Welcome */
  .welcome { text-align: center; margin: auto; padding: 40px; }
  .welcome h2 { font-size: 28px; font-weight: 700; background: linear-gradient(135deg, #6366f1, #8b5cf6, #06b6d4); -webkit-background-clip: text; -webkit-text-fill-color: transparent; margin-bottom: 12px; }
  .welcome p { color: var(--muted); font-size: 15px; max-width: 420px; line-height: 1.6; }
  .suggestions { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 20px; }
  .suggestion { font-size: 13px; padding: 8px 14px; border-radius: 20px; border: 1px solid var(--border); color: var(--text); cursor: pointer; transition: all 0.2s; background: var(--surface); }
  .suggestion:hover { border-color: var(--accent); color: var(--accent); transform: translateY(-1px); }

  /* Input */
  .input-area { padding: 16px 24px 20px; background: var(--surface); border-top: 1px solid var(--border); }
  .input-row { display: flex; gap: 10px; align-items: flex-end; }
  textarea {
    flex: 1; background: var(--surface2); border: 1px solid var(--border); border-radius: var(--r);
    color: var(--text); font-family: 'Inter', sans-serif; font-size: 14px;
    padding: 12px 16px; resize: none; outline: none; min-height: 48px; max-height: 200px;
    transition: border-color 0.2s;
  }
  textarea:focus { border-color: var(--accent); }
  textarea::placeholder { color: var(--muted); }
  .send-btn {
    width: 48px; height: 48px; border-radius: var(--r); border: none; cursor: pointer;
    background: linear-gradient(135deg, var(--accent), var(--accent2));
    color: white; font-size: 20px; display: flex; align-items: center; justify-content: center;
    transition: all 0.2s; flex-shrink: 0;
  }
  .send-btn:hover { transform: translateY(-1px); box-shadow: 0 4px 15px rgba(99,102,241,0.4); }
  .send-btn:disabled { opacity: 0.4; cursor: not-allowed; transform: none; }

  /* Thinking */
  .thinking { display: flex; gap: 6px; align-items: center; padding: 14px 18px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent); animation: pulse 1.4s infinite; }
  .dot:nth-child(2) { animation-delay: 0.2s; }
  .dot:nth-child(3) { animation-delay: 0.4s; }
  @keyframes pulse { 0%,80%,100% { opacity: 0.2; transform: scale(0.8); } 40% { opacity: 1; transform: scale(1); } }

  /* Code blocks */
  code { font-family: 'JetBrains Mono', monospace; font-size: 13px; background: var(--surface2); padding: 2px 6px; border-radius: 4px; color: var(--cyan); }
  pre { background: #0d1117; border: 1px solid var(--border); border-radius: 8px; padding: 14px; overflow-x: auto; margin: 8px 0; }
  pre code { background: none; padding: 0; color: #e6edf3; }
</style>
</head>
<body>
<header>
  <div class="logo">⚛ QuantClaw</div>
  <span class="badge">v1.0.0</span>
  <span class="badge" id="model-badge">Multi-Agent</span>
  <div class="header-right">
    <button class="toggle-btn" id="web-toggle" onclick="toggleWeb()">🌐 Web</button>
    <button class="toggle-btn" id="code-toggle" onclick="toggleCode()">⚙️ Code</button>
  </div>
</header>

<div class="main">
  <!-- Sidebar -->
  <aside class="sidebar">
    <div class="sidebar-title">Active Agents</div>
    <div class="agent-card"><div class="agent-dot" style="background:#3b82f6"></div><div class="agent-info"><div class="agent-name">Nova</div><div class="agent-role">Researcher</div></div></div>
    <div class="agent-card"><div class="agent-dot" style="background:#22c55e"></div><div class="agent-info"><div class="agent-name">Volt</div><div class="agent-role">Engineer</div></div></div>
    <div class="agent-card"><div class="agent-dot" style="background:#06b6d4"></div><div class="agent-info"><div class="agent-name">Apex</div><div class="agent-role">Analyst</div></div></div>
    <div class="agent-card"><div class="agent-dot" style="background:#a855f7"></div><div class="agent-info"><div class="agent-name">Muse</div><div class="agent-role">Creative</div></div></div>
    <div class="agent-card"><div class="agent-dot" style="background:#ef4444"></div><div class="agent-info"><div class="agent-name">Shield</div><div class="agent-role">Security</div></div></div>
    <div class="agent-card"><div class="agent-dot" style="background:#eab308"></div><div class="agent-info"><div class="agent-name">Architect</div><div class="agent-role">Planner</div></div></div>

    <div style="height:1px;background:var(--border);margin:4px 0"></div>
    <div class="sidebar-title">System Stats</div>
    <div class="stat-grid" id="stats">
      <div class="stat-box"><div class="stat-val" id="stat-mem">—</div><div class="stat-label">Memories</div></div>
      <div class="stat-box"><div class="stat-val" id="stat-learn">—</div><div class="stat-label">Learnings</div></div>
      <div class="stat-box"><div class="stat-val" id="stat-audit">—</div><div class="stat-label">Events</div></div>
      <div class="stat-box"><div class="stat-val" id="stat-blocked">—</div><div class="stat-label">Blocked</div></div>
    </div>
  </aside>

  <!-- Chat -->
  <div class="chat-area">
    <div class="messages" id="messages">
      <div class="welcome" id="welcome">
        <h2>⚛ QuantClaw</h2>
        <p>Quantum multi-agent AI. Your question is answered by 6 specialist agents in parallel, then synthesized into the best possible response.</p>
        <div class="suggestions">
          <div class="suggestion" onclick="suggest(this)">Explain quantum computing simply</div>
          <div class="suggestion" onclick="suggest(this)">Write a Python web scraper</div>
          <div class="suggestion" onclick="suggest(this)">Plan a machine learning project</div>
          <div class="suggestion" onclick="suggest(this)">Analyze risks of deploying AI</div>
        </div>
      </div>
    </div>

    <div class="input-area">
      <div class="input-row">
        <textarea id="input" placeholder="Ask QuantClaw anything..." rows="1" onkeydown="handleKey(event)" oninput="autoResize(this)"></textarea>
        <button class="send-btn" id="send-btn" onclick="sendMessage()">➤</button>
      </div>
    </div>
  </div>
</div>

<script>
let webOn = false, codeOn = false, loading = false;
const AGENT_COLORS = {researcher:'#3b82f6',coder:'#22c55e',analyst:'#06b6d4',creative:'#a855f7',security:'#ef4444',planner:'#eab308'};

function toggleWeb() { webOn=!webOn; document.getElementById('web-toggle').classList.toggle('active',webOn); }
function toggleCode() { codeOn=!codeOn; document.getElementById('code-toggle').classList.toggle('active',codeOn); }

function suggest(el) {
  document.getElementById('input').value = el.textContent;
  sendMessage();
}

function autoResize(el) {
  el.style.height='auto';
  el.style.height=Math.min(el.scrollHeight,200)+'px';
}

function handleKey(e) {
  if(e.key==='Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
}

function addMessage(role, content, meta={}) {
  const welcome = document.getElementById('welcome');
  if(welcome) welcome.remove();

  const msgs = document.getElementById('messages');
  const div = document.createElement('div');
  div.className = `msg ${role}`;

  const bubble = document.createElement('div');
  bubble.className = 'msg-bubble';
  bubble.innerHTML = formatContent(content);
  div.appendChild(bubble);

  if(Object.keys(meta).length) {
    const metaDiv = document.createElement('div');
    metaDiv.className = 'msg-meta';

    if(meta.agents?.length) {
      meta.agents.forEach(a => {
        const pill = document.createElement('span');
        pill.className = 'agent-pill';
        pill.textContent = '● ' + a;
        pill.style.background = (AGENT_COLORS[a]||'#6366f1')+'22';
        pill.style.color = AGENT_COLORS[a]||'#6366f1';
        metaDiv.appendChild(pill);
      });
    }
    if(meta.score) {
      const bar = document.createElement('div'); bar.className='quality-bar';
      const fill = document.createElement('div'); fill.className='quality-fill';
      fill.style.width=(meta.score*10)+'%';
      bar.appendChild(fill); metaDiv.appendChild(bar);
      const tag = document.createElement('span'); tag.className='meta-tag';
      tag.textContent=meta.score.toFixed(1)+'/10';
      metaDiv.appendChild(tag);
    }
    if(meta.latency) {
      const tag = document.createElement('span'); tag.className='meta-tag';
      tag.textContent=meta.latency+'s';
      metaDiv.appendChild(tag);
    }
    div.appendChild(metaDiv);
  }

  msgs.appendChild(div);
  msgs.scrollTop = msgs.scrollHeight;
  return div;
}

function addThinking() {
  const msgs = document.getElementById('messages');
  const div = document.createElement('div');
  div.className='msg assistant'; div.id='thinking';
  const bubble = document.createElement('div');
  bubble.className='msg-bubble thinking';
  bubble.innerHTML='<div class="dot"></div><div class="dot"></div><div class="dot"></div>';
  div.appendChild(bubble); msgs.appendChild(div);
  msgs.scrollTop=msgs.scrollHeight;
}

function formatContent(text) {
  // Simple markdown: code blocks, inline code, bold
  text = text.replace(/```(\w*)\n?([\s\S]*?)```/g, '<pre><code>$2</code></pre>');
  text = text.replace(/`([^`]+)`/g, '<code>$1</code>');
  text = text.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  text = text.replace(/\n/g, '<br>');
  return text;
}

async function sendMessage() {
  if(loading) return;
  const input = document.getElementById('input');
  const msg = input.value.trim();
  if(!msg) return;

  input.value=''; input.style.height='auto';
  loading=true; document.getElementById('send-btn').disabled=true;

  addMessage('user', msg);
  addThinking();

  try {
    const resp = await fetch('/api/chat', {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({message:msg, enable_web:webOn, enable_code:codeOn})
    });
    const data = await resp.json();
    document.getElementById('thinking')?.remove();

    addMessage('assistant', data.answer||data.error||'No response', {
      agents: data.agents||[],
      score: data.critic_score,
      latency: data.latency,
    });

    loadStats();
  } catch(e) {
    document.getElementById('thinking')?.remove();
    addMessage('assistant','⚠️ Connection error: '+e.message);
  }

  loading=false; document.getElementById('send-btn').disabled=false;
  document.getElementById('input').focus();
}

async function loadStats() {
  try {
    const resp = await fetch('/api/status');
    const data = await resp.json();
    document.getElementById('stat-mem').textContent = data.memory?.long_term_memories??'—';
    document.getElementById('stat-learn').textContent = data.memory?.learnings??'—';
    document.getElementById('stat-audit').textContent = data.audit?.total_events??'—';
    document.getElementById('stat-blocked').textContent = data.audit?.blocked_count??'—';
  } catch(e) {}
}

// Init
loadStats();
document.getElementById('input').focus();
</script>
</body>
</html>"""


if __name__ == "__main__":
    import uvicorn
    sc = QuantClaw().config.get("security", {})
    host = sc.get("bind_host", "127.0.0.1")
    port = sc.get("bind_port", 8000)
    print(f"\n⚛ QuantClaw Web Dashboard")
    print(f"  URL: http://{host}:{port}")
    print(f"  Security: localhost-only\n")
    uvicorn.run(app, host=host, port=port, log_level="warning")
