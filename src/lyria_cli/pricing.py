"""Model catalog, official pricing, and input validation for Lyria models."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelSpec:
    model_id: str
    display_name: str
    price_usd: float
    duration: str
    formats: tuple[str, ...]
    supports_ref_audio: bool
    supports_images: bool
    max_images: int
    supports_multi_turn_edit: bool
    notes: str


MODELS: dict[str, ModelSpec] = {
    "lyria-4": ModelSpec(
        model_id="lyria-4",
        display_name="Lyria 4",
        price_usd=0.10,
        duration="~45s to 5 min",
        formats=("mp3", "wav"),
        supports_ref_audio=True,
        supports_images=False,
        max_images=0,
        supports_multi_turn_edit=True,
        notes="48 kHz stereo MP3 (192 kbps) or WAV; purely instrumental ref audio; multi-turn edit (inpainting, lyrics, outpainting, stems); SynthID + C2PA.",
    ),
    "lyria-3.5": ModelSpec(
        model_id="lyria-3.5",
        display_name="Lyria 3.5",
        price_usd=0.08,
        duration="Full-length (prompt-guided)",
        formats=("mp3",),
        supports_ref_audio=False,
        supports_images=True,
        max_images=10,
        supports_multi_turn_edit=False,
        notes="44.1 kHz stereo MP3; text + up to 10 images (visual soundtrack); SynthID.",
    ),
    "lyria-3-clip-preview": ModelSpec(
        model_id="lyria-3-clip-preview",
        display_name="Lyria 3 Clip",
        price_usd=0.04,
        duration="30 seconds",
        formats=("mp3",),
        supports_ref_audio=False,
        supports_images=True,
        max_images=10,
        supports_multi_turn_edit=False,
        notes="44.1 kHz stereo MP3; 30s clip; text + images; lowest cost option; SynthID.",
    ),
}

DEFAULT_MODEL = "lyria-4"


def get_model_spec(model_id: str) -> ModelSpec | None:
    return MODELS.get(model_id)


def get_price_usd(model_id: str) -> float:
    spec = MODELS.get(model_id)
    if spec is not None:
        return spec.price_usd
    return 0.10


def validate_request(
    model_id: str,
    audio_format: str,
    ref_audio: str | None = None,
    images: list[str] | None = None,
    is_edit: bool = False,
) -> None:
    """Validate model constraints before making a paid API call."""
    spec = MODELS.get(model_id)
    if spec is None:
        return

    fmt = audio_format.lower()
    if fmt not in spec.formats:
        allowed = ", ".join(spec.formats)
        raise ValueError(
            f"Model '{model_id}' does not support format '{fmt}'. Supported formats: {allowed}."
        )

    if ref_audio and not spec.supports_ref_audio:
        raise ValueError(
            f"Model '{model_id}' does not support instrumental audio references (--ref-audio). Use 'lyria-4'."
        )

    if images:
        if not spec.supports_images:
            raise ValueError(
                f"Model '{model_id}' does not support image inputs (--image). Use 'lyria-3.5' or 'lyria-3-clip-preview'."
            )
        if len(images) > spec.max_images:
            raise ValueError(
                f"Model '{model_id}' accepts at most {spec.max_images} images, got {len(images)}."
            )

    if is_edit and not spec.supports_multi_turn_edit:
        raise ValueError(
            f"Model '{model_id}' does not support multi-turn editing. Use 'lyria-4'."
        )
