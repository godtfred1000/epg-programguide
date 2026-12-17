# EPG Programguide

**[Open the public web program guide](https://godtfred1000.github.io/epg-programguide/)**

A self-hosted, read-only electronic program guide for Raspberry Pi, Linux, macOS and Windows. Starts with public TV listings automatically, or bring your own **authorized** XMLTV and M3U files. No IPTV player, subscription, provider-specific API, login, playlist or TV schedule is included.

## Features

- Channel groups from M3U Plus, with country filters, channel logos and EPG status.
- Three-hour timeline, current-time marker, program titles and descriptions.
- Search across channels, groups and program titles/descriptions.
- Multilingual search for 73 common sports and TV categories, including Norwegian, English, Polish, Swedish and Danish.
- Expired dated event channels are hidden by default; a checkbox restores them without modifying the playlist.
- Upcoming events from dated channel names (when time zone is known), with estimated end times clearly marked. Old generated events expire automatically.
- Conservative shared-logo fallback from supplied EPG or M3U metadata, without replacing existing logos.
- No external Python dependencies. XMLTV and gzip supported.
- Read-only: never modifies the input files, streams or existing IPTV configuration.

## Install

Requires Python 3.10 or newer and an internet connection for the initial public guide download. No configuration needed.

```sh
git clone https://github.com/godtfred1000/epg-programguide.git
cd epg-programguide
python3 server.py
```

Open http://127.0.0.1:8091 in your browser. To use it on a Raspberry Pi from another computer on your **trusted local network**:

```sh
python3 server.py --host 0.0.0.0 --port 8091
```

Open http://PI-IP:8091. Use a different port if 8091 already serves your existing EPG system. Do not expose this unauthenticated HTTP server directly to the internet. Use a private VPN or a properly authenticated reverse proxy if needed.

### Standard sources

In default mode, the app downloads public XMLTV files for Norway, Sweden, Denmark, UK, Australia, Ireland, USA, New Zealand and Poland and Canada. Listings come from [Open-EPG](https://www.open-epg.com/app/guides.php) and [EPGShare01](https://epgshare01.online/) (USA). Downloads are cached locally and attempted at most once per source per 24 hours, including failures. This respects Open-EPG's requested daily download frequency. An existing cached file is reused when a source is unavailable. The first load can take a minute or more; the status line reports loaded countries. Listings, images and coverage depend on the third-party sources. No listings or logos are bundled in Git. In default mode select a country in the sidebar or dropdown, then choose familiar country subgroups such as sports, national channels, movies, news and known service brands. The group headings follow a familiar TV-guide layout; channel membership is inferred from public channel names. Groups with no public listings are visible with zero channels. Private provider data is never included. Unrecognized names appear in “Andre kanaler”.

### Optional custom files

```sh
python3 server.py --xmltv /path/to/epg.xml --m3u /path/to/channels.m3u
```

Omit `--m3u` if only XMLTV is available. Custom mode is fully local and uses explicit M3U channel groups when supplied.

## Updates and matching

The guide reads the files and reloads its metadata when their modification times change. Custom mode constructs temporary programme entries for dated event channels when existing EPG is missing; it never modifies the input XMLTV or M3U files. default mode downloads the public files once daily. An existing XMLTV generator may continue updating the files normally. M3U stream URLs are not retained or played. The dashboard uses explicit tvg-id first, then unique display-name matching; ambiguous names are not automatically linked. Logo URLs come from your own files and may be loaded by your browser.

The Norwegian UI displays program times in Europe/Oslo; XMLTV timestamps should include offsets (timestamps without offsets are treated as UTC). The timeline covers roughly six hours back and 24 hours ahead for regular channels, and up to 14 days ahead for event channels. Search expands common vocabulary, not arbitrary machine translations. Description matches can mention a sport without broadcasting it.

## Norsk

Installer på Raspberry Pi eller en vanlig datamaskin. Standardoppsettet henter ti åpne EPG-kilder automatisk. Du kan også bruke din egen XMLTV-fil og eventuelt M3U Plus-fil. Programguiden viser grupper, logoer, tidslinje og søk på tvers av språk. Ved manglende EPG kan den vise kommende arrangementer fra daterte kanalnavn, med estimert sluttid og uten å gjette ukjent tidssone. Den endrer ikke EPG-filen eller IPTV-spilleren.

Denne offentlige utgaven er en frittstående programguide, ikke den private EPG-generatoren eller administrasjonstjenesten på utviklerens Pi.

## Tests

```sh
python3 -m unittest discover -s tests
```

## License

MIT. No channel lists, credentials, stream addresses, proprietary logos or provider data are distributed.

