import argparse
import asyncio
import json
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
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

ROOT = Path(__file__).resolve().parent
OUTPUT, WORK = ROOT / "output", ROOT / "work"
load_dotenv(ROOT / ".env")
SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.force-ssl"]
MODEL = os.getenv("GEMINI_MODEL") or "gemini-3.8-flash"
VOICE = os.getenv("TTS_VOICE", "en-US-AriaNeural")
WIDTH, HEIGHT, FPS = 1280, 720, 24
SCENE_COUNT = max(8, min(30, int(os.getenv("SCENE_COUNT", "18"))))


def read_json(env_name, file_env, default_file):
    raw = os.getenv(env_name, "").strip()
    if raw:
        return json.loads(raw)
    path = Path(os.getenv(file_env, default_file))
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        raise RuntimeError(f"Missing {path.name}; follow the OAuth steps in README.md.")
    return json.loads(path.read_text(encoding="utf-8"))


def credentials():
    raw = os.getenv("YOUTUBE_TOKEN_JSON", "").strip()
    if raw:
        creds = Credentials.from_authorized_user_info(json.loads(raw), scopes=SCOPES)
        if not creds.refresh_token:
            raise RuntimeError("YOUTUBE_TOKEN_JSON lacks refresh_token; repeat local OAuth setup.")
        return creds
    token = ROOT / os.getenv("YOUTUBE_TOKEN_FILE", "token.json")
    if token.exists():
        creds = Credentials.from_authorized_user_file(str(token), scopes=SCOPES)
        if creds.refresh_token:
            return creds
    info = read_json("YOUTUBE_CLIENT_SECRETS_JSON", "YOUTUBE_CLIENT_SECRETS", "client_secret.json")
    flow = InstalledAppFlow.from_client_config(info, SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    token.write_text(creds.to_json(), encoding="utf-8")
    return creds


def youtube():
    return build("youtube", "v3", credentials=credentials(), cache_discovery=False)


def whoami():
    items = youtube().channels().list(part="snippet,id", mine=True).execute().get("items", [])
    if not items:
        raise RuntimeError("OAuth succeeded but no YouTube channel was returned.")
    for item in items:
        print(f"Authorized channel: {item['snippet']['title']} | ID {item['id']}")
    print("Confirm this is the intended channel before generating uploads.")


def gemini(prompt):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Set GEMINI_API_KEY from Google AI Studio in your local .env or GitHub secret.")
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           + urllib.parse.quote(MODEL, safe="") + ":generateContent?key=" + urllib.parse.quote(key, safe=""))
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"}}
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as response:
            result = json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Gemini HTTP {exc.code}: {exc.read().decode(errors='replace')[:1000]}") from exc
    candidates = result.get("candidates", [])
    if not candidates:
        raise RuntimeError("Gemini returned no content; check model access and API quota.")
    raw = "".join(p.get("text", "") for p in candidates[0].get("content", {}).get("parts", []))
    fence = chr(96) * 3
    raw = raw.strip().removeprefix(fence + "json").removeprefix(fence).removesuffix(fence).strip()
    data = json.loads(raw)
    title, script = str(data.get("title", "")).strip(), str(data.get("script", "")).strip()
    words = len(script.split())
    if not title or words < 1200:
        raise RuntimeError(f"Story has only {words} words; need at least 1,200 for a long-form narration.")
    data["title"], data["script"] = title[:95], script
    data["description"] = str(data.get("description", "")).strip()
    return data


