import argparse, asyncio, json, logging, os, random, re, shutil, subprocess, sys, textwrap, urllib.parse, urllib.request, urllib.error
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

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"output"; WORK=ROOT/"work"
load_dotenv(ROOT/".env")
SCOPES=["https://www.googleapis.com/auth/youtube.upload","https://www.googleapis.com/auth/youtube.force-ssl"]
MODEL=os.getenv("GEMINI_MODEL","gemini-2.5-flash")
VOICE=os.getenv("TTS_VOICE","en-US-AriaNeural")
W,H,FPS=1280,720,24
SCENES=max(12,min(30,int(os.getenv("SCENE_COUNT","20"))))
TOPICS=["Tomatoes: nutrition, benefits, cooking and storage","Carrots: beta-carotene, nutrition and preparation","Spinach: nutrients, balanced eating and safe handling","Bananas: nutrition, ripeness and storage","Broccoli: nutrients, cooking methods and meal ideas","Oranges: vitamin C, whole fruit versus juice","Beetroot: nutrition, preparation and food safety","Cucumbers: hydration, nutrition and storage","Sweet potatoes: nutrients and balanced meals","Mangoes: seasonal nutrition and storage","Papaya: nutrition, ripeness and preparation","Green peas: fibre, plant protein and storage","Cauliflower: nutrients and cooking methods","Pomegranates: nutrition and serving tips","Pumpkin: nutrients, cooking and storage"]
log=logging.getLogger("healthy_hub")

def setup():
    OUT.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s",handlers=[logging.StreamHandler(sys.stdout),logging.FileHandler(OUT/"automation.log",encoding="utf-8")],force=True)

def service():
    raw=os.getenv("YOUTUBE_TOKEN_JSON","").strip(); token=ROOT/"token.json"
    if raw: c=Credentials.from_authorized_user_info(json.loads(raw),scopes=SCOPES)
    elif token.exists(): c=Credentials.from_authorized_user_file(str(token),scopes=SCOPES)
    else: c=None
    if c:
        if not c.refresh_token: raise RuntimeError("OAuth token has no refresh token. Repeat oauth_setup.py.")
        if not c.valid:
            if not c.expired: raise RuntimeError("YouTube credentials are invalid.")
            c.refresh(Request())
        if not raw: token.write_text(c.to_json(),encoding="utf-8")
    else:
        if os.getenv("GITHUB_ACTIONS")=="true": raise RuntimeError("Missing YOUTUBE_TOKEN_JSON GitHub secret.")
        raw=os.getenv("YOUTUBE_CLIENT_SECRETS_JSON","").strip()
        client=json.loads(raw) if raw else json.loads((ROOT/"client_secret.json").read_text(encoding="utf-8"))
        flow=InstalledAppFlow.from_client_config(client,SCOPES)
        c=flow.run_local_server(port=0,access_type="offline",prompt="consent")
        token.write_text(c.to_json(),encoding="utf-8")
    return build("youtube","v3",credentials=c,cache_discovery=False)

def whoami():
    rows=service().channels().list(part="snippet,id",mine=True).execute().get("items",[])
    if not rows: raise RuntimeError("No YouTube channel found for this Google account.")
    for x in rows: log.info("Channel: %s | %s",x["snippet"]["title"],x["id"])

