#!/usr/bin/env python3
"""Local, read-only XMLTV/M3U program guide. No third-party dependencies."""
import argparse
import datetime as dt
from collections import defaultdict, Counter
from functools import lru_cache
import gzip
import hashlib
from event_guide import event_slot, event_family, programme_from_name
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import threading
import time
import unicodedata
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
COUNTRIES = {"no":"NO","norway":"NO","norge":"NO","se":"SE","sweden":"SE","sverige":"SE","dk":"DK","denmark":"DK","danmark":"DK","uk":"UK","gb":"UK","united kingdom":"UK","great britain":"UK","au":"AU","australia":"AU","ie":"IE","ireland":"IE","us":"US","usa":"US","united states":"US","nz":"NZ","new zealand":"NZ","ca":"CA","canada":"CA","pl":"PL","poland":"PL","polska":"PL","polen":"PL"}
ATTR = re.compile(r'''([\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s,]+))''')
EXT = re.compile(r'''^((?:[^"',]|"[^"]*"|'[^']*')*),(.*)$''')
def country(name, group="", ident=""):
    for t in (group, name):
        t = t.casefold().strip()
        for label, code in sorted(COUNTRIES.items(),key=lambda kv:-len(kv[0])):
            if re.match(re.escape(label)+r"(?:$|[\s:|\-])",t):return code
    suffix=ident.rsplit(".",1)[-1].casefold()
    return COUNTRIES.get(suffix,"OTHER")
def normalized(name):
    s=unicodedata.normalize("NFKD",name.casefold())
    return "".join(c for c in s if c.isalnum() and not unicodedata.combining(c))
def logo_url(value):
    """Only standard HTTP(S) image URLs, never script/data URLs."""
    try:
        u=urlsplit(value or "")
        return value if u.scheme in ("http","https") and u.hostname and not u.username and not u.password else ""
    except ValueError:return ""
@lru_cache(maxsize=32768)
def stamp(value):
    if not value:return None
    try:return dt.datetime.strptime(value.strip(),"%Y%m%d%H%M%S %z").astimezone(dt.timezone.utc)
    except ValueError:
        try:return dt.datetime.strptime(value.strip(),"%Y%m%d%H%M%S").replace(tzinfo=dt.timezone.utc)
        except ValueError:return None
def read_m3u(path):
    if path is None:return []
    rows=[]
    with path.open(encoding="utf-8-sig",errors="replace") as f:
        for line in f:
            if not line.startswith("#EXTINF:"):continue
            m=EXT.match(line.rstrip("\r\n"))
            if not m:continue
            meta,name=m.groups()
            a={k.lower(): next((v for v in (d,s,b) if v is not None),"") for k,d,s,b in ((m.group(1),m.group(2),m.group(3),m.group(4)) for m in ATTR.finditer(meta))}
            # Never read or retain the following stream URL.
            n=name.strip() or a.get("tvg-name","")
            if not n:continue
            i=a.get("tvg-id","")
            g=a.get("group-title") or "Ungrouped"
            rows.append({"name":n,"group":g,"country":country(n,g,i),"requested":i,"alternate":a.get("tvg-name",""),"logo":logo_url(a.get("tvg-logo",""))})
    return rows
