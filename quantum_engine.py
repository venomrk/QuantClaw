"""QuantClaw — Quantum Reasoning Engine
Parallel multi-model reasoning with specialist agents, collapse, and self-critique.
"""

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from model_router import ModelRouter
from self_critic import SelfCritic


# ──────────────────────────────────────────────────
#  Specialist Agent Definitions (Kimi-style)
# ──────────────────────────────────────────────────

AGENTS: Dict[str, Dict[str, str]] = {
    "researcher": {
        "name": "Nova",
        "role": "Deep Research Analyst",
        "system": (
            "You are Nova, a deep research analyst. Your strength is thorough investigation, "
            "finding multiple perspectives, citing evidence, and providing comprehensive analysis. "
            "You think step-by-step, consider edge cases, and never make claims without reasoning. "
            "Structure your answers with clear sections and bullet points."
        ),
    },
    "coder": {
        "name": "Volt",
        "role": "Senior Software Engineer",
        "system": (
            "You are Volt, a senior software engineer with 15 years of experience. "
            "You write clean, production-ready code with proper error handling. "
            "You explain architecture decisions, suggest best practices, and always "
            "consider security, performance, and maintainability. Show code with comments."
        ),
    },
    "analyst": {
        "name": "Apex",
        "role": "Data & Logic Analyst",
        "system": (
            "You are Apex, a data and logic analyst. You excel at breaking down complex problems "
            "into logical steps, finding patterns in data, and producing clear conclusions. "
            "You use mathematical reasoning, statistical thinking, and structured argumentation. "
            "Always show your reasoning chain."
        ),
    },
    "creative": {
        "name": "Muse",
        "role": "Creative Strategist",
        "system": (
            "You are Muse, a creative strategist. You think outside the box, generate "
            "innovative solutions, and connect ideas across domains. You produce compelling "
            "narratives, unique angles, and solutions others wouldn't consider. "
            "Balance creativity with practicality."
        ),
    },
    "security": {
        "name": "Shield",
        "role": "Security & Risk Analyst",
        "system": (
            "You are Shield, a security and risk analyst. You evaluate threats, identify "
            "vulnerabilities, assess risks, and recommend defensive strategies. "
            "You think about edge cases, attack vectors, and failure modes. "
            "Always prioritize user safety and data privacy."
        ),
    },
    "planner": {
        "name": "Architect",
        "role": "Strategic Planner",
        "system": (
            "You are Architect, a strategic planner. You break complex goals into actionable "
            "phases, identify dependencies, estimate effort, and create execution roadmaps. "
            "You think about order of operations, risk mitigation, and resource optimization. "
            "Produce structured plans with clear milestones."
        ),
    },
}

# ──────────────────────────────────────────────────
#  Brain Agent — Coordinates Specialists
# ──────────────────────────────────────────────────

BRAIN_SYSTEM = (
    "You are the QuantClaw Brain — a meta-intelligence that coordinates specialist agents. "
    "You receive multiple responses from different specialists and synthesize the BEST answer. "
    "Your job:\n"
    "1. Identify which specialist(s) gave the strongest reasoning\n"
    "2. Merge the best insights from each into one coherent response\n"
    "3. Remove redundancy and contradictions\n"
    "4. Add any missing context\n"
    "5. Produce a response that is BETTER than any individual specialist\n\n"
    "The final response should feel like it came from one brilliant mind, not a committee."
)

COLLAPSE_PROMPT = """You are the QuantClaw Brain. Multiple specialist agents answered the same question.
Your job: synthesize the BEST possible answer by merging the strongest insights from each.

ORIGINAL QUESTION:
{question}

{agent_responses}

INSTRUCTIONS:
1. Identify which specialist(s) had the strongest reasoning
2. Merge the best parts into ONE coherent, comprehensive response
3. Remove any redundancy or contradictions
4. The final answer should be BETTER than any individual response
5. Do NOT mention the specialists or that multiple agents were used — present as one unified answer

YOUR SYNTHESIZED ANSWER:"""

