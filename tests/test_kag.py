# -*- coding: utf-8 -*-
"""Regression tests for the KAG front end (kag.py)."""

import os
import sys
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
KAG = os.path.join(ROOT, 'kag.py')
OUT = os.path.join(ROOT, 'out', 'tests', 'kag')
SAMPLE = '\r\n'.join([
    '; sample script',
    '*start',
    '[jump target=*middle storage="a.ks"]',
    '【旁白】第一句话。',
    '第二句话，没有标签。',
    '*middle',
    '[next storage="b.ks"]',
])


def make_ks(path):
    data = b'\xff\xfe' + SAMPLE.encode('utf-16-le')
    with open(path, 'wb') as f:
        f.write(data)
    return path


def run(*args):
    import subprocess
    p = subprocess.run([sys.executable, KAG] + list(args), capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    return p.returncode, (p.stdout or '') + (p.stderr or '')


class KagTest(unittest.TestCase):
    def setUp(self):
        if os.path.isdir(OUT):
            shutil.rmtree(OUT)
        os.makedirs(OUT)

    def test_roundtrip(self):
        p = make_ks(os.path.join(OUT, 'a.ks'))
        rc, out = run('roundtrip', OUT)
        self.assertEqual(rc, 0, out)
        self.assertIn('mismatches: 0', out)

    def test_index_and_labels(self):
        make_ks(os.path.join(OUT, 'a.ks'))
        rc, out = run('index', OUT)
        self.assertEqual(rc, 0, out)
        self.assertIn('labels: 2', out)
        self.assertIn('refs: 2', out)
        rc, out = run('labels', OUT)
        self.assertIn('*start', out)
        self.assertIn('*middle', out)

    def test_messages(self):
        make_ks(os.path.join(OUT, 'a.ks'))
        rc, out = run('messages', OUT)
        self.assertEqual(rc, 0, out)
        self.assertIn('messages: 2', out)
        self.assertIn('第一句话', out)

    def test_graph_mermaid(self):
        make_ks(os.path.join(OUT, 'a.ks'))
        mmd = os.path.join(OUT, 'g.mmd')
        rc, out = run('graph', OUT, '--mermaid', mmd)
        self.assertEqual(rc, 0, out)
        self.assertIn('nodes:', out)
        with open(mmd, encoding='utf-8') as f:
            text = f.read()
        self.assertIn('flowchart LR', text)
        self.assertIn('*middle', text)

    def test_edit_text(self):
        p = make_ks(os.path.join(OUT, 'a.ks'))
        q = os.path.join(OUT, 'b.ks')
        rc, out = run('edit', p, '--line', '5', '--text', '改过的第二句。', '--out', q)
        self.assertEqual(rc, 0, out)
        self.assertIn('gate   : OK', out)
        doc = __import__('kag_io').read(q)
        self.assertEqual(doc.lines[4].text, '改过的第二句。')

    def test_edit_jump(self):
        p = make_ks(os.path.join(OUT, 'a.ks'))
        q = os.path.join(OUT, 'c.ks')
        rc, out = run('edit', p, '--line', '3', '--target', '*other', '--out', q)
        self.assertEqual(rc, 0, out)
        self.assertIn('gate   : OK', out)
        text = __import__('kag_io').read_text(q)
        self.assertIn('target=*other', text)

    def test_edit_refuses_tag_line(self):
        p = make_ks(os.path.join(OUT, 'a.ks'))
        q = os.path.join(OUT, 'd.ks')
        rc, out = run('edit', p, '--line', '3', '--text', 'x', '--out', q)
        self.assertNotEqual(rc, 0)
        self.assertIn('not a message line', out)

    def test_check_missing_label(self):
        text = '\r\n'.join(['*start', '[jump storage="b.ks" target=*nope]'])
        data = b'\xff\xfe' + text.encode('utf-16-le')
        with open(os.path.join(OUT, 'a.ks'), 'wb') as fh:
            fh.write(data)
        text2 = '\r\n'.join(['*run'])
        data2 = b'\xff\xfe' + text2.encode('utf-16-le')
        with open(os.path.join(OUT, 'b.ks'), 'wb') as fh:
            fh.write(data2)
        rc, out = run('check', OUT)
        self.assertEqual(rc, 1, out)
        self.assertIn('label *nope not found', out)


if __name__ == '__main__':
    unittest.main(verbosity=2)