def load_guide(xmltv, m3u=None, now=None, country_hint=None):
    now=now or dt.datetime.now(dt.timezone.utc)
    guide={}; event_ids=set(); names=defaultdict(set); schedule=defaultdict(list); active=Counter()
    opener=gzip.open if xmltv.suffix.lower()==".gz" else open
    with opener(xmltv,"rb") as f:
        parser=ET.iterparse(f,events=("start","end"))
        _,root=next(parser)
        if root.tag!="tv":raise ValueError("Not an XMLTV <tv> file")
        for event,e in parser:
            if event!="end":continue
            if e.tag=="channel":
                ident=e.get("id") or ""
                labels=[n.text or "" for n in e.findall("display-name")]
                icon=e.find("icon"); logo=logo_url(icon.get("src") if icon is not None else "")
                if ident:
                    guide[ident]={"name":labels[0] if labels else ident,"logo":logo}
                    if any(event_slot(n) for n in labels):event_ids.add(ident)
                    for n in labels:names[normalized(n)].add(ident)
                e.clear();root.remove(e)
            elif e.tag=="programme":
                ident=e.get("channel") or ""
                start,stop=stamp(e.get("start")),stamp(e.get("stop"))
                if start and stop and stop>start:
                    if stop>now:active[ident]+=1
                    if stop>now-dt.timedelta(hours=6) and start<now+dt.timedelta(hours=336 if ident in event_ids else 24):
                        schedule[ident].append({"start":int(start.timestamp()*1000),"stop":int(stop.timestamp()*1000),"title":(e.findtext("title") or "Untitled")[:300],"desc":(e.findtext("desc") or "")[:400]})
                e.clear();root.remove(e)
    playlist=read_m3u(m3u)
    if m3u is not None and not playlist:raise ValueError("M3U has no EXTINF channel entries")
    if m3u is None:
        playlist=[{"name":g["name"],"group":country(g["name"],"",i),"country":country_hint or country(g["name"],"",i),"requested":i,"alternate":"","logo":g["logo"]} for i,g in guide.items()]
    rows=[]
    # Only reuse a family logo when a same-country, explicitly branded family
    # has exactly one known logo. Never use generic sport/PPV group logos.
    brands=re.compile(r"\b(TV\s*2 Play|Viaplay|HBO\s*Max|Stan Sport|ITVX|DAZN|Sky Sports|TNT Sports|Handbollsligan|Svensk Hockey|TSN\+|Sportsnet\+|beIN Sports|FIFA\+|ESPN\+|Peacock|Pluto TV|TV4 Play|Prime Video|Paramount\+|Disney\+|Flo Racing|Flo Rugby|Flo Sports|Fubo|Victory\+)(?!\w)",re.I)
    def brand(name,group=""):
        m=brands.search(name) or brands.search(group)
        return normalized(m.group(0)) if m else ""
    family_logos=defaultdict(set)
    for ident,g in guide.items():
        c=country_hint or country(g["name"],"",ident)
        k=brand(g["name"])
        if k and g["logo"]:family_logos[c,k].add(g["logo"])
    for item in playlist:
        k=brand(item["name"],item["group"])
        if k and item["logo"]:family_logos[item["country"],k].add(item["logo"])
    for item in playlist:
        requested=item["requested"];target=requested if requested in guide else ""
        hits=names.get(normalized(item["name"]),set())|names.get(normalized(item["alternate"]),set())
        if not target and len(hits)==1:target=next(iter(hits))
        logo=guide.get(target,{}).get("logo") or item["logo"]
        shared=False
        k=brand(item["name"],item["group"])
        possibilities=family_logos.get((item["country"],k),set())
        if not logo and k and len(possibilities)==1:
            logo=next(iter(possibilities));shared=True
        event=event_slot(item["name"]) or target in event_ids
        generated=False
        if event and not active[target] and not (not target and len(hits)>1):
            # Separate synthetic IDs never overwrite real XMLTV programmes, even
            # when a playlist has reused an ID across multiple event channels.
            programme,reason=programme_from_name(item["name"],item["country"].lower(),now)
            if programme is not None:
                start,stop=stamp(programme.get("start")),stamp(programme.get("stop"))
                target="event:"+hashlib.sha256((item["country"]+"\0"+item["group"]+"\0"+item["name"]+"\0"+requested).encode()).hexdigest()[:24]
                schedule[target]=[{"start":int(start.timestamp()*1000),"stop":int(stop.timestamp()*1000),"title":programme.findtext("title")[:300],"desc":programme.findtext("desc") or "Starttid fra kanalnavnet.","estimated":programme.find("desc") is not None}]
                active[target]=1;generated=True
        rows.append({"name":item["name"],"group":item["group"],"country":item["country"],"id":target,"logo":logo,"hasLogo":bool(logo),"networkLogo":shared,"epg":bool(active[target]),"programmes":active[target],"ambient":False,"event":event,"generated":generated,"uncertain":not target and bool(hits),"source":"M3U" if m3u is not None else "XMLTV"})
    used={r["id"] for r in rows if r["id"]}
    return {"channels":rows,"schedule":{i:sorted(schedule[i],key=lambda p:p["start"]) for i in used if schedule.get(i)},"updated":dt.datetime.fromtimestamp(xmltv.stat().st_mtime).isoformat(timespec="seconds"),"report":{}}
