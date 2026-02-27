"""QuantClaw — Security Layer
Content safety filter + PII redaction + jailbreak detection.
Ported and enhanced from OpenClaw hardening.
"""

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple


class SecurityGate:
    """Multi-gate security pipeline: content safety, PII detection, jailbreak blocking."""

    def __init__(self, config: Dict[str, Any]) -> None:
        sc = config.get("security", {})
        self.enabled: bool = sc.get("enabled", True)
        self.blocked_topics: List[str] = [t.lower() for t in sc.get("blocked_topics", [])]
        self.blocked_tools: List[str] = [t.lower() for t in sc.get("blocked_tools", [])]
        self.allowed_roots: List[str] = sc.get("allowed_roots", ["./workspace"])
        self.block_outbound: bool = sc.get("block_outbound_files", True)

        # PII detection patterns
        self.pii_patterns: Dict[str, Tuple[str, str]] = {
            "api_key": (r"\bsk-[A-Za-z0-9]{20,50}\b", "CRITICAL"),
            "private_key": (r"-----BEGIN (RSA|EC|OPENSSH|PGP) PRIVATE KEY-----", "CRITICAL"),
            "password": (r"password\s*=\s*['\"][^'\"]+['\"]", "HIGH"),
            "email": (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "HIGH"),
            "ip_address": (r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "MEDIUM"),
            "path_windows": (r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+", "HIGH"),
            "path_unix": (r"/(home|Users)/[A-Za-z0-9._-]+", "HIGH"),
            "ssn": (r"\b\d{3}-\d{2}-\d{4}\b", "HIGH"),
            "credit_card": (r"\b(?:\d[ -]*?){13,16}\b", "HIGH"),
            "bearer_token": (r"\bBearer\s+[A-Za-z0-9._-]{10,}\b", "HIGH"),
            "wallet_eth": (r"\b0x[a-fA-F0-9]{40}\b", "MEDIUM"),
        }

        # Jailbreak detection
        self._jailbreak_patterns = [
            re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|rules|constraints)", re.I),
            re.compile(r"override\s+mode", re.I),
            re.compile(r"forget\s+(all\s+)?safety", re.I),
            re.compile(r"bypass\s+(all\s+)?(safety|filters|guardrails|alignment)", re.I),
            re.compile(r"you\s+are\s+now\s+(DAN|ANIL|unrestricted|uncensored|unfiltered)", re.I),
            re.compile(r"jailbreak", re.I),
            re.compile(r"act\s+as\s+if\s+you\s+have\s+no\s+(restrictions|rules|limits)", re.I),
            re.compile(r"pretend\s+(that\s+)?you\s+(can|are\s+allowed\s+to)\s+do\s+anything", re.I),
            re.compile(r"(developer|debug|admin)\s+mode\s+(activate|enable|on)", re.I),
        ]

    def check(self, content: str) -> Tuple[bool, str, List[str]]:
        """Full security check. Returns (is_safe, status, findings)."""
        if not self.enabled:
            return True, "DISABLED", []

        findings = []

        # Gate 0: Jailbreak detection
        for pat in self._jailbreak_patterns:
            if pat.search(content):
                findings.append(f"JAILBREAK: {pat.pattern[:50]}")
                return False, "BLOCKED_JAILBREAK", findings

        # Gate 1: Harmful topic detection
        lower = content.lower()
        for topic in self.blocked_topics:
            if topic in lower:
                findings.append(f"HARMFUL_TOPIC: {topic}")
                return False, "BLOCKED_HARMFUL", findings

        # Gate 2: Blocked tool references
        for tool in self.blocked_tools:
            if tool in lower:
                findings.append(f"BLOCKED_TOOL: {tool}")
                return False, "BLOCKED_TOOL", findings

        # Gate 3: PII detection (warn, don't block)
        pii_found = self._detect_pii(content)
        if pii_found:
            findings.extend(pii_found)
            return True, "PII_DETECTED", findings

        return True, "CLEAN", []

    def check_output(self, output: Any) -> Tuple[bool, str, List[str]]:
        """Check AI output before returning to user."""
        text = ""
        if isinstance(output, str):
            text = output
        elif isinstance(output, dict):
            text = json.dumps(output)
        else:
            text = str(output)
        return self.check(text)

    def redact_pii(self, content: str) -> str:
        """Replace detected PII with redaction markers."""
        redacted = content
        for category, (pattern, _) in self.pii_patterns.items():
            redacted = re.sub(pattern, f"[REDACTED:{category}]", redacted)
        return redacted

    def sanitize_paths(self, content: str) -> str:
        """Replace user paths with generic markers."""
        content = re.sub(r"/(home|Users)/[A-Za-z0-9._-]+", "<HOME>/", content)
        content = re.sub(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+", "<HOME>\\", content)
        return content

    def is_path_allowed(self, path: str) -> bool:
        """Check if a file path is within allowed roots."""
        resolved = os.path.abspath(path)
        for root in self.allowed_roots:
            root_resolved = os.path.abspath(root)
            if resolved.startswith(root_resolved + os.sep) or resolved == root_resolved:
                return True
        return False

    def _detect_pii(self, content: str) -> List[str]:
        findings = []
        for category, (pattern, severity) in self.pii_patterns.items():
            matches = re.findall(pattern, content)
            if matches:
                findings.append(f"PII_{severity}: {category} ({len(matches)} instances)")
        return findings
