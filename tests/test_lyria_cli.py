"""Unit tests for lyria-cli."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from lyria_cli.auth import resolve_api_key
from lyria_cli.cli import main
from lyria_cli.ledger import get_last_interaction_id, summarize_costs
from lyria_cli.pricing import validate_request


def test_resolve_api_key_prefers_env_then_mcp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mcp_file = tmp_path / "mcp_config.json"
    mcp_file.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "nanobanana": {
                        "env": {
                            "GEMINI_API_KEY": "test-key-from-mcp",
                            "NANOBANANA_MONTHLY_BUDGET_USD": "10",
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.delenv("LYRIA_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    res = resolve_api_key(mcp_config_path=mcp_file)
    assert res.api_key == "test-key-from-mcp"
    assert "nanobanana" in res.source
    assert res.nanobanana_monthly_budget_usd == 10.0

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-from-env")
    res2 = resolve_api_key(mcp_config_path=mcp_file)
    assert res2.api_key == "test-key-from-env"
    assert res2.source == "env:GEMINI_API_KEY"

    monkeypatch.setenv("LYRIA_API_KEY", "test-key-from-lyria-env")
    res3 = resolve_api_key(mcp_config_path=mcp_file)
    assert res3.api_key == "test-key-from-lyria-env"
    assert res3.source == "env:LYRIA_API_KEY"


def test_validate_request_rules() -> None:
    validate_request("lyria-4", "wav", ref_audio="x.wav")
    validate_request("lyria-3.5", "mp3", images=["a.jpg", "b.jpg"])

    with pytest.raises(ValueError, match="format"):
        validate_request("lyria-3.5", "wav")

    with pytest.raises(ValueError, match="image"):
        validate_request("lyria-4", "mp3", images=["a.jpg"])

    with pytest.raises(ValueError, match="at most 10"):
        validate_request("lyria-3.5", "mp3", images=[f"{i}.jpg" for i in range(11)])

    with pytest.raises(ValueError, match="ref-audio"):
        validate_request("lyria-3.5", "mp3", ref_audio="a.wav")

    with pytest.raises(ValueError, match="multi-turn"):
        validate_request("lyria-3.5", "mp3", is_edit=True)


def test_generate_and_edit_mocked_with_cost_tracking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setenv("LYRIA_LEDGER_PATH", str(ledger))
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    monkeypatch.delenv("LYRIA_MONTHLY_BUDGET_USD", raising=False)

    fake_audio = base64.b64encode(b"ID3fake-mp3-bytes").decode("ascii")

    class FakeInteractions:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        def create(self, **kwargs):
            self.calls.append(kwargs)
            idx = len(self.calls)
            return SimpleNamespace(
                id=f"int_mock_{idx}",
                output_text=f"# Track {idx}\nVerse 1",
                output_audio=SimpleNamespace(data=fake_audio, mime_type="audio/mpeg"),
            )

    fake_interactions = FakeInteractions()
    fake_client = SimpleNamespace(interactions=fake_interactions)

    out1 = tmp_path / "song1.mp3"
    with patch("lyria_cli.cli.build_client", return_value=fake_client):
        rc = main(["generate", "45s upbeat funk", "-o", str(out1), "--json"])
    assert rc == 0
    payload1 = json.loads(capsys.readouterr().out)
    assert payload1["cost_usd"] == 0.10
    assert payload1["today_usd"] == 0.10
    assert payload1["month_usd"] == 0.10
    assert payload1["interaction_id"] == "int_mock_1"
    assert out1.read_bytes() == b"ID3fake-mp3-bytes"
    assert Path(payload1["lyrics_path"]).read_text(encoding="utf-8") == "# Track 1\nVerse 1"
    assert get_last_interaction_id(ledger) == "int_mock_1"

    # Multi-turn edit using 'last'
    out2 = tmp_path / "song2.mp3"
    with patch("lyria_cli.cli.build_client", return_value=fake_client):
        rc2 = main(["edit", "last", "Add sax solo at 0:20", "-o", str(out2)])
    assert rc2 == 0
    stdout2 = capsys.readouterr().out
    assert "This call : $0.10 (lyria-4)" in stdout2
    assert "This month: $0.20 (2 calls)" in stdout2
    assert fake_interactions.calls[1]["previous_interaction_id"] == "int_mock_1"

    summary = summarize_costs(ledger)
    assert summary.total_calls == 2
    assert summary.total_usd == 0.20


def test_budget_guard_blocks_when_exceeded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setenv("LYRIA_LEDGER_PATH", str(ledger))
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    monkeypatch.setenv("LYRIA_MONTHLY_BUDGET_USD", "0.05")

    rc = main(["generate", "test song", "--dry-run"])
    assert rc == 1
    assert "Monthly budget exceeded" in capsys.readouterr().err

    # 0.04 clip fits under $0.05 budget
    rc_clip = main(["generate", "test clip", "-m", "lyria-3-clip-preview", "--dry-run"])
    assert rc_clip == 0
    assert "Estimated cost: $0.04" in capsys.readouterr().out
