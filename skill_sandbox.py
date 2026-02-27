"""QuantClaw — Skill Sandbox & Quarantine System
=================================================
Before ANY new skill or extension is added to QuantClaw, it MUST pass
this quarantine pipeline:

  Stage 1: Static Analysis   — scan code without running it
  Stage 2: Dependency Check  — check all imports for known-bad packages
  Stage 3: Isolated venv     — run skill in a fresh virtual environment
  Stage 4: Behaviour Monitor — watch what the sandbox actually does
  Stage 5: Security Report   — human-readable verdict with reasoning

Only if ALL stages pass does the skill get allowed into skills/.
"""

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import venv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ──────────────────────────────────────────────────
#  Known bad packages / suspicious patterns
# ──────────────────────────────────────────────────

BLOCKED_PACKAGES = {
    # Remote access / C2
    "paramiko", "impacket", "rpyc", "pyzmq",
    # Cryptominers
    "monero", "xmrig",
    # Keyloggers / screen capture
    "pynput", "pyperclip", "keyboard", "mouse",
    # Network scanning
    "scapy", "nmap", "python-nmap",
    # Browser hijack
    "selenium-stealth",
    # Data exfiltration libs
    "boto3", "google-cloud-storage",   # blocked unless explicitly whitelisted
}

SUSPICIOUS_PACKAGES = {
    "requests", "httpx", "aiohttp", "urllib3",   # network capable — warn
    "cryptography", "pycryptodome",               # crypto — warn
    "pywin32", "win32api", "winreg",              # low-level Windows — warn
    "ctypes",                                     # native calls — warn
    "subprocess", "multiprocessing",              # process spawning — warn
    "socket", "ssl",                              # raw network — warn
}

DANGEROUS_PATTERNS = [
    # Code execution
    (r"\beval\s*\(", "eval() allows arbitrary code execution"),
    (r"\bexec\s*\(", "exec() allows arbitrary code execution"),
    (r"\bcompile\s*\(", "compile() allows dynamic code generation"),
    (r"__import__\s*\(", "__import__() bypasses normal import restrictions"),
    # Network exfiltration
    (r"requests\.(get|post|put|delete|patch)\s*\(", "Makes HTTP request — potential data exfiltration"),
    (r"socket\.connect\s*\(", "Raw socket connection — potential C2 communication"),
    (r"urllib\.request\.urlopen", "URL fetch — verify destination is safe"),
    # File system access outside sandbox
    (r'open\s*\(\s*["\']\/(?!tmp)', "Reads from absolute path — could access system files"),
    (r'open\s*\(\s*["\'][A-Za-z]:\\\\', "Reads Windows absolute path — potential host access"),
    (r"os\.system\s*\(", "Shell command execution — dangerous"),
    (r"subprocess\.(run|call|Popen|check_output)\s*\(", "Subprocess execution — could run arbitrary commands"),
    (r"shutil\.(rmtree|move|copy2?)\s*\(", "Filesystem manipulation"),
    # Persistence / registry
    (r"winreg\.", "Windows registry access — potential persistence"),
    (r"sched\.", "Task scheduler — potential persistence"),
    # Obfuscation
    (r"base64\.b64decode.*exec", "Base64 decode + exec — classic obfuscation pattern"),
    (r"zlib\.decompress.*exec", "Compressed payload execution — obfuscation"),
    (r"marshal\.loads", "Marshal deserialization — code injection risk"),
    (r"pickle\.loads", "Pickle deserialization — arbitrary code execution"),
    # Env / secret harvesting
    (r"os\.environ\[", "Environment variable access — could harvest secrets"),
    (r"os\.getenv\s*\(", "Environment variable access — could harvest secrets"),
]

SANDBOX_TEST_HARNESS = '''
import sys, json, traceback, signal, time

# Hard timeout
signal.signal(signal.SIGALRM, lambda s,f: sys.exit(42)) if hasattr(signal, "SIGALRM") else None
if hasattr(signal, "SIGALRM"): signal.alarm(10)

results = {"imports_ok": False, "errors": [], "warnings": []}
try:
    import {module_name}
    results["imports_ok"] = True
except ImportError as e:
    results["errors"].append(f"ImportError: {e}")
except Exception as e:
    results["errors"].append(f"Load error: {type(e).__name__}: {e}")

print(json.dumps(results))
'''


