# -*- coding: utf-8 -*-
"""Self-contained open-source test suite for YSC Studio.

Runs cleanly on Windows, macOS, and Linux with ZERO commercial game files,
ZERO extracted game assets, and ZERO companion `krkr-studio` repo.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Guarantee standalone isolation (no external game dirs or companion repo)
os.environ.setdefault('YSC_GAME_DIR', '')
os.environ.setdefault('YSC_ASSETS_DIR', '')
os.environ.setdefault('YSC_KRKR_ROOT', '')

from PIL import Image, ImageDraw

import ysc
import ysc_io
import ysc_play
import ysc_serve
import ysc_studio
import ysc_xp3


class YscOpenSourceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ysc_oss_t_')
        self._orig_studio_dir = ysc_studio.STUDIO_DIR
        self._orig_thumb_dir = ysc_studio.THUMB_DIR
        self._orig_tachie_dir = ysc_studio.TACHIE_DIR
        ysc_studio.STUDIO_DIR = os.path.join(self.tmp, 'studio')
        ysc_studio.THUMB_DIR = os.path.join(self.tmp, 'thumbs')
        os.makedirs(ysc_studio.STUDIO_DIR, exist_ok=True)
        os.makedirs(ysc_studio.THUMB_DIR, exist_ok=True)

    def tearDown(self):
        ysc_studio.STUDIO_DIR = self._orig_studio_dir
        ysc_studio.THUMB_DIR = self._orig_thumb_dir
        ysc_studio.TACHIE_DIR = self._orig_tachie_dir
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_synthetic_psb_v3_roundtrip_with_float_fidelity(self):
        tree = {
            'name': 'synthetic_test',
            'version': 3,
            'ratio32': ysc_io.F32(1.5),
            'ratio64': ysc_io.F64(3.1415926535),
            'flags': [True, False, None, 0, -42, 123456],
            'scenes': [
                {
                    'label': '*start',
                    'texts': [['Alice', 'Hello, PSB v3!']],
                    'lines': [1],
                }
            ],
        }
        raw = ysc_io.dumps(tree, version=3)
        self.assertTrue(raw.startswith(b'PSB\0'))
        _, loaded = ysc_io.load_bytes(raw)
        self.assertTrue(ysc_io.semantic_equal(tree, loaded), f'Diff: {ysc_io.diff(tree, loaded)}')
        self.assertIsInstance(loaded['ratio32'], ysc_io.F32)
        self.assertIsInstance(loaded['ratio64'], ysc_io.F64)

    def test_xp3_pack_and_read_roundtrip(self):
        xp3_path = os.path.join(self.tmp, 'sample.xp3')
        payloads = {
            'hello.txt': b'Hello YSC XP3!',
            'sub/data.json': json.dumps({'ok': True, 'n': 42}).encode('utf-8'),
        }
        ysc_xp3.build_stream(xp3_path, payloads.items())
        self.assertTrue(os.path.isfile(xp3_path))
        arc = ysc_xp3.Xp3(xp3_path)
        for name, expected in payloads.items():
            self.assertTrue(arc.has(name))
            self.assertEqual(arc.read(name), expected)

    def test_play_parser_multi_scene_and_choices(self):
        script = (
            '# ysc-play 1\n'
            'scene *intro\n'
            'title Opening\n'
            '【Alice】「Welcome to YSC Studio!」\n'
            '@wait 250\n'
            '@choice\n'
            '- Go left -> *left_route\n'
            '- Go right -> *right_route\n\n'
            'scene *left_route\n'
            '【Bob】「Left route chosen.」\n'
        )
        blocks = ysc_play.parse_many(script)
        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0]['errors'], [])
        self.assertEqual(blocks[1]['errors'], [])
        self.assertEqual(blocks[0]['label'], '*intro')
        self.assertEqual(blocks[1]['label'], '*left_route')

    def test_frameless_avatar_crop_rgba_aspect_ratio(self):
        tachie_dir = os.path.join(self.tmp, 'tachie')
        os.makedirs(tachie_dir, exist_ok=True)
        sprite_path = os.path.join(tachie_dir, 'test_char_01.png')
        im = Image.new('RGBA', (420, 820), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.ellipse((150, 40, 270, 190), fill=(255, 224, 206, 255))
        dr.rectangle((120, 190, 300, 800), fill=(110, 95, 215, 255))
        im.save(sprite_path, 'PNG')
        manifest = {
            'entries': [
                {'char': '乃愛', 'dress': 'default', 'face': '01', 'file': 'test_char_01.png'}
            ]
        }
        with open(os.path.join(tachie_dir, 'manifest.json'), 'w', encoding='utf-8') as fh:
            json.dump(manifest, fh, ensure_ascii=False)

        ysc_studio.TACHIE_DIR = tachie_dir
        # Test simplified-to-traditional character alias resolution (`乃爱` -> `乃愛`)
        crop_path = ysc_studio.face_crop_path('乃爱', '01', 'default', 200)
        self.assertIsNotNone(crop_path)
        self.assertTrue(os.path.isfile(crop_path))
        with Image.open(crop_path) as av:
            self.assertEqual(av.mode, 'RGBA')
            self.assertEqual(av.getpixel((0, 0))[3], 0)
            self.assertGreater(av.size[0], 50)
            self.assertGreater(av.size[1], 50)

    def test_doctor_and_missing_optional_deps_graceful(self):
        import argparse
        rc = ysc.cmd_doctor(argparse.Namespace(game='', json=True))
        self.assertEqual(rc, 0)

        orig_krkr = ysc_studio.KRKR_ROOT
        orig_game = ysc_studio.GAME_DIR
        try:
            ysc_studio.KRKR_ROOT = ''
            ysc_studio.GAME_DIR = ''
            self.assertFalse(ysc_studio.launch_game()['ok'])
            self.assertFalse(ysc_studio.launch_krkr(self.tmp)['ok'])
            self.assertFalse(ysc_studio.export_to_krkr_project(ysc_studio.demo_project())['ok'])
        finally:
            ysc_studio.KRKR_ROOT = orig_krkr
            ysc_studio.GAME_DIR = orig_game

    def test_studio_http_server_and_csv_export(self):
        srv = ysc_serve.make_server(port=0, base_dir=self.tmp)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            base = f'http://127.0.0.1:{port}'
            with urllib.request.urlopen(base + '/', timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertIn('YSC', r.read().decode('utf-8'))
            with urllib.request.urlopen(base + '/api/studio/health', timeout=5) as r:
                h = json.loads(r.read().decode('utf-8'))
                self.assertTrue(h.get('ok'))
            with urllib.request.urlopen(base + '/api/studio/bootstrap', timeout=5) as r:
                boot = json.loads(r.read().decode('utf-8'))
                self.assertIn('demo', boot)

            demo = boot['demo']
            req = urllib.request.Request(
                base + '/api/studio/export_csv',
                data=json.dumps({'project': demo}).encode('utf-8'),
                headers={'Content-Type': 'application/json'},
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                csv_res = json.loads(r.read().decode('utf-8'))
                self.assertTrue(csv_res.get('ok'))
                self.assertGreater(csv_res.get('rows', 0), 0)
                self.assertTrue(csv_res['content'].startswith('\ufeff'))

            req2 = urllib.request.Request(
                base + '/api/studio/save',
                data=json.dumps({'project': demo}).encode('utf-8'),
                headers={'Content-Type': 'application/json'},
            )
            with urllib.request.urlopen(req2, timeout=5) as r:
                sres = json.loads(r.read().decode('utf-8'))
                self.assertTrue(sres.get('ok'))
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == '__main__':
    unittest.main()
