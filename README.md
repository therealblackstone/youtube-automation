# Healthy Hub — Automated YouTube Health Education

Generates approximately 15-minute educational videos about fruits, vegetables and practical nutrition. Gemini writes the script, Edge TTS creates narration, Pillow creates illustrated scene cards, FFmpeg renders the video, and YouTube uploads it as **Private**.

Channel: https://www.youtube.com/@therealblackstone

## Features
- Rotating fruit and vegetable topics.
- 1,650–2,200 word scripts (runtime varies with narration speed).
- English narration, 20 illustrated motion scenes, SRT and WebVTT captions.
- Private YouTube upload and best-effort caption-track upload.
- Generated files and logs saved as GitHub Actions artifacts.
- Daily schedule at 18:00 India Standard Time and manual workflow dispatch.

Visuals are illustrated cards with slow zoom, not photorealistic footage or full character animation. The workflow never publishes videos publicly.

## Required GitHub secrets
In Settings → Secrets and variables → Actions, add:
1. GEMINI_API_KEY — Google AI Studio API key.
2. YOUTUBE_CLIENT_SECRETS_JSON — complete Google OAuth Desktop client JSON.
3. YOUTUBE_TOKEN_JSON — complete token.json created by oauth_setup.py.

Optional Actions variable: GEMINI_MODEL (default gemini-2.5-flash). Never commit or share API keys or OAuth files.

## One-time YouTube authorization
1. In Google Cloud Console, enable YouTube Data API v3.
2. Configure Google Auth Platform / OAuth consent screen.
3. Create an OAuth Client ID of type Desktop app and download it as client_secret.json beside oauth_setup.py.
4. On a computer with Python 3.11+, install requirements and run python oauth_setup.py.
5. Sign in to the Google account managing the intended channel.
6. Run python main.py whoami and verify the channel.
7. Add the complete client_secret.json and token.json contents as the two GitHub secrets above.

OAuth apps left in Testing may have refresh tokens expire after seven days for these scopes. Review Google's current publishing and verification requirements for unattended automation. If invalid_grant occurs, redo OAuth and update YOUTUBE_TOKEN_JSON.

## Run using Android
1. Open this repository on GitHub.
2. Tap Actions.
3. Select Healthy Hub daily video.
4. Tap Run workflow, then Run workflow again.
5. Open the run and monitor its job.
6. Download the healthy-hub-output artifact when complete.
7. Review the uploaded video in YouTube Studio. It remains Private.

## Local run
Copy .env.example to .env, add GEMINI_API_KEY, install Python dependencies and FFmpeg, complete OAuth, then run python main.py whoami and python main.py run.

## Output
- output/script.txt — narration script.
- output/video.json — title, description, topic and source URLs.
- output/healthy_hub_video.mp4 — rendered video.
- output/captions.srt and output/captions.vtt — timed captions.
- output/upload_result.json — uploaded video ID and URL.
- output/automation.log — execution log.

## Health-content review
This is general food and nutrition education, not diagnosis or treatment. AI-generated facts and source URLs must be checked by a human before publication. Review YouTube policies before changing visibility.

## Troubleshooting
- Gemini model not found: set GEMINI_MODEL to a model available to your API key.
- Gemini 429: check AI Studio quota and retry.
- Missing secret: verify all three required secrets.
- OAuth invalid_grant: redo local OAuth and replace YOUTUBE_TOKEN_JSON.
- Wrong channel: stop and verify with python main.py whoami.
- Caption API failure: use captions.srt from the Actions artifact to add captions manually in YouTube Studio.