ROUTER_PROMPT = """Analyze this user request and determine which specialist agents should handle it.

USER REQUEST: {question}

AVAILABLE SPECIALISTS:
- researcher: Deep research, investigation, evidence-based analysis
- coder: Software engineering, code, debugging, architecture
- analyst: Data analysis, logic, math, structured problem-solving
- creative: Innovation, brainstorming, strategy, unique solutions
- security: Risk assessment, threat analysis, privacy, safety
- planner: Project planning, roadmaps, task breakdown, dependencies

Select 2-4 specialists that are most relevant. Respond ONLY with a JSON array:
["specialist1", "specialist2", ...]"""


@dataclass
class QuantumResult:
    question: str
    branches: List[Dict[str, Any]] = field(default_factory=list)
    collapsed_answer: str = ""
    critic_scores: Optional[Dict[str, Any]] = None
    refinement_count: int = 0
    agents_used: List[str] = field(default_factory=list)
    total_latency: float = 0.0
    depth: int = 0


class QuantumEngine:
    """Parallel multi-model reasoning with specialist agents."""

    def __init__(self, config: Dict[str, Any], router: ModelRouter) -> None:
        qc = config.get("quantum", {})
        self.branch_count: int = qc.get("branch_count", 3)
        self.max_depth: int = qc.get("max_depth", 3)
        self.collapse_strategy: str = qc.get("collapse_strategy", "judge")

        self.router = router
        self.critic = SelfCritic(
            threshold=qc.get("critic_threshold", 6.5),
            max_retries=qc.get("critic_max_retries", 2),
        )
        self.config = config

    async def think(
        self,
        question: str,
        context: str = "",
        memory_context: str = "",
        depth: int = 0,
    ) -> QuantumResult:
        """Main quantum reasoning pipeline."""
        start = time.time()
        result = QuantumResult(question=question, depth=depth)

        # Step 1: Route to specialist agents
        agents = await self._select_agents(question)
        result.agents_used = agents

        # Step 2: Branch — query multiple models with specialist personas
        branches = await self._branch(question, agents, context, memory_context)
        result.branches = branches

        # Filter out errors
        valid_branches = [b for b in branches if "content" in b and not b.get("error")]
        if not valid_branches:
            result.collapsed_answer = "I encountered errors from all models. Please try again."
            result.total_latency = time.time() - start
            return result

        # Step 3: Collapse — synthesize best answer
        if len(valid_branches) == 1:
            result.collapsed_answer = valid_branches[0]["content"]
        else:
            result.collapsed_answer = await self._collapse(question, valid_branches)

        # Step 4: Self-critique
        if depth < self.max_depth:
            critic_result = await self._critique(question, result.collapsed_answer)
            result.critic_scores = critic_result

            if self.critic.needs_refinement(critic_result):
                # Re-branch with refinement context
                refinement_prompt = self.critic.build_refinement_prompt(
                    question, result.collapsed_answer, critic_result
                )
                refined = await self.think(
                    refinement_prompt,
                    context=f"Previous answer scored {critic_result.get('overall', '?')}/10",
                    memory_context=memory_context,
                    depth=depth + 1,
                )
                result.collapsed_answer = refined.collapsed_answer
                result.refinement_count = refined.refinement_count + 1
                result.critic_scores = refined.critic_scores

        result.total_latency = time.time() - start
        return result

    async def _select_agents(self, question: str) -> List[str]:
        """Use LLM to select which specialist agents to activate."""
        prompt = ROUTER_PROMPT.format(question=question)
        models = self.router.get_available_models(1)
        if not models:
            return ["researcher", "analyst"]

        response = await self.router.call_model(
            models[0],
            [{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=100,
        )

        if "error" in response:
            return ["researcher", "analyst"]

        content = response.get("content", "")
        try:
            # Try to parse JSON array
            import re
            match = re.search(r'\[.*?\]', content, re.DOTALL)
            if match:
                agents = json.loads(match.group())
                valid = [a for a in agents if a in AGENTS]
                return valid if valid else ["researcher", "analyst"]
        except (json.JSONDecodeError, ValueError):
            pass

        # Fallback: keyword matching
        lower = question.lower()
        selected = []
        if any(w in lower for w in ["code", "program", "function", "bug", "debug", "build", "implement"]):
            selected.append("coder")
        if any(w in lower for w in ["research", "explain", "what is", "how does", "why"]):
            selected.append("researcher")
        if any(w in lower for w in ["data", "analyze", "calculate", "math", "logic", "number"]):
            selected.append("analyst")
        if any(w in lower for w in ["creative", "idea", "brainstorm", "design", "innovate", "strategy"]):
            selected.append("creative")
        if any(w in lower for w in ["security", "risk", "threat", "safe", "protect", "vulnerability"]):
            selected.append("security")
        if any(w in lower for w in ["plan", "roadmap", "steps", "breakdown", "project", "milestone"]):
            selected.append("planner")

        return selected if selected else ["researcher", "analyst"]

    async def _branch(
        self,
        question: str,
        agents: List[str],
        context: str = "",
        memory_context: str = "",
    ) -> List[Dict[str, Any]]:
        """Send question to multiple models with specialist personas in parallel."""
        models = self.router.get_available_models(min(len(agents), self.branch_count))

        # Build specialist prompts
        tasks = []
        for i, agent_key in enumerate(agents):
            agent = AGENTS.get(agent_key, AGENTS["researcher"])
            model = models[i % len(models)]

            messages = [{"role": "system", "content": agent["system"]}]
            if memory_context:
                messages.append({"role": "system", "content": f"RELEVANT MEMORIES:\n{memory_context}"})
            if context:
                messages.append({"role": "system", "content": f"CONTEXT:\n{context}"})
            messages.append({"role": "user", "content": question})

            tasks.append(self._call_with_tag(model, messages, agent_key, agent["name"]))

        results = await asyncio.gather(*tasks, return_exceptions=True)

        branches = []
        for r in results:
            if isinstance(r, Exception):
                branches.append({"error": str(r), "agent": "unknown"})
            else:
                branches.append(r)

        return branches

    async def _call_with_tag(
        self, model: str, messages: List[Dict[str, str]], agent_key: str, agent_name: str
    ) -> Dict[str, Any]:
        """Call a model and tag the result with agent info."""
        result = await self.router.call_model(model, messages)
        result["agent"] = agent_key
        result["agent_name"] = agent_name
        return result

    async def _collapse(self, question: str, branches: List[Dict[str, Any]]) -> str:
        """Synthesize multiple specialist responses into one answer."""
        # Build the agent responses section
        response_sections = []
        for branch in branches:
            agent_name = branch.get("agent_name", "Agent")
            agent_key = branch.get("agent", "unknown")
            content = branch.get("content", "")
            role = AGENTS.get(agent_key, {}).get("role", "Specialist")
            response_sections.append(f"--- {agent_name} ({role}) ---\n{content}")

        agent_responses = "\n\n".join(response_sections)
        prompt = COLLAPSE_PROMPT.format(question=question, agent_responses=agent_responses)

        models = self.router.get_available_models(1)
        if not models:
            # Fallback: return the longest response
            return max(branches, key=lambda b: len(b.get("content", "")))["content"]

        result = await self.router.call_model(
            models[0],
            [
                {"role": "system", "content": BRAIN_SYSTEM},
                {"role": "user", "content": prompt},
            ],
            temperature=0.4,
            max_tokens=3000,
        )

        if "error" in result:
            return max(branches, key=lambda b: len(b.get("content", "")))["content"]

        return result.get("content", "")

    async def _critique(self, question: str, answer: str) -> Dict[str, Any]:
        """Have the critic evaluate the answer quality."""
        prompt = self.critic.build_critic_prompt(question, answer)

        models = self.router.get_available_models(1)
        if not models:
            return {"overall": 8.0, "critique": "No critic model available"}

        result = await self.router.call_model(
            models[0],
            [{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=500,
            json_mode=True,
        )

        if "error" in result:
            return {"overall": 7.0, "critique": "Critic unavailable"}

        return self.critic.parse_critic_score(result.get("content", ""))
