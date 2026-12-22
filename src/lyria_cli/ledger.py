"""Persistent local JSONL ledger for Lyria API spend and interaction history."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from .auth import get_env_file_path, parse_env_file

DEFAULT_LEDGER_PATH = Path.home() / ".config" / "lyria-cli" / "ledger.jsonl"


@dataclass
class LedgerEntry:
    timestamp: str
    action: str  # "generate" or "edit"
    model: str
    cost_usd: float
    charged: bool
    interaction_id: str | None
    previous_interaction_id: str | None
    audio_format: str
    output_path: str | None
    lyrics_path: str | None
    audio_bytes: int
    prompt: str
    error: str | None = None


@dataclass
class CostSummary:
    today_usd: float
    today_calls: int
    month_usd: float
    month_calls: int
    total_usd: float
    total_calls: int
    by_model_month: dict[str, tuple[int, float]]
    by_model_total: dict[str, tuple[int, float]]
    monthly_budget_usd: float | None


def get_ledger_path() -> Path:
    override = os.environ.get("LYRIA_LEDGER_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    return DEFAULT_LEDGER_PATH


def get_monthly_budget_usd(env_file_path: Path | None = None) -> float | None:
    raw = os.environ.get("LYRIA_MONTHLY_BUDGET_USD", "").strip()
    if not raw:
        file_vars = parse_env_file(env_file_path or get_env_file_path())
        raw = file_vars.get("LYRIA_MONTHLY_BUDGET_USD", "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def append_entry(entry: LedgerEntry, ledger_path: Path | None = None) -> Path:
    path = ledger_path or get_ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(asdict(entry), ensure_ascii=False)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    return path


def load_entries(ledger_path: Path | None = None) -> list[LedgerEntry]:
    path = ledger_path or get_ledger_path()
    if not path.is_file():
        return []
    entries: list[LedgerEntry] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
            entries.append(
                LedgerEntry(
                    timestamp=data.get("timestamp", ""),
                    action=data.get("action", "generate"),
                    model=data.get("model", "unknown"),
                    cost_usd=float(data.get("cost_usd", 0.0)),
                    charged=bool(data.get("charged", True)),
                    interaction_id=data.get("interaction_id"),
                    previous_interaction_id=data.get("previous_interaction_id"),
                    audio_format=data.get("audio_format", "mp3"),
                    output_path=data.get("output_path"),
                    lyrics_path=data.get("lyrics_path"),
                    audio_bytes=int(data.get("audio_bytes", 0)),
                    prompt=data.get("prompt", ""),
                    error=data.get("error"),
                )
            )
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
    return entries


def get_last_interaction_id(ledger_path: Path | None = None) -> str | None:
    for entry in reversed(load_entries(ledger_path)):
        if entry.charged and entry.interaction_id:
            return entry.interaction_id
    return None


def summarize_costs(
    ledger_path: Path | None = None,
    now: datetime | None = None,
    monthly_budget_usd: float | None = None,
) -> CostSummary:
    entries = load_entries(ledger_path)
    current = (now or datetime.now(timezone.utc)).astimezone()
    today_prefix = current.strftime("%Y-%m-%d")
    month_prefix = current.strftime("%Y-%m")

    today_usd = 0.0
    today_calls = 0
    month_usd = 0.0
    month_calls = 0
    total_usd = 0.0
    total_calls = 0
    by_model_month: dict[str, tuple[int, float]] = {}
    by_model_total: dict[str, tuple[int, float]] = {}

    for e in entries:
        if not e.charged:
            continue
        total_usd += e.cost_usd
        total_calls += 1
        cnt, amt = by_model_total.get(e.model, (0, 0.0))
        by_model_total[e.model] = (cnt + 1, round(amt + e.cost_usd, 6))

        try:
            dt = datetime.fromisoformat(e.timestamp).astimezone()
            day_str = dt.strftime("%Y-%m-%d")
            mon_str = dt.strftime("%Y-%m")
        except ValueError:
            day_str = e.timestamp[:10]
            mon_str = e.timestamp[:7]

        if day_str == today_prefix:
            today_usd += e.cost_usd
            today_calls += 1
        if mon_str == month_prefix:
            month_usd += e.cost_usd
            month_calls += 1
            mcnt, mamt = by_model_month.get(e.model, (0, 0.0))
            by_model_month[e.model] = (mcnt + 1, round(mamt + e.cost_usd, 6))

    budget = (
        monthly_budget_usd
        if monthly_budget_usd is not None
        else get_monthly_budget_usd()
    )

    return CostSummary(
        today_usd=round(today_usd, 6),
        today_calls=today_calls,
        month_usd=round(month_usd, 6),
        month_calls=month_calls,
        total_usd=round(total_usd, 6),
        total_calls=total_calls,
        by_model_month=by_model_month,
        by_model_total=by_model_total,
        monthly_budget_usd=budget,
    )
