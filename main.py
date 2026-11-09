
import argparse
import asyncio
import json
import logging
import os
import random
import re
import shutil
import subprocess
import sys
import textwrap
import urllib.error
import urllib.parse
import urllib.request

from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import edge_tts

from dotenv import load_dotenv

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


# ============================================================
# 1. PROJECT CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"
WORK = ROOT / "work"
LOGS = OUTPUT / "logs"

load_dotenv(ROOT / ".env")

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]

MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
VOICE = os.getenv("TTS_VOICE", "en-US-AriaNeural")

WIDTH = 1280
HEIGHT = 720
FPS = 24

SCENE_COUNT = max(
    8,
    min(30, int(os.getenv("SCENE_COUNT", "18")))
)

MIN_WORDS = 1200
MAX_WORDS = 2500

logger = logging.getLogger("healthy_hub")


def setup_logging():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(
                LOGS / "automation.log",
                encoding="utf-8",
            ),
        ],
        force=True,
    )


# ============================================================
# 2. GENERAL UTILITIES
# ============================================================

def require_program(name):
    if not shutil.which(name):
        raise RuntimeError(
            f"{name} is not installed or is missing from PATH."
        )


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_json(path):
    return json.loads(
        path.read_text(encoding="utf-8")
    )


def format_vtt_time(milliseconds):
    milliseconds = max(0, int(milliseconds))

    hours = milliseconds // 3600000
    milliseconds %= 3600000

    minutes = milliseconds // 60000
    milliseconds %= 60000

    seconds = milliseconds // 1000
    milliseconds %= 1000

    return (
        f"{hours:02d}:{minutes:02d}:"
        f"{seconds:02d}.{milliseconds:03d}"
    )


# ============================================================
# 3. GOOGLE OAUTH AUTHENTICATION
# ============================================================

def get_client_config():
    raw = os.getenv(
        "YOUTUBE_CLIENT_SECRETS_JSON", ""
    ).strip()

    if raw:
        return json.loads(raw)

    path = ROOT / "client_secret.json"

    if not path.exists():
        raise RuntimeError(
            "Missing client_secret.json. "
            "Configure YOUTUBE_CLIENT_SECRETS_JSON "
            "in GitHub Actions Secrets."
        )

    return load_json(path)


def get_credentials():

    token_raw = os.getenv(
        "YOUTUBE_TOKEN_JSON", ""
    ).strip()

    token_path = ROOT / "token.json"

    if token_raw:
        creds = Credentials.from_authorized_user_info(
            json.loads(token_raw),
            scopes=SCOPES,
        )

    elif token_path.exists():

        creds = Credentials.from_authorized_user_file(
            str(token_path),
            scopes=SCOPES,
        )

    else:
        creds = None

    # Refresh existing authorization.
    if creds:

        if not creds.refresh_token:
            raise RuntimeError(
                "YouTube token has no refresh_token. "
                "Repeat oauth_setup.py with offline access."
            )

        if not creds.valid:

            if not creds.expired:
                raise RuntimeError(
                    "YouTube credentials are invalid."
                )

            logger.info(
                "Refreshing YouTube access token..."
            )

            creds.refresh(Request())

        # Save updated credentials locally.
        if not token_raw:
            token_path.write_text(
                creds.to_json(),
                encoding="utf-8",
            )

        return creds

    # Never start interactive OAuth in GitHub Actions.
    if os.getenv("GITHUB_ACTIONS") == "true":
        raise RuntimeError(
            "GitHub Actions has no YOUTUBE_TOKEN_JSON. "
            "Generate token.json locally and add its contents "
            "as a repository secret."
        )

    # Local computer authentication.
    config = get_client_config()

    flow = InstalledAppFlow.from_client_config(
        config,
        SCOPES,
    )

    creds = flow.run_local_server(
        port=0,
        access_type="offline",
        prompt="consent",
    )

    token_path.write_text(
        creds.to_json(),
        encoding="utf-8",
    )

    logger.info("YouTube OAuth authentication completed.")

    return creds


def youtube_service():
    return build(
        "youtube",
        "v3",
        credentials=get_credentials(),
        cache_discovery=False,
    )


