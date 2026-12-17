"""Render the pixels independently from OCR spelling and detection errors."""

import unittest

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from screencast.code_layout import recover_code
from screencast.demo import font


def render(rows, *, size=24, light=False, proportional=False):
    face = ImageFont.load_default(size) if proportional else font(size)
    left, step = 87, round(size * 1.6)
    width, height = 850, (len(rows) + 2) * step
    bg, fg = (245, 20) if light else (24, 235)
    image = Image.new('L', (width, height), bg)
    draw = ImageDraw.Draw(image)
    lines = []
    for i, (visible, fragments) in enumerate(rows, 1):
        cy = i * step
        draw.text((left, cy), visible, font=face, fill=fg, anchor='lm')
        for source, reading in fragments:
            start = visible.index(source)
            x = left + face.getlength(visible[:start])
            end = x + face.getlength(source)
            lines.append({'text': reading, 'confidence': .98,
                          'box': [x / width, (cy - size * .6) / height,
                                  end / width, (cy + size * .6) / height]})
    return cv2.cvtColor(np.asarray(image), cv2.COLOR_GRAY2BGR), lines


class CodeLayoutTests(unittest.TestCase):
    def test_spaces_fragments_and_highlight(self):
        rows = [
            ('def load_item(path):', [('def load_item(path):', 'defload_item（path）:')]),
            ('    if path == "a b":', [('if path', 'ifpath'), ('==', '=='), ('"a b":', '“ab”:')]),
            ('        return  value_1', [('return  value_1', 'returnvalue_1')]),
        ]
        for size, light in [(17, True), (25, False)]:
            with self.subTest(size=size):
                image, lines = render(rows, size=size, light=light)
                result = recover_code(image, lines)
                self.assertEqual([r['text'] for r in result], [r[0] for r in rows])
                self.assertAlmostEqual(result[1]['box'][0], lines[1]['box'][0], delta=.004)
                self.assertAlmostEqual(result[1]['box'][2], lines[3]['box'][2], delta=.004)

    def test_missing_marks_and_similar_letters(self):
        rows = [
            ('function call_it() {', [('function call_it() {', 'function callit() {')]),
            ('  const all = 11;', [('const all = 11;', 'const all=11;')]),
            ('  return all || 11;', [('return all || 11;', 'returnall1l11;')]),
            ('  call_it();', [('call_it();', 'call_it;')]),
            ('}', []),
        ]
        image, lines = render(rows, size=22)
        result = recover_code(image, lines)
        self.assertEqual([r['text'] for r in result], [r[0] for r in rows])
        for line in result:
            left, top, right, bottom = line['box']
            self.assertTrue(0 <= left < right <= 1 and 0 <= top < bottom <= 1)
            self.assertTrue(0 <= line['confidence'] <= 1)

    def test_no_invented_closing_brace(self):
        rows = [('function read_file() {', [('function read_file() {', 'function read_file(){')]),
                ('    return file_name;', [('return file_name;', 'returnfile_name;')])]
        for last in ['', ')', ']', '1', 'l', '  } extra']:
            with self.subTest(last=last):
                image, lines = render([*rows, (last, [])])
                self.assertEqual([r['text'] for r in recover_code(image, lines)], [r[0] for r in rows])

    def test_prose_and_ambiguous_layout_keep_original_ocr(self):
        rows = [('Account (required)', [('Account (required)', 'Account（required）')]),
                ('Additional details (optional)', [('Additional details (optional)', 'Additional details(optional)')]),
                ('Search for documents', [('Search for documents', 'Search for documents')])]
        image, lines = render(rows, proportional=True, light=True)
        lines.append({'text': '正在加载（可选）', 'confidence': .99, 'box': [.1, .8, .5, .9]})
        self.assertEqual(recover_code(image, lines), lines)
        self.assertEqual(recover_code(np.zeros_like(image), lines), lines)
        self.assertEqual(recover_code(image, []), [])
