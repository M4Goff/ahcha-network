import unittest

from addresses import decode_address, encode_address


class AddressCodecTests(unittest.TestCase):
    def setUp(self):
        self.public_key = bytes(range(32))

    def test_round_trip(self):
        address = encode_address(self.public_key, "ahchatest")
        version, decoded_key = decode_address(address, expected_hrp="ahchatest")
        self.assertEqual(version, 0)
        self.assertEqual(decoded_key, self.public_key)

    def test_address_is_lowercase_and_uses_given_prefix(self):
        address = encode_address(self.public_key, "example")
        self.assertTrue(address.startswith("example1"))
        self.assertEqual(address, address.lower())

    def test_wrong_network_prefix_is_rejected(self):
        address = encode_address(self.public_key, "ahchatest")
        with self.assertRaisesRegex(ValueError, "different network"):
            decode_address(address, expected_hrp="ahchamain")

    def test_checksum_corruption_is_rejected(self):
        address = encode_address(self.public_key, "ahchatest")
        replacement = "q" if address[-1] != "q" else "p"
        corrupted = address[:-1] + replacement
        with self.assertRaisesRegex(ValueError, "checksum"):
            decode_address(corrupted)

    def test_unsupported_version_is_rejected(self):
        address = encode_address(self.public_key, "ahchatest", version=1)
        with self.assertRaisesRegex(ValueError, "unsupported"):
            decode_address(address)

    def test_wrong_public_key_length_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "32 bytes"):
            encode_address(b"short", "ahchatest")

    def test_mixed_case_is_rejected(self):
        address = encode_address(self.public_key, "ahchatest")
        mixed = address[:2].upper() + address[2:]
        with self.assertRaisesRegex(ValueError, "Mixed-case"):
            decode_address(mixed)

    def test_invalid_hrp_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "lowercase"):
            encode_address(self.public_key, "AHCHA")

    def test_invalid_character_is_rejected(self):
        address = encode_address(self.public_key, "ahchatest")
        invalid = address[:-1] + "b"
        # 'b' is outside the Bech32 alphabet.
        with self.assertRaisesRegex(ValueError, "invalid Bech32 character"):
            decode_address(invalid)


if __name__ == "__main__":
    unittest.main()
