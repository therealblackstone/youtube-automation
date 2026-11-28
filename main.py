import argparse, asyncio, json, logging, os, re, shutil, subprocess, urllib.request, urllib.parse
from pathlib import Path
from datetime import datetime, timezone
import edge_tts
from PIL import Image, ImageDraw, ImageFont
from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

ROOT=Path(__file__).resolve().parent
OUT, TMP=ROOT/"output",ROOT/"work"
load_dotenv(ROOT/".env")
SCOPES=["https://www.googleapis.com/auth/youtube.upload","https://www.googleapis.com/auth/youtube.force-ssl"]
MODEL=os.getenv("GEMINI_MODEL","gemini-2.5-flash")
VOICE=os.getenv("TTS_VOICE","en-US-AriaNeural")
logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")

def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")

def story():
    key=os.getenv("GEMINI_API_KEY","")
    if not key: raise RuntimeError("Missing GEMINI_API_KEY.")
    prompt='''Return JSON with title, script, description only. Write an original family-friendly moral story for The Real Blackstone. Script must be 1,500–2,300 English words, about 11–16 minutes narrated. Include a strong hook, memorable characters, dialogue, conflict, emotional turning point, satisfying ending and one practical life lesson. Simple English, vivid settings. No headings, timestamps, camera directions, copied stories or copyrighted characters. Title short and compelling. Description 2–4 sentences.'''
    url="https://generativelanguage.googleapis.com/v1beta/models/"+urllib.parse.quote(MODEL,safe="")+":generateContent?key="+urllib.parse.quote(key,safe="")
    payload={"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"temperature":0.85,"responseMimeType":"application/json"}}
    req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=240) as res: data=json.loads(res.read())
    raw="".join(p.get("text","") for p in data["candidates"][0]["content"]["parts"])
    raw=re.sub(r"^\x60{3}(?:json)?\s*|\s*\x60{3}$","",raw.strip(),flags=re.I)
    item=json.loads(raw)
    count=len(item["script"].split())
    if not 1500<=count<=2300: raise RuntimeError(f"Story length {count}; required 1,500–2,300 words.")
    item["title"]=item["title"][:95]; item["word_count"]=count
    OUT.mkdir(exist_ok=True)
    save(OUT/"story.json",item); (OUT/"story.txt").write_text(item["script"],encoding="utf-8")
    logging.info("Story created: %s (%d words)",item["title"],count)
    return item

def font(size):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf","C:/Windows/Fonts/arial.ttf"]:
        if Path(p).exists(): return ImageFont.truetype(p,size)
    return ImageFont.load_default()

async def voice(script,audio,caption):
    marks=[]
    with audio.open("wb") as f:
        async for c in edge_tts.Communicate(script,VOICE,rate="-5%").stream():
            if c["type"]=="audio": f.write(c["data"])
            elif c["type"]=="WordBoundary": marks.append((c["offset"]/10000,(c["offset"]+c["duration"])/10000,c["text"]))
    def tc(n):
        n=max(0,int(n)); h,n=divmod(n,3600000); m,n=divmod(n,60000); s,n=divmod(n,1000)
        return f"{h:02d}:{m:02d}:{s:02d}.{n:03d}"
    lines=["WEBVTT",""]
    for i in range(0,len(marks),8):
        g=marks[i:i+8]; lines += [f"{tc(g[0][0])} --> {tc(g[-1][1])}"," ".join(x[2] for x in g),""]
    caption.write_text("\n".join(lines),encoding="utf-8")

