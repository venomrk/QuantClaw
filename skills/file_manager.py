"""QuantClaw Skill — File Manager
Sandboxed file read/write within allowed workspace only.
"""

import os
from typing import Dict, List, Optional


class FileManager:
    """Sandboxed file operations restricted to workspace directory."""

    def __init__(self, workspace: str = "./workspace") -> None:
        self.workspace = os.path.abspath(workspace)
        os.makedirs(self.workspace, exist_ok=True)

    def _resolve(self, path: str) -> Optional[str]:
        """Resolve path and check it's within workspace."""
        resolved = os.path.abspath(os.path.join(self.workspace, path))
        if not resolved.startswith(self.workspace):
            return None
        return resolved

    def read(self, path: str, max_bytes: int = 8192) -> Dict[str, str]:
        resolved = self._resolve(path)
        if not resolved:
            return {"status": "blocked", "error": "Path outside workspace"}
        if not os.path.isfile(resolved):
            return {"status": "error", "error": "File not found"}
        try:
            with open(resolved, "r", encoding="utf-8", errors="replace") as f:
                content = f.read(max_bytes)
            return {"status": "ok", "content": content, "path": resolved}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    def write(self, path: str, content: str) -> Dict[str, str]:
        resolved = self._resolve(path)
        if not resolved:
            return {"status": "blocked", "error": "Path outside workspace"}
        try:
            os.makedirs(os.path.dirname(resolved), exist_ok=True)
            with open(resolved, "w", encoding="utf-8") as f:
                f.write(content)
            return {"status": "ok", "path": resolved, "bytes": len(content.encode())}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    def list_dir(self, path: str = ".") -> Dict[str, any]:
        resolved = self._resolve(path)
        if not resolved:
            return {"status": "blocked", "error": "Path outside workspace"}
        if not os.path.isdir(resolved):
            return {"status": "error", "error": "Not a directory"}
        try:
            entries = []
            for name in sorted(os.listdir(resolved)):
                full = os.path.join(resolved, name)
                entries.append({
                    "name": name,
                    "type": "dir" if os.path.isdir(full) else "file",
                    "size": os.path.getsize(full) if os.path.isfile(full) else 0,
                })
            return {"status": "ok", "entries": entries}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    def search(self, pattern: str, path: str = ".") -> List[str]:
        """Simple filename search within workspace."""
        resolved = self._resolve(path)
        if not resolved:
            return []
        matches = []
        pattern_lower = pattern.lower()
        for root, dirs, files in os.walk(resolved):
            for f in files:
                if pattern_lower in f.lower():
                    rel = os.path.relpath(os.path.join(root, f), self.workspace)
                    matches.append(rel)
            if len(matches) >= 50:
                break
        return matches