# Public EPG sources. No provider account, playlist or video streams.
PUBLIC_SOURCES = {
 "NO": "https://www.open-epg.com/files/norway.xml.gz",
 "SE": "https://www.open-epg.com/files/sweden.xml.gz",
 "DK": "https://www.open-epg.com/files/denmark.xml.gz",
 "UK": "https://www.open-epg.com/files/unitedkingdom.xml.gz",
 "AU": "https://www.open-epg.com/files/australia.xml.gz",
 "IE": "https://www.open-epg.com/files/ireland.xml.gz",
 "US": "https://epgshare01.online/epgshare01/epg_ripper_US2.xml.gz",
 "NZ": "https://www.open-epg.com/files/newzealand.xml.gz",
 "PL": "https://www.open-epg.com/files/poland.xml.gz",
 "CA": "https://www.open-epg.com/files/canada.xml.gz",
}
GROUP_NAMES = {"NO":"Norway","SE":"Sweden","DK":"Denmark","UK":"United Kingdom","AU":"Australia","IE":"Ireland","US":"USA","NZ":"New Zealand","PL":"Poland","CA":"Canada"}
# Navigation categories only; no provider channel IDs, counts, streams or credentials.
# Empty categories remain visible so missing public programme sources are transparent.
COUNTRY_GROUPS = {
    "NO": ["Nasjonale", "Sport", "TV2 Play", "Viaplay", "Barn", "Nyheter", "Underholdning", "Filmer & Serier", "Dokumentarer & Livsstil", "Musikk", "LokalKanalen", "VG+ Play", "Direktesport", "HBO Max Sport", "Movies Club", "Pluto TV"],
    "SE": ["Nationella", "Sport", "Nyheter", "Barn", "Underhållning", "Filmer & Serier", "Dokumentärer & Livsstil", "Musik", "TV4 Play", "Movies Club", "Telia Play", "Prime Video", "Eurosport Play", "Ettan Play", "Disney+", "Sport Expressen", "Hockeyettan", "InneBandy", "Aftonbladet Play", "Handbollsligan", "Viaplay", "Svensk Hockey.tv", "HBO Max Sport", "ESS Play", "Fanseat", "Svensk Bilsport.tv", "SBL Play", "Pluto TV", "DAZN", "Padel-TV", "Regionala"],
    "DK": ["Nationale", "Sport", "LokalKanalen", "Børn", "Underholdning", "Dokumentar & Livsstil", "Nyheder", "TV2 Play", "Film & Serier", "Movies Club", "Musik", "Metalligaen.tv", "Direktesport", "Padel-TV", "HBO Max Sport", "Viaplay", "Disney+", "DAZN"],
    "UK": ["", "Sport", "Prime Video", "Championship", "League One & Two", "Documentaries", "Entertainment", "Movies & Series", "DAZN", "SPFL", "Sky Sports +", "HBO Max Sport", "BBC Red Button", "PDC Board", "EuroLeague.tv Pass", "Music", "International", "News", "Kids", "Religions", "ITVX", "Sky Store Movies", "Matchroom", "GAAGO", "RUGBY PPV", "ECB", "National League"],
    "IE": ["", "Sport", "LOITV.ie", "Clubber TV", "Armagh TV", "Prime Video", "NIFL"],
    "AU": ["", "Sport", "Foxtel", "9Now", "Bein Connect", "Paramount+", "Stan"],
    "NZ": ["", "Sport", "DAZN"],
    "US": ["", "Sport", "ABC Network", "CBS Network", "FOX Network", "NBC Network", "CW Network", "PBS Network", "Fox One", "Netflix Network", "Flo Rugby", "Flo Racing", "Flo College", "Flo Sport", "Peacock", "Big Brother", "Apple TV F1", "Prime Video", "Other Sports", "PPV Events", "Paramount+", "DAZN", "B1G+", "Formula 1", "Fite TV", "MotoGP", "Bleachers", "Netflix PPV", "FIFA +", "MLS", "Tennis Plus", "ESPN+", "NCAAF", "WNBA", "UFC", "MLB", "NBA", "NFL", "NHL", "Dirtivision", "Triller TV", "Disney+ Network", "HBO Max Network", "Hulu Network", "Paramount+ Network", "Peacock Network", "MILB", "APPLE TV+ Network"],
    "CA": ["", "Sport", "TSN+", "DAZN", "Fubo", "Prime Video", "SuperSport PPV", "Sportsnet+", "Victory+", "AHL TV", "WHL TV", "OHL TV", "QMJHL TV"],
    "PL": ["Publiczne", "Sportowe", "Muzyka", "Dzieci", "Rozrywka", "Dokumentalne i Styl Życia", "Filmy i Seriale", "Eurosport Play & Max Sport", "Informacyjne", "Walki PPV", "LocalKanaŁy", "DAZN", "TVN Player", "Movies Club", "Eleven Online", "TVP Sport.pl"],
}
GROUP_TRANSLATIONS = {
    "NO": {"Film og serier":"Filmer & Serier","Dokumentar og livsstil":"Dokumentarer & Livsstil","Regionale":"LokalKanalen"},
    "SE": {"Nasjonale":"Nationella","Film og serier":"Filmer & Serier","Dokumentar og livsstil":"Dokumentärer & Livsstil","Underholdning":"Underhållning","Musikk":"Musik","Regionale":"Regionala"},
    "DK": {"Nasjonale":"Nationale","Barn":"Børn","Nyheter":"Nyheder","Film og serier":"Film & Serier","Dokumentar og livsstil":"Dokumentar & Livsstil","Underholdning":"Underholdning","Musikk":"Musik","Regionale":"LokalKanalen"},
    "UK": {"Nasjonale":"","Film og serier":"Movies & Series","Dokumentar og livsstil":"Documentaries","Underholdning":"Entertainment","Nyheter":"News","Barn":"Kids","Musikk":"Music","Livssyn":"Religions"},
    "AU": {"Nasjonale":""}, "IE": {"Nasjonale":""}, "NZ": {"Nasjonale":""},
    "PL": {"Nasjonale":"Publiczne","Sport":"Sportowe","Musikk":"Muzyka","Barn":"Dzieci","Underholdning":"Rozrywka","Dokumentar og livsstil":"Dokumentalne i Styl Życia","Film og serier":"Filmy i Seriale","Nyheter":"Informacyjne","Regionale":"LocalKanaŁy"},
}
GROUP_LINKS = {
    "Norway - TV2 Play": {"label":"Se offentlig sportsprogram for TV 2 Play","url":"https://www.tvkampen.com/kanal/tv-2-play-no"},
}
def group_name(code,label):
    label=GROUP_TRANSLATIONS.get(code,{}).get(label,label)
    return GROUP_NAMES[code]+(" - "+label if label else "")

