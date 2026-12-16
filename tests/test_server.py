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

if __name__=="__main__":unittest.main()

