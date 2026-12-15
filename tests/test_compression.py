import gzip
import json
import unittest
from io import BytesIO
from types import SimpleNamespace

from arkhimedes import server


def send(body, ctype="application/json", accept="gzip, deflate"):
    h = server.Handler.__new__(server.Handler)
    h.headers = {"Accept-Encoding": accept} if accept else {}
    h.server = SimpleNamespace(tls=None)
    h.request_version = "HTTP/1.1"
    h.requestline = "GET / HTTP/1.1"
    h.command = "GET"
    h.wfile = BytesIO()
    h.log_message = lambda *a: None
    h._send(200, body, ctype)
    head, _, payload = h.wfile.getvalue().partition(b"\r\n\r\n")
    return head.decode(), payload


class CompressionTests(unittest.TestCase):
    def test_large_json_is_gzipped_when_accepted(self):
        data = {"events": ["craft"] * 1000}
        head, payload = send(data)
        self.assertIn("Content-Encoding: gzip", head)
        self.assertIn(f"Content-Length: {len(payload)}", head)
        self.assertEqual(json.loads(gzip.decompress(payload)), data)

    def test_skips_when_not_accepted_small_or_image(self):
        cases = [({"x": "y" * 5000}, "application/json", None),
                 ({"x": 1}, "application/json", "gzip"),
                 (b"\x89PNG" * 1000, "image/png", "gzip")]
        for body, ctype, accept in cases:
            head, _ = send(body, ctype, accept)
            self.assertNotIn("Content-Encoding", head)


if __name__ == "__main__":
    unittest.main()
