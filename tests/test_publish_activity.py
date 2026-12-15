import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from tools import publish_activity as activity


class RelayActivityTests(unittest.TestCase):
    def response(self, packet):
        stream = io.BytesIO(bytes(17) + struct.pack('<I', len(packet)) + packet)
        with patch.object(activity.secrets, 'token_bytes', return_value=bytes(8)):
            result = activity.query(stream)
        self.assertEqual(stream.getvalue()[:17], struct.pack('<IB', 13, 78) + b'BAR\x02' + bytes(8))
        return result

    def test_allow_only_totals_and_timestamp(self):
        for players, matches in [(0, 0), (1, 0), (0, 1), (12, 3)]:
            packet = b'OBAR\x02' + bytes(8) + struct.pack('<II', players, matches) + b'0.6.0'
            with patch.object(activity.time, 'time', return_value=12345):
                self.assertEqual(self.response(packet), dict(players=players, matches=matches, updated=12345))

    def test_reject_wrong_nonce_old_and_malformed_replies(self):
        for packet in [b'OBAR\x02' + bytes([1])*16 + b'0.6.0', b'OBAR\x01' + bytes(8) + b'0.5.0',
                       b'OBAR\x02' + bytes(16) + b'0.6.0\nname', b'x'*86]:
            with self.assertRaises(ValueError):
                self.response(packet)

    def test_failed_probe_clears_previous_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = dict(players=2, matches=1, updated=12345)
            with patch.object(activity, 'snapshot', side_effect=[data, TimeoutError()]):
                for expected in [data, {}]:
                    activity.publish(folder)
                    self.assertEqual(json.loads((folder/'activity.json').read_text()), expected)