def verify_channel():

    logger.info("Verifying YouTube channel...")

    service = youtube_service()

    response = (
        service.channels()
        .list(part="snippet,id", mine=True)
        .execute()
    )

    channels = response.get("items", [])

    if not channels:
        raise RuntimeError(
            "No YouTube channel found for this account."
        )

    for channel in channels:
        logger.info(
            "Authorized channel: %s | ID: %s",
            channel["snippet"]["title"],
            channel["id"],
        )

    return service


# ============================================================
# 4. GEMINI AI STORY GENERATION
# ============================================================

def gemini_request(prompt):

    api_key = os.getenv(
        "GEMINI_API_KEY", ""
    ).strip()

    if not api_key:
        raise RuntimeError(
            "Missing GEMINI_API_KEY. "
            "Add it to GitHub Actions Secrets."
        )

    url = (
        "https://generativelanguage.googleapis.com/"
        "v1beta/models/"
        + urllib.parse.quote(MODEL, safe="")
        + ":generateContent?key="
        + urllib.parse.quote(api_key, safe="")
    )

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt}
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.85,
            "responseMimeType": "application/json",
        },
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json"
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=240,
        ) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

    except urllib.error.HTTPError as exc:

        details = exc.read().decode(
            errors="replace"
        )

        raise RuntimeError(
            f"Gemini API error {exc.code}: {details[:1500]}"
        ) from exc

    except urllib.error.URLError as exc:

        raise RuntimeError(
            f"Gemini network error: {exc}"
        ) from exc

    candidates = result.get("candidates", [])

    if not candidates:
        raise RuntimeError(
            "Gemini returned no story. "
            "Check model availability and API quota."
        )

    parts = candidates[0].get(
        "content", {}
    ).get("parts", [])

    raw = "".join(
        part.get("text", "")
        for part in parts
    ).strip()

    raw = re.sub(
        r"^```(?:json)?\s*|\s*```$",
        "",
        raw,
    ).strip()

    try:
        return json.loads(raw)

    except json.JSONDecodeError as exc:
        raise RuntimeError(
            "Gemini did not return valid JSON."
        ) from exc


def create_story():

    logger.info("Generating original moral story with Gemini...")

    prompt = """
Return ONLY valid JSON with exactly these keys:
title, script, description.

Create an original, family-friendly fictional moral story
for a YouTube animation channel called Healthy Hub.

SCRIPT REQUIREMENTS:

- 1,800 to 2,100 English words.
- Strong opening that catches attention.
- Distinct characters with names and personalities.
- Natural and engaging dialogue.
- A meaningful conflict.
- An emotional turning point.
- A satisfying ending.
- A practical and memorable life lesson.
- Simple English that is easy to understand.
- Vivid settings that can be illustrated.
- Smooth narration suitable for text-to-speech.

Do not include scene directions, headings,
timestamps, or camera instructions in the script.

Do not copy existing stories.
Do not use copyrighted characters.

TITLE:
Create a short, attractive YouTube title.

DESCRIPTION:
Write 2-4 sentences.
Explain that this is an original fictional story
with a meaningful life lesson.

Return valid JSON only.
"""

    data = gemini_request(prompt)

    title = str(
        data.get("title", "")
    ).strip()

    script = str(
        data.get("script", "")
    ).strip()

    description = str(
        data.get("description", "")
    ).strip()

    words = len(script.split())

    if not title:
        raise RuntimeError(
            "Gemini generated an empty title."
        )

    if words < MIN_WORDS:
        raise RuntimeError(
            f"Story contains only {words} words. "
            f"Minimum required: {MIN_WORDS}."
        )

    if words > MAX_WORDS:
        raise RuntimeError(
            f"Story contains {words} words. "
            f"Maximum allowed: {MAX_WORDS}."
        )

    story = {
        "title": title[:95],
        "script": script,
        "description": description,
    }

    OUTPUT.mkdir(parents=True, exist_ok=True)

    save_json(
        OUTPUT / "story.json",
        story,
    )

    (OUTPUT / "story.txt").write_text(
        script,
        encoding="utf-8",
    )

    logger.info(
        "Story generated successfully: %s (%s words)",
        title,
        words,
    )

    return story


