import datetime as dt
import json, os, re
from pathlib import Path
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup
BASE="https://sakurazaka46.com/s/s46/media/list"
JST=ZoneInfo("Asia/Tokyo")
ICT=ZoneInfo("Asia/Bangkok")
DATE=re.compile(r"^(\d{4})\.(\d{2})\.(\d{2})(?:\s+(.*))?$")
def parse(html, prefix, url):
    soup=BeautifulSoup(html,"html.parser")
    for tag in soup(["script","style","noscript"]): tag.decompose()
    lines=list(soup.stripped_strings)
    starts=[i for i,s in enumerate(lines) if DATE.fullmatch(s)]
    events=[]
    for j,i in enumerate(starts):
        match=DATE.fullmatch(lines[i])
        day="-".join(match.groups()[:3])
        if not day.startswith(prefix): continue
        block=lines[i+1:starts[j+1] if j+1<len(starts) else len(lines)]
        if len(block)<2: continue
        raw=match.group(4) or ""
        if not raw and re.match(r"^\d{1,2}:\d{2}",block[0]): raw=block.pop(0)
        if len(block)<2: continue
        t=re.match(r"(\d{1,2}):(\d{2})",raw)
        instant=None
        if t:
            instant=(dt.datetime.fromisoformat(day).replace(tzinfo=JST)+dt.timedelta(hours=int(t[1]),minutes=int(t[2]))).isoformat()
        events.append(dict(date=day,time=raw,instant=instant,category=block[0],title=block[1],details="\n".join(block[2:])[:1200],source=url))
    return events
from pykakasi import kakasi
MANUAL=json.loads(Path("translations_manual.json").read_text())
MEMBERS=json.loads(Path("members.json").read_text())
KKS=kakasi()
JP=re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
def normalize_name(text):
    return re.sub(r"\s+","",text).replace("崎","﨑")
MEMBER_KEYS={normalize_name(k):v for k,v in MEMBERS.items()}
def english(text):
    if text in MANUAL: return MANUAL[text]
    if not JP.search(text): return text
    for name,value in sorted(MANUAL.items(),key=lambda p:-len(p[0])):
        if JP.search(name): text=text.replace(name,value)
    for name,value in MEMBERS.items():
        text=text.replace(name,value)
    return re.sub(r"[\u3040-\u30ff\u3400-\u9fff]+",lambda m:" ".join(p["hepburn"].capitalize() for p in KKS.convert(m.group())),text)
def member_names(details):
    lines=details.splitlines()
    if "メンバー" not in lines: return []
    names=[]
    for line in lines[lines.index("メンバー")+1:]:
        name=MEMBER_KEYS.get(normalize_name(line))
        if not name: break
        if name not in names: names.append(name)
    return names
def main():
    today=dt.datetime.now(ICT).date()
    docs=Path("docs"); docs.mkdir(exist_ok=True)
    path=docs/"schedule.json"
    events=json.loads(path.read_text())["events"] if path.exists() else []
    for offset in (-1,0,1,2):
        y,m=divmod(today.year*12+today.month-1+offset,12); m+=1
        prefix=f"{y}-{m:02}"
        url=f"{BASE}?ima=0000&dy={y}{m:02}"
        res=requests.get(url,timeout=40); res.raise_for_status()
        fresh=parse(res.content,prefix,url)
        if not fresh:
            if offset==0: raise RuntimeError("No current-month events parsed; check official page")
            continue
        events=[e for e in events if not e["date"].startswith(prefix)]+fresh
    events=list({(e["date"],e["time"],e["category"],e["title"]):e for e in events}.values())
    events.sort(key=lambda e:(e["date"],e["instant"] or "",e["title"]))
    for e in events:
        e["title_en"]=english(e["title"])
        e["category_en"]=english(e["category"])
        e["members"]=member_names(e["details"])
    path.write_text(json.dumps(dict(updated=dt.datetime.now(dt.timezone.utc).isoformat(),events=events),ensure_ascii=False,indent=2))
    hook=os.getenv("DISCORD_WEBHOOK_URL")
    if not hook: return
    groups={}
    for e in events:
        local=dt.datetime.fromisoformat(e["instant"]).astimezone(ICT) if e["instant"] else None
        day=local.date().isoformat() if local else e["date"]
        if not today.isoformat() <= day <= (today+dt.timedelta(days=7)).isoformat(): continue
        label=f"{local:%H:%M}" if local else "Time TBA"
        cat=e["category_en"]
        title=e["title_en"]
        if e["members"]: title+="\n👤 "+", ".join(e["members"])
        emoji={"TV":"📺","RADIO":"🎙️","MAGAZINE":"📖","LIVE":"🎤","EVENT":"📅","WEB":"💻"}.get(cat.upper(),"🌸")
        groups.setdefault(day,[]).append((local.strftime("%H:%M") if local else "",f"{emoji} **{label} · {cat}**\n{title}"))
    embeds=[]
    for i in range(8):
        day=(today+dt.timedelta(days=i)).isoformat()
        desc="\n\n".join(v for _,v in sorted(groups.get(day,[]))) or "No scheduled events"
        embeds.append(dict(title=dt.date.fromisoformat(day).strftime("%A, %B %d")+(" — TODAY" if i==0 else ""),description=desc if len(desc)<=680 else desc[:650]+"… (see full calendar)",color=0xD978A1))
    payload=dict(content="🌸 **Sakurazaka46 Schedule**\nThailand time (UTC+7) · Today + 7 days\nhttps://pangda19.github.io/saku-schedule/",embeds=embeds,allowed_mentions={"parse":[]})
    idfile=docs/"discord-id.txt"
    mid=os.getenv("DISCORD_MESSAGE_ID") or (idfile.read_text().strip() if idfile.exists() else "")
    res=requests.patch(hook.rstrip("/")+"/messages/"+mid,json=payload,timeout=30) if mid else requests.post(hook,params={"wait":"true"},json=payload,timeout=30)
    res.raise_for_status()
    if not mid: idfile.write_text(res.json()["id"])
if __name__=="__main__": main()
