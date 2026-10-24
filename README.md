# AI YouTube Moral-Story Automation

Creates an original moral story, generates narration and captions, renders illustrated scenes with slow zoom motion, and uploads the MP4 to YouTube as **Private**. It supports Windows local runs and scheduled GitHub Actions runs.

Channel reference: https://www.youtube.com/@therealblackstone

## What this version does

- Uses Gemini API for a new 1,800–2,100 word story (free tier availability and quotas depend on Google's current terms).
- Uses Edge TTS for narration (free online service; requires internet).
- Draws original illustrated scene cards with Python/Pillow and adds slow zoom motion with FFmpeg.
- Creates an English VTT caption file and attempts to attach it to the YouTube upload.
- Uploads as **Private only**. There is a code safety guard against non-private visibility. Review in YouTube Studio and change visibility yourself only when ready.

Important: this is illustrated motion/slideshow animation, not 15 minutes of fully AI-generated character animation. Actual runtime depends on narration speed; script length targets about 15 minutes. Free tiers and GitHub runner limits can change.

## Files

- main.py — story generation, narration, scenes, rendering, YouTube upload.
- oauth_setup.py — one-time Google OAuth flow for Windows.
- requirements.txt — Python packages.
- .github/workflows/daily-story.yml — daily schedule and manual run.
- .env.example — names of local settings; no secrets.
- output/ and work/ — generated files (ignored by Git).

## Part A — Google setup (one time)

1. Open Google Cloud Console: https://console.cloud.google.com/
2. Create a project (or choose one) and enable **YouTube Data API v3**.
3. Configure the OAuth consent screen / Google Auth Platform. Add your own Google account as a test user while the app is in Testing.
4. Create an OAuth Client ID of type **Desktop app**.
5. Download the JSON file and save it in the repository folder as client_secret.json.
6. Install Python 3.11+ and FFmpeg on Windows. Confirm python --version and ffmpeg -version work in a new terminal.
7. In the repository folder, open Command Prompt or PowerShell and run:

   python -m venv .venv

   Windows Command Prompt: .venv\Scripts\activate

   PowerShell: .\.venv\Scripts\Activate.ps1

   Then run:
   python -m pip install -r requirements.txt
   python oauth_setup.py

8. A browser opens. Sign in to the Google account that owns/manages the intended YouTube channel and grant access. This creates token.json.
9. Verify the selected channel before uploading:

   python main.py whoami

   Compare the channel name/ID with the intended channel. The public URL alone does not authorize access; the Google account you choose must have channel permissions.

Security: never commit client_secret.json, token.json, .env, or real API keys. .gitignore excludes them. Never paste OAuth tokens or secrets into chat.

### OAuth testing note

Google OAuth apps left in Testing can have refresh tokens expire after seven days for these scopes. For reliable daily automation, check the current Google Auth Platform publishing/verification requirements and configure the app appropriately. Do not assume a one-time local login will work forever.

## Part B — Gemini API key

1. Open Google AI Studio: https://aistudio.google.com/
2. Create an API key, using a project with the free tier if available to you.
3. Create a local .env file by copying .env.example, then put the key after GEMINI_API_KEY=. Do not commit .env.

The current script reads environment variables. For a simple Windows session, set the key for that terminal before running:
PowerShell: $env:GEMINI_API_KEY="YOUR_KEY"
Command Prompt: set GEMINI_API_KEY=YOUR_KEY

## Part C — First local test

With client_secret.json, token.json, FFmpeg, dependencies, and GEMINI_API_KEY in place:

1. Run python main.py whoami.
2. Run python main.py run.
3. Wait for story generation, narration, scene rendering, and upload. The first render may take a while.
4. Check output/story.txt, output/captions.vtt, output/moral_story_private.mp4, and output/upload_result.json.
5. Open YouTube Studio and confirm the uploaded video is **Private**. Inspect narration, visuals, captions, title, and description before deciding whether to publish.

The program does not publish videos publicly or schedule public releases.

## Part D — Daily GitHub Actions automation

GitHub Actions cannot open the interactive OAuth browser, so use GitHub repository **Settings → Secrets and variables → Actions**. Add these **Repository secrets**:

- GEMINI_API_KEY — your Gemini API key.
- YOUTUBE_CLIENT_SECRETS_JSON — the complete contents of client_secret.json.
- YOUTUBE_TOKEN_JSON — the complete contents of token.json after local OAuth setup.

Paste the complete JSON as each secret's value; do not put secrets in repository files, issues, or workflow YAML. Do not share screenshots showing secret values. The workflow forces YOUTUBE_PRIVACY_STATUS=private.

Optional repository variable:
- GEMINI_MODEL = gemini-3.8-flash

Then open the **Actions** tab → **Daily private moral story** → **Run workflow**. Watch the logs. The schedule is 12:30 UTC / 18:00 India Standard Time daily. GitHub scheduled jobs can start late and may be disabled in inactive repositories. Private repositories have account-plan Actions-minute limits; this job may use significant minutes and storage.

If Google OAuth is still in Testing, the refresh token may expire. If a scheduled run reports invalid credentials, redo local OAuth and update YOUTUBE_TOKEN_JSON in GitHub Secrets.

## Local run on Windows

Open a terminal in the repository folder, activate .venv, set GEMINI_API_KEY, and run python main.py run. You can use the same token for local uploads and GitHub Actions, but treat it like a password. For stricter security, use a separate OAuth client for the automation environment.

## Optional — OmniRoute Tray (local OpenAI-compatible router)

The repository includes omniroute_test.py to test the endpoint shown in your example. It does not replace the existing Gemini story-generation path yet; it is a standalone connection test.

On a Mac that has Homebrew, install OmniRoute Tray using the command from its project instructions:

    brew install --cask zoispag/tap/omniroute-tray

This Homebrew cask command is for macOS only. It will not install OmniRoute Tray on Windows or on GitHub's hosted Ubuntu runner. For Windows, use a Windows-supported OmniRoute installation if the project provides one, or run the router on a Mac/Linux machine where it is supported.

Start OmniRoute Tray and confirm its local OpenAI-compatible API is listening at http://localhost:3001/v1. Then set the unified key in your terminal; do not hardcode it into Python or commit it.

PowerShell:

    $env:OMNIROUTE_API_KEY="YOUR_UNIFIED_KEY"
    $env:OMNIROUTE_BASE_URL="http://localhost:3001/v1"
    $env:OMNIROUTE_MODEL="auto"
    python -m pip install -r requirements.txt
    python omniroute_test.py

macOS/Linux shell:

    export OMNIROUTE_API_KEY="YOUR_UNIFIED_KEY"
    export OMNIROUTE_BASE_URL="http://localhost:3001/v1"
    export OMNIROUTE_MODEL="auto"
    python -m pip install -r requirements.txt
    python omniroute_test.py

The example defaults to model=auto and prints the x-routed-via response header if the router supplies it. You can set OMNIROUTE_MODEL to auto:fast, auto:smart, a profile, or a supported model ID.

Important for GitHub Actions: localhost inside GitHub Actions means the temporary hosted runner, not your personal computer. A router running on your own machine cannot be reached by the scheduled workflow using this URL. Keep OmniRoute as a local smoke test unless you deliberately configure a secure, reachable remote endpoint. Do not expose a local router to the public internet or store a real unified key in repository code. The scheduled workflow continues to use the existing Gemini API integration.
## Troubleshooting

- **Gemini 429 / quota:** wait for quota reset or check the current model and free-tier limits in Google AI Studio.
- **Gemini model not found:** set GEMINI_MODEL to a model available to your API key.
- **OAuth invalid_grant:** redo python oauth_setup.py, then update GitHub secret YOUTUBE_TOKEN_JSON.
- **Wrong channel:** stop. Run python main.py whoami and authenticate using the account/channel with the correct permissions.
- **FFmpeg not found:** install FFmpeg and ensure ffmpeg and ffprobe are on PATH.
- **Captions failed:** the video can still upload; add output/captions.vtt manually in YouTube Studio.
- **No upload happened:** check Actions logs and confirm YouTube Data API v3 is enabled, both OAuth scopes were granted, and the selected Google account has upload access.

## Current limitations

- No paid services are required by this code, but external free tiers can change and online narration/story generation requires internet access.
- Illustrated scene cards and slow zoom provide motion; this is not full character animation.
- The workflow uploads privately but does not send notifications or make the video public.
- Always review AI-generated stories and check YouTube's current synthetic-content, child-directed-content, copyright, and monetization policies.
