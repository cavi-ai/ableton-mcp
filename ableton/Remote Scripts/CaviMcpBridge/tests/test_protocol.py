import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from protocol import decode_lines, encode_message


class ProtocolTest(unittest.TestCase):
    def test_partial_and_multiple_frames(self):
        first = encode_message({"id": "1"})
        messages, remainder = decode_lines(first[:-1])
        self.assertEqual(messages, [])
        messages, remainder = decode_lines(remainder + first[-1:] + encode_message({"id": "2"}))
        self.assertEqual([message["id"] for message in messages], ["1", "2"])
        self.assertEqual(remainder, b"")

    def test_oversized_frame_is_rejected(self):
        previous = os.environ.get("ABLETON_MCP_BRIDGE_MAX_FRAME_BYTES")
        os.environ["ABLETON_MCP_BRIDGE_MAX_FRAME_BYTES"] = "32"
        try:
            with self.assertRaises(ValueError):
                decode_lines(b"x" * 33)
            with self.assertRaises(ValueError):
                decode_lines(b"x" * 33 + b"\n")
        finally:
            if previous is None:
                os.environ.pop("ABLETON_MCP_BRIDGE_MAX_FRAME_BYTES", None)
            else:
                os.environ["ABLETON_MCP_BRIDGE_MAX_FRAME_BYTES"] = previous


if __name__ == "__main__":
    unittest.main()