# ============================================================
# 5. ILLUSTRATED SCENE GENERATION
# ============================================================

def get_font(size, bold=False):

    if bold:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
        ]
    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "C:/Windows/Fonts/arial.ttf",
        ]

    for candidate in candidates:

        if Path(candidate).exists():
            return ImageFont.truetype(
                candidate,
                size,
            )

    return ImageFont.load_default()


def draw_scene(path, title, cue, index):

    rng = random.Random(
        index * 871 + sum(map(ord, title))
    )

    palette = [
        ("#dceefa", "#79b6a5", "#f7d58b"),
        ("#f7e4d5", "#d88f72", "#a6c8a1"),
        ("#e9e1f8", "#8c82bc", "#f3c86a"),
        ("#dcebd8", "#6e9f78", "#f2c6a2"),
    ]

    sky, hill, accent = palette[
        index % len(palette)
    ]

    image = Image.new(
        "RGB",
        (WIDTH, HEIGHT),
        sky,
    )

    draw = ImageDraw.Draw(image)

    # Sun.
    sx = rng.randint(950, 1120)
    sy = rng.randint(90, 180)

    draw.ellipse(
        (sx-45, sy-45, sx+45, sy+45),
        fill=accent,
    )

    # Landscape.
    draw.ellipse(
        (-160, 390, 650, 920),
        fill=hill,
    )

    draw.ellipse(
        (400, 420, 1400, 950),
        fill=hill,
    )

    # Small mountain.
    draw.polygon(
        [(520, 720), (760, 720), (680, 430)],
        fill="#d9c29b",
    )

    # Houses.
    for x in (140, 930):

        y = rng.randint(390, 450)

        draw.rectangle(
            (x, y, x+160, y+115),
            fill="#fff5df",
            outline="#765f50",
            width=4,
        )

        draw.polygon(
            [
                (x-15, y),
                (x+80, y-70),
                (x+175, y),
            ],
            fill=accent,
        )

        draw.rectangle(
            (x+65, y+50, x+100, y+115),
            fill="#9b725c",
        )

        draw.rectangle(
            (x+18, y+25, x+50, y+55),
            fill="#8ec5d8",
        )

    # Main character.
    cx = rng.randint(480, 800)
    cy = rng.randint(405, 460)

    skin = (
        "#b87956"
        if index % 2
        else "#e0ae82"
    )

    draw.ellipse(
        (cx-38, cy-100, cx+38, cy-24),
        fill=skin,
        outline="#5b493f",
        width=3,
    )

    draw.pieslice(
        (cx-42, cy-108, cx+42, cy-18),
        180,
        360,
        fill="#47352f",
    )

    clothes = [
        "#496e9c",
        "#bd6b58",
        "#6d8b55",
        "#9470a5",
    ]

    draw.rounded_rectangle(
        (cx-52, cy-22, cx+52, cy+135),
        radius=25,
        fill=clothes[index % len(clothes)],
        outline="#4b4b4b",
        width=3,
    )

    draw.line(
        (cx-28, cy+130, cx-42, cy+200),
        fill="#51443c",
        width=18,
    )

    draw.line(
        (cx+28, cy+130, cx+42, cy+200),
        fill="#51443c",
        width=18,
    )

    # Caption panel.
    draw.rounded_rectangle(
        (50, HEIGHT-185, WIDTH-50, HEIGHT-30),
        radius=24,
        fill="#142c3b",
    )

    draw.text(
        (78, HEIGHT-164),
        title[:58],
        font=get_font(27, True),
        fill="white",
    )

    short_cue = textwrap.shorten(
        re.sub(r"\s+", " ", cue),
        width=105,
        placeholder="...",
    )

    draw.text(
        (78, HEIGHT-112),
        short_cue,
        font=get_font(21),
        fill="#e7edf0",
    )

    image.save(
        path,
        format="JPEG",
        quality=92,
    )


def scene_cues(script, count):

    sentences = re.split(
        r"(?<=[.!?])\s+",
        script,
    )

    return [
        " ".join(
            sentences[
                i * len(sentences) // count:
                (i + 1) * len(sentences) // count
            ]
        ).strip()
        for i in range(count)
    ]


