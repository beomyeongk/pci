import base64
import os
import subprocess
import tempfile
import requests


AUDIO_ANALYSIS_PROMPT = (
    "Analyze all sounds in this audio clip and reply in the exact format below:\n"
    "- Speech: <verbatim transcription in the original spoken language, or \"None\">\n"
    "- Ambient/SFX: <describe ALL non-speech sounds including weather, wind, footsteps, music, environmental noise, and sound effects, or \"None\">\n"
    "Do not ignore subtle background or environmental sounds. Do not add greetings or extra explanations."
)


_MIME_TO_EXT = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "video/x-matroska": ".mkv",
    "video/ogg": ".ogv",
    "video/avi": ".avi",
    "video/x-msvideo": ".avi",
}


def extract_audio_from_video_data_url(video_data_url: str, timeout: int = 30) -> str | None:
    """Extract a 16kHz mono WAV audio track from a base64 video data URL.

    Returns raw base64-encoded WAV data (without data: prefix), or None if
    extraction fails or the video has no audio stream.
    """
    if not isinstance(video_data_url, str) or ";base64," not in video_data_url:
        return None

    header, b64_data = video_data_url.split(";base64,", 1)
    mime = header[5:].lower().strip() if header.startswith("data:") else ""
    ext = _MIME_TO_EXT.get(mime, ".mp4")

    try:
        video_bytes = base64.b64decode(b64_data)
    except Exception as e:
        print(f"Audio extraction skipped (invalid base64): {e}")
        return None

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            in_path = os.path.join(tmpdir, f"input{ext}")
            out_path = os.path.join(tmpdir, "audio.wav")

            with open(in_path, "wb") as f:
                f.write(video_bytes)

            result = subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    in_path,
                    "-vn",
                    "-acodec",
                    "pcm_s16le",
                    "-ar",
                    "16000",
                    "-ac",
                    "1",
                    out_path,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=timeout,
            )

            if result.returncode != 0 or not os.path.exists(out_path):
                err = result.stderr.decode("utf-8", errors="replace").strip()
                if err:
                    print(f"Audio extraction skipped (ffmpeg): {err}")
                return None

            with open(out_path, "rb") as f:
                wav_bytes = f.read()

            if not wav_bytes:
                return None

            return base64.b64encode(wav_bytes).decode("ascii")
    except FileNotFoundError:
        print("Audio extraction skipped: ffmpeg not found in PATH")
        return None
    except subprocess.TimeoutExpired:
        print(f"Audio extraction skipped: ffmpeg timed out after {timeout}s")
        return None
    except Exception as e:
        print(f"Audio extraction error: {e}")
        return None


def build_input_audio_block(audio_b64: str, audio_format: str = "wav") -> dict:
    """Build an OpenAI-compatible input_audio content block (vLLM / llama-server)."""
    return {
        "type": "input_audio",
        "input_audio": {
            "data": audio_b64,
            "format": audio_format,
        },
    }


def transcribe_video_audio(
    video_data_url: str,
    api_url: str,
    model_name: str,
    extract_timeout: int = 30,
    request_timeout: int = 60,
    payload_builder=None,
) -> str | None:
    """Extract audio from a video data URL and transcribe/summarize it via the model."""
    audio_b64 = extract_audio_from_video_data_url(video_data_url, timeout=extract_timeout)
    if not audio_b64:
        return None

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": AUDIO_ANALYSIS_PROMPT},
                build_input_audio_block(audio_b64, "wav"),
            ],
        }
    ]

    if payload_builder is not None:
        payload = payload_builder(messages)
    else:
        payload = {
            "model": model_name,
            "messages": messages,
            "max_tokens": 512,
            "temperature": 0.0,
            "stream": False,
        }

    try:
        res = requests.post(api_url, json=payload, timeout=request_timeout)
        if not res.ok:
            print(f"[vLLM Audio Error] status={res.status_code} body={res.text}", flush=True)
            res.raise_for_status()
        data = res.json()
        choices = data.get("choices") or []
        if not choices:
            return None
        content = (choices[0].get("message", {}).get("content") or "").strip()
        if not content or content.strip(".\"'` ").upper() == "NONE":
            return None
        return content
    except Exception as e:
        print(f"Audio transcription skipped: {e}", flush=True)
        return None
