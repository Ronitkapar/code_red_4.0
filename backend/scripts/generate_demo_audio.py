"""Generate expressive, human-acted MP3 caller clips for the Person Demo using Gemini TTS."""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent
SCRIPT_PATH = BACKEND_DIR / "data" / "demo_script.json"
OUT_DIR = REPO_DIR / "frontend" / "public" / "audio" / "demo"

load_dotenv(BACKEND_DIR / ".env")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
TTS_MODELS = ("gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts")

VOICE_BY_PROFILE = {
    "new_ramesh": "Puck",
    "returning_anita": "Kore",
    "urgent_demo": "Fenrir",
    "fault_suresh": "Charon",
}

DIRECTIONS: dict[tuple[str, int], str] = {
    ("new_ramesh", 0): (
        "You are Ramesh, a 46-year-old Indian man calling a hospital reception desk while walking into work. "
        "Speak in natural Indian Hinglish phone cadence — polite, slightly rushed, with a tiny upward lilt on 'Hello?' "
        "like you're checking if the line connected."
    ),
    ("new_ramesh", 1): (
        "You are Ramesh, a 46-year-old Indian man giving your registration details over the phone. "
        "Speak warmly, casually, and clearly in natural Indian Hinglish, with a slight pause before your age and insurance name."
    ),
    ("new_ramesh", 2): (
        "You are Ramesh interrupting the receptionist mid-sentence because 9:30 AM won't work for you. "
        "Sound brisk, apologetic, and mildly urgent — 'Arre rukiye' should sound like a genuine mid-thought interjection."
    ),
    ("new_ramesh", 3): (
        "You are Ramesh, relieved and smiling now that the 11:30 AM slot works. "
        "Sound warm, upbeat, and genuinely appreciative."
    ),
    ("returning_anita", 0): (
        "You are Anita, a busy Indian woman in her 30s calling between errands. "
        "Speak in natural, conversational Indian Hinglish — brisk, friendly, slightly multi-tasking, with natural curiosity on the two quick questions at the end."
    ),
    ("returning_anita", 1): (
        "You are Anita following up quickly on the phone. "
        "Sound slightly hurried and curious, with natural Indian conversational inflection."
    ),
    ("urgent_demo", 0): (
        "You are a worried, anxious son calling a hospital reception desk to get a doctor quickly for your father who has chest heaviness and sweating. "
        "Speak fast, breathlessly, and urgently with genuine concern in your voice."
    ),
    ("fault_suresh", 0): (
        "You are Suresh, an impatient middle-aged Indian man calling to check an appointment slot. "
        "Sound slightly brusque and matter-of-fact, like someone who has been waiting on hold."
    ),
    ("fault_suresh", 1): (
        "You are Suresh, noticeably frustrated and worried about whether the doctor is running late. "
        "Let a subtle sigh and genuine concern come through in your voice."
    ),
}


def synthesize_pcm(text: str, voice_name: str, direction: str) -> bytes:
    prompt = (
        f"Audio performance direction: {direction}\n"
        "Speak ONLY the exact line below as a real human on a phone call. "
        "Do not add extra words or narration.\n\n"
        f"Line: {text}"
    )
    last_err = ""
    for model in TTS_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        resp = httpx.post(
            url,
            headers={"x-goog-api-key": GEMINI_API_KEY},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {
                        "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}
                    },
                },
            },
            timeout=45.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            cand = (data.get("candidates") or [{}])[0]
            parts = (cand.get("content") or {}).get("parts") or []
            for part in parts:
                inline = part.get("inlineData") or {}
                if inline.get("data"):
                    return base64.b64decode(inline["data"])
            last_err = f"{model}: no audio ({cand.get('finishReason', 'unknown')})"
        else:
            last_err = f"{model}: HTTP {resp.status_code} {resp.text[:200]}"
    raise RuntimeError(f"Gemini TTS failed: {last_err}")


def pcm_to_mp3(pcm_bytes: bytes, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "s16le",
            "-ar",
            "24000",
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "128k",
            str(out_path),
        ],
        input=pcm_bytes,
        capture_output=True,
        check=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode(errors="ignore"))


def main() -> int:
    if not GEMINI_API_KEY:
        print("GEMINI_API_KEY is not set in backend/.env", file=sys.stderr)
        return 1
    only = set(sys.argv[1:])
    script = json.loads(SCRIPT_PATH.read_text(encoding="utf-8"))
    for profile in script["profiles"]:
        pid = profile["id"]
        voice = VOICE_BY_PROFILE.get(pid, "Puck")
        for idx, utt in enumerate(profile["utterances"]):
            stem = f"{pid}-{idx}"
            if only and stem not in only and pid not in only:
                continue
            direction = DIRECTIONS.get((pid, idx), "Speak naturally in Indian Hinglish.")
            out_path = OUT_DIR / f"{stem}.mp3"
            print(f"Generating {out_path.name} ({voice}, {utt.get('emotion', 'natural')})...")
            pcm = synthesize_pcm(utt["text"], voice, direction)
            pcm_to_mp3(pcm, out_path)
            print(f"  -> wrote {out_path.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
