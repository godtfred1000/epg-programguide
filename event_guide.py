import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, time, timedelta, timezone
UTC = timezone.utc
from zoneinfo import ZoneInfo

DATE = r'(?:\d{4}-\d{2}-\d{2}|\d{1,2}[./-]\d{1,2}(?:[./-]\d{4})?)'
CLOCK = r'\d{1,2}:\d{2}(?::\d{2})?'
ZONE = r'(?:UTC|GMT|BST|CEST|CET|AEDT|AEST|ACDT|ACST|AWST|NZDT|NZST|[+-]\d{2}:?\d{2})'
STAMP = re.compile(
    rf'(?<![\d:])\(?\s*(?P<date>{DATE})\s*\)?[ ,T]+(?P<start>{CLOCK})'
    rf'(?:\s*[-–—]\s*(?P<end>{CLOCK}))?(?:\s+(?P<zone>{ZONE})(?![\w:]))?', re.I)
FAMILIES = re.compile(
    r'^TV\s*2\s*Play|^Viaplay(?!.*(?:film|premier\s*league))|^(?:HBO\s*)?Max'
    r'|^Direkt|^VGTV|^EuroLeagueTV|^ITVX\b|^Sky\s*Sports?\s*(?:\+|Plus)'
    r'|^TNT\s*Sports?\b|^Stan\s*Sport|^Prime\s*(?:UK|Amazon)|^P\+\s*AUS|^DAZN'
    r'|^BBC Red Button|^SPFL|^MATCHROOM|^PREMIER LEAGUE RUGBY|^NATIONAL LEAGUE'
    r'|^\[Hand\]|^Clubber TV|^AFL Live|^NRL Live|^TVNZ\+|^Netflix\b|^Tennis Plus|^Bleachers|^Fite TV'
    r'|^Dirtvision|^UFC\b|^NBA League Pass|^NFL Sunday Ticket|\b(?:PPV|Events?)\b', re.I)
TAG = re.compile(r'^\[([^]]+)\]')
FANSEAT = re.compile(r'^(?:[A-Z]{2,3}\s*[:|]\s*)?(?:\[Fanseat\]|Fanseat\b)', re.I)
SVENSK_HOCKEY = re.compile(r'^(?:[A-Z]{2,3}\s*[:|]\s*)?(?:\[Svensk\]|Svensk\s*Hockey\s*\.\s*tv\b)', re.I)
TAG_COUNTRIES = {
    'tv2': 'no', 'vgtv': 'no', 'direkt': 'no', 'direktesport': 'no',
    'viaplay no': 'no', 'viaplay se': 'se', 'viaplay dk': 'dk',
    'max no': 'no', 'hbomax no': 'no', 'hbo max no': 'no',
    'hbomax se': 'se', 'hbo max se': 'se', 'max se': 'se', 'hbo max uk': 'uk', 'hbomax uk': 'uk', 'daznnz': 'nz', 'daznse': 'se', 'euroleaguetv': 'no',
}
REGION = {'no': 'Europe/Oslo', 'se': 'Europe/Stockholm', 'dk': 'Europe/Copenhagen',
          'uk': 'Europe/London', 'ie': 'Europe/Dublin', 'pl': 'Europe/Warsaw',
          'nz': 'Pacific/Auckland'}
OFFSETS = {'UTC': 0, 'GMT': 0, 'BST': 60, 'CEST': 120, 'CET': 60,
           'AEDT': 660, 'AEST': 600, 'ACDT': 630, 'ACST': 570, 'AWST': 480,
           'NZDT': 780, 'NZST': 720}
MISSING_DATE = 'Dato mangler'
MISSING_TIMEZONE = 'Tidssone mangler'


def event_country(name, country=''):
    country = country.lower()
    text = re.sub(r'^[A-Z]{2,3}\s*(?::|\|)\s*', '', name.strip(), flags=re.I)
    tag = TAG.match(text)
    if tag and tag[1].casefold() in TAG_COUNTRIES:
        return TAG_COUNTRIES[tag[1].casefold()]
    if re.match(r'^P\+\s*AUS\b', text, re.I):
        return 'au'
    if re.match(r'^PRIME\s+UK\b', text, re.I):
        return 'uk'
    if SVENSK_HOCKEY.match(text):
        return 'se'
    return country or ('fanseat' if FANSEAT.match(text) else '')


def event_family(name):
    text = re.sub(r'^[A-Z]{2,3}\s*(?::|\|)\s*', '', name.strip(), flags=re.I)
    if SVENSK_HOCKEY.match(text):
        return 'Svensk Hockey.tv'
    if FANSEAT.match(text):
        return 'Fanseat'
    tag = TAG.match(text)
    if tag and tag[1].casefold() in TAG_COUNTRIES:
        return tag[1]
    match = FAMILIES.search(text)
    if match:
        return match[0].strip()
    if STAMP.search(text):
        return tag[1] if tag else 'datert arrangement'
    return ''