# Public XMLTV does not include M3U groups. Classify recognizable channel
# names, without importing a provider playlist or inventing channels.
PUBLIC_GROUP_RULES = (
    ("VG+ Play", r"\bvg\+\s*play\b"),
    ("TV4 Play", r"\btv4\s*play\b"),
    ("Telia Play", r"\btelia play\b"),
    ("Eurosport Play", r"\beurosport play\b"),
    ("Svensk Hockey.tv", r"\bsvensk hockey\.tv\b"),
    ("Handbollsligan", r"\bhandbollsligan\b"),
    ("BBC Red Button", r"\bbbc red button\b"),
    ("Sky Store Movies", r"\bsky store movies\b"),
    ("TSN+", r"\btsn\s*\+"),
    ("Sportsnet+", r"\bsportsnet\s*\+"),
    ("Fubo", r"\bfubo\b"),
    ("9Now", r"\b9now\b"),
    ("TV2 Play", r"\btv\s*2\s*play\b"),
    ("Viaplay", r"\bviaplay\b"),
    ("HBO Max Sport", r"\b(?:hbo\s*max|max)\b.*\b(?:sport|event)\b"),
    ("Stan", r"\bstan sport\b"),
    ("Sky Sports", r"\bsky sports?\b"),
    ("TNT Sports", r"\btnt sports?\b"),
    ("beIN Sports", r"\bbein sports?\b"),
    ("DAZN", r"\bdazn\b"),
    ("ITVX", r"\bitvx\b"),
    ("Direktesport", r"\bdirektesport\b"),
    ("Pluto TV", r"\bpluto\b"),
    ("Prime Video", r"\bprime video\b"),
    ("Paramount+", r"\bparamount\s*\+"),
    ("Foxtel", r"\bfoxtel\b"),
    ("Disney+", r"\bdisney\s*\+"),
    ("Barn", r"\b(?:baby tv|baby shark|boomerang|cartoon(?:ito| network)|cbeebies|cbbc|nick(?:elodeon| jr|toons)|disney (?:channel|jr|junior|xd)|nrk super|svt barn|dr ramasjang|dr ultra|kid[s]?|moonbug|c[uú]la4|tvp abc|minimini|junior|teletoon)\b"),
    ("Nyheter", r"\b(?:news|nyheter|nyhed(?:er)?|nytt|wiadomości|aktualno[śs]ci|24h|cnn|cnbc|bloomberg|al jazeera|al arabiya|euronews|africanews|france 24|dw english|cgtn|tv avis(en)?|tvp info|polsat news|tvn24|biznes24|fox business|weather channel)\b"),
    ("Sport", r"\b(?:sport(?:s|en|kanalen|owy|owe|live|net)?|sportpremium|football|fotboll|fotbal|futbol|soccer|hockey|golf|tennis|cricket|racing|motorvision|motorsport|fight|ufc|wwe|eurosport|espn\d*|tsn\d*|mlb|nba|nhl|nfl|nrl|afl|redbull|red bull|ginx|fuel tv|atg live|horse & country|eleven sports|canal\+\s*(?:360|4k ultra))\b"),
    ("Film og serier", r"\b(?:film\d*|movies?|cinema|kino|kinowy|filmy|romance|drama|western[s]?|cinemax|hbo|starz|showtime|amc|axn|syfy|tv4 (?:guld|hits|stars)|5action|5drama|7flix|movie[s]?phere|movie hub|great (?:action|mystery|christmas)|canal\+|13th street|tv3 plus|tv3\+)\b"),
    ("Dokumentar og livsstil", r"\b(?:documentary|documentaries|dokumentar|dokument|discovery|nat geo|national geographic|animal planet|bbc earth|history|science|smithsonian|nature|natur|travel|food|hgtv|home|living|livsstil|fakta|crime|kryminal|id|curiosity|investigation|museum|dmax|quest|outdoor|fashion|cooking|destination america)\b"),
    ("Musikk", r"\b(?:mtv\d*|music|musikk|musik|muzyka|mezzo|hits|vh1|vevo|radio|stingray|concert|konsert|4fun|juice tv)\b"),
    ("Voksne", r"\b(?:adult|hustler|brazzers|babestation|playboy|barely legal|maleflixxx)\b"),
    ("Livssyn", r"\b(?:god tv|god channel|hope channel|daystar|tbn|ewtn|faith|christian|bib[e]?l tv|aast(h)?a|religion)\b"),
    ("Offentlig og lokal-TV", r"\b(?:parliament|stortinget|folketinget|frikanalen|cpac|c-span|cspan|parlament|community|city council|public access)\b"),
    ("Underholdning", r"\b(?:comedy|komedi|reality|e! entertainment|entertainment|bravo|tlc|challenge|game show|lifetime|comet|ion mystery|paramount network|e4|dave|gold|uktv|zebra)\b"),
)
NATIONAL_RULES = {
    "NO": r"^(?:nrk[123]|tv\s*2(?: direkte)?|tvnorge|tv3|tv6|fem|max|vox)(?:\s|$)",
    "SE": r"^(?:svt[124]|svt\s*24|tv[3468]|kanal\s*[59]|tv10|sjuan|tolvan|kunskapskanalen)(?:\s|$)",
    "DK": r"^(?:dr[12]|tv\s*2|tv3|tv3\+|dk4|kanal\s*[45]|6'eren|canal 9)(?:\s|$)",
    "UK": r"^(?:bbc (?:one|two|three|four|alba|scotland)|itv[1-4]?|channel [45]|5|4seven|5star|5usa|s4c)(?:\s|$)",
    "IE": r"^(?:rt[ée]\s*(?:one|two|1|2)|tg4|virgin media|bbc (?:one|two)|itv[1-4]?|channel [45]|5)(?:\s|$)",
    "AU": r"^(?:abc(?: tv| plus| hd)?|sbs(?: one| hd| vic| nsw| qld| world movies)?|[179]|10|7two|7mate|9gem|9go|9life|7bravo)(?:\s|$)",
    "NZ": r"^(?:tvnz\s*(?:1|2|duke)|three|choice tv|māori television|whakaata māori|prime)(?:\s|$)",
    "PL": r"^(?:tvp\s*[123]|tvn[7]?|polsat|tv4|tv6|tv puls|puls 2)(?:\s|$)",
}
def public_group(row, code):
    name=re.sub(r"\.(?:no|se|dk|uk|gb|ie|au|nz|pl|us|ca)$","",row["name"],flags=re.I).strip().casefold()
    prefix=GROUP_NAMES[code]+" - "
    if code=="UK" and re.search(r"\bsky sports?\s*(?:\+|plus)",name):
        return group_name(code,"Sky Sports +")
    if code=="AU" and re.search(r"\bbein\s*(?:connect|sports? max)\b",name):
        return group_name(code,"Bein Connect")
    if code=="UK" and re.search(r"\bsky sports?\b",name):
        return group_name(code,"Sport")
    for label,rule in PUBLIC_GROUP_RULES:
        if re.search(rule,name,re.I):
            return group_name(code,label)
    if row.get("event"):
        return group_name(code,"Eventkanaler")
    if code in ("US","CA"):
        station=re.match(r"^(abc|cbs|nbc|fox|pbs|cw|cbc|ctv|global|citytv)\b",name,re.I)
        if station:
            network=station.group(1)
            return prefix+(network.upper() if network not in ("global","citytv") else network.title())+" Network"
    if code in NATIONAL_RULES and re.search(NATIONAL_RULES[code],name,re.I):
        if code in ("NO","SE","DK") and re.search(r"\b(?:innlandet|midtnytt|nordland|nordnytt|rog(a|e)land|sørlandet|vestland|østlandet|østk|østjylland|nord|fyn|bornholm|kosmopol|mid(t|d)vest|syd|södertälje|vestfold|møre og romsdal|telemar[kc])\b",name):
            return group_name(code,"Regionale")
        return group_name(code,"Nasjonale")
    return group_name(code,"Andre kanaler")

