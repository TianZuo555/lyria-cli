"""Google GenAI Interactions API wrapper for Lyria models."""

from __future__ import annotations

import base64
import mimetypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any

AUDIO_MIME_MAP = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
}


@dataclass
class LyriaResult:
    interaction_id: str | None
    model: str
    audio_bytes: bytes
    mime_type: str
    lyrics_text: str | None


def _guess_mime(path: Path, fallback: str) -> str:
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or fallback


def build_client(api_key: str, timeout_ms: int = 300_000) -> Any:
    from google import genai

    return genai.Client(
        api_key=api_key,
        http_options={"api_version": "v1beta", "timeout": timeout_ms},
    )


def run_lyria_interaction(
    *,
    client: Any,
    model: str,
    prompt: str,
    audio_format: str = "mp3",
    ref_audio_path: Path | None = None,
    image_paths: list[Path] | None = None,
    previous_interaction_id: str | None = None,
    audio_only: bool = False,
) -> LyriaResult:
    """Invoke client.interactions.create for Lyria generation or editing."""
    inputs: Any = prompt

    if ref_audio_path is not None or image_paths:
        blocks: list[dict[str, Any]] = [{"type": "text", "text": prompt}]

        if ref_audio_path is not None:
            mime = _guess_mime(ref_audio_path, "audio/wav")
            uploaded = client.files.upload(
                file=str(ref_audio_path),
                config={"mime_type": mime},
            )
            blocks.append(
                {
                    "type": "audio",
                    "uri": uploaded.uri,
                    "mime_type": getattr(uploaded, "mime_type", None) or mime,
                }
            )

        for img_path in image_paths or []:
            mime = _guess_mime(img_path, "image/jpeg")
            b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
            blocks.append(
                {
                    "type": "image",
                    "data": b64,
                    "mime_type": mime,
                }
            )

        inputs = blocks

    kwargs: dict[str, Any] = {
        "model": model,
        "input": inputs,
    }
    if previous_interaction_id:
        kwargs["previous_interaction_id"] = previous_interaction_id

    if audio_only:
        kwargs["response_modalities"] = ["audio"]
    else:
        kwargs["response_modalities"] = ["audio", "text"]

    fmt = audio_format.lower()
    if fmt == "wav":
        kwargs["response_format"] = {"type": "audio", "mime_type": AUDIO_MIME_MAP["wav"]}

    interaction = client.interactions.create(**kwargs)

    audio_bytes, mime_type = _extract_audio(interaction, fmt)
    lyrics_text = _extract_text(interaction)
    interaction_id = getattr(interaction, "id", None)

    return LyriaResult(
        interaction_id=interaction_id,
        model=model,
        audio_bytes=audio_bytes,
        mime_type=mime_type,
        lyrics_text=lyrics_text,
    )


def _extract_audio(interaction: Any, requested_format: str) -> tuple[bytes, str]:
    output_audio = getattr(interaction, "output_audio", None)
    if output_audio is not None and getattr(output_audio, "data", None):
        raw = output_audio.data
        audio_bytes = base64.b64decode(raw) if isinstance(raw, str) else bytes(raw)
        mime_type = (
            getattr(output_audio, "mime_type", None)
            or AUDIO_MIME_MAP.get(requested_format, "audio/mpeg")
        )
        return audio_bytes, mime_type

    # Fallback: walk interaction.steps
    for step in getattr(interaction, "steps", None) or []:
        if getattr(step, "type", None) != "model_output":
            continue
        for block in getattr(step, "content", None) or []:
            if getattr(block, "type", None) == "audio" and getattr(block, "data", None):
                raw = block.data
                audio_bytes = (
                    base64.b64decode(raw) if isinstance(raw, str) else bytes(raw)
                )
                mime_type = (
                    getattr(block, "mime_type", None)
                    or AUDIO_MIME_MAP.get(requested_format, "audio/mpeg")
                )
                return audio_bytes, mime_type

    status = getattr(interaction, "status", None)
    errors = getattr(interaction, "errors", None)
    raise RuntimeError(
        f"Lyria returned no audio payload (status={status}, errors={errors})."
    )


def _extract_text(interaction: Any) -> str | None:
    text = getattr(interaction, "output_text", None)
    if text:
        return str(text)

    parts: list[str] = []
    for step in getattr(interaction, "steps", None) or []:
        if getattr(step, "type", None) != "model_output":
            continue
        for block in getattr(step, "content", None) or []:
            if getattr(block, "type", None) == "text" and getattr(block, "text", None):
                parts.append(str(block.text))
    return "\n\n".join(parts) if parts else None