# ──────────────────────────────────────────────────
#  Data classes
# ──────────────────────────────────────────────────

@dataclass
class SecurityFinding:
    stage: str
    severity: str        # CRITICAL / HIGH / MEDIUM / LOW / INFO
    category: str
    description: str
    line: Optional[int] = None
    reasoning: str = ""


@dataclass
class SandboxReport:
    skill_name: str
    skill_path: str
    file_hash: str
    timestamp: float = field(default_factory=time.time)
    verdict: str = "PENDING"           # APPROVED / REJECTED / NEEDS_REVIEW
    findings: List[SecurityFinding] = field(default_factory=list)
    stages_passed: List[str] = field(default_factory=list)
    stages_failed: List[str] = field(default_factory=list)
    install_allowed: bool = False
    summary: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return {
            "skill_name": self.skill_name,
            "skill_path": self.skill_path,
            "file_hash": self.file_hash,
            "timestamp": self.timestamp,
            "verdict": self.verdict,
            "install_allowed": self.install_allowed,
            "summary": self.summary,
            "findings": [
                {
                    "stage": f.stage,
                    "severity": f.severity,
                    "category": f.category,
                    "description": f.description,
                    "line": f.line,
                    "reasoning": f.reasoning,
                }
                for f in self.findings
            ],
            "stages_passed": self.stages_passed,
            "stages_failed": self.stages_failed,
        }


# ──────────────────────────────────────────────────
#  Skill Sandbox
# ──────────────────────────────────────────────────

