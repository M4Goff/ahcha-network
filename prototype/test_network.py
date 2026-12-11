import json
import struct
import unittest

from network import (
    MAX_MESSAGE_BYTES,
    PROTOCOL_VERSION,
    decode_body,
    encode_message,
    make_message,
    receive_message,
    send_message,
)


class FakeSocket:
    def __init__(self, incoming=b"", chunk_size=3):
        self.incoming = bytearray(incoming)
        self.chunk_size = chunk_size
        self.sent = None

    def recv(self, size):
        take = min(size, self.chunk_size, len(self.incoming))
        result = bytes(self.incoming[:take])
        del self.incoming[:take]
        return result

    def sendall(self, data):
        self.sent = data


class PeerMessageTests(unittest.TestCase):
    def setUp(self):
        self.message = make_message("ping", "req_123", {"nonce": 7})

    def test_message_round_trip(self):
        frame = encode_message(self.message)
        decoded = receive_message(FakeSocket(frame))
        self.assertEqual(decoded, self.message)

    def test_send_uses_complete_length_prefixed_frame(self):
        stream = FakeSocket()
        send_message(stream, self.message)
        self.assertEqual(receive_message(FakeSocket(stream.sent)), self.message)

    def test_partial_socket_reads_are_reassembled(self):
        frame = encode_message(self.message)
        self.assertEqual(receive_message(FakeSocket(frame, chunk_size=1)), self.message)

    def test_protocol_version_is_explicit(self):
        self.assertEqual(self.message["protocol_version"], PROTOCOL_VERSION)

    def test_rejects_unknown_protocol_version(self):
        bad = dict(self.message, protocol_version=99)
        with self.assertRaisesRegex(ValueError, "unsupported peer protocol"):
            encode_message(bad)

    def test_rejects_unknown_message_type(self):
        bad = dict(self.message, message_type="execute")
        with self.assertRaisesRegex(ValueError, "unsupported peer message"):
            encode_message(bad)

    def test_rejects_missing_or_extra_envelope_fields(self):
        with self.assertRaises(ValueError):
            encode_message({"protocol_version": 1})
        bad = dict(self.message, extra=True)
        with self.assertRaisesRegex(ValueError, "unexpected or missing"):
            encode_message(bad)

    def test_rejects_invalid_request_id(self):
        for value in ("", "bad id", "x" * 65, "кириллица"):
            bad = dict(self.message, request_id=value)
            with self.subTest(value=value), self.assertRaises(ValueError):
                encode_message(bad)

    def test_rejects_non_object_payload(self):
        bad = dict(self.message, payload=[])
        with self.assertRaisesRegex(ValueError, "payload must be an object"):
            encode_message(bad)

    def test_rejects_duplicate_json_keys(self):
        body = b'{"protocol_version":1,"protocol_version":1}'
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            decode_body(body)

    def test_rejects_non_finite_json_numbers(self):
        body = json.dumps({
            "protocol_version": 1,
            "message_type": "ping",
            "request_id": "r1",
            "payload": {"value": float("nan")},
        }).encode()
        with self.assertRaisesRegex(ValueError, "non-finite JSON"):
            decode_body(body)

    def test_rejects_invalid_utf8_and_json(self):
        for body in (b"\xff", b"{not-json"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                decode_body(body)

    def test_rejects_zero_or_oversized_frame_before_body_read(self):
        for size in (0, MAX_MESSAGE_BYTES + 1):
            stream = FakeSocket(struct.pack("!I", size))
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, "frame length"):
                receive_message(stream)

    def test_rejects_truncated_header_and_body(self):
        valid = encode_message(self.message)
        for frame in (valid[:2], valid[:-1]):
            with self.subTest(frame_length=len(frame)), self.assertRaises(ConnectionError):
                receive_message(FakeSocket(frame))

    def test_rejects_oversized_encoded_message(self):
        message = make_message("blocks", "r2", {"blob": "x" * MAX_MESSAGE_BYTES})
        with self.assertRaisesRegex(ValueError, "maximum frame size"):
            encode_message(message)


if __name__ == "__main__":
    unittest.main()
