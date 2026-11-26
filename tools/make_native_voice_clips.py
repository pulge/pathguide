#!/usr/bin/env python3
"""Generate studio-clear, loudness-normalized English voice guide MP3 clips for the native app.

Uses open-source Piper neural TTS (`en_US-lessac-high`, MIT license) and FFmpeg
to produce loud (-13 LUFS), crisp mono MP3 clips bundled in `native/assets/voice/`.

This is a dev-time asset generator (not imported by `alerts/`, which stays Python stdlib-only).
Run from repo root using the local venv:
    native/.tools/tts-venv/Scripts/python.exe tools/make_native_voice_clips.py
"""

from __future__ import annotations

import pathlib
import subprocess
import sys
import tempfile
import urllib.request
import wave

ROOT = pathlib.Path(__file__).resolve().parent.parent
VOICE_DIR = ROOT / "native" / ".tools" / "piper-voices"
OUT_DIR = ROOT / "native" / "assets" / "voice"

VOICE_NAME = "en_US-lessac-high"
HF_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/high"

# Each entry: (clip_id, exact_app_text, tts_spoken_text_with_pronunciation_hints)
CLIPS: list[tuple[str, str, str]] = [
    (
        "role_welcome",
        "Welcome to PathGuide. Double tap anywhere on the screen for Wearer mode.",
        "Welcome to Path Guide. Double tap anywhere on the screen for Wearer mode.",
    ),
    (
        "wearer_welcome",
        "Wearer mode opened. Swipe right to hear the 5 gesture instructions, swipe left to go back, or draw a circle to mute.",
        "Wearer mode opened. Swipe right to hear the 5 gesture instructions, swipe left to go back, or draw a circle to mute.",
    ),
    (
        "guide_1",
        "Instruction 1 of 5. Emergency S O S. Tap the screen 7 or more times quickly to alert your caregivers right away. Swipe right for the next instruction, or draw a circle to mute.",
        "Instruction 1 of 5. Emergency S, O, S. Tap the screen 7 or more times quickly to alert your caregivers right away. Swipe right for the next instruction, or draw a circle to mute.",
    ),
    (
        "guide_2",
        "Instruction 2 of 5. Live location and route learning start on automatically. Draw an L shape, down then right, to turn location sharing on or off.",
        "Instruction 2 of 5. Live location and route learning start on automatically. Draw an L shape, down then right, to turn location sharing on or off.",
    ),
    (
        "guide_3",
        "Instruction 3 of 5. Swipe down in an I line anytime to restart these instructions. Swipe right for next, swipe left to go back, double tap to repeat, or draw a circle to mute speech.",
        "Instruction 3 of 5. Swipe down in an I line anytime to restart these instructions. Swipe right for next, swipe left to go back, double tap to repeat, or draw a circle to mute speech.",
    ),
    (
        "guide_4",
        "Instruction 4 of 5. Microphone alerts. Triple tap anywhere to turn the microphone on or off. It listens for sudden loud sounds and crowded areas to alert your bodyband.",
        "Instruction 4 of 5. Microphone alerts. Triple tap anywhere to turn the microphone on or off. It listens for sudden loud sounds and crowded areas to alert your body band.",
    ),
    (
        "guide_5",
        "Instruction 5 of 5. Status and battery. Tap once for quick status. Hold the screen, or swipe up, to hear your band connection, phone battery, and latest alert.",
        "Instruction 5 of 5. Status and battery. Tap once for quick status. Hold the screen, or swipe up, to hear your band connection, phone battery, and latest alert.",
    ),
    (
        "wearer_opened",
        "Wearer mode opened.",
        "Wearer mode opened.",
    ),
    (
        "guardian_opened",
        "Guardian mode opened.",
        "Guardian mode opened.",
    ),
    (
        "gps_on",
        "Live location sharing started.",
        "Live location sharing started.",
    ),
    (
        "gps_off",
        "Location sharing stopped.",
        "Location sharing stopped.",
    ),
    (
        "sos_confirm",
        "Send an SOS alert now? Say 1 for yes, send SOS, or say 2 to cancel.",
        "Send an S, O, S alert now? Say 1 for yes, send S, O, S, or say 2 to cancel.",
    ),
    (
        "sos_sent",
        "SOS alert sent to your caregivers.",
        "S, O, S alert sent to your caregivers.",
    ),
    (
        "sos_cancelled",
        "SOS cancelled.",
        "S, O, S cancelled.",
    ),
    (
        "sos_hint",
        "Tap 7 or more times quickly to send Emergency S O S.",
        "Tap 7 or more times quickly to send Emergency S, O, S.",
    ),
    (
        "sos_alarm",
        "Emergency S O S. Wearer needs help.",
        "Emergency S, O, S! Wearer needs help!",
    ),
    (
        "alert_offline",
        "Alert. Band went offline.",
        "Alert. Band went offline.",
    ),
    (
        "alert_route",
        "Alert. Wearer is away from familiar routes.",
        "Alert. Wearer is away from familiar routes.",
    ),
    (
        "alert_low_battery",
        "Alert. Bodyband battery is low.",
        "Alert. Body band battery is low.",
    ),
    (
        "not_paired_sos",
        "Phone is not paired yet. Switch to UI mode at the top right to pair with your caregiver.",
        "Phone is not paired yet. Switch to U, I mode at the top right to pair with your caregiver.",
    ),
    (
        "not_paired_gps",
        "Phone is not paired yet. Switch to UI mode at the top right to pair.",
        "Phone is not paired yet. Switch to U, I mode at the top right to pair.",
    ),
    (
        "mic_on",
        "Microphone active for loud sound and crowd alerts.",
        "Microphone active for loud sound and crowd alerts.",
    ),
    (
        "mic_off",
        "Microphone paused.",
        "Microphone paused.",
    ),
]