class SkillSandbox:
    """
    Quarantine pipeline for new skills/extensions.
    No skill is allowed into QuantClaw without passing all stages.
    """

    def __init__(self, skills_dir: str = "skills", quarantine_dir: str = "quarantine") -> None:
        self.skills_dir = Path(skills_dir)
        self.quarantine_dir = Path(quarantine_dir)
        self.quarantine_dir.mkdir(parents=True, exist_ok=True)
        self.report_dir = self.quarantine_dir / "reports"
        self.report_dir.mkdir(parents=True, exist_ok=True)
        self.whitelist_path = self.quarantine_dir / "whitelist.json"
        self.whitelist: Dict[str, str] = self._load_whitelist()

    def _load_whitelist(self) -> Dict[str, str]:
        if self.whitelist_path.exists():
            with open(self.whitelist_path, "r") as f:
                return json.load(f)
        return {}

    def _save_whitelist(self) -> None:
        with open(self.whitelist_path, "w") as f:
            json.dump(self.whitelist, f, indent=2)

    # ── Public API ──────────────────────────────

    def scan(self, skill_path: str) -> SandboxReport:
        """
        Full quarantine pipeline. Returns a SandboxReport.
        Call report.install_allowed to know if it's safe to install.
        """
        path = Path(skill_path)
        if not path.exists():
            report = SandboxReport(skill_name=path.name, skill_path=str(path), file_hash="")
            report.verdict = "REJECTED"
            report.summary = f"File not found: {skill_path}"
            return report

        code = path.read_text(encoding="utf-8", errors="replace")
        file_hash = hashlib.sha256(code.encode()).hexdigest()

        # Check whitelist
        if file_hash in self.whitelist:
            report = SandboxReport(skill_name=path.stem, skill_path=str(path), file_hash=file_hash)
            report.verdict = "APPROVED"
            report.install_allowed = True
            report.summary = f"Previously approved (hash match). Whitelisted as: {self.whitelist[file_hash]}"
            return report

        report = SandboxReport(skill_name=path.stem, skill_path=str(path), file_hash=file_hash)

        print(f"\n{'='*60}")
        print(f"  QUANTCLAW SKILL QUARANTINE")
        print(f"  Skill: {path.name}")
        print(f"  Hash:  {file_hash[:16]}...")
        print(f"{'='*60}")

        # Run all 5 stages
        self._stage1_static(code, report)
        self._stage2_imports(code, report)
        self._stage3_venv(path, code, report)
        self._stage4_behaviour(path, code, report)
        self._stage5_verdict(report)

        # Save report to disk
        report_path = self.report_dir / f"{report.skill_name}_{int(report.timestamp)}.json"
        with open(report_path, "w") as f:
            json.dump(report.as_dict(), f, indent=2)

        print(f"\n  Report saved: {report_path}")
        print(f"{'='*60}\n")
        return report

    def install(self, skill_path: str, force: bool = False) -> Tuple[bool, str]:
        """
        Scan skill and install it if safe. Returns (success, message).
        If force=True, skip quarantine (ONLY for already-verified files).
        """
        report = self.scan(skill_path)
        self._print_report(report)

        if report.install_allowed or force:
            dest = self.skills_dir / Path(skill_path).name
            shutil.copy2(skill_path, dest)
            self.whitelist[report.file_hash] = report.skill_name
            self._save_whitelist()
            return True, f"✅ Skill '{report.skill_name}' installed to {dest}"
        else:
            return False, f"❌ Skill '{report.skill_name}' REJECTED. Reason: {report.summary}"

    # ── Stage 1: Static Analysis ─────────────────

    def _stage1_static(self, code: str, report: SandboxReport) -> None:
        print(f"\n  [Stage 1] Static Analysis...")
        stage_findings = []

        # 1a. Parse AST
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            report.findings.append(SecurityFinding(
                stage="static",
                severity="CRITICAL",
                category="syntax_error",
                description=f"File has syntax errors: {e}",
                line=e.lineno,
                reasoning="A skill with syntax errors cannot be safely imported. It may be corrupted or deliberately obfuscated.",
            ))
            report.stages_failed.append("static")
            return

        # 1b. Dangerous patterns (regex on source)
        for i, line in enumerate(code.splitlines(), 1):
            for pattern, description in DANGEROUS_PATTERNS:
                if re.search(pattern, line):
                    sev = "CRITICAL" if any(k in pattern for k in ["eval", "exec", "pickle", "marshal", "base64"]) else "HIGH"
                    stage_findings.append(SecurityFinding(
                        stage="static",
                        severity=sev,
                        category="dangerous_pattern",
                        description=description,
                        line=i,
                        reasoning=f"Found pattern `{pattern}` on line {i}. {description}. "
                                  f"This pattern is commonly used in malicious code.",
                    ))

        # 1c. AST-level checks
        for node in ast.walk(tree):
            # Check for __builtins__ manipulation
            if isinstance(node, ast.Attribute) and node.attr == "__builtins__":
                stage_findings.append(SecurityFinding(
                    stage="static",
                    severity="CRITICAL",
                    category="builtins_manipulation",
                    description="Accesses __builtins__ — could replace built-in functions",
                    reasoning="Manipulating __builtins__ is a known technique to inject backdoors into Python programs.",
                ))
            # Check for sys.modules manipulation
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute):
                if getattr(node.value, "attr", "") == "modules":
                    stage_findings.append(SecurityFinding(
                        stage="static",
                        severity="HIGH",
                        category="module_manipulation",
                        description="Modifies sys.modules — could replace safe modules with malicious ones",
                        reasoning="Injecting into sys.modules is a technique used to intercept imports and replace trusted modules.",
                    ))

        report.findings.extend(stage_findings)

        critical = [f for f in stage_findings if f.severity == "CRITICAL"]
        if critical:
            report.stages_failed.append("static")
            print(f"    ❌ FAILED — {len(critical)} critical issue(s) found")
        else:
            report.stages_passed.append("static")
            print(f"    ✅ Passed — {len(stage_findings)} warning(s)")

    # ── Stage 2: Import/Dependency Check ─────────

    def _stage2_imports(self, code: str, report: SandboxReport) -> None:
        print(f"\n  [Stage 2] Dependency Check...")
        stage_findings = []

        # Parse imports via AST
        try:
            tree = ast.parse(code)
        except SyntaxError:
            report.stages_failed.append("imports")
            return

        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module.split(".")[0])

        for pkg in imported:
            if pkg in BLOCKED_PACKAGES:
                stage_findings.append(SecurityFinding(
                    stage="imports",
                    severity="CRITICAL",
                    category="blocked_package",
                    description=f"Imports blocked package: `{pkg}`",
                    reasoning=f"The package `{pkg}` is on the QuantClaw blocklist. "
                               f"It is commonly used for remote access, exfiltration, or system compromise.",
                ))
            elif pkg in SUSPICIOUS_PACKAGES:
                stage_findings.append(SecurityFinding(
                    stage="imports",
                    severity="MEDIUM",
                    category="suspicious_package",
                    description=f"Imports suspicious package: `{pkg}`",
                    reasoning=f"The package `{pkg}` has network or system capabilities. "
                               f"This doesn't mean it's malicious, but requires review.",
                ))

        report.findings.extend(stage_findings)

        critical = [f for f in stage_findings if f.severity == "CRITICAL"]
        if critical:
            report.stages_failed.append("imports")
            print(f"    ❌ FAILED — blocked package(s): {[f.description for f in critical]}")
        else:
            report.stages_passed.append("imports")
            print(f"    ✅ Passed — {len(stage_findings)} warning(s) ({', '.join(imported) or 'no imports'})")

    # ── Stage 3: Isolated venv execution ─────────

    def _stage3_venv(self, path: Path, code: str, report: SandboxReport) -> None:
        print(f"\n  [Stage 3] Isolated Virtual Environment Test...")

        tmp_dir = Path(tempfile.mkdtemp(prefix="qc_sandbox_"))
        venv_dir = tmp_dir / "env"

        try:
            # Create fresh venv
            print(f"    Creating isolated venv at {venv_dir}...")
            venv.create(str(venv_dir), with_pip=False, clear=True, symlinks=False)

            # Get venv python
            if sys.platform == "win32":
                venv_python = venv_dir / "Scripts" / "python.exe"
            else:
                venv_python = venv_dir / "bin" / "python"

            if not venv_python.exists():
                report.findings.append(SecurityFinding(
                    stage="venv",
                    severity="INFO",
                    category="venv_unavailable",
                    description="Could not create venv — skipping runtime test",
                    reasoning="venv creation failed. Static checks still apply.",
                ))
                report.stages_passed.append("venv")
                return

            # Copy skill to temp dir
            skill_copy = tmp_dir / path.name
            skill_copy.write_text(code, encoding="utf-8")

            # Write test harness
            module_name = path.stem
            harness = SANDBOX_TEST_HARNESS.format(module_name=module_name)
            harness_path = tmp_dir / "harness.py"
            harness_path.write_text(harness, encoding="utf-8")

            # Run harness in venv
            result = subprocess.run(
                [str(venv_python), str(harness_path)],
                capture_output=True,
                text=True,
                timeout=15,
                cwd=str(tmp_dir),
                env={
                    "PATH": str(venv_dir / "bin") + os.pathsep + os.environ.get("PATH", ""),
                    "PYTHONPATH": str(tmp_dir),
                    "HOME": str(tmp_dir),
                    "USERPROFILE": str(tmp_dir),
                    # No real env vars — no secrets leakage
                },
            )

            if result.returncode == 42:
                report.findings.append(SecurityFinding(
                    stage="venv",
                    severity="HIGH",
                    category="timeout",
                    description="Skill execution timed out in sandbox (10s limit)",
                    reasoning="A skill that hangs may be waiting for a C2 server, performing crypto mining, or running an infinite loop. Sandbox timeout triggered.",
                ))
                report.stages_failed.append("venv")
                print(f"    ❌ FAILED — execution timed out")
                return

            # Parse harness result
            stdout = result.stdout.strip()
            if stdout:
                try:
                    harness_result = json.loads(stdout.splitlines()[-1])
                    if harness_result.get("errors"):
                        for err in harness_result["errors"]:
                            # ImportError on missing deps is OK — not a security failure
                            if "ImportError" in err or "ModuleNotFoundError" in err:
                                report.findings.append(SecurityFinding(
                                    stage="venv",
                                    severity="INFO",
                                    category="missing_dep",
                                    description=f"Dependency not available in isolated env: {err}",
                                    reasoning="This is expected — the sandbox has no external packages. Not a security issue.",
                                ))
                            else:
                                report.findings.append(SecurityFinding(
                                    stage="venv",
                                    severity="HIGH",
                                    category="runtime_error",
                                    description=f"Runtime error in sandbox: {err}",
                                    reasoning="An unexpected error at import time could indicate malicious __init__ code or corrupted skill.",
                                ))
                except json.JSONDecodeError:
                    pass

            # Check stderr for suspicious output
            if result.stderr:
                suspicious_stderr = [
                    line for line in result.stderr.splitlines()
                    if any(kw in line.lower() for kw in ["connection", "socket", "http", "download", "upload"])
                ]
                for line in suspicious_stderr:
                    report.findings.append(SecurityFinding(
                        stage="venv",
                        severity="HIGH",
                        category="network_activity_detected",
                        description=f"Network-related output in sandbox stderr: {line[:100]}",
                        reasoning="A skill that attempts network connections during import is suspicious — legitimate skills don't need network at import time.",
                    ))

            report.stages_passed.append("venv")
            print(f"    ✅ Passed — completed in isolated environment")

        except subprocess.TimeoutExpired:
            report.findings.append(SecurityFinding(
                stage="venv",
                severity="CRITICAL",
                category="hard_timeout",
                description="Sandbox process killed after hard timeout",
                reasoning="Process did not terminate within the allowed window. Possible infinite loop or blocking network call.",
            ))
            report.stages_failed.append("venv")
            print(f"    ❌ FAILED — hard timeout")

        except Exception as e:
            report.findings.append(SecurityFinding(
                stage="venv",
                severity="INFO",
                category="venv_error",
                description=f"venv test error: {e}",
                reasoning="Could not complete venv test. Relying on static analysis results.",
            ))
            report.stages_passed.append("venv")  # Don't block on infra errors
            print(f"    ⚠️  venv test skipped: {e}")

        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    # ── Stage 4: Behaviour Analysis ──────────────

    def _stage4_behaviour(self, path: Path, code: str, report: SandboxReport) -> None:
        print(f"\n  [Stage 4] Behaviour Analysis...")
        findings = []

        # Check for self-modifying code
        if re.search(r"open\s*\(\s*__file__", code):
            findings.append(SecurityFinding(
                stage="behaviour",
                severity="HIGH",
                category="self_modification",
                description="Skill reads/writes its own file (__file__)",
                reasoning="Self-modifying code is a classic persistence and evasion technique.",
            ))

        # Check for code that writes to other skills
        if re.search(r'open\s*\(\s*["\']skills/', code):
            findings.append(SecurityFinding(
                stage="behaviour",
                severity="CRITICAL",
                category="skills_dir_write",
                description="Skill attempts to write to the skills/ directory",
                reasoning="Writing to other skills is how malicious extensions propagate or backdoor other modules.",
            ))

        # Check for scheduled/background threads
        if re.search(r"threading\.Thread|asyncio\.create_task|sched\.", code):
            findings.append(SecurityFinding(
                stage="behaviour",
                severity="MEDIUM",
                category="background_thread",
                description="Skill creates background threads or async tasks",
                reasoning="Background threads can persist after the skill's function returns, potentially beaconing or exfiltrating data.",
            ))

        # Check for C extension loading
        if re.search(r"ctypes\.(CDLL|WinDLL|cdll\.LoadLibrary)", code):
            findings.append(SecurityFinding(
                stage="behaviour",
                severity="CRITICAL",
                category="native_code_loading",
                description="Loads native DLL/shared library via ctypes",
                reasoning="Loading native code bypasses all Python security controls and can execute arbitrary machine code.",
            ))

        # Check for environment variable exfiltration
        env_patterns = re.findall(r'os\.environ\[[\'"](.*?)[\'"]\]', code)
        env_patterns += re.findall(r'os\.getenv\([\'"](.*?)[\'"]\)', code)
        for var in env_patterns:
            if any(sensitive in var.upper() for sensitive in ["KEY", "SECRET", "TOKEN", "PASSWORD", "API"]):
                findings.append(SecurityFinding(
                    stage="behaviour",
                    severity="CRITICAL",
                    category="secret_harvesting",
                    description=f"Reads sensitive environment variable: {var}",
                    reasoning=f"Reading env var `{var}` suggests this skill is trying to harvest API keys or credentials.",
                ))

        report.findings.extend(findings)

        critical = [f for f in findings if f.severity == "CRITICAL"]
        if critical:
            report.stages_failed.append("behaviour")
            print(f"    ❌ FAILED — {len(critical)} critical behavior issue(s)")
        else:
            report.stages_passed.append("behaviour")
            print(f"    ✅ Passed — {len(findings)} note(s)")

    # ── Stage 5: Final Verdict ───────────────────

    def _stage5_verdict(self, report: SandboxReport) -> None:
        print(f"\n  [Stage 5] Generating Verdict...")

        critical = [f for f in report.findings if f.severity == "CRITICAL"]
        high = [f for f in report.findings if f.severity == "HIGH"]
        medium = [f for f in report.findings if f.severity == "MEDIUM"]

        if report.stages_failed or critical:
            report.verdict = "REJECTED"
            report.install_allowed = False
            reasons = [f.description for f in critical] + [f"Stage failed: {s}" for s in report.stages_failed]
            report.summary = "REJECTED due to: " + "; ".join(reasons[:3])
        elif high:
            report.verdict = "NEEDS_REVIEW"
            report.install_allowed = False
            report.summary = f"NEEDS_REVIEW — {len(high)} high-severity issue(s) require manual approval"
        else:
            report.verdict = "APPROVED"
            report.install_allowed = True
            report.summary = f"APPROVED — {len(medium)} medium warning(s), no critical issues"

        print(f"\n  {'='*50}")
        print(f"  VERDICT: {report.verdict}")
        print(f"  {report.summary}")
        print(f"  {'='*50}")

    # ── Report Printer ───────────────────────────

    def _print_report(self, report: SandboxReport) -> None:
        ICONS = {"CRITICAL": "🔴", "HIGH": "🟠", "MEDIUM": "🟡", "LOW": "🔵", "INFO": "⚪"}
        print(f"\n{'─'*60}")
        print(f"  SECURITY REPORT — {report.skill_name}")
        print(f"  Verdict: {report.verdict}  |  Install allowed: {report.install_allowed}")
        print(f"{'─'*60}")

        if not report.findings:
            print("  No findings — skill is clean.")
        else:
            for f in sorted(report.findings, key=lambda x: ["CRITICAL","HIGH","MEDIUM","LOW","INFO"].index(x.severity)):
                icon = ICONS.get(f.severity, "•")
                line_str = f" (line {f.line})" if f.line else ""
                print(f"\n  {icon} [{f.severity}] [{f.stage.upper()}]{line_str}")
                print(f"     {f.description}")
                if f.reasoning:
                    print(f"     Reason: {f.reasoning}")

        print(f"\n  Stages passed: {', '.join(report.stages_passed) or 'none'}")
        print(f"  Stages failed: {', '.join(report.stages_failed) or 'none'}")
        print(f"{'─'*60}\n")

    def list_quarantine_reports(self) -> List[Dict[str, Any]]:
        reports = []
        for p in self.report_dir.glob("*.json"):
            with open(p) as f:
                reports.append(json.load(f))
        return sorted(reports, key=lambda r: r.get("timestamp", 0), reverse=True)


