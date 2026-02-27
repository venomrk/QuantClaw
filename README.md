# ⚛ QuantClaw

> **10x AI agent with quantum multi-agent reasoning.** Sends every question to 6 specialist agents in parallel, synthesizes the best answer, then self-critiques and refines.

## Specialists

| Agent | Name | Strength |
|-------|------|---------|
| Researcher | Nova | Deep analysis, evidence, multiple perspectives |
| Engineer | Volt | Code, architecture, debugging |
| Analyst | Apex | Logic, math, data, structured reasoning |
| Creative | Muse | Innovation, strategy, lateral thinking |
| Security | Shield | Risk, threats, privacy, defense |
| Planner | Architect | Roadmaps, dependencies, milestones |

## Quick Start

```powershell
cd c:\Users\raksh\Desktop\english\QuantClaw

# Set your OpenRouter API key (free at openrouter.ai)
$env:OPENROUTER_API_KEY = "sk-or-..."

# Option 1: CLI (recommended for first use)
pip install -r requirements.txt
python cli.py

# Option 2: Web Dashboard
python web_app.py
# → open http://127.0.0.1:8000

# Option 3: Docker Sandbox (most secure)
docker compose up --build -d
# → open http://127.0.0.1:8000
```

## CLI Commands

| Command | Action |
|---------|--------|
| `/web` | Toggle live web search |
| `/code` | Toggle code execution |
| `/agents` | Show agents used in last reply |
| `/memory` | Show recent learnings |
| `/status` | System stats |
| `/clear` | Reset conversation |
| `/help` | Show all commands |

## How It Works

```
User Question
     ↓
Security Gate (jailbreak + harmful content check)
     ↓
Agent Router (selects 2-4 relevant specialists)
     ↓
Quantum Branch (3 models answer in PARALLEL)
     ↓
Brain Collapse (synthesizes best answer)
     ↓
Self-Critic (scores quality, retries if < 6.5/10)
     ↓
Safety Output Check
     ↓
Memory Store (learns for next time)
     ↓
Final Answer
```

## Free Models Used (via OpenRouter)
- google/gemma-3-27b-it:free
- meta-llama/llama-3.3-70b-instruct:free
- deepseek/deepseek-r1-0528:free
- + 5 fallback models

Get a free API key at [openrouter.ai](https://openrouter.ai)