def ensure_voice_model() -> tuple[pathlib.Path, pathlib.Path]:
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    model_path = VOICE_DIR / f"{VOICE_NAME}.onnx"
    config_path = VOICE_DIR / f"{VOICE_NAME}.onnx.json"
    for filename, target in [
        (f"{VOICE_NAME}.onnx", model_path),
        (f"{VOICE_NAME}.onnx.json", config_path),
    ]:
        if target.exists() and target.stat().st_size > 100:
            continue
        url = f"{HF_BASE}/{filename}"
        print(f"Downloading {url} -> {target.name} ...")
        urllib.request.urlretrieve(url, target)
    return model_path, config_path


def synthesize_wav(voice, text: str, wav_path: pathlib.Path) -> None:
    from piper.config import SynthesisConfig

    syn_cfg = SynthesisConfig(
        length_scale=1.02,
        noise_scale=0.5,
        noise_w_scale=0.7,
        volume=1.0,
        normalize_audio=True,
    )
    with wave.open(str(wav_path), "wb") as wf:
        voice.synthesize_wav(text, wf, syn_config=syn_cfg)


def encode_loud_mp3(wav_path: pathlib.Path, mp3_path: pathlib.Path) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(wav_path),
        "-af",
        "highpass=f=85,loudnorm=I=-13:TP=-1.0:LRA=7",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "64k",
        "-ar",
        "24000",
        "-ac",
        "1",
        str(mp3_path),
    ]
    subprocess.run(cmd, check=True)


def main() -> int:
    try:
        from piper.voice import PiperVoice
    except ImportError:
        print(
            "piper-tts is not installed in this Python environment.\n"
            "Run with: native/.tools/tts-venv/Scripts/python.exe tools/make_native_voice_clips.py",
            file=sys.stderr,
        )
        return 1

    model_path, config_path = ensure_voice_model()
    print(f"Loading English Piper voice {model_path.name} ...")
    voice = PiperVoice.load(str(model_path), config_path=str(config_path))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    total_bytes = 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = pathlib.Path(tmp)
        for clip_id, _app_text, spoken_text in CLIPS:
            wav_path = tmp_dir / f"{clip_id}.wav"
            mp3_path = OUT_DIR / f"{clip_id}.mp3"
            synthesize_wav(voice, spoken_text, wav_path)
            encode_loud_mp3(wav_path, mp3_path)
            size = mp3_path.stat().st_size
            total_bytes += size
            print(f"  {mp3_path.name:24s} {size // 1024:4d} KB")

    print(f"Generated {len(CLIPS)} clips ({total_bytes / 1024:.1f} KB total) in {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
