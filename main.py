import argparse, asyncio, html, io, json, logging, os, random, re, shutil, subprocess, sys, textwrap, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageOps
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
Script: 1900-2200 English words targeting about 15 minutes; engaging opening, clear explanation, practical food preparation and storage tips, balanced diet context, concise conclusion. Plain spoken English, no headings or timestamps.
Be medically cautious: no diagnosis, treatment, cure or disease-prevention promises; no invented nutrient quantities or study results; explain individual needs vary.
Use reputable sources only (WHO, NIH, USDA, NHS or universities); provide 3-6 relevant URLs you are confident exist. Description 2-4 sentences with general-information disclaimer. tags is an array of 8-15 short search tags. Title under 95 characters."""
    d=gemini(prompt); title=str(d.get("title","")).strip(); text=str(d.get("script","")).strip(); n=len(text.split())
    if not title or not 1900<=n<=2200: raise RuntimeError(f"Script length is {n} words; expected 1900-2200 for an approximately 15-minute video. Retry workflow.")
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

def clean_meta(value):
    return re.sub(r"<[^>]+>", "", html.unescape(str(value or ""))).strip()

def commons_images(topic):
    """Download reusable Wikimedia Commons food images and retain attribution."""
    folder=WORK/"photos"; folder.mkdir(exist_ok=True)
    words=re.sub(r"[^a-zA-Z ]"," ",topic.split(":")[0]).strip()
    queries=[words+" food photography",words+" fresh food",words+" plant"]
    found=[]; seen=set()
    for query in queries:
        params={"action":"query","generator":"search","gsrsearch":query+" filetype:bitmap","gsrnamespace":6,"gsrlimit":8,"prop":"imageinfo","iiprop":"url|extmetadata","iiurlwidth":1400,"format":"json"}
        url="https://commons.wikimedia.org/w/api.php?"+urllib.parse.urlencode(params)
        req=urllib.request.Request(url,headers={"User-Agent":"HealthyHubVideoBot/1.0 (educational video project)"})
        try:
            with urllib.request.urlopen(req,timeout=25) as response: data=json.loads(response.read().decode("utf-8"))
        except Exception as e:
            log.warning("Wikimedia image search failed for %s: %s",query,e); continue
        pages=data.get("query",{}).get("pages",{})
        for page in pages.values():
            info=(page.get("imageinfo") or [{}])[0]; image_url=info.get("thumburl") or info.get("url","")
            if not image_url or image_url in seen or not re.search(r"\.(jpg|jpeg|png|webp)(?:\?|$)",image_url,re.I): continue
            seen.add(image_url)
            try:
                req=urllib.request.Request(image_url,headers={"User-Agent":"HealthyHubVideoBot/1.0"})
                with urllib.request.urlopen(req,timeout=35) as response: raw=response.read()
                im=Image.open(io.BytesIO(raw)).convert("RGB")
                if im.width<500 or im.height<300: continue
                im=ImageOps.fit(im,(W,H),method=Image.Resampling.LANCZOS)
                path=folder/f"commons_{len(found):02d}.jpg"; im.save(path,"JPEG",quality=91)
                meta=info.get("extmetadata",{})
                artist=clean_meta(meta.get("Artist",{}).get("value","Unknown author"))
                license_name=clean_meta(meta.get("LicenseShortName",{}).get("value","License details on source page"))
                source=info.get("descriptionurl","")
                credit=f"{page.get('title','Wikimedia Commons image')} — {artist} ({license_name}) — {source}"
                found.append((path,credit))
                if len(found)>=6: return found
            except Exception as e: log.info("Skipping an unsuitable Commons image: %s",e)
    return found

def scene(path,title,cue,i,photos):
    if photos:
        photo=photos[i%len(photos)][0]
        im=Image.open(photo).convert("RGB").resize((W,H))
        im=ImageEnhance.Brightness(im).enhance(0.58)
        im=ImageEnhance.Color(im).enhance(0.88)
    else:
        im=Image.new("RGB",(W,H),"#173344")
        d=ImageDraw.Draw(im)
        d.ellipse((820,70,1250,500),fill="#6f9f70")
        d.ellipse((900,180,1170,450),fill="#e45c43")
    overlay=Image.new("RGBA",(W,H),(0,0,0,0)); od=ImageDraw.Draw(overlay)
    od.rectangle((0,0,W,155),fill=(12,35,43,180))
    od.rounded_rectangle((48,H-225,W-48,H-42),radius=24,fill=(10,30,40,210))
    im=Image.alpha_composite(im.convert("RGBA"),overlay)
    d=ImageDraw.Draw(im)
    d.text((78,48),"HEALTHY HUB  |  FOOD & NUTRITION",font=font(27,True),fill="white")
    d.text((78,H-198),title[:58],font=font(34,True),fill="#f5d47b")
    cue_lines=textwrap.wrap(re.sub(r"\s+"," ",cue),width=76)[:2]
    for j,line in enumerate(cue_lines):
        d.text((80,H-135+j*42),line,font=font(25),fill="white")
    im.convert("RGB").save(path,"JPEG",quality=91)

def make_thumbnail(title,photos):
    if photos:
        im=Image.open(photos[0][0]).convert("RGB").resize((W,H))
        im=ImageEnhance.Brightness(im).enhance(0.52)
    else:
        im=Image.new("RGB",(W,H),"#183c37")
    overlay=Image.new("RGBA",(W,H),(0,0,0,0)); d=ImageDraw.Draw(overlay)
    d.rectangle((0,0,W,H),fill=(0,0,0,55))
    d.rounded_rectangle((48,65,W-48,H-65),radius=28,fill=(8,29,38,175),outline=(255,255,255,100),width=2)
    im=Image.alpha_composite(im.convert("RGBA"),overlay); d=ImageDraw.Draw(im)
    d.text((92,112),"HEALTHY HUB",font=font(38,True),fill="#f4d477")
    lines=textwrap.wrap(title,width=28)[:3]
    y=235
    for line in lines:
        d.text((88,y),line,font=font(62,True),fill="white",stroke_width=2,stroke_fill="#173344")
        y+=82
    d.text((92,H-145),"PRACTICAL FOOD & NUTRITION EDUCATION",font=font(24,True),fill="#e7edf0")
    im.convert("RGB").save(OUT/"thumbnail.jpg","JPEG",quality=93)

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
    photos=commons_images(d["topic"]); d["image_credits"]=[credit for _,credit in photos]
    make_thumbnail(d["title"],photos)
    log.info("Found %d reusable food images for scenes.",len(photos))
    for i,c in enumerate(parts):
        still=WORK/f"scene_{i:02d}.jpg"; clip=WORK/f"scene_{i:02d}.mp4"; scene(still,d["title"],c,i,photos)
        vf=f"zoompan=z='min(zoom+0.0004,1.07)':d=1:s={W}x{H}:fps={FPS},format=yuv420p"
        subprocess.run(["ffmpeg","-y","-loglevel","error","-loop","1","-framerate",str(FPS),"-i",str(still),"-t",f"{per:.3f}","-vf",vf,"-an","-c:v","libx264","-preset","ultrafast","-crf","25","-pix_fmt","yuv420p","-r",str(FPS),str(clip)],check=True)
        clips.append(clip); log.info("Rendered scene %d/%d",i+1,len(parts))
    concat=WORK/"concat.txt"; concat.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in clips),encoding="utf-8")
    final=OUT/"healthy_hub_video.mp4"
    subprocess.run(["ffmpeg","-y","-loglevel","error","-f","concat","-safe","0","-i",str(concat),"-i",str(audio),"-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac","-b:a","160k","-shortest","-movflags","+faststart",str(final)],check=True)
    if not final.exists() or final.stat().st_size<100000: raise RuntimeError("MP4 render failed.")
    log.info("Rendered %.1f-minute video",total/60)
    if total<12*60 or total>18*60: log.warning("Rendered duration is outside the 12-18 minute review range; check the narration before approval.")
    return final

def upload(path,d):
    api=service()
    desc=d["description"]+"\n\nEducational sources (verify before relying on them):\n"+"\n".join(str(x) for x in d["sources"])+"\n\nImage credits and licenses:\n"+"\n".join(d.get("image_credits",[]))+"\n\nSubscribe to Healthy Hub for practical food and nutrition education."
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
    try:
        api.thumbnails().set(videoId=vid,media_body=MediaFileUpload(str(OUT/"thumbnail.jpg"),mimetype="image/jpeg")).execute()
        log.info("Custom thumbnail uploaded.")
    except Exception as e: log.warning("Custom thumbnail upload was not accepted; thumbnail.jpg is saved in the artifact: %s",e)
    log.info("Uploaded PRIVATE: https://www.youtube.com/watch?v=%s",vid)

def main():
    setup(); p=argparse.ArgumentParser(); p.add_argument("command",nargs="?",choices=["run","whoami"],default="run"); a=p.parse_args()
    if a.command=="whoami": whoami(); return
    log.info("Starting Healthy Hub automation."); d=make_script(); path=render(d); upload(path,d)
    log.info("Finished. Video remains PRIVATE for review.")

if __name__=="__main__": main()