def source_data(code,url,cache_dir):
    path=cache_dir/(code+".xml.gz")
    attempt=cache_dir/(code+".attempt")
    error=None
    if not attempt.exists() or time.time()-attempt.stat().st_mtime>=86400:
        attempt.touch()
        temp=cache_dir/(code+".download.xml.gz")
        try:
            with urlopen(Request(url,headers={"User-Agent":"EPG-Programguide/1.0"}),timeout=45) as response,temp.open("wb") as out:
                size=0
                while True:
                    chunk=response.read(65536)
                    if not chunk:break
                    size+=len(chunk)
                    if size>32_000_000:raise ValueError("Compressed EPG too large")
                    out.write(chunk)
            result=load_guide(temp,country_hint=code)
            if not result["channels"]:raise ValueError("Empty EPG")
            temp.replace(path)
            result["updated"]=dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
            return code,result,None
        except (OSError,ValueError,ET.ParseError,EOFError) as exc:
            error=type(exc).__name__
            temp.unlink(missing_ok=True)
    if path.exists():
        try:return code,load_guide(path,country_hint=code),error
        except (OSError,ValueError,ET.ParseError,EOFError):pass
    return code,None,error or "Waiting for next daily refresh"
def default_data(cache_dir):
    cache_dir.mkdir(parents=True,exist_ok=True)
    results=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(lambda item:source_data(*item,cache_dir),PUBLIC_SOURCES.items()))
    rows=[];schedule={};status={}
    updated=[]
    for code,result,error in results:
        status[code]={"loaded":bool(result),"error":error}
        if not result:continue
        updated.append(result["updated"])
        for r in result["channels"]:
            item=dict(r,country=code,group=public_group(r,code),source="Public XMLTV")
            item["id"]=code+":"+item["id"] if item["id"] else ""
            rows.append(item)
        for ident,programmes in result["schedule"].items():
            schedule[code+":"+ident]=programmes
    return {"channels":rows,"schedule":schedule,"updated":max(updated,default="Not available"),"report":{"sources":status},"sourceStatus":status,"groupCatalog":{c:[group_name(c,g) for g in labels] for c,labels in COUNTRY_GROUPS.items()},"groupLinks":GROUP_LINKS}
