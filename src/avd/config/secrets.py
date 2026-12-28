"""Secret management: environment first, optional strict-permission local store.

Secrets are never written to project JSON, logs, or error messages.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


class SecretStore:
    """Resolve backend credentials without leaking them."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else Path.home() / ".avd" / "secrets.json"

    def get(self, key: str, env_var: str | None = None) -> str | None:
        """Return secret or None. Env var takes precedence."""
        name = env_var or f"AVD_{key.upper()}"
        value = os.environ.get(name)
        if value:
            return value
        if not self.path.exists():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        secret = data.get(key)
        return str(secret) if isinstance(secret, str) and secret else None

    def require(self, key: str, env_var: str | None = None) -> str:
        value = self.get(key, env_var)
        if not value:
            raise RuntimeError(f"缺少密钥 {key!r}（请设置环境变量或写入 {self.path}）")
        return value

    def set(self, key: str, value: str) -> Path:
        """Persist a secret with 0600 permissions."""
        if not value:
            raise ValueError("密钥不能为空")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data: dict[str, str] = {}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = {k: str(v) for k, v in loaded.items()}
            except (OSError, json.JSONDecodeError):
                pass
        data[key] = value
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.chmod(self.path, 0o600)
        return self.path

    def delete(self, key: str) -> bool:
        if not self.path.exists():
            return False
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        if key not in data:
            return False
        del data[key]
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.chmod(self.path, 0o600)
        return True

    def keys(self) -> list[str]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return sorted(str(k) for k in data if isinstance(data, dict))

    def mask(self, key: str) -> str:
        """Return a safe, non-reversible display form."""
        value = self.get(key)
        if not value:
            return "<unset>"
        return f"<set:{len(value)}chars>"
