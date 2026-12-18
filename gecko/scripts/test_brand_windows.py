"""Verify native application resources against the actual pinned Mozilla stub."""
import json
import os
from pathlib import Path
import tempfile
import unittest

import brand_windows as brand

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'.tools/gecko/firefox-162.0.1-en-US/core/firefox.exe'


@unittest.skipUnless(os.name=='nt' and SOURCE.is_file(),'Windows and the pinned runtime are required')
class NativeBrandingTests(unittest.TestCase):
    def test_native_code_is_unchanged_and_every_application_icon_is_replaced(self):
        original=SOURCE.read_bytes()
        with tempfile.TemporaryDirectory(prefix='minefox-native-') as temporary:
            output=Path(temporary)/'MinefoxRuntime.exe'
            report=brand.brand(SOURCE,output,ROOT/'gecko/branding/minefox.ico')
            self.assertTrue(report['native_code_unchanged'])
            self.assertFalse(report['mozilla_signature_retained'])
            self.assertEqual(SOURCE.read_bytes(),original)
            self.assertIn(32512,report['icon_groups'])
            for name in brand.resource_names(output,16):
                for language in brand.resource_languages(output,16,name):
                    version=brand.resource_bytes(output,16,name,language)
                    self.assertIn('FileDescription\x00\x00Minefox\x00'.encode('utf-16le'),version)
                    self.assertNotIn('Gecko browser'.encode('utf-16le'),version)
                    self.assertNotIn('Firefox'.encode('utf-16le'),version)
            for name in brand.resource_names(SOURCE,24):
                for language in brand.resource_languages(SOURCE,24,name):
                    self.assertEqual(brand.resource_bytes(SOURCE,24,name,language),brand.resource_bytes(output,24,name,language))

    def test_refuses_to_change_the_original_file(self):
        with self.assertRaises(ValueError):
            brand.brand(SOURCE,SOURCE,ROOT/'gecko/branding/minefox.ico')
