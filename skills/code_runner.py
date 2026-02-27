"""QuantClaw Skill — Code Runner
Sandboxed Python code execution with timeout and restricted imports.
"""

import io
import os
import sys
import subprocess
import tempfile
from typing import Dict


BLOCKED_IMPORTS = {
    "socket", "http.server", "smtplib", "ftplib", "telnetlib",
    "ctypes", "subprocess", "shutil", "win32api", "winreg",
    "paramiko", "fabric", "requests", "urllib", "aiohttp",
}

BLOCKED_FUNCTIONS = {
    "exec(", "eval(", "compile(", "__import__(",
    "os.system(", "os.popen(", "os.exec",
    "subprocess.call(", "subprocess.run(", "subprocess.Popen(",
    "open('/etc", "open('C:\\\\Windows",
}


def validate_code(code: str) -> tuple[bool, str]:
    """Check code for dangerous patterns before execution."""
    for imp in BLOCKED_IMPORTS:
        if f"import {imp}" in code or f"from {imp}" in code:
            return False, f"Blocked import: {imp}"

    for func in BLOCKED_FUNCTIONS:
        if func in code:
            return False, f"Blocked function: {func}"

    return True, "OK"


def run_code(code: str, timeout: int = 10) -> Dict[str, str]:
    """Execute Python code in a sandboxed subprocess."""
    safe, reason = validate_code(code)
    if not safe:
        return {"status": "blocked", "output": "", "error": reason}

    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write(code)
            tmp_path = f.name

        result = subprocess.run(
            [sys.executable, tmp_path],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=tempfile.gettempdir(),
            env={
                "PATH": os.environ.get("PATH", ""),
                "PYTHONPATH": "",
                "HOME": tempfile.gettempdir(),
                "USERPROFILE": tempfile.gettempdir(),
            },
        )

        return {
            "status": "success" if result.returncode == 0 else "error",
            "output": result.stdout[:3000],
            "error": result.stderr[:1000],
        }

    except subprocess.TimeoutExpired:
        return {"status": "timeout", "output": "", "error": f"Execution timed out after {timeout}s"}
    except Exception as e:
        return {"status": "error", "output": "", "error": str(e)}
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass
