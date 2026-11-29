# Healthy Hub — Automated YouTube Health Education

Healthy Hub automatically creates approximately 15-minute English-language educational videos about fruits, vegetables and practical nutrition. The workflow uses Gemini for scripts, Edge TTS for narration, Wikimedia Commons for reusable food imagery, Pillow and FFmpeg for video and thumbnail production, and the YouTube Data API for upload.

**Every upload is set to PRIVATE.** The workflow does not publish videos publicly.

## What the automation does

1. Selects a fruit or vegetable topic (or accepts a topic entered during a manual run).
2. Generates a 1,650–2,200-word script with cautious, general-audience nutrition language.
3. Creates English narration and timed SRT/WebVTT captions.
4. Searches Wikimedia Commons for relevant reusable food images, downloads suitable images and records available attribution/license information.
5. Builds 20 image-led scenes with motion, plus a custom 1280×720 thumbnail.
6. Renders an MP4 using FFmpeg.
7. Uploads the video as PRIVATE, attempts to upload the English caption track and custom thumbnail, and saves all outputs as a GitHub Actions artifact.

If Wikimedia Commons is unavailable or has no suitable image, the video renderer uses a simple fallback graphic. Thumbnail and caption upload are best-effort because YouTube may reject these features for some channels. Their files remain in the artifact.

The script length targets roughly 15 minutes; actual runtime depends on narration speed. Review the rendered duration and content before changing visibility.

## Required GitHub Actions secrets

Open **Settings → Secrets and variables → Actions** and create:

- `GEMINI_API_KEY` — API key from Google AI Studio.
- `YOUTUBE_TOKEN_JSON` — the complete contents of a valid YouTube OAuth `token.json` with a refresh token and YouTube upload scope.

Do not paste secrets into chat, commit them to the repository, or place them in ordinary GitHub variables.

Optional repository variable:

- `GEMINI_MODEL` — defaults to `gemini-2.5-flash`. Use a model enabled for your Google AI Studio project.

## One-time YouTube OAuth setup

### Option A — Desktop OAuth helper

1. Enable **YouTube Data API v3** in Google Cloud.
2. Configure the Google OAuth consent screen and add your Google account as a test user if the app is in Testing.
3. Create an OAuth Client ID of type **Desktop app**.
4. Download the client JSON and save it beside `oauth_setup.py` as `client_secret.json`.
5. On a computer with Python installed, install `requirements.txt` and run `python oauth_setup.py`.
6. Sign in to the Google account that owns the intended YouTube channel.
7. Add the complete generated `token.json` contents as the GitHub secret `YOUTUBE_TOKEN_JSON`.

### Option B — Android browser using Google OAuth Playground

1. In Google Cloud, create an OAuth Client ID of type **Web application**.
2. Add `https://developers.google.com/oauthplayground` as an authorized redirect URI.
3. Open [Google OAuth Playground](https://developers.google.com/oauthplayground).
4. Open its settings (gear icon), enable **Use your own OAuth credentials**, and enter that Web application's client ID and client secret.
5. In Step 1, enter these scopes: `https://www.googleapis.com/auth/youtube.upload` and `https://www.googleapis.com/auth/youtube.force-ssl`.
6. Authorize with the Google account that owns the intended YouTube channel, then exchange the authorization code for tokens in Step 2.
7. Keep the returned access token and refresh token private. In GitHub, create the `YOUTUBE_TOKEN_JSON` secret with this JSON structure, substituting the values from your OAuth client and token response:

   ```json
   {
     "token": "PASTE_ACCESS_TOKEN",
     "refresh_token": "PASTE_REFRESH_TOKEN",
     "token_uri": "https://oauth2.googleapis.com/token",
     "client_id": "PASTE_OAUTH_CLIENT_ID",
     "client_secret": "PASTE_OAUTH_CLIENT_SECRET",
     "scopes": [
       "https://www.googleapis.com/auth/youtube.upload",
       "https://www.googleapis.com/auth/youtube.force-ssl"
     ],
     "expiry": "2000-01-01T00:00:00Z"
   }
   ```

   The past expiry value forces the automation to refresh the access token using the refresh token. Do not put this JSON in the repository or share it in chat.

The workflow cannot authorize itself: `YOUTUBE_TOKEN_JSON` must be created once before the first upload. Google OAuth apps left in Testing can issue refresh tokens that expire after seven days for these scopes; review the consent-screen publishing status and redo authorization if YouTube returns `invalid_grant`. Google may also require app verification for broader use.

## Run from an Android phone

1. Open the repository on GitHub.
2. Tap **Actions**.
3. Select **Healthy Hub daily video**.
4. Tap **Run workflow**.
5. Optionally enter a topic; leave it blank for automatic topic selection.
6. Tap **Run workflow** again.
7. Open the run and inspect the job logs.
8. When it completes, download the `healthy-hub-output` artifact.
9. Review the video in YouTube Studio. It remains **Private**.

The scheduled workflow runs daily at **18:00 India Standard Time**.

## Output files

- `output/script.txt` — generated narration script.
- `output/video.json` — title, description, tags, source URLs and image credits.
- `output/healthy_hub_video.mp4` — rendered video.
- `output/thumbnail.jpg` — custom thumbnail.
- `output/captions.srt` and `output/captions.vtt` — timed captions.
- `output/upload_result.json` — YouTube video ID, URL and privacy state.
- `output/automation.log` — execution log.

## Health-content and copyright review

This channel provides general food and nutrition education, not diagnosis or treatment. AI-generated facts and suggested source URLs are not guaranteed to be correct; a human must check claims and sources before publication. Wikimedia Commons image metadata is included for attribution, but review the source page and license requirements before reuse. Do not change a video's visibility until it has been reviewed.

## Troubleshooting

- **Missing GEMINI_API_KEY:** add the secret in repository Actions settings.
- **Missing YOUTUBE_TOKEN_JSON:** complete the one-time OAuth flow and add the token JSON secret.
- **Gemini model error:** set `GEMINI_MODEL` to a model available to your API key.
- **Gemini quota error:** check Google AI Studio quota and retry later.
- **OAuth invalid_grant:** redo OAuth and replace `YOUTUBE_TOKEN_JSON`.
- **Wrong YouTube channel:** verify the Google account used for OAuth before running the workflow.
- **Thumbnail or caption upload warning:** download the artifact and add the saved thumbnail/captions manually in YouTube Studio.
