"""API key and local config resolution for lyria-cli."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_ENV_FILE = Path.home() / ".config" / "lyria-cli" / ".env"


@dataclass(frozen=True)
class ApiKeyResolution:
    api_key: str
    source: str


def get_env_file_path() -> Path:
    override = os.environ.get("LYRIA_ENV_FILE", "").strip()
    if override:
        return Path(override).expanduser()
    return DEFAULT_ENV_FILE


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE .env file without external dependencies."""
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def resolve_api_key(env_file_path: Path | None = None) -> ApiKeyResolution:
    """Resolve Gemini API key in priority order.

    1. LYRIA_API_KEY environment variable
    2. GEMINI_API_KEY environment variable
    3. ~/.config/lyria-cli/.env (LYRIA_API_KEY or GEMINI_API_KEY)
    """
    for env_name in ("LYRIA_API_KEY", "GEMINI_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return ApiKeyResolution(api_key=val, source=f"env:{env_name}")

    env_path = env_file_path or get_env_file_path()
    file_vars = parse_env_file(env_path)
    for key_name in ("LYRIA_API_KEY", "GEMINI_API_KEY"):
        val = file_vars.get(key_name, "").strip()
        if val:
            return ApiKeyResolution(api_key=val, source=f"{env_path} ({key_name})")

    raise RuntimeError(
        "No Gemini API key found. Set GEMINI_API_KEY (or LYRIA_API_KEY) in your "
        f"environment, or add GEMINI_API_KEY=... to {env_path}."
    )
