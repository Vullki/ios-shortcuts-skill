#!/usr/bin/env python3
"""Tests for the QR code of an iCloud link.

    python tests/test_qr_code.py

The expected squares come from two other libraries that agree (qrcodegen and qrcode, version 4-L, mask 0).
On 2026-12-22 300 more links gave the same squares as qrcodegen, and OpenCV read their pictures.
"""
import struct
import unittest
import zlib

import paths  # noqa: F401
from qr_code import qr_png, qr_squares

LINK = "https://www.icloud.com/shortcuts/d0655090194b4d8f83da3698e53b4f1d"
EXPECTED = """1fc93327f 10473fe41 175d0575d 174e7575d 17447765d 104833341 1fd55557f 001dbad00 1df6dcbc4 09b6dcdc9 1d581119b
1312aae5a 0ee1a8bc9 19bb88d4d 1edf800e3 0a89aa82a 1ce6ee8c3 0f12c4dc5 10d855cfb 0316dadba 00c188f43 0883880c5
116b0888b 08818bfd2 11524cbf8 001a04b13 1fd88435b 105e2b910 17591cdf9 174b9cd32 17575d61b 1051fdb92 1fd658fbb"""


class QRCode(unittest.TestCase):
    def test_every_square(self):
        rows = ["%09x" % int("".join("01"[dark] for dark in row), 2) for row in qr_squares(LINK)]
        self.assertEqual(rows, EXPECTED.split())

    def test_the_picture_shows_the_squares_with_a_white_border(self):
        data = qr_png(LINK, scale=3)
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        width, height, depth, colour = struct.unpack(">IIBB", data[16:26])
        self.assertEqual((width, height, depth, colour), (123, 123, 8, 0))  # 33 squares and a border of 4 on each side
        packed = data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8]
        lines = zlib.decompress(packed)
        pixels = [lines[y * 124 + 1:(y + 1) * 124] for y in range(123)]
        seen = [[pixels[y * 3 + 1][x * 3 + 1] == 0 for x in range(4, 37)] for y in range(4, 37)]
        self.assertEqual(seen, qr_squares(LINK))
        border = b"".join(pixels[:12] + pixels[-12:] + [line[:12] + line[-12:] for line in pixels])
        self.assertEqual(set(border), {255})

    def test_the_longest_text(self):
        self.assertEqual(len(qr_squares("x" * 78)), 33)
        with self.assertRaises(ValueError):
            qr_squares("x" * 79)


if __name__ == "__main__":
    unittest.main()
