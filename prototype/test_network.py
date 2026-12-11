import json
import struct
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from network import (
    MAX_MESSAGE_BYTES,
    PROTOCOL_VERSION,
    decode_body,
    encode_message,
    make_message,
    receive_message,
    send_message,
    make_hello_payload,
    validate_hello_payload,
)
from transactions import OutPoint, Transaction, TxInput, TxOutput, public_key_hex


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
        self.message = make_message("ping", "req_123", {"nonce": "n-123"})


    def test_valid_hello_payload_and_network_identity(self):
        payload = make_hello_payload(
            "ahcha-testnet", "a" * 64, "0.1.0", ["headers", "blocks"]
        )
        self.assertEqual(
            validate_hello_payload(
                payload,
                expected_network_id="ahcha-testnet",
                expected_genesis_hash="a" * 64,
            ),
            payload,
        )

    def test_hello_rejects_wrong_network_or_genesis(self):
        payload = make_hello_payload("ahcha-testnet", "a" * 64, "0.1.0")
        with self.assertRaisesRegex(ValueError, "different network"):
            validate_hello_payload(payload, expected_network_id="ahcha-mainnet")
        with self.assertRaisesRegex(ValueError, "different genesis"):
            validate_hello_payload(payload, expected_genesis_hash="b" * 64)

    def test_hello_rejects_malformed_identity_fields(self):
        valid = make_hello_payload("ahcha-testnet", "a" * 64, "0.1.0")
        invalid_values = [
            ("network_id", "AHCHA"),
            ("network_id", "bad network"),
            ("genesis_hash", "z" * 64),
            ("genesis_hash", "a" * 63),
            ("software_version", ""),
            ("software_version", "x" * 33),
            ("capabilities", ["headers", "headers"]),
            ("capabilities", ["unknown"]),
            ("capabilities", ["headers", 3]),
            ("capabilities", ["headers"] * 4),
        ]
        for key, value in invalid_values:
            payload = dict(valid, **{key: value})
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate_hello_payload(payload)

    def test_hello_requires_exact_fields(self):
        payload = make_hello_payload("ahcha-testnet", "a" * 64, "0.1.0")
        with self.assertRaisesRegex(ValueError, "unexpected or missing"):
            validate_hello_payload(dict(payload, extra="no"))


    def test_rejects_invalid_ping_payload(self):
        for payload in ({}, {"nonce": 3}, {"nonce": "bad nonce"}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                make_message("ping", "r1", payload)

    def test_peer_list_payload_is_bounded_and_validated(self):
        valid = make_message("peers", "r1", {
            "peers": [{"host": "node.example.org", "port": 30303},
                      {"host": "127.0.0.1", "port": 30304}]
        })
        self.assertEqual(len(valid["payload"]["peers"]), 2)
        invalid = [
            {"peers": [{"host": "bad host", "port": 30303}]},
            {"peers": [{"host": "node.example.org", "port": 0}]},
            {"peers": [{"host": "node.example.org", "port": True}]},
            {"peers": [{"host": "node.example.org", "port": 30303}] * 33},
        ]
        for payload in invalid:
            with self.subTest(payload=str(payload)[:60]), self.assertRaises(ValueError):
                make_message("peers", "r2", payload)

    def test_header_and_block_request_limits(self):
        with self.assertRaises(ValueError):
            make_message("get_headers", "r1", {"locator": [], "limit": 10})
        with self.assertRaises(ValueError):
            make_message("get_headers", "r1", {"locator": ["a" * 64], "limit": 201})
        with self.assertRaises(ValueError):
            make_message("get_blocks", "r1", {"block_hashes": []})
        self.assertEqual(
            make_message("get_blocks", "r2", {"block_hashes": ["a" * 64]})["message_type"],
            "get_blocks",
        )

    def test_block_announcement_requires_structurally_valid_block(self):
        block = {
            "height": 1, "timestamp": 2, "previous_hash": "a" * 64,
            "data": [], "nonce": 0, "difficulty": 1, "block_hash": "b" * 64,
        }
        self.assertEqual(
            make_message("new_block", "r1", {"block": block})["message_type"],
            "new_block",
        )
        block["height"] = True
        with self.assertRaises(ValueError):
            make_message("new_block", "r1", {"block": block})

    def test_transaction_relay_schema_accepts_signed_record_and_rejects_malformed(self):
        owner = Ed25519PrivateKey.generate()
        recipient = Ed25519PrivateKey.generate()
        tx = Transaction(
            (TxInput(OutPoint("a" * 64, 0)),),
            (TxOutput(public_key_hex(recipient), 1),),
        ).sign_input(0, owner)
        record = tx.to_record()
        message = make_message("tx_relay", "tx1", {"transaction": record})
        self.assertEqual(message["message_type"], "tx_relay")
        self.assertEqual(
            make_message("get_transactions", "tx2", {"txids": [tx.txid]})["message_type"],
            "get_transactions",
        )
        malformed = dict(record)
        malformed["inputs"] = [{"txid": "a" * 64, "output_index": 0,
                                "public_key": "bad", "signature": "bad"}]
        with self.assertRaises(ValueError):
            make_message("tx_relay", "tx3", {"transaction": malformed})

    def test_peer_message_schemas_reject_extra_fields(self):
        with self.assertRaises(ValueError):
            make_message("get_peers", "r1", {"extra": True})
        with self.assertRaises(ValueError):
            make_message("pong", "r1", {"nonce": "n1", "extra": 1})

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
        block = {
            "height": 1, "timestamp": 2, "previous_hash": "a" * 64,
            "data": [{"blob": "x" * MAX_MESSAGE_BYTES}], "nonce": 0,
            "difficulty": 0, "block_hash": "b" * 64,
        }
        message = make_message("blocks", "r2", {"blocks": [block]})
        with self.assertRaisesRegex(ValueError, "maximum frame size"):
            encode_message(message)


if __name__ == "__main__":
    unittest.main()
