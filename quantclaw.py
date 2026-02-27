"""QuantClaw — Main Orchestrator
The central brain that wires all components together.
"""

import asyncio
import json
import os
import time
from typing import Any, Dict, List, Optional

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Skill sandbox — enforced for ALL new skill installs
from skill_sandbox import SkillSandbox

from audit import AuditLog
from memory import Memory
from model_router import ModelRouter
from quantum_engine import QuantumEngine, QuantumResult
from security import SecurityGate
from skills.file_manager import FileManager
from skills import web_search, code_runner


def load_config(path: str = "config.json") -> Dict[str, Any]:
    base = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(base, path), "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"[QuantClaw] Warning: could not load config ({e}). Using defaults.")
        return {}


class QuantClaw:
    """QuantClaw — Quantum-thinking multi-agent AI assistant."""

    VERSION = "1.0.0"

    def __init__(self, config_path: str = "config.json") -> None:
        self.config = load_config(config_path)
        agent_cfg = self.config.get("agent", {})
        self.name: str = agent_cfg.get("name", "QuantClaw")
        self.personality: str = agent_cfg.get("personality", "I am QuantClaw.")

        # Check API key
        if not os.environ.get("OPENROUTER_API_KEY"):
            print("[QuantClaw] WARNING: OPENROUTER_API_KEY not set. LLM calls will fail.")

        # Wire components
        self.router = ModelRouter(self.config)
        self.engine = QuantumEngine(self.config, self.router)
        self.memory = Memory(self.config)
        self.security = SecurityGate(self.config)
        self.audit = AuditLog(self.config)

        workspace = self.config.get("security", {}).get("allowed_roots", ["./workspace"])[0]
        self.files = FileManager(workspace)

        skills_cfg = self.config.get("skills", {})
        self.skill_web: bool = skills_cfg.get("web_search", True)
        self.skill_code: bool = skills_cfg.get("code_runner", True)
        self.skill_files: bool = skills_cfg.get("file_manager", True)

        self.audit.log("system_start", "QuantClaw", f"v{self.VERSION} initialized")

    # ──────────────────────────────────────────────
    #  Main query pipeline
    # ──────────────────────────────────────────────

    async def ask(
        self,
        question: str,
        session_id: str = "default",
        enable_web: bool = False,
        enable_code: bool = False,
    ) -> Dict[str, Any]:
        """Process a user question through the full QuantClaw pipeline."""
        start = time.time()

        # Gate 0: Security check
        safe, status, findings = self.security.check(question)
        if not safe:
            reason = findings[0] if findings else status
            self.audit.log_security("input", status, reason, question[:100])
            return {
                "answer": f"⛔ I can't help with that. Reason: {reason}",
                "status": "blocked",
                "agents": [],
                "latency": round(time.time() - start, 2),
            }

        if findings:  # PII detected — redact
            question = self.security.redact_pii(question)
            self.audit.log_security("input", "PII_REDACTED", str(findings), "")

        # Build enriched context from skills
        extra_context = ""

        if enable_web and self.skill_web:
            self.audit.log("skill_call", "web_search", question[:100])
            results = await web_search.search(question, max_results=4)
            if results:
                extra_context += web_search.format_results(results) + "\n\n"

        # Retrieve relevant memories
        memories = self.memory.recall(question, limit=5)
        mem_ctx = ""
        if memories:
            mem_lines = []
            for m in memories:
                mem_lines.append(f"• [relevance={m['relevance']}] {m['content'][:200]}")
            mem_ctx = "\n".join(mem_lines)

        # Store this question in short-term memory
        self.memory.add_message("user", question, session_id)

        # Run quantum engine
        self.audit.log("quantum_start", "engine", question[:100])
        result: QuantumResult = await self.engine.think(
            question=question,
            context=extra_context,
            memory_context=mem_ctx,
        )

        # Run optional code if reply contains a code block and code skill is on
        code_output = ""
        if enable_code and self.skill_code:
            import re
            code_match = re.search(r"```python\n(.*?)```", result.collapsed_answer, re.DOTALL)
            if code_match:
                code = code_match.group(1)
                run_result = code_runner.run_code(code)
                if run_result["status"] == "success" and run_result["output"]:
                    code_output = f"\n\n**Code Output:**\n```\n{run_result['output']}\n```"

        # Gate 3: Check output
        out_safe, out_status, out_findings = self.security.check_output(result.collapsed_answer)
        if not out_safe:
            self.audit.log_security("output", out_status, str(out_findings), "")
            result.collapsed_answer = "⛔ The generated response was blocked by the safety filter."

        final_answer = result.collapsed_answer + code_output

        # Store answer in memory
        self.memory.add_message("assistant", final_answer, session_id)
        self.memory.store(
            f"Q: {question[:150]}\nA: {final_answer[:400]}",
            tags=["conversation"],
            source="conversation",
        )

        # Learn from this interaction
        if result.critic_scores:
            score = result.critic_scores.get("overall", 0)
            if score > 0:
                self.memory.record_learning(
                    question=question[:100],
                    outcome="completed",
                    lesson=result.critic_scores.get("critique", "good response"),
                    score=score,
                )

        self.audit.log("quantum_complete", "engine",
                       f"agents={result.agents_used} refinements={result.refinement_count} latency={result.total_latency:.1f}s")

        return {
            "answer": final_answer,
            "status": "ok",
            "agents": result.agents_used,
            "critic_score": result.critic_scores.get("overall") if result.critic_scores else None,
            "refinements": result.refinement_count,
            "branches": len(result.branches),
            "latency": round(time.time() - start, 2),
        }

    def ask_sync(self, question: str, **kwargs) -> Dict[str, Any]:
        """Synchronous wrapper for use outside async contexts."""
        return asyncio.run(self.ask(question, **kwargs))

    # ──────────────────────────────────────────────
    #  System info
    # ──────────────────────────────────────────────

    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "version": self.VERSION,
            "memory": self.memory.stats(),
            "audit": self.audit.stats(),
            "router": self.router.stats(),
        }

    # ──────────────────────────────────────────────
    #  Skill / Extension loader (MANDATORY quarantine)
    # ──────────────────────────────────────────────

    def load_skill(self, skill_path: str, force: bool = False) -> Dict[str, Any]:
        """
        Install a new skill into QuantClaw — ALWAYS runs through the
        5-stage sandbox quarantine first.

        Returns a dict with:
          - installed (bool)
          - verdict (APPROVED / REJECTED / NEEDS_REVIEW)
          - message (human-readable outcome)
          - report (full security findings)
        """
        sandbox = SkillSandbox(
            skills_dir="skills",
            quarantine_dir="quarantine",
        )

        self.audit.log("skill_install_attempt", "sandbox", skill_path)

        report = sandbox.scan(skill_path)
        sandbox._print_report(report)

        if report.install_allowed and not force:
            ok, msg = sandbox.install(skill_path)
            self.audit.log(
                "skill_installed" if ok else "skill_install_failed",
                "sandbox",
                f"{skill_path} → {report.verdict}",
            )
            return {
                "installed": ok,
                "verdict": report.verdict,
                "message": msg,
                "report": report.as_dict(),
            }

        elif force:
            # Force-install bypasses quarantine — log this prominently
            self.audit.log("skill_force_install", "sandbox",
                           f"WARNING: force-installed {skill_path} bypassing quarantine")
            import shutil
            from pathlib import Path
            dest = Path("skills") / Path(skill_path).name
            shutil.copy2(skill_path, dest)
            return {
                "installed": True,
                "verdict": "FORCE_INSTALL",
                "message": f"⚠️ Force-installed {skill_path} — quarantine bypassed. This is logged.",
                "report": report.as_dict(),
            }

        else:
            self.audit.log("skill_rejected", "sandbox",
                           f"{skill_path} → {report.verdict}: {report.summary}")
            return {
                "installed": False,
                "verdict": report.verdict,
                "message": f"❌ Skill rejected: {report.summary}",
                "report": report.as_dict(),
            }
