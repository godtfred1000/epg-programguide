#!/usr/bin/env python3
"""Local, read-only XMLTV/M3U program guide. No third-party dependencies."""
import argparse
import datetime as dt
from collections import defaultdict, Counter
from functools import lru_cache
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import threading
import time
import unicodedata
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
COUNTRIES = {"no":"NO","norway":"NO","norge":"NO","se":"SE","sweden":"SE","sverige":"SE","dk":"DK","denmark":"DK","danmark":"DK","uk":"UK","gb":"UK","united kingdom":"UK","great britain":"UK","au":"AU","australia":"AU","ie":"IE","ireland":"IE","us":"US","usa":"US","united states":"US","nz":"NZ","new zealand":"NZ","pl":"PL","poland":"PL","polska":"PL","polen":"PL"}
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
def load_guide(xmltv, m3u=None, now=None):
    now=now or dt.datetime.now(dt.timezone.utc)
    guide={}; names=defaultdict(set); schedule=defaultdict(list); active=Counter()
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
                    for n in labels:names[normalized(n)].add(ident)
                e.clear();root.remove(e)
            elif e.tag=="programme":
                ident=e.get("channel") or ""
                start,stop=stamp(e.get("start")),stamp(e.get("stop"))
                if start and stop and stop>start:
                    if stop>now:active[ident]+=1
                    if stop>now-dt.timedelta(hours=6) and start<now+dt.timedelta(hours=24):
                        schedule[ident].append({"start":int(start.timestamp()*1000),"stop":int(stop.timestamp()*1000),"title":(e.findtext("title") or "Untitled")[:300],"desc":(e.findtext("desc") or "")[:400]})
                e.clear();root.remove(e)
    playlist=read_m3u(m3u)
    if m3u is not None and not playlist:raise ValueError("M3U has no EXTINF channel entries")
    if m3u is None:
        playlist=[{"name":g["name"],"group":country(g["name"],"",i),"country":country(g["name"],"",i),"requested":i,"alternate":"","logo":g["logo"]} for i,g in guide.items()]
    rows=[]
    for item in playlist:
        requested=item["requested"];target=requested if requested in guide else ""
        hits=names.get(normalized(item["name"]),set())|names.get(normalized(item["alternate"]),set())
        if not target and len(hits)==1:target=next(iter(hits))
        logo=guide.get(target,{}).get("logo") or item["logo"]
        rows.append({"name":item["name"],"group":item["group"],"country":item["country"],"id":target,"logo":logo,"hasLogo":bool(logo),"epg":bool(active[target]),"programmes":active[target],"ambient":False,"uncertain":not target and bool(hits),"source":"M3U" if m3u is not None else "XMLTV"})
    used={r["id"] for r in rows if r["id"]}
    return {"channels":rows,"schedule":{i:sorted(schedule[i],key=lambda p:p["start"]) for i in used if schedule.get(i)},"updated":dt.datetime.fromtimestamp(xmltv.stat().st_mtime).isoformat(timespec="seconds"),"report":{}}
def make_handler(xmltv,m3u):
    lock=threading.Lock(); cache={}
    def data():
        signature=(xmltv.stat().st_mtime_ns,m3u.stat().st_mtime_ns if m3u else 0,int(time.time()//600))
        with lock:
            if cache.get("key")!=signature:
                cache["data"]=json.dumps(load_guide(xmltv,m3u),ensure_ascii=False).encode()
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
    ap.add_argument("--xmltv",required=True,type=Path,help="Local XMLTV .xml or .xml.gz")
    ap.add_argument("--m3u",type=Path,help="Optional local M3U/M3U Plus file")
    ap.add_argument("--host",default="127.0.0.1",help="Bind address; use 0.0.0.0 only on trusted LAN")
    ap.add_argument("--port",default=8091,type=int)
    args=ap.parse_args()
    if not args.xmltv.is_file() or (args.m3u and not args.m3u.is_file()):ap.error("Input file not found")
    print(f"EPG guide running on http://{args.host}:{args.port}/")
    ThreadingHTTPServer((args.host,args.port),make_handler(args.xmltv,args.m3u)).serve_forever()
if __name__=="__main__":main()

