"""Command-line interface for Google DeepMind Lyria music generation."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version as pkg_version
from pathlib import Path
from typing import Any

from . import __version__
from .auth import resolve_api_key
from .client import build_client, run_lyria_interaction
from .ledger import (
    LedgerEntry,
    append_entry,
    get_last_interaction_id,
    get_ledger_path,
    get_monthly_budget_usd,
    load_entries,
    summarize_costs,
)
from .pricing import (
    DEFAULT_MODEL,
    MODELS,
    get_price_usd,
    validate_request,
)


def _default_output_path(
    output_dir: Path,
    audio_format: str,
    interaction_id: str | None,
    prefix: str = "lyria",
) -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    suffix_id = (interaction_id or "track")[-8:]
    safe_id = "".join(ch for ch in suffix_id if ch.isalnum() or ch in ("-", "_")) or "track"
    ext = "wav" if audio_format.lower() == "wav" else "mp3"
    return output_dir / f"{prefix}_{stamp}_{safe_id}.{ext}"


def _resolve_output_path(
    output_arg: str | None,
    output_dir_arg: str | None,
    audio_format: str,
    interaction_id: str | None,
    prefix: str,
) -> Path:
    if output_arg:
        p = Path(output_arg).expanduser()
        if p.is_dir():
            return _default_output_path(p, audio_format, interaction_id, prefix=prefix)
        return p
    out_dir = Path(output_dir_arg).expanduser() if output_dir_arg else Path.cwd()
    return _default_output_path(out_dir, audio_format, interaction_id, prefix=prefix)


def _check_budget_guard(next_cost: float, force: bool = False) -> None:
    budget = get_monthly_budget_usd()
    if budget is None or force:
        return
    summary = summarize_costs(monthly_budget_usd=budget)
    projected = summary.month_usd + next_cost
    if projected > budget + 1e-9:
        raise RuntimeError(
            f"Monthly budget exceeded: current month spend is ${summary.month_usd:.2f}, "
            f"this call costs ${next_cost:.2f} (projected ${projected:.2f} > budget ${budget:.2f}). "
            "Pass --ignore-budget or raise LYRIA_MONTHLY_BUDGET_USD to proceed."
        )


def _format_cost_block(call_cost: float, model: str, summary: Any) -> str:
    lines = [
        "--- Cost Summary ---",
        f"This call : ${call_cost:.2f} ({model})",
        f"Today     : ${summary.today_usd:.2f} ({summary.today_calls} calls)",
        f"This month: ${summary.month_usd:.2f} ({summary.month_calls} calls)",
        f"All-time  : ${summary.total_usd:.2f} ({summary.total_calls} calls)",
    ]
    if summary.monthly_budget_usd is not None:
        remaining = max(0.0, summary.monthly_budget_usd - summary.month_usd)
        lines.append(
            f"Budget    : ${summary.month_usd:.2f} / ${summary.monthly_budget_usd:.2f} "
            f"(remaining ${remaining:.2f})"
        )
    return "\n".join(lines)


def _execute_generation(
    *,
    action: str,
    prompt: str,
    model: str,
    audio_format: str,
    output: str | None,
    output_dir: str | None,
    ref_audio: str | None,
    images: list[str] | None,
    previous_interaction_id: str | None,
    audio_only: bool,
    save_lyrics: bool,
    timeout_sec: int,
    dry_run: bool,
    ignore_budget: bool,
    play: bool,
    as_json: bool,
) -> int:
    is_edit = action == "edit"
    validate_request(
        model_id=model,
        audio_format=audio_format,
        ref_audio=ref_audio,
        images=images,
        is_edit=is_edit,
    )

    ref_path: Path | None = None
    if ref_audio:
        ref_path = Path(ref_audio).expanduser().resolve()
        if not ref_path.is_file():
            raise FileNotFoundError(f"Reference audio not found: {ref_path}")

    img_paths: list[Path] = []
    for raw_img in images or []:
        ip = Path(raw_img).expanduser().resolve()
        if not ip.is_file():
            raise FileNotFoundError(f"Image file not found: {ip}")
        img_paths.append(ip)

    prev_id = previous_interaction_id
    if is_edit:
        if not prev_id:
            raise ValueError("Edit requires an interaction ID (or 'last').")
        if prev_id.lower() == "last":
            prev_id = get_last_interaction_id()
            if not prev_id:
                raise RuntimeError(
                    "No previous interaction found in ledger. Run `lyria generate` first "
                    "or pass an explicit interaction ID."
                )

    call_cost = get_price_usd(model)
    key_info = resolve_api_key()
    _check_budget_guard(call_cost, force=ignore_budget)

    if dry_run:
        summary = summarize_costs()
        payload = {
            "dry_run": True,
            "action": action,
            "model": model,
            "estimated_cost_usd": call_cost,
            "format": audio_format,
            "previous_interaction_id": prev_id,
            "ref_audio": str(ref_path) if ref_path else None,
            "images": [str(p) for p in img_paths],
            "api_key_source": key_info.source,
            "month_usd_so_far": summary.month_usd,
        }
        if as_json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(f"[DRY RUN] Would run {action} with {model} ({audio_format})")
            print(f"Estimated cost: ${call_cost:.2f}")
            print(f"API key source: {key_info.source}")
            if prev_id:
                print(f"Previous ID   : {prev_id}")
            if ref_path:
                print(f"Ref audio     : {ref_path}")
            if img_paths:
                print(f"Images        : {', '.join(str(p) for p in img_paths)}")
            print(f"Prompt        : {prompt}")
            print(f"Month so far  : ${summary.month_usd:.2f} ({summary.month_calls} calls)")
        return 0

    client = build_client(key_info.api_key, timeout_ms=timeout_sec * 1000)

    try:
        result = run_lyria_interaction(
            client=client,
            model=model,
            prompt=prompt,
            audio_format=audio_format,
            ref_audio_path=ref_path,
            image_paths=img_paths,
            previous_interaction_id=prev_id,
            audio_only=audio_only,
        )
    except Exception as exc:
        append_entry(
            LedgerEntry(
                timestamp=datetime.now(timezone.utc).isoformat(),
                action=action,
                model=model,
                cost_usd=0.0,
                charged=False,
                interaction_id=None,
                previous_interaction_id=prev_id,
                audio_format=audio_format,
                output_path=None,
                lyrics_path=None,
                audio_bytes=0,
                prompt=prompt[:300],
                error=str(exc)[:500],
            )
        )
        raise

    out_path = _resolve_output_path(
        output_arg=output,
        output_dir_arg=output_dir,
        audio_format=audio_format,
        interaction_id=result.interaction_id,
        prefix="lyria_edit" if is_edit else "lyria",
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(result.audio_bytes)

    lyrics_path: Path | None = None
    if save_lyrics and result.lyrics_text:
        lyrics_path = out_path.with_suffix(".lyrics.md")
        lyrics_path.write_text(result.lyrics_text, encoding="utf-8")

    append_entry(
        LedgerEntry(
            timestamp=datetime.now(timezone.utc).isoformat(),
            action=action,
            model=model,
            cost_usd=call_cost,
            charged=True,
            interaction_id=result.interaction_id,
            previous_interaction_id=prev_id,
            audio_format=audio_format,
            output_path=str(out_path.resolve()),
            lyrics_path=str(lyrics_path.resolve()) if lyrics_path else None,
            audio_bytes=len(result.audio_bytes),
            prompt=prompt[:300],
        )
    )
    summary = summarize_costs()

    if as_json:
        payload = {
            "action": action,
            "model": model,
            "interaction_id": result.interaction_id,
            "previous_interaction_id": prev_id,
            "audio_path": str(out_path.resolve()),
            "lyrics_path": str(lyrics_path.resolve()) if lyrics_path else None,
            "mime_type": result.mime_type,
            "audio_bytes": len(result.audio_bytes),
            "cost_usd": call_cost,
            "today_usd": summary.today_usd,
            "today_calls": summary.today_calls,
            "month_usd": summary.month_usd,
            "month_calls": summary.month_calls,
            "total_usd": summary.total_usd,
            "total_calls": summary.total_calls,
            "monthly_budget_usd": summary.monthly_budget_usd,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        size_kb = len(result.audio_bytes) / 1024
        print(f"Saved audio    : {out_path.resolve()} ({result.mime_type}, {size_kb:.1f} KB)")
        if lyrics_path:
            print(f"Saved lyrics   : {lyrics_path.resolve()}")
        if result.interaction_id:
            print(f"Interaction ID : {result.interaction_id}")
        if result.lyrics_text and not save_lyrics:
            print("\n--- Lyrics / Structure ---")
            print(result.lyrics_text)
        print()
        print(_format_cost_block(call_cost, model, summary))

    if play:
        subprocess.run(["afplay", str(out_path.resolve())], check=False)

    return 0


def cmd_models(args: argparse.Namespace) -> int:
    if args.json:
        data = [
            {
                "model_id": s.model_id,
                "display_name": s.display_name,
                "price_usd": s.price_usd,
                "duration": s.duration,
                "formats": list(s.formats),
                "supports_ref_audio": s.supports_ref_audio,
                "supports_images": s.supports_images,
                "supports_multi_turn_edit": s.supports_multi_turn_edit,
                "notes": s.notes,
            }
            for s in MODELS.values()
        ]
        print(json.dumps(data, indent=2))
        return 0

    print(f"{'MODEL ID':<22} {'PRICE':<10} {'FORMATS':<10} {'DURATION':<28} CAPABILITIES")
    print("-" * 100)
    for spec in MODELS.values():
        caps = []
        if spec.supports_ref_audio:
            caps.append("ref-audio")
        if spec.supports_images:
            caps.append(f"images(<={spec.max_images})")
        if spec.supports_multi_turn_edit:
            caps.append("multi-turn-edit")
        print(
            f"{spec.model_id:<22} ${spec.price_usd:<9.2f} "
            f"{','.join(spec.formats):<10} {spec.duration:<28} {', '.join(caps)}"
        )
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    try:
        genai_ver = pkg_version("google-genai")
    except PackageNotFoundError:
        genai_ver = "NOT INSTALLED"

    key_status = "MISSING"
    key_source = None
    nb_budget = None
    try:
        res = resolve_api_key()
        key_status = f"OK ({len(res.api_key)} chars, prefix={res.api_key[:4]}...)"
        key_source = res.source
        nb_budget = res.nanobanana_monthly_budget_usd
    except Exception as exc:
        key_status = f"ERROR: {exc}"

    summary = summarize_costs()
    ledger = get_ledger_path()

    if args.json:
        print(
            json.dumps(
                {
                    "lyria_cli_version": __version__,
                    "google_genai_version": genai_ver,
                    "api_key_status": key_status,
                    "api_key_source": key_source,
                    "nanobanana_monthly_budget_usd": nb_budget,
                    "lyria_monthly_budget_usd": summary.monthly_budget_usd,
                    "ledger_path": str(ledger),
                    "today_usd": summary.today_usd,
                    "month_usd": summary.month_usd,
                    "total_usd": summary.total_usd,
                },
                indent=2,
            )
        )
        return 0 if key_source else 1

    print(f"lyria-cli     : {__version__}")
    print(f"google-genai  : {genai_ver}")
    print(f"API key       : {key_status}")
    if key_source:
        print(f"Key source    : {key_source}")
    print(f"Ledger        : {ledger}")
    print(
        f"Spend         : today ${summary.today_usd:.2f} | "
        f"month ${summary.month_usd:.2f} | all-time ${summary.total_usd:.2f}"
    )
    if summary.monthly_budget_usd is not None:
        print(f"Lyria budget  : ${summary.monthly_budget_usd:.2f}/month")
    elif nb_budget is not None:
        print(
            f"Note          : Nano Banana budget is ${nb_budget:.2f}/month "
            "(set LYRIA_MONTHLY_BUDGET_USD to cap Lyria spend)"
        )
    return 0 if key_source else 1


def cmd_cost(args: argparse.Namespace) -> int:
    summary = summarize_costs()
    if args.json:
        print(
            json.dumps(
                {
                    "today_usd": summary.today_usd,
                    "today_calls": summary.today_calls,
                    "month_usd": summary.month_usd,
                    "month_calls": summary.month_calls,
                    "total_usd": summary.total_usd,
                    "total_calls": summary.total_calls,
                    "monthly_budget_usd": summary.monthly_budget_usd,
                    "by_model_month": {
                        k: {"calls": v[0], "usd": v[1]}
                        for k, v in summary.by_model_month.items()
                    },
                    "by_model_total": {
                        k: {"calls": v[0], "usd": v[1]}
                        for k, v in summary.by_model_total.items()
                    },
                },
                indent=2,
            )
        )
        return 0

    print(f"Today     : ${summary.today_usd:.2f} ({summary.today_calls} calls)")
    print(f"This month: ${summary.month_usd:.2f} ({summary.month_calls} calls)")
    print(f"All-time  : ${summary.total_usd:.2f} ({summary.total_calls} calls)")
    if summary.monthly_budget_usd is not None:
        remaining = max(0.0, summary.monthly_budget_usd - summary.month_usd)
        print(
            f"Budget    : ${summary.month_usd:.2f} / ${summary.monthly_budget_usd:.2f} "
            f"(remaining ${remaining:.2f})"
        )
    if summary.by_model_month:
        print("\nThis month by model:")
        for m, (cnt, usd) in sorted(summary.by_model_month.items()):
            print(f"  - {m:<22} {cnt:>3} calls   ${usd:.2f}")
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    entries = load_entries()
    recent = entries[-args.limit :] if args.limit > 0 else entries
    if args.json:
        print(json.dumps([e.__dict__ for e in recent], indent=2, ensure_ascii=False))
        return 0

    if not recent:
        print("No Lyria calls recorded yet.")
        return 0

    for e in reversed(recent):
        status = f"${e.cost_usd:.2f}" if e.charged else "FAILED($0.00)"
        iid = e.interaction_id or "-"
        ts = e.timestamp[:19].replace("T", " ")
        prompt_preview = e.prompt.replace("\n", " ")[:60]
        print(f"{ts}  {e.action:<8} {e.model:<20} {status:<12} id={iid}")
        if e.output_path:
            print(f"    file  : {e.output_path}")
        if e.error:
            print(f"    error : {e.error}")
        else:
            print(f"    prompt: {prompt_preview}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lyria",
        description="Generate and edit music with Google DeepMind Lyria models (with per-call cost tracking).",
    )
    parser.add_argument(
        "-V", "--version", action="version", version=f"lyria-cli {__version__}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # generate
    p_gen = sub.add_parser(
        "generate",
        aliases=["gen"],
        help="Generate a new song from text (plus optional ref audio or images).",
    )
    p_gen.add_argument("prompt", help="Music prompt (style, BPM, duration, structure, lyrics).")
    p_gen.add_argument(
        "-m", "--model", default=DEFAULT_MODEL, help=f"Model ID (default: {DEFAULT_MODEL})."
    )
    p_gen.add_argument(
        "-f",
        "--format",
        choices=("mp3", "wav"),
        default="mp3",
        help="Output audio format (wav supported on lyria-4 only).",
    )
    p_gen.add_argument("-o", "--output", help="Output file path (or directory).")
    p_gen.add_argument("--output-dir", help="Output directory when --output is omitted.")
    p_gen.add_argument(
        "--ref-audio",
        help="Purely instrumental audio reference file path (lyria-4 only).",
    )
    p_gen.add_argument(
        "--image",
        action="append",
        default=[],
        help="Image file path for visual soundtrack (repeatable, up to 10; lyria-3.5 / lyria-3-clip-preview).",
    )
    p_gen.add_argument(
        "--audio-only",
        action="store_true",
        help="Request audio only without text/lyrics output.",
    )
    p_gen.add_argument(
        "--no-save-lyrics",
        action="store_true",
        help="Do not save <audio>.lyrics.md sidecar file.",
    )
    p_gen.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="HTTP timeout in seconds (default: 300).",
    )
    p_gen.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate arguments and show estimated cost without calling the API.",
    )
    p_gen.add_argument(
        "--ignore-budget",
        action="store_true",
        help="Bypass LYRIA_MONTHLY_BUDGET_USD guard for this call.",
    )
    p_gen.add_argument(
        "--play",
        action="store_true",
        help="Play saved audio with macOS afplay after generation.",
    )
    p_gen.add_argument("--json", action="store_true", help="Output JSON.")

    # edit
    p_edit = sub.add_parser(
        "edit",
        help="Iteratively edit a previously generated track via previous_interaction_id (lyria-4).",
    )
    p_edit.add_argument(
        "interaction_id",
        help="Previous interaction ID, or 'last' to edit the most recent track.",
    )
    p_edit.add_argument(
        "prompt",
        help="Edit instruction (inpainting, lyric edit/translation, outpainting, single-stem edit).",
    )
    p_edit.add_argument(
        "-m", "--model", default=DEFAULT_MODEL, help=f"Model ID (default: {DEFAULT_MODEL})."
    )
    p_edit.add_argument(
        "-f",
        "--format",
        choices=("mp3", "wav"),
        default="mp3",
        help="Output audio format.",
    )
    p_edit.add_argument("-o", "--output", help="Output file path (or directory).")
    p_edit.add_argument("--output-dir", help="Output directory when --output is omitted.")
    p_edit.add_argument("--audio-only", action="store_true")
    p_edit.add_argument("--no-save-lyrics", action="store_true")
    p_edit.add_argument("--timeout", type=int, default=300)
    p_edit.add_argument("--dry-run", action="store_true")
    p_edit.add_argument("--ignore-budget", action="store_true")
    p_edit.add_argument("--play", action="store_true")
    p_edit.add_argument("--json", action="store_true")

    # models
    p_models = sub.add_parser("models", help="List supported Lyria models and pricing.")
    p_models.add_argument("--json", action="store_true")

    # doctor
    p_doc = sub.add_parser(
        "doctor", help="Verify SDK, reused Gemini API key, and local spend ledger."
    )
    p_doc.add_argument("--json", action="store_true")

    # cost
    p_cost = sub.add_parser(
        "cost", aliases=["spend"], help="Show today, monthly, and all-time Lyria spend."
    )
    p_cost.add_argument("--json", action="store_true")

    # history
    p_hist = sub.add_parser(
        "history", aliases=["log"], help="Show recent Lyria generations and interaction IDs."
    )
    p_hist.add_argument("-n", "--limit", type=int, default=15)
    p_hist.add_argument("--json", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command in ("generate", "gen"):
            return _execute_generation(
                action="generate",
                prompt=args.prompt,
                model=args.model,
                audio_format=args.format,
                output=args.output,
                output_dir=args.output_dir,
                ref_audio=args.ref_audio,
                images=args.image,
                previous_interaction_id=None,
                audio_only=args.audio_only,
                save_lyrics=not args.no_save_lyrics,
                timeout_sec=args.timeout,
                dry_run=args.dry_run,
                ignore_budget=args.ignore_budget,
                play=args.play,
                as_json=args.json,
            )
        if args.command == "edit":
            return _execute_generation(
                action="edit",
                prompt=args.prompt,
                model=args.model,
                audio_format=args.format,
                output=args.output,
                output_dir=args.output_dir,
                ref_audio=None,
                images=None,
                previous_interaction_id=args.interaction_id,
                audio_only=args.audio_only,
                save_lyrics=not args.no_save_lyrics,
                timeout_sec=args.timeout,
                dry_run=args.dry_run,
                ignore_budget=args.ignore_budget,
                play=args.play,
                as_json=args.json,
            )
        if args.command == "models":
            return cmd_models(args)
        if args.command == "doctor":
            return cmd_doctor(args)
        if args.command in ("cost", "spend"):
            return cmd_cost(args)
        if args.command in ("history", "log"):
            return cmd_history(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