# ============================================================
# 6. EDGE TTS NARRATION AND REAL WEBVTT SUBTITLES
# ============================================================

async def generate_narration(script, audio_path, caption_path):

    communicate = edge_tts.Communicate(
        script,
        VOICE,
        rate="-5%",
    )

    boundaries = []

    with open(audio_path, "wb") as audio_file:

        async for chunk in communicate.stream():

            if chunk["type"] == "audio":

                audio_file.write(
                    chunk["data"]
                )

            elif chunk["type"] == "WordBoundary":

                data = chunk["offset"]

                duration_ticks = chunk["duration"]

                # Edge TTS offsets use 100-nanosecond ticks.
                start_ms = data / 10000

                end_ms = (
                    data + duration_ticks
                ) / 10000

                word = chunk["text"].strip()

                if word:
                    boundaries.append(
                        (start_ms, end_ms, word)
                    )

    if not audio_path.exists() or audio_path.stat().st_size == 0:
        raise RuntimeError(
            "Edge TTS did not generate audio."
        )

    # Group word boundaries into readable subtitle cues.
    subtitle_lines = ["WEBVTT", ""]

    group_size = 8

    for i in range(0, len(boundaries), group_size):

        group = boundaries[
            i:i + group_size
        ]

        start = group[0][0]
        end = group[-1][1]

        words = " ".join(
            item[2] for item in group
        )

        subtitle_lines.extend([
            (
                f"{format_vtt_time(start)} --> "
                f"{format_vtt_time(end)}"
            ),
            words,
            "",
        ])

    caption_path.write_text(
        "\n".join(subtitle_lines),
        encoding="utf-8",
    )

    logger.info(
        "Narration and %s subtitle words generated.",
        len(boundaries),
    )


# ============================================================
# 7. AUDIO DURATION
# ============================================================

def get_audio_duration(path):

    result = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    return float(result.stdout.strip())


# ============================================================
# 8. VIDEO RENDERING
# ============================================================

def render_video(story):

    require_program("ffmpeg")
    require_program("ffprobe")

    OUTPUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)

    audio = WORK / "narration.mp3"
    captions = OUTPUT / "captions.vtt"

    logger.info("Generating voice narration...")

    asyncio.run(
        generate_narration(
            story["script"],
            audio,
            captions,
        )
    )

    total_duration = get_audio_duration(audio)

    cues = scene_cues(
        story["script"],
        SCENE_COUNT,
    )

    scene_duration = total_duration / len(cues)

    clips = []

    logger.info(
        "Rendering %s illustrated scenes...",
        len(cues),
    )

    for index, cue in enumerate(cues):

        still = WORK / f"scene_{index:02d}.jpg"

        clip = WORK / f"scene_{index:02d}.mp4"

        draw_scene(
            still,
            story["title"],
            cue,
            index,
        )

        video_filter = (
            f"zoompan=z='min(zoom+0.00035,1.08)':"
            f"x='iw/2-(iw/zoom/2)':"
            f"y='ih/2-(ih/zoom/2)':"
            f"d=1:s={WIDTH}x{HEIGHT}:fps={FPS},"
            "format=yuv420p"
        )

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel", "error",
                "-loop", "1",
                "-framerate", str(FPS),
                "-i", str(still),
                "-t", f"{scene_duration:.3f}",
                "-vf", video_filter,
                "-an",
                "-c:v", "libx264",
                "-preset", "ultrafast",
                "-crf", "27",
                "-pix_fmt", "yuv420p",
                "-r", str(FPS),
                str(clip),
            ],
            check=True,
        )

        clips.append(clip)

        logger.info(
            "Rendered scene %s/%s",
            index + 1,
            len(cues),
        )

    concat_file = WORK / "concat.txt"

    concat_file.write_text(
        "".join(
            "file '" + clip.resolve().as_posix() + "'\n"
            for clip in clips
        ),
        encoding="utf-8",
    )

    final_video = OUTPUT / "moral_story_private.mp4"

    logger.info("Combining scenes and narration...")

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel", "error",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_file),
            "-i", str(audio),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "aac",
            "-b:a", "160k",
            "-shorte