def render(item):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"): raise RuntimeError("FFmpeg and ffprobe are required.")
    OUT.mkdir(exist_ok=True); TMP.mkdir(exist_ok=True)
    audio,cap=TMP/"voice.mp3",OUT/"captions.vtt"
    asyncio.run(voice(item["script"],audio,cap))
    dur=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(audio)],text=True))
    sentences=[x.strip() for x in re.split(r"(?<=[.!?])\s+",item["script"]) if x.strip()]
    count=18; clips=[]
    for i in range(count):
        cue=" ".join(sentences[i*len(sentences)//count:(i+1)*len(sentences)//count])
        img=TMP/f"s{i}.jpg"; clip=TMP/f"s{i}.mp4"
        im=Image.new("RGB",(1280,720),["#dceefa","#f7e4d5","#e9e1f8","#dcebd8"][i%4]); d=ImageDraw.Draw(im)
        d.ellipse((950,90,1050,190),fill="#f3c86a"); d.ellipse((-160,390,650,920),fill="#79b6a5")
        d.ellipse((480,310,620,450),fill="#d4a078"); d.rounded_rectangle((450,440,650,650),radius=35,fill="#496e9c")
        d.rounded_rectangle((45,530,1235,680),radius=20,fill="#142c3b")
        d.text((75,555),item["title"][:55],font=font(28),fill="white")
        d.text((75,610),cue[:105],font=font(20),fill="#e7edf0")
        im.save(img,quality=90)
        vf="zoompan=z='min(zoom+0.00035,1.08)':d=1:s=1280x720:fps=24,format=yuv420p"
        subprocess.run(["ffmpeg","-y","-loglevel","error","-loop","1","-i",str(img),"-t",str(dur/count),"-vf",vf,"-an","-c:v","libx264","-preset","ultrafast","-pix_fmt","yuv420p",str(clip)],check=True)
        clips.append(clip); logging.info("Scene %d/%d",i+1,count)
    listing=TMP/"list.txt"; listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips))
    video=OUT/"moral_story.mp4"
    subprocess.run(["ffmpeg","-y","-loglevel","error","-f","concat","-safe","0","-i",str(listing),"-i",str(audio),"-map","0:v","-map","1:a","-c:v","copy","-c:a","aac","-shortest",str(video)],check=True)
    return video,cap

def yt():
    raw=os.getenv("YOUTUBE_TOKEN_JSON","").strip(); token=ROOT/"token.json"
    if raw: c=Credentials.from_authorized_user_info(json.loads(raw),scopes=SCOPES)
    elif token.exists(): c=Credentials.from_authorized_user_file(str(token),scopes=SCOPES)
    else: raise RuntimeError("Missing YOUTUBE_TOKEN_JSON secret or token.json.")
    if not c.refresh_token: raise RuntimeError("OAuth token has no refresh token.")
    if not c.valid:
        if not c.expired: raise RuntimeError("Invalid YouTube OAuth token.")
        c.refresh(Request())
    return build("youtube","v3",credentials=c,cache_discovery=False)

def main():
    p=argparse.ArgumentParser(); p.add_argument("command",nargs="?",choices=["run","generate","whoami"],default="run")
    cmd=p.parse_args().command
    if cmd=="whoami":
        ch=yt().channels().list(part="snippet,id",mine=True).execute().get("items",[])
        if not ch: raise RuntimeError("No YouTube channel on this Google account.")
        for x in ch: logging.info("Channel: %s (%s)",x["snippet"]["title"],x["id"])
        return
    item=story(); video,cap=render(item)
    if cmd=="generate": logging.info("Rendered; upload skipped."); return
    service=yt()
    body={"snippet":{"title":item["title"][:100],"description":item["description"],"tags":["moral story","life lessons","inspirational story"],"categoryId":"27"},"status":{"privacyStatus":"private","selfDeclaredMadeForKids":False}}
    req=service.videos().insert(part="snippet,status",body=body,media_body=MediaFileUpload(str(video),mimetype="video/mp4",chunksize=8*1024*1024,resumable=True))
    result=None
    while result is None:
        status,result=req.next_chunk()
        if status: logging.info("Upload %d%%",int(status.progress()*100))
    vid=result.get("id")
    if not vid: raise RuntimeError("YouTube returned no video ID.")
    url="https://www.youtube.com/watch?v="+vid
    save(OUT/"upload_result.json",{"video_id":vid,"url":url,"privacy_status":"private"})
    try:
        service.captions().insert(part="snippet",body={"snippet":{"videoId":vid,"language":"en","name":"English","isDraft":False}},media_body=MediaFileUpload(str(cap),mimetype="text/vtt",resumable=False)).execute()
    except Exception: logging.exception("Caption attachment failed; captions.vtt is in output.")
    logging.info("Uploaded PRIVATE: %s",url)

if __name__=="__main__":
    try: main()
    except Exception as e:
        logging.exception("Automation failed: %s",e); raise SystemExit(1)
