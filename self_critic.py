"""QuantClaw — Self-Critic
Scores AI responses and triggers re-generation if quality is low.
"""

from typing import Any, Dict, List, Tuple


CRITIC_PROMPT = """You are a strict quality judge. Score the following AI response on a scale of 1-10.

ORIGINAL QUESTION:
{question}

AI RESPONSE TO JUDGE:
{response}

Score on these 4 dimensions (1-10 each):
1. LOGICAL COHERENCE — Is the reasoning sound and well-structured?
2. FACTUAL DENSITY — Does it contain specific, useful information (not vague platitudes)?
3. COMPLETENESS — Does it fully address the question?
4. RELEVANCE — Is every part of the response relevant to the question?

Respond in this exact JSON format:
{{
    "logic": <score>,
    "facts": <score>,
    "completeness": <score>,
    "relevance": <score>,
    "overall": <average>,
    "critique": "<one sentence explaining the main weakness>",
    "improvement_hint": "<one sentence on how to improve>"
}}"""


REFINEMENT_PROMPT = """You previously answered a question but the answer was not strong enough.

ORIGINAL QUESTION:
{question}

YOUR PREVIOUS ANSWER:
{previous_answer}

CRITIC FEEDBACK:
Score: {score}/10
Weakness: {critique}
Improvement hint: {improvement_hint}

Now provide an IMPROVED answer that addresses the critique. Be more specific, logical, and complete."""


class SelfCritic:
    """Evaluates AI responses and produces refinement prompts when quality is low."""

    def __init__(self, threshold: float = 6.5, max_retries: int = 2) -> None:
        self.threshold = threshold
        self.max_retries = max_retries

    def build_critic_prompt(self, question: str, response: str) -> str:
        return CRITIC_PROMPT.format(question=question, response=response)

    def parse_critic_score(self, critic_output: str) -> Dict[str, Any]:
        """Parse the critic's JSON response, with fallback for non-JSON."""
        import json
        import re

        # Try direct JSON parse
        try:
            return json.loads(critic_output)
        except json.JSONDecodeError:
            pass

        # Try extracting JSON from markdown code block
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", critic_output, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                pass

        # Fallback: extract numbers
        numbers = re.findall(r"(\d+(?:\.\d+)?)", critic_output)
        if len(numbers) >= 4:
            scores = [float(n) for n in numbers[:4]]
            return {
                "logic": scores[0],
                "facts": scores[1],
                "completeness": scores[2],
                "relevance": scores[3],
                "overall": sum(scores) / 4,
                "critique": "Could not parse detailed critique",
                "improvement_hint": "Try to be more specific",
            }

        # Ultimate fallback
        return {
            "logic": 5, "facts": 5, "completeness": 5, "relevance": 5,
            "overall": 5.0,
            "critique": "Critic output unparseable",
            "improvement_hint": "Provide more detail",
        }

    def needs_refinement(self, scores: Dict[str, Any]) -> bool:
        overall = scores.get("overall", 0)
        return overall < self.threshold

    def build_refinement_prompt(
        self, question: str, previous_answer: str, scores: Dict[str, Any]
    ) -> str:
        return REFINEMENT_PROMPT.format(
            question=question,
            previous_answer=previous_answer,
            score=scores.get("overall", "?"),
            critique=scores.get("critique", "No details"),
            improvement_hint=scores.get("improvement_hint", "Be more specific"),
        )
