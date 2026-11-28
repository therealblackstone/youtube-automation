# The Real Blackstone — Moral Story Automation

This project creates an original family-friendly moral story, English narration, timed captions and an illustrated 16:9 video. It uploads the finished video to YouTube as **Private**.

## Pipeline
1. Gemini generates a 1,500–2,300-word story and metadata.
2. Edge TTS generates narration.
3. Pillow creates illustrated scene cards.
4. FFmpeg renders a 1280×720 MP4 with slow zoom motion.
5. The script creates an English WebVTT caption file and attempts to attach it.
6. YouTube Data API uploads with privacy hard-coded to private.

This is an illustrated slideshow with motion, not fully animated AI characters. Review each upload in YouTube Studio before changing visibility.

## GitHub Actions setup
Open Settings → Secrets and variables → Actions and add repository secrets:
- GEMINI_API_KEY: your key from Google AI Studio.
- YOUTUBE_TOKEN_JSON: complete authorized OAuth token JSON, including refresh_token.

Optional repository variable:
- GEMINI_MODEL: defaults to gemini-2.5-flash.

The workflow runs daily at 18:00 India Standard Time and can also be started manually from Actions. GitHub may delay scheduled starts.

## YouTube OAuth
Enable YouTube Data API v3 in Google Cloud and create an OAuth client. Run oauth_setup.py on a computer with Python to authorize the channel and create token.json. Copy the contents of token.json into the YOUTUBE_TOKEN_JSON GitHub secret.

The OAuth setup script uses a local browser callback and is not designed to run inside GitHub Actions. Google OAuth apps left in Testing may issue refresh tokens that expire after seven days; configure the consent screen appropriately for reliable automation.

Never commit or share token.json, client_secret.json, .env, or API keys. Revoke and replace any credential that has been exposed.

## Commands
- python main.py generate — generate and render without uploading.
- python main.py whoami — show the authorized YouTube channel.
- python main.py run — generate, render and upload privately.

Local runs require Python 3.11+, FFmpeg, requirements.txt dependencies, GEMINI_API_KEY and a valid token.json.

## Output
- output/story.json and output/story.txt
- output/moral_story.mp4
- output/captions.vtt
- output/upload_result.json after a successful upload

The script never sets an upload to Public. Review in YouTube Studio and publish manually only when ready.
