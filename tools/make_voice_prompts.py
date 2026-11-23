"""Make the voice clips for the wearer's guided setup (/initialize), from the words in alerts/pathguide_alerts/texts.py.

    python tools/make_voice_prompts.py            # make or refresh the clips in alerts/voice/
    python tools/make_voice_prompts.py --list     # show the voices installed on this PC
    python tools/make_voice_prompts.py --voice "Microsoft Zira Desktop" --force

It uses the text-to-speech voice built into Windows (no internet, no account) and ffmpeg to turn the sound into the
Opus format Telegram plays as a voice message. A person can instead record the clips: put alerts/voice/<name>.ogg
(or .mp3 or .m4a) in place with the same names (welcome, code, location, ...) and the bot sends those. If the words
in texts.py change, run this again: a test fails while a clip no longer matches its words.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "alerts"))
from pathguide_alerts.onboarding import VOICE_STEPS  # noqa: E402
from pathguide_alerts.texts import TEXT  # noqa: E402

VOICE_DIR = REPO / "alerts" / "voice"
MANIFEST = VOICE_DIR / "manifest.json"
DEFAULT_VOICE = "Microsoft Zira Desktop"

SPEAK = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
         "$s.SelectVoice($env:PG_VOICE); $s.Rate = -1; $s.SetOutputToWaveFile($env:PG_OUT); "
         "$s.Speak([IO.File]::ReadAllText($env:PG_TEXT, [Text.Encoding]::UTF8)); $s.Dispose()")
LIST = ("Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() | "
        "ForEach-Object { $_.VoiceInfo.Name + ' (' + $_.VoiceInfo.Culture + ')' }")


def words(name):
    return TEXT["ob_" + name]


def digest(name):
    return hashlib.sha256(words(name).encode("utf-8")).hexdigest()


def powershell(script, env=None):
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                          env={**os.environ, **(env or {})}, timeout=120)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--voice", default=DEFAULT_VOICE, help=f"the Windows voice to use (default: {DEFAULT_VOICE})")
    p.add_argument("--force", action="store_true", help="make every clip again, even if its words did not change")
    p.add_argument("--list", action="store_true", help="show the voices installed on this PC and stop")
    args = p.parse_args(argv)
    if args.list:
        r = powershell(LIST)
        print(r.stdout.strip() or r.stderr.strip() or "no voices found")
        return 0
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("[ !! ] ffmpeg was not found, and it turns the sound into a Telegram voice message. Run this command to install it, "
              "then open a new window and run this script again: winget install Gyan.FFmpeg")
        return 1
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = {}
    if manifest.get("voice") != args.voice:
        args.force = True  # another voice: every clip changes
    clips = {} if args.force else dict(manifest.get("clips", {}))
    made = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name in VOICE_STEPS:
            target = VOICE_DIR / f"{name}.ogg"
            if clips.get(name) == digest(name) and target.is_file():
                continue
            text_file, wav = Path(tmp) / f"{name}.txt", Path(tmp) / f"{name}.wav"
            text_file.write_text(words(name), encoding="utf-8")
            r = powershell(SPEAK, {"PG_VOICE": args.voice, "PG_OUT": str(wav), "PG_TEXT": str(text_file)})
            if r.returncode != 0 or not wav.is_file():
                print(f"[ !! ] the Windows voice failed for '{name}': {(r.stderr or r.stdout).strip()[:200]}. Run this command to see the voices: python tools/make_voice_prompts.py --list")
                return 1
            c = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "libopus", "-b:a", "24k", "-ac", "1",
                                "-application", "voip", str(target)], capture_output=True, text=True)
            if c.returncode != 0:
                print(f"[ !! ] ffmpeg could not make '{name}': {c.stderr.strip()[:200]}")
                return 1
            clips[name] = digest(name)
            made += 1
            print(f"[ ok ] {name}.ogg  ({target.stat().st_size // 1024} KB)")
    MANIFEST.write_text(json.dumps({"voice": args.voice, "clips": clips}, indent=2) + "\n", encoding="utf-8")
    print(f"[ ok ] {made} clip(s) made, {len(VOICE_STEPS) - made} already up to date, in {VOICE_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
