import datetime as dt
from pathlib import Path
import tempfile
import unittest
import server

class GuideTest(unittest.TestCase):
    def test_match_and_no_stream(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); x=root/"guide.xml"; m=root/"channels.m3u"
            x.write_text('<tv><channel id="demo.no"><display-name>Example Sport</display-name><icon src="https://example.invalid/logo.png"/></channel><programme channel="demo.no" start="20261216180000 +0100" stop="20261216200000 +0100"><title>Volleyball</title><desc>Example match</desc></programme></tv>')
            m.write_text('#EXTM3U\n#EXTINF:-1 tvg-id="demo.no" group-title="Norway - Sport",Example Sport\nhttps://example.invalid/private-stream\n')
            data=server.load_guide(x,m,dt.datetime(2026,12,16,17,30,tzinfo=dt.timezone.utc))
            c=data["channels"][0]
            self.assertEqual(c["group"],"Norway - Sport")
            self.assertEqual(c["id"],"demo.no")
            self.assertTrue(c["epg"])
            self.assertTrue(c["hasLogo"])
            self.assertEqual(data["schedule"]["demo.no"][0]["title"],"Volleyball")
            self.assertNotIn("private-stream",str(data))
            self.assertEqual(server.load_guide(x,None)["channels"][0]["name"],"Example Sport")

    def test_ambiguous_name_is_not_linked(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); x=root/"guide.xml"; m=root/"channels.m3u"
            x.write_text('<tv><channel id="a"><display-name>Duplicate</display-name></channel><channel id="b"><display-name>Duplicate</display-name></channel></tv>')
            m.write_text('#EXTM3U\n#EXTINF:-1 group-title="Demo",Duplicate\nhttps://example.invalid/stream\n')
            c=server.load_guide(x,m)["channels"][0]
            self.assertTrue(c["uncertain"])
            self.assertEqual(c["id"],"")

    def test_event_and_logo_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); x=root/"guide.xml"; m=root/"channels.m3u"
            x.write_text('<tv><channel id="hbo.se"><display-name>HBO Max</display-name><icon src="https://example.invalid/hbo.png"/></channel><channel id="hand.se"><display-name>Handbollsligan</display-name></channel></tv>')
            m.write_text('#EXTM3U\n#EXTINF:-1 group-title="Sweden - HBO Max Sport",[HBOMax SE] (19/12) 07:01 World Cup\nhttps://example.invalid/secret\n#EXTINF:-1 group-title="Sweden - Handbollsligan",[Hand] (17/12) 18:45 Demo Match\nhttps://example.invalid/private\n#EXTINF:-1 group-title="Sweden - Handbollsligan",[Hand] (16/12) 18:45 Old Match\nhttps://example.invalid/private\n#EXTINF:-1 group-title="USA - Event",Event (19/12) 07:01 Unknown clock\nhttps://example.invalid/secret\n')
            data=server.load_guide(x,m,dt.datetime(2026,12,17,10,tzinfo=dt.timezone.utc))
            h,hand,old,unknown=data["channels"]
            self.assertTrue(h["generated"])
            self.assertTrue(h["networkLogo"])
            self.assertEqual(h["logo"],"https://example.invalid/hbo.png")
            p=data["schedule"][h["id"]][0]
            self.assertEqual(p["title"],"World Cup")
            self.assertTrue(p["estimated"])
            self.assertEqual(dt.datetime.fromtimestamp(p["start"]/1000,dt.timezone.utc).hour,6)
            self.assertTrue(hand["generated"])
            self.assertFalse(old["epg"])
            self.assertFalse(unknown["epg"])
            self.assertNotIn("example.invalid/secret",str(data))

    def test_existing_epg_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); x=root/"guide.xml"; m=root/"channels.m3u"
            x.write_text('<tv><channel id="event.se"><display-name>[Hand] (17/12) 18:45 Demo Match</display-name></channel><programme channel="event.se" start="20261217184500 +0100" stop="20261217203000 +0100"><title>Verified title</title></programme></tv>')
            m.write_text('#EXTM3U\n#EXTINF:-1 tvg-id="event.se" group-title="Sweden - Handbollsligan",[Hand] (17/12) 18:45 Demo Match\nhttps://example.invalid/stream\n')
            data=server.load_guide(x,m,dt.datetime(2026,12,17,10,tzinfo=dt.timezone.utc))
            self.assertEqual(data["channels"][0]["id"],"event.se")
            self.assertFalse(data["channels"][0]["generated"])
            self.assertEqual(data["schedule"]["event.se"][0]["title"],"Verified title")

    def test_fourteen_day_event_horizon(self):
        with tempfile.TemporaryDirectory() as d:
            x=Path(d)/"guide.xml"
            x.write_text('<tv><channel id="sport.se"><display-name>[Hand] (20/12) 18:45 Match</display-name></channel><programme channel="sport.se" start="20261220184500 +0100" stop="20261220203000 +0100"><title>Future event</title></programme></tv>')
            data=server.load_guide(x,now=dt.datetime(2026,12,17,10,tzinfo=dt.timezone.utc))
            self.assertEqual(data["schedule"]["sport.se"][0]["title"],"Future event")

    def test_public_group_assignment(self):
        self.assertIn("TV2 Play",server.COUNTRY_GROUPS["NO"])
        self.assertEqual(server.group_name("NO","Regionale"),"Norway - LokalKanalen")
        self.assertEqual(server.public_group({"name":"Sky Sports+ 1.uk"},"UK"),"United Kingdom - Sky Sports +")
        cases = [
            ("NRK1.no", "NO", "Norway - Nasjonale"),
            ("NRK Super.no", "NO", "Norway - Barn"),
            ("TV2 Sport 1.no", "NO", "Norway - Sport"),
            ("TV2 Nyheter.no", "NO", "Norway - Nyheter"),
            ("SVT1.se", "SE", "Sweden - Nationella"),
            ("TV4 Film.se", "SE", "Sweden - Filmer & Serier"),
            ("Stan Sport 1.au", "AU", "Australia - Stan"),
            ("Sky Sports Main Event.uk", "UK", "United Kingdom - Sport"),
            ("CBS Detroit", "US", "USA - CBS Network"),
            ("DAZN 1.ca", "CA", "Canada - DAZN"),
            ("Unknown Channel", "NZ", "New Zealand - Andre kanaler"),
        ]
        for name, code, expected in cases:
            with self.subTest(channel=name):
                self.assertEqual(server.public_group({"name":name},code), expected)

if __name__=="__main__":unittest.main()

