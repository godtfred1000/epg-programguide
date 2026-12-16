"""Build a static, read-only site from public country-guide listings."""
import json
from pathlib import Path
import server

def main():
    path=Path("site")
    path.mkdir(exist_ok=True)
    data=server.default_data(Path.home()/".cache"/"epg-programguide")
    if not data["channels"]:
        raise SystemExit("No sources available; keep the existing live deployment.")
    # Share only factual programme titles and broadcast time metadata, not full descriptions.
    for programmes in data["schedule"].values():
        for p in programmes:
            p.pop("desc",None)
    fragment=Path("dashboard.html").read_text(encoding="utf-8")
    fragment=fragment.replace("fetch('/dashboard-data.json'", "fetch('./dashboard-data.json'")
    fragment=fragment.replace("Søker i programtitler og beskrivelser på tvers av kanalgrupper, med flerspråklige synonymer for vanlige sporter og programtyper. Beskrivelsestreff kan være omtale.", "Søker i programtitler på tvers av land og språk.")
    fragment=fragment.replace("Ingen beskrivelse tilgjengelig","Den offentlige guiden viser programtittel og sendetid.")
    fragment=fragment.replace("Ingen avspilling eller endringer i XMLTV, kanalliste eller logoer.","Kun programinformasjon. Ingen TV-avspilling. Offentlige kilder oppdateres daglig.")
    html="""<!doctype html><html lang="nb"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>EPG Programguide</title><meta name="description" content="Søk etter TV-programmer og sport på tvers av ni land."><style>html{color-scheme:dark}a{color:#a8ebcb}footer{color:#a7c4b2;font:14px system-ui;line-height:1.6;padding:8px 4px}</style></head><body><h1 style="color:#e7f1ea;font:700 26px system-ui">EPG Programguide</h1>"""+fragment+"""<footer>Programdata fra <a href="https://www.open-epg.com/app/guides.php">Open-EPG</a> og <a href="https://epgshare01.online/">EPGShare01</a>. Kildenes dekning kan variere. TV-guide uten strømming eller abonnement. <a href="https://github.com/godtfred1000/epg-programguide">Åpen kildekode</a>.</footer></body></html>"""
    (path/"index.html").write_text(html,encoding="utf-8")
    (path/"dashboard-data.json").write_text(json.dumps(data,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    (path/".nojekyll").touch()
    print(len(data["channels"]),"channels,",sum(map(len,data["schedule"].values())),"programmes;",sum(x["loaded"] for x in data["sourceStatus"].values()),"sources")
if __name__=="__main__":main()

