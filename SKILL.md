---
name: lyria
description: Generate and iteratively edit music tracks with Google DeepMind Lyria models (lyria-4, lyria-3.5, lyria-3-clip-preview) using the local `lyria` CLI. Automatically reuses the Nano Banana Gemini API key and tracks per-call and monthly spend.
---

# Lyria Music Generation Skill

Use the local `lyria` CLI to generate and edit music via Google DeepMind's Lyria models on the Gemini Interactions API.

## Mandatory Cost Reporting Rule

**Every time you run `lyria generate` or `lyria edit`, you MUST tell the user the exact cost in your reply:**

1. State the model used and this call's cost (`$0.10` for `lyria-4`, `$0.08` for `lyria-3.5`, `$0.04` for `lyria-3-clip-preview`).
2. State the updated cumulative spend reported by the CLI (today and this month, plus total calls).
3. Never run batch/multiple paid generations without confirming the total expected cost with the user first.

## Authentication (Automatic)

The CLI resolves the Gemini API key in order:
1. `LYRIA_API_KEY`
2. `GEMINI_API_KEY`
3. `~/.gemini/config/mcp_config.json` (`mcpServers.nanobanana.env.GEMINI_API_KEY`)

Verify setup without spending money:
```bash
lyria doctor
```

## Model Selection & Pricing

| Model | Price | Best For | Output |
| :--- | :--- | :--- | :--- |
| `lyria-4` (default) | `$0.10` / call | Full songs (~45s–5min), WAV output, instrumental audio reference, multi-turn editing | 48 kHz stereo MP3 or WAV |
| `lyria-3.5` | `$0.08` / call | Full-length songs from text + up to 10 images | 44.1 kHz stereo MP3 |
| `lyria-3-clip-preview` | `$0.04` / call | Cheap 30s test clips from text + images | 44.1 kHz stereo MP3 |

Constraints:
- `lyria-4` does **not** accept `--image`. Use `lyria-3.5` or `lyria-3-clip-preview`.
- `--ref-audio` requires `lyria-4` and must be **purely instrumental** (no vocals, speech, or humming).
- `-f wav` requires `lyria-4`.

## Common Commands

Check models and spend (free):
```bash
lyria models
lyria cost
lyria history -n 10
```

Dry run before paying:
```bash
lyria generate "<prompt>" --dry-run
```

Generate a song (saves audio + `.lyrics.md` sidecar, prints cost block):
```bash
lyria generate "45-second upbeat brass-driven funk-soul song at 112 BPM" -o song.mp3
lyria generate "45-second solo nylon guitar in E minor, instrumental only" -f wav -o guitar.wav
lyria generate "30-second cozy lo-fi coffee shop loop" -m lyria-3-clip-preview -o clip.mp3
```

Condition on a purely instrumental audio reference (`lyria-4` only):
```bash
lyria generate "Keep this chord progression and build a 60s dream-pop arrangement" --ref-audio sketch.wav -o arranged.mp3
```

Image-to-music (`lyria-3.5` or `lyria-3-clip-preview`):
```bash
lyria generate "Warm acoustic soundtrack for this scene" -m lyria-3.5 --image photo.jpg -o soundtrack.mp3
```

Iterative multi-turn editing (`lyria-4`, use `last` or an explicit `interaction_id` from `lyria history`):
```bash
lyria edit last "Between 0:25 and 0:40, replace the synth lead with a soaring tenor saxophone solo" -o song_v2.mp3
lyria edit last "Translate the chorus lyrics into Japanese while keeping melody and instrumentation" -o song_jp.mp3
lyria edit last "Prepend a 12-second ambient intro with vinyl crackle" -o song_intro.mp3
lyria edit last "Isolate only the drums and percussion from this track" -o drums.mp3
```

Machine-readable output (includes `audio_path`, `lyrics_path`, `interaction_id`, `cost_usd`, `today_usd`, `month_usd`):
```bash
lyria generate "<prompt>" -o out.mp3 --json
```

## Prompting Tips
- Specify target duration (45s–5min on `lyria-4`), genre/instruments, mood, BPM, key, vocal style or `Instrumental only`, and section structure (`Intro`, `Verse`, `Chorus`, `Outro`) for best results.
- For multi-turn edits, explicitly name timestamps or sections and state what to keep unchanged.