def event_slot(name):
    if not event_family(name):
        return False
    plain = re.sub(r'^[A-Z]{2,3}\s*(?::|\|)\s*', '', name.strip(), flags=re.I)
    return bool(TAG.match(plain) or STAMP.search(plain) or re.search(
        r'\b(?:PPV|Events?)\b|^Sky\s*Sports?\s*(?:\+|Plus)\s*\d'
        r'|^PRIME UK\s+\d|^P\+\s*AUS\s+\d', plain, re.I))


def _zone(label, start, country, family):
    if start['zone']:
        value = start['zone'].upper().replace(':', '')
        if value in OFFSETS:
            return timezone(timedelta(minutes=OFFSETS[value]))
        hours, minutes = int(value[1:3]), int(value[3:])
        if hours < 24 and minutes < 60:
            sign = 1 if value[0] == '+' else -1
            return timezone(sign * timedelta(hours=hours, minutes=minutes))
        return None
    if family.casefold() == 'euroleaguetv':
        return None
    if country == 'au':
        feed_label = label[:start.start()].split('|', 1)[0]
        for pattern, zone in [
            (r'\b(?:Sydney|NSW|Melbourne|VIC)\b', 'Australia/Sydney'),
            (r'\b(?:Brisbane|QLD)\b', 'Australia/Brisbane'),
            (r'\b(?:Perth|WA)\b', 'Australia/Perth'),
            (r'\b(?:Adelaide|SA)\b', 'Australia/Adelaide'),
        ]:
            # A city in an event title is the venue, not the feed clock.
            if re.search(pattern, feed_label, re.I):
                return ZoneInfo(zone)
    if country in REGION:
        return ZoneInfo(REGION[country])
    return None


def _date(value, today):
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        return date.fromisoformat(value)
    day, month, *year = map(int, re.split(r'[./-]', value))
    if year:
        return date(year[0], month, day)
    options = []
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            options.append(date(y, month, day))
        except ValueError:
            continue
    return min(options, key=lambda value: abs(value - today))


def _clock(value):
    return time(*map(int, value.split(':')))


def _local(day, clock, zone):
    start = datetime.combine(day, clock, zone)
    alternate = start.replace(fold=1)
    if start.utcoffset() != alternate.utcoffset():
        raise ValueError('Ambiguous or invalid local time')
    return start


def _duration(title):
    title = title.casefold()
    if "v75 x2" in title or "nm padel" in title:
        return 360
    if re.search(r'weigh.in|team talks|preview|prolog', title):
        return 60
    if re.search(r'\bnfl\b|redzone|cricket|golf|invitational|mauritius open|darts', title):
        return 240
    if re.search(r'\bnhl\b|snooker|tennis|atp |wta |figure skating', title):
        return 180
    return 150


def programme_from_name(name, country, now, *, estimate_minutes=None):
    family = event_family(name)
    if not family:
        return None, ''
    stamp = STAMP.search(name)
    if not stamp:
        return None, MISSING_DATE if re.search(CLOCK, name) else 'Dato eller starttid mangler'
    # Expired labels can be identified even if an international feed omits its timezone.
    if family == 'Fanseat':
        try:
            if _date(stamp['date'], now.date()) < now.date() - timedelta(days=1):
                return None, 'Utløpt eller utenfor 14 dager'
        except ValueError:
            return None, 'Ugyldig dato eller klokkeslett'
    zone = _zone(name, stamp, event_country(name, country), family)
    if zone is None:
        return None, MISSING_TIMEZONE
    try:
        today = now.astimezone(zone).date()
        day = _date(stamp['date'], today)
        start = _local(day, _clock(stamp['start']), zone)
        head = name[:stamp.start()].strip(' |:–-')
        tail = name[stamp.end():].lstrip().removeprefix(')').lstrip(' |:–-').strip()
        if tail:
            title = tail
        else:
            pieces = head.split('|', 1)
            title = pieces[1].strip() if len(pieces) == 2 else ''
        if not title or len(title) < 3:
            return None, 'Arrangementsnavn mangler'
        end_clock = _clock(stamp['end']) if stamp['end'] else None
        end_day = day + timedelta(days=1) if end_clock and end_clock < start.time() else day
        stop = _local(end_day, end_clock, zone) if end_clock else (
            start.astimezone(UTC) + timedelta(minutes=estimate_minutes or _duration(title))).astimezone(zone)
    except (ValueError, TypeError):
        return None, 'Ugyldig dato eller klokkeslett'
    if stop <= start:
        return None, 'Ugyldig sluttid'
    if (stop.astimezone(UTC) <= now) or start.astimezone(UTC) > now + timedelta(days=14):
        return None, 'Utløpt eller utenfor 14 dager'
    fmt = '%Y%m%d%H%M%S %z'
    programme = ET.Element('programme', {'start': start.strftime(fmt), 'stop': stop.strftime(fmt)})
    ET.SubElement(programme, 'title').text = title
    if not end_clock:
        ET.SubElement(programme, 'desc', lang='no').text = (
            'Starttid fra kanalnavnet. Sluttid estimert.')
    return programme, ''