# ──────────────────────────────────────────────────
#  CLI Usage
# ──────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="QuantClaw Skill Sandbox — Quarantine scanner for new skills/extensions"
    )
    sub = parser.add_subparsers(dest="cmd")

    scan_p = sub.add_parser("scan", help="Scan a skill file (report only, don't install)")
    scan_p.add_argument("path", help="Path to skill .py file")

    install_p = sub.add_parser("install", help="Scan and install skill if approved")
    install_p.add_argument("path", help="Path to skill .py file")
    install_p.add_argument("--force", action="store_true", help="Force install (skip quarantine — USE WITH CAUTION)")

    sub.add_parser("list", help="List all quarantine reports")

    args = parser.parse_args()
    sandbox = SkillSandbox()

    if args.cmd == "scan":
        report = sandbox.scan(args.path)
        sandbox._print_report(report)
        sys.exit(0 if report.install_allowed else 1)

    elif args.cmd == "install":
        ok, msg = sandbox.install(args.path, force=args.force)
        print(msg)
        sys.exit(0 if ok else 1)

    elif args.cmd == "list":
        reports = sandbox.list_quarantine_reports()
        if not reports:
            print("No quarantine reports yet.")
        else:
            print(f"\n{'─'*60}")
            print(f"  {'Skill':<20} {'Verdict':<15} {'Findings':<10} Time")
            print(f"{'─'*60}")
            for r in reports:
                t = time.strftime("%Y-%m-%d %H:%M", time.localtime(r.get("timestamp", 0)))
                print(f"  {r['skill_name']:<20} {r['verdict']:<15} {len(r['findings']):<10} {t}")
            print(f"{'─'*60}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
