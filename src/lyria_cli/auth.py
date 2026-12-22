"""API key resolution reusing Nano Banana MCP config when env vars are unset."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MCP_CONFIG = Path.home() / ".gemini" / "config" / "mcp_config.json"


@dataclass(frozen=True)
class ApiKeyResolution:
    api_key: str
    source: str
    nanobanana_monthly_budget_usd: float | None = None


def resolve_api_key(
    mcp_config_path: Path | None = None,
) -> ApiKeyResolution:
    """Resolve Gemini API key in priority order without copying secrets.

    1. LYRIA_API_KEY environment variable
    2. GEMINI_API_KEY environment variable
    3. ~/.gemini/config/mcp_config.json -> mcpServers.nanobanana.env.GEMINI_API_KEY
       (or any other MCP server entry providing GEMINI_API_KEY)
    """
    mcp_path = mcp_config_path or DEFAULT_MCP_CONFIG
    nb_budget = _read_nanobanana_budget(mcp_path)

    for env_name in ("LYRIA_API_KEY", "GEMINI_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return ApiKeyResolution(
                api_key=val,
                source=f"env:{env_name}",
                nanobanana_monthly_budget_usd=nb_budget,
            )

    if mcp_path.is_file():
        try:
            data = json.loads(mcp_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Failed to read MCP config at {mcp_path}: {exc}"
            ) from exc

        servers = data.get("mcpServers", {})
        if isinstance(servers, dict):
            # Prefer nanobanana first
            ordered_names = ["nanobanana"] + [
                k for k in servers.keys() if k != "nanobanana"
            ]
            for name in ordered_names:
                cfg = servers.get(name)
                if not isinstance(cfg, dict):
                    continue
                env = cfg.get("env")
                if not isinstance(env, dict):
                    continue
                key = str(env.get("GEMINI_API_KEY", "")).strip()
                if key:
                    return ApiKeyResolution(
                        api_key=key,
                        source=f"{mcp_path} (mcpServers.{name}.env.GEMINI_API_KEY)",
                        nanobanana_monthly_budget_usd=nb_budget,
                    )

    raise RuntimeError(
        "No Gemini API key found. Set GEMINI_API_KEY (or LYRIA_API_KEY), "
        f"or configure mcpServers.nanobanana.env.GEMINI_API_KEY in {mcp_path}."
    )


def _read_nanobanana_budget(mcp_path: Path) -> float | None:
    if not mcp_path.is_file():
        return None
    try:
        data = json.loads(mcp_path.read_text(encoding="utf-8"))
        raw = (
            data.get("mcpServers", {})
            .get("nanobanana", {})
            .get("env", {})
            .get("NANOBANANA_MONTHLY_BUDGET_USD")
        )
        if raw is not None and str(raw).strip():
            return float(raw)
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return None
    return None