def make_handler(xmltv,m3u,cache_dir):
    lock=threading.Lock(); cache={}
    def data():
        signature=(xmltv.stat().st_mtime_ns if xmltv else 0,m3u.stat().st_mtime_ns if m3u else 0,int(time.time()//600))
        with lock:
            if cache.get("key")!=signature:
                cache["data"]=json.dumps(load_guide(xmltv,m3u) if xmltv else default_data(cache_dir),ensure_ascii=False).encode()
                cache["key"]=signature
            return cache["data"]
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route=urlsplit(self.path).path
            try:
                if route=="/":
                    fragment=(ROOT/"dashboard.html").read_text(encoding="utf-8")
                    body=("<!doctype html><html lang='nb'><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>EPG Programguide</title><body><h1 style='color:#e7f1ea;font:700 26px system-ui'>EPG Programguide</h1>"+fragment+"</body></html>").encode()
                    typ="text/html; charset=utf-8"
                elif route=="/dashboard-data.json":
                    body=data();typ="application/json; charset=utf-8"
                else:self.send_error(404);return
                self.send_response(200);self.send_header("Content-Type",typ);self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError):pass
            except (OSError,ValueError,ET.ParseError):
                self.send_error(503,"Cannot read XMLTV or M3U data; check local files")
    return Handler
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--xmltv",type=Path,help="Optional local XMLTV .xml or .xml.gz; default uses public EPG sources")
    ap.add_argument("--cache-dir",type=Path,default=Path.home()/".cache"/"epg-programguide",help="Local cache for public EPG files")
    ap.add_argument("--m3u",type=Path,help="Optional local M3U/M3U Plus file")
    ap.add_argument("--host",default="127.0.0.1",help="Bind address; use 0.0.0.0 only on trusted LAN")
    ap.add_argument("--port",default=8091,type=int)
    args=ap.parse_args()
    if args.m3u and not args.xmltv:ap.error("--m3u requires --xmltv")
    if (args.xmltv and not args.xmltv.is_file()) or (args.m3u and not args.m3u.is_file()):ap.error("Input file not found")
    print(f"EPG guide running on http://{args.host}:{args.port}/")
    ThreadingHTTPServer((args.host,args.port),make_handler(args.xmltv,args.m3u,args.cache_dir)).serve_forever()
if __name__=="__main__":main()