def gemini(prompt):
    key=os.getenv("GEMINI_API_KEY","").strip()
    if not key: raise RuntimeError("Missing GEMINI_API_KEY GitHub secret.")
    url="https://generativelanguage.googleapis.com/v1beta/models/"+urllib.parse.quote(MODEL,safe="")+":generateContent?key="+urllib.parse.quote(key,safe="")
    body={"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"temperature":0.65,"responseMimeType":"application/json"}}
    req=urllib.request.Request(url,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"},method="POST")
    try:
        with urllib.request.urlopen(req,timeout=240) as r: data=json.loads(r.read().decode())
    except urllib.error.HTTPError as e: raise RuntimeError("Gemini API "+str(e.code)+": "+e.read().decode(errors="replace")[:1000]) from e
    parts=data.get("candidates",[{}])[0].get("content",{}).get("parts",[])
    raw="".join(p.get("text","") for p in parts).strip()
    try: return json.loads(raw)
    except Exception as e: raise RuntimeError("Gemini returned invalid JSON. Check model response.") from e

def make_script():
    topic=os.getenv("VIDEO_TOPIC","").strip() or random.choice(TOPICS)
    prompt=f"""Create an evidence-informed, general-audience Healthy Hub YouTube video about: {topic}.
Return ONLY JSON with keys title, script, description, tags, sources.
Script: 1650-2200 English words for about 15 minutes; engaging opening, clear explanation, practical food preparation and storage tips, balanced diet context, concise conclusion. Plain spoken English, no headings or timestamps.
Be medically cautious: no diagnosis, treatment, cure or disease-prevention promises; no invented nutrient quantities or study results; explain individual needs vary.
Use reputable sources only (WHO, NIH, USDA, NHS or universities); provide 3-6 relevant URLs you are confident exist. Description 2-4 sentences with general-information disclaimer. tags is an array of 8-15 short search tags. Title under 95 characters."""
    d=gemini(prompt); title=str(d.get("title","")).strip(); text=str(d.get("script","")).strip(); n=len(text.split())
    if not title or not 1650<=n<=2200: raise RuntimeError(f"Script length is {n} words; expected 1650-2200. Retry workflow.")
    tags=d.get("tags",[]); sources=d.get("sources",[])
    if not isinstance(tags,list): tags=[]
    if not isinstance(sources,list): sources=[]
    result={"title":title[:95],"script":text,"description":str(d.get("description",""))[:4000],"tags":[str(x)[:30] for x in tags[:15]],"sources":[str(x)[:500] for x in sources[:6]],"topic":topic,"word_count":n,"created_at":datetime.now(timezone.utc).isoformat()}
    (OUT/"script.txt").write_text(text,encoding="utf-8")
    (OUT/"video.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    return result

def font(size,bold=False):
    p="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    return ImageFont.truetype(p,size) if Path(p).exists() else ImageFont.load_default()

def scene(path,title,cue,i):
    colors=[("#e7f3e8","#6f9f70","#f3c86b"),("#e5eff8","#6b94b7","#f2b27c"),("#f7eadb","#b77b56","#83ad83"),("#eee8f7","#8b7aa8","#e6bd65")]
    sky,ground,accent=colors[i%4]; im=Image.new("RGB",(W,H),sky); d=ImageDraw.Draw(im)
    d.ellipse((960,70,1090,200),fill=accent); d.ellipse((-150,400,700,900),fill=ground); d.ellipse((450,420,1450,950),fill=ground)
    x,y=640,325
    if i%4==0:
        d.ellipse((x-150,y-130,x+150,y+150),fill="#e45c43",outline="#9f3e32",width=8); d.polygon([(x-20,y-130),(x+5,y-185),(x+75,y-145),(x+35,y-105)],fill="#477c4c")
    elif i%4==1: d.rounded_rectangle((x-75,y-190,x+75,y+190),radius=70,fill="#f4a928",outline="#b87918",width=7)
    elif i%4==2:
        for off in (-85,0,85): d.ellipse((x-120+off,y-95,x+15+off,y+105),fill="#68a95d",outline="#3f7540",width=6)
    else: d.ellipse((x-150,y-130,x+150,y+150),fill="#8c5b9d",outline="#56355f",width=8)
    d.rounded_rectangle((45,H-185,W-45,H-28),radius=24,fill="#173344")
    d.text((75,H-164),title[:55],font=font(28,True),fill="white")
    d.text((75,H-108),textwrap.shorten(re.sub(r"\s+"," ",cue),width=105,placeholder="..."),font=font(21),fill="#e7edf0")
    im.save(path,"JPEG",quality=90)

def cues(text,n):
    ss=[x.strip() for x in re.split(r"(?<=[.!?])\s+",text) if x.strip()]
    return [" ".join(ss[i*len(ss)//n:(i+1)*len(ss)//n]) for i in range(n)]

def stamp(ms,comma=False):
    ms=max(0,int(ms)); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); s,ms=divmod(ms,1000)
    return f"{h:02d}:{m:02d}:{s:02d}{',' if comma else '.'}{ms:03d}"

async def voice(text,audio,srt,vtt):
    tts=edge_tts.Communicate(text,VOICE,rate="-4%"); words=[]
    with open(audio,"wb") as f:
        async for c in tts.stream():
            if c["type"]=="audio": f.write(c["data"])
            elif c["type"]=="WordBoundary":
                st=c["offset"]/10000; en=(c["offset"]+c["duration"])/10000; word=c["text"].strip()
                if word: words.append((st,en,word))
    if not audio.exists() or audio.stat().st_size<1000: raise RuntimeError("TTS audio generation failed.")
    v=["WEBVTT",""]; sub=[]
    for i in range(0,len(words),8):
        g=words[i:i+8]; st,en=g[0][0],g[-1][1]; line=" ".join(x[2] for x in g)
        v += [f"{stamp(st)} --> {stamp(en)}",line,""]
        sub += [str(i//8+1),f"{stamp(st,True)} --> {stamp(en,True)}",line,""]
    srt.write_text("\n".join(sub),encoding="utf-8"); vtt.write_text("\n".join(v),encoding="utf-8")

def render(d):
    for p in ("ffmpeg","ffprobe"):
        if not shutil.which(p): raise RuntimeError(p+" is not installed.")
    WORK.mkdir(exist_ok=True); audio=WORK/"voice.mp3"; srt=OUT/"captions.srt"; vtt=OUT/"captions.vtt"
    log.info("Generating narration and captions...")
    asyncio.run(voice(d["script"],audio,srt,vtt))
    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(audio)],capture_output=True,text=True,check=True)
    total=float(probe.stdout.strip()); parts=cues(d["script"],SCENES); per=total/len(parts); clips=[]
    for i,c in enumerate(parts):
        still=WORK/f"scene_{i:02d}.jpg"; clip=WORK/f"scene_{i:02d}.mp4"; scene(still,d["title"],c,i)
        vf=f"zoompan=z='min(zoom+0.0004,1.07)':d=1:s={W}x{H}:fps={FPS},format=yuv420p"
        subprocess.run(["ffmpeg","-y","-loglevel","error","-loop","1","-framerate",str(FPS),"-i",str(still),"-t",f"{per:.3f}","-vf",vf,"-an","-c:v","libx264","-preset","ultrafast","-crf","25","-pix_fmt","yuv420p","-r",str(FPS),str(clip)],check=True)
        clips.append(clip); log.info("Rendered scene %d/%d",i+1,len(parts))
    concat=WORK/"concat.txt"; concat.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in clips),encoding="utf-8")
    final=OUT/"healthy_hub_video.mp4"
    subprocess.run(["ffmpeg","-y","-loglevel","error","-f","concat","-safe","0","-i",str(concat),"-i",str(audio),"-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac","-b:a","160k","-shortest","-movflags","+faststart",str(final)],check=True)
    if not final.exists() or final.stat().st_size<100000: raise RuntimeError("MP4 render failed.")
    log.info("Rendered %.1f-minute video",total/60); return final

def upload(path,d):
    api=service()
    desc=d["description"]+"\n\nEducational sources:\n"+"\n".join(str(x) for x in d["sources"])+"\n\nSubscribe to Healthy Hub for practical food and nutrition education."
    body={"snippet":{"title":d["title"],"description":desc,"tags":list(dict.fromkeys(d["tags"]+["Healthy Hub","nutrition","healthy food"]))[:20],"categoryId":"27","defaultLanguage":"en"},"status":{"privacyStatus":"private","selfDeclaredMadeForKids":False}}
    req=api.videos().insert(part="snippet,status",body=body,media_body=MediaFileUpload(str(path),mimetype="video/mp4",chunksize=8*1024*1024,resumable=True))
    response=None
    while response is None:
        status,response=req.next_chunk()
        if status: log.info("Upload %d%%",int(status.progress()*100))
    vid=response["id"]
    (OUT/"upload_result.json").write_text(json.dumps({"video_id":vid,"url":"https://www.youtube.com/watch?v="+vid,"privacy":"private"},indent=2),encoding="utf-8")
    try:
        api.captions().insert(part="snippet",body={"snippet":{"videoId":vid,"language":"en","name":"English","isDraft":False}},media_body=MediaFileUpload(str(OUT/"captions.srt"),mimetype="application/octet-stream",resumable=True)).execute()
        log.info("Caption track uploaded.")
    except Exception as e: log.warning("Caption API upload failed; captions.srt remains available: %s",e)
    log.info("Uploaded PRIVATE: https://www.youtube.com/watch?v=%s",vid)

def main():
    setup(); p=argparse.ArgumentParser(); p.add_argument("command",nargs="?",choices=["run","whoami"],default="run"); a=p.parse_args()
    if a.command=="whoami": whoami(); return
    log.info("Starting Healthy Hub automation."); d=make_script(); path=render(d); upload(path,d)
    log.info("Finished. Video remains PRIVATE for review.")

if __name__=="__main__": main()