def create_story():
    prompt = """
Return only valid JSON with keys title, script, description. Write an original, family-friendly,
fictional moral story for a YouTube animation. The spoken English script must be 1,800-2,100 words,
with a compelling opening, distinct characters, natural dialogue, a meaningful conflict and turning
point, satisfying ending, and an earned practical life lesson. Use vivid, easy-to-illustrate settings.
Do not copy existing stories or use copyrighted characters, stage directions, or headings in the script.
Description: 2-4 sentences; say it is an original fictional story with a life lesson.
"""
    story = gemini(prompt)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "story.json").write_text(json.dumps(story, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUTPUT / "story.txt").write_text(story["script"], encoding="utf-8")
    print(f"Story ready: {story['title']} ({len(story['script'].split())} words)")
    return story


def font(size, bold=False):
    candidates = (["C:/Windows/Fonts/arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
                  if bold else ["C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"])
    for name in candidates:
        if Path(name).exists():
            return ImageFont.truetype(name, size)
    return ImageFont.load_default()


def draw_scene(path, title, cue, index):
    rng = random.Random(index * 871 + sum(map(ord, title)))
    palette = [("#dceefa", "#79b6a5", "#f7d58b"), ("#f7e4d5", "#d88f72", "#a6c8a1"),
               ("#e9e1f8", "#8c82bc", "#f3c86a"), ("#dcebd8", "#6e9f78", "#f2c6a2")]
    sky, hill, accent = palette[index % len(palette)]
    im = Image.new("RGB", (WIDTH, HEIGHT), sky)
    d = ImageDraw.Draw(im)
    sx, sy = rng.randint(950, 1120), rng.randint(90, 180)
    d.ellipse((sx-45, sy-45, sx+45, sy+45), fill=accent)
    d.ellipse((-160, 390, 650, 920), fill=hill)
    d.ellipse((400, 420, 1400, 950), fill=hill)
    d.polygon([(520,720),(760,720),(680,430)], fill="#d9c29b")
    for x in (140, 930):
        y = rng.randint(390, 450)
        d.rectangle((x,y,x+160,y+115), fill="#fff5df", outline="#765f50", width=4)
        d.polygon([(x-15,y),(x+80,y-70),(x+175,y)], fill=accent)
        d.rectangle((x+65,y+50,x+100,y+115), fill="#9b725c")
        d.rectangle((x+18,y+25,x+50,y+55), fill="#8ec5d8")
    cx, cy = rng.randint(480, 800), rng.randint(405, 460)
    skin = "#b87956" if index % 2 else "#e0ae82"
    d.ellipse((cx-38,cy-100,cx+38,cy-24), fill=skin, outline="#5b493f", width=3)
    d.pieslice((cx-42,cy-108,cx+42,cy-18), 180, 360, fill="#47352f")
    d.rounded_rectangle((cx-52,cy-22,cx+52,cy+135), radius=25,
                        fill=["#496e9c","#bd6b58","#6d8b55","#9470a5"][index%4],
                        outline="#4b4b4b", width=3)
    d.line((cx-28,cy+130,cx-42,cy+200), fill="#51443c", width=18)
    d.line((cx+28,cy+130,cx+42,cy+200), fill="#51443c", width=18)
    d.rounded_rectangle((50, HEIGHT-185, WIDTH-50, HEIGHT-30), radius=24, fill="#142c3b")
    d.text((78, HEIGHT-164), title[:58], font=font(27, True), fill="white")
    d.text((78, HEIGHT-112), textwrap.shorten(re.sub(r"\s+", " ", cue), width=105, placeholder="…"),
           font=font(21), fill="#e7edf0")
    im.save(path, quality=92)


def scene_cues(script, count):
    sentences = re.split(r"(?<=[.!?])\s+", script)
    return [" ".join(sentences[i*len(sentences)//count:(i+1)*len(sentences)//count]).strip()
            for i in range(count)]


def require_program(name):
    if not shutil.which(name):
        raise RuntimeError(f"Install {name} and add it to PATH before running.")


async def narration(script, audio, captions):
    await edge_tts.Communicate(script, VOICE, rate="-5%").save(str(audio), str(captions))


def duration(path):
    result = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration",
        "-of","default=noprint_wrappers=1:nokey=1",str(path)], capture_output=True, text=True, check=True)
    return float(result.stdout.strip())


def render(story):
    require_program("ffmpeg")
    require_program("ffprobe")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    audio, captions = WORK / "narration.mp3", OUTPUT / "captions.vtt"
    asyncio.run(narration(story["script"], audio, captions))
    total = duration(audio)
    clips = []
    cues = scene_cues(story["script"], SCENE_COUNT)
    for i, cue in enumerate(cues):
        still, clip = WORK / f"scene_{i:02d}.jpg", WORK / f"scene_{i:02d}.mp4"
        draw_scene(still, story["title"], cue, i)
        vf = (f"zoompan=z='min(zoom+0.00035,1.08)':x='iw/2-(iw/zoom/2)':"
              f"y='ih/2-(ih/zoom/2)':d=1:s={WIDTH}x{HEIGHT}:fps={FPS},format=yuv420p")
        subprocess.run(["ffmpeg","-y","-loglevel","error","-loop","1","-framerate",str(FPS),
            "-i",str(still),"-t",f"{total/len(cues):.3f}","-vf",vf,"-an","-c:v","libx264",
            "-preset","ultrafast","-crf","27","-pix_fmt","yuv420p","-r",str(FPS),str(clip)], check=True)
        clips.append(clip)
        print(f"Rendered scene {i+1}/{len(cues)}")
    concat = WORK / "concat.txt"
    concat.write_text("".join("file '" + p.resolve().as_posix() + "'\n" for p in clips), encoding="utf-8")
    final = OUTPUT / "moral_story_private.mp4"
    subprocess.run(["ffmpeg","-y","-loglevel","error","-f","concat","-safe","0","-i",str(concat),
        "-i",str(audio),"-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac",
        "-b:a","160k","-shortest","-movflags","+faststart",str(final)], check=True)
    print(f"Rendered {final}; narration is {total/60:.1f} minutes.")
    return final, captions


def upload(story, video, captions):
    service = youtube()
    if os.getenv("YOUTUBE_PRIVACY_STATUS", "private").lower() != "private":
        raise RuntimeError("Safety guard: uploads must remain PRIVATE.")
    description = (story.get("description","").strip() +
        "\n\nAn original fictional moral story with a life lesson. Created with AI-assisted writing and illustrated animation.")[:4900]
    body = {"snippet":{"title":story["title"][:95],"description":description,
            "tags":["moral story","life lesson","animated story","family friendly","original story"],
            "categoryId":"22","defaultLanguage":"en"},
            "status":{"privacyStatus":"private","selfDeclaredMadeForKids":False}}
    media = MediaFileUpload(str(video), mimetype="video/mp4", resumable=True, chunksize=8*1024*1024)
    req = service.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        progress, response = req.next_chunk()
        if progress:
            print(f"Upload {int(progress.progress()*100)}%")
    vid = response["id"]
    print(f"PRIVATE upload: https://www.youtube.com/watch?v={vid}")
    try:
        service.captions().insert(part="snippet", body={"snippet":{"videoId":vid,
            "language":"en","name":"English captions","isDraft":False}},
            media_body=MediaFileUpload(str(captions), mimetype="text/vtt", resumable=False)).execute()
        print("Captions uploaded.")
    except Exception as exc:
        print(f"Caption upload warning: {exc}; output/captions.vtt can be added manually.")
    (OUTPUT / "upload_result.json").write_text(json.dumps({"video_id":vid,
        "url":f"https://www.youtube.com/watch?v={vid}","privacy":"private",
        "uploaded_at":datetime.now(timezone.utc).isoformat()}, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["run","whoami"])
    args = parser.parse_args()
    if args.command == "whoami":
        whoami()
        return
    whoami()
    story = create_story()
    video, captions = render(story)
    upload(story, video, captions)
    print("Finished. Video visibility is PRIVATE; review it in YouTube Studio.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        raise SystemExit(130)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)

import argparse
import logging
import os
import sys
from pathlib import Path

from config import (
    CHANNEL_NAME,
    VIDEO_TOPIC,
    TARGET_DURATION_MINUTES,
    OUTPUT_DIR,
)

from script_generator import generate_script
from voice_generator import generate_voice
from video_maker import make_video
from seo_generator import generate_seo


def setup_logging():
    """Save workflow logs to a file and display them in the terminal."""
    log_dir = Path(OUTPUT_DIR) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(
                log_dir / "automation.log",
                encoding="utf-8",
            ),
        ],
    )


def run_workflow(topic, duration, upload=False):
    """Run the YouTube content workflow from start to finish."""
    logger = logging.getLogger("healthy_hub")

    logger.info("Starting %s automation", CHANNEL_NAME)
    logger.info("Topic: %s", topic)
    logger.info("Target duration: %s minutes", duration)

    # Step 1: Generate script.
    logger.info("Step 1/5: Generating script...")
    script_path = generate_script(
        topic=topic,
        duration_minutes=duration,
    )
    logger.info("Script saved: %s", script_path)

    # Step 2: Generate narration for that exact script.
    logger.info("Step 2/5: Generating voice narration...")
    audio_path = generate_voice(script_path=script_path)
    logger.info("Narration saved: %s", audio_path)

    # Step 3: Build the video using the same script.
    logger.info("Step 3/5: Creating video...")
    video_path = make_video(script_path=script_path)
    logger.info("Video saved: %s", video_path)

    # Step 4: Generate metadata for the same script.
    logger.info("Step 4/5: Generating SEO metadata...")
    seo_path = generate_seo(script_path=script_path)
    logger.info("SEO data saved: %s", seo_path)

    # Step 5: Upload only when explicitly requested.
    if upload:
        logger.info("Step 5/5: Uploading to YouTube...")
        from youtube_uploader import upload_video

        video_url = upload_video(video_path=video_path)
        logger.info("Upload result: %s", video_url)
    else:
        logger.info(
            "Step 5/5: Upload skipped. Review the video and metadata first."
        )

    logger.info("Workflow completed successfully.")

    print("\n========== WORKFLOW COMPLETE ==========")
    print(f"Script: {script_path}")
    print(f"Audio:  {audio_path}")
    print(f"Video:  {video_path}")
    print(f"SEO:    {seo_path}")
    print("=======================================")

    return {
        "script": script_path,
        "audio": audio_path,
        "video": video_path,
        "seo": seo_path,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Healthy Hub YouTube content automation"
    )

    parser.add_argument(
        "--topic",
        default=VIDEO_TOPIC,
        help="Topic for the video",
    )

    parser.add_argument(
        "--duration",
        type=int,
        default=TARGET_DURATION_MINUTES,
        help="Target narration duration in minutes",
    )

    parser.add_argument(
        "--upload",
        action="store_true",
        help="Request a YouTube upload after generating the video",
    )

    args = parser.parse_args()

    if not args.topic.strip():
        parser.error("The topic cannot be empty.")

    if args.duration < 1 or args.duration > 60:
        parser.error("Duration must be between 1 and 60 minutes.")

    setup_logging()

    try:
        run_workflow(
            topic=args.topic.strip(),
            duration=args.duration,
            upload=args.upload,
        )
    except KeyboardInterrupt:
        logging.getLogger("healthy_hub").warning(
            "Workflow interrupted by the user."
        )
        sys.exit(130)
    except Exception:
        logging.getLogger("healthy_hub").exception(
            "Workflow failed. Check the error and logs before retrying."
        )
        sys.exit(1)


if __name__ == "__main__":
    main()

