import unittest
from xml.etree import ElementTree as ET
from scripts.appcast import APP, NS, feed


class AppcastTests(unittest.TestCase):
    def test_feed(self):
        channel = ET.fromstring(feed("0.6.12", 53, "sig")).find("channel")
        self.assertEqual(channel.findtext(f"{{{NS}}}bundleIdentifier"), APP)
        self.assertEqual(channel.findtext(f"item/{{{NS}}}version"), "0.6.12")
        file = channel.find("item/enclosure")
        self.assertTrue(file.get("url").endswith("/v0.6.12/mtga-zh-helper-0.6.12-arm64.dmg"))
        self.assertEqual(file.get("length"), "53")
        self.assertEqual(file.get(f"{{{NS}}}edSignature"), "sig")

    def test_reject_bad_input(self):
        for version, size in [("0.6.1", 0), ("../file", 3)]:
            with self.assertRaises(ValueError):
                feed(version, size, "sig")
