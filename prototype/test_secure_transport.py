import unittest

from peer_auth import generate_identity
from secure_transport import (
    build_transcript, derive_secure_channels, generate_ephemeral_keypair,
    new_session_nonce, sign_transcript, verify_transcript,
)


class SecureTransportPrimitiveTests(unittest.TestCase):
    def setUp(self):
        self.alice_private, self.alice = generate_identity()
        self.bob_private, self.bob = generate_identity()
        self.alice_eph_private, self.alice_eph = generate_ephemeral_keypair()
        self.bob_eph_private, self.bob_eph = generate_ephemeral_keypair()
        self.inonce, self.rnonce = new_session_nonce(), new_session_nonce()
        self.transcript = build_transcript(
            network_id="ahcha-local-test", genesis_hash="ab" * 32,
            initiator_identity=self.alice, responder_identity=self.bob,
            initiator_ephemeral=self.alice_eph, responder_ephemeral=self.bob_eph,
            initiator_nonce=self.inonce, responder_nonce=self.rnonce,
        )

    def test_both_pinned_identities_sign_same_transcript(self):
        a_sig = sign_transcript(self.alice_private, self.transcript)
        b_sig = sign_transcript(self.bob_private, self.transcript)
        self.assertTrue(verify_transcript(self.alice, a_sig, self.transcript))
        self.assertTrue(verify_transcript(self.bob, b_sig, self.transcript))
        self.assertFalse(verify_transcript(self.bob, a_sig, self.transcript))

    def test_transcript_binds_network_keys_ephemerals_and_nonces(self):
        signature = sign_transcript(self.alice_private, self.transcript)
        changed = build_transcript(
            network_id="different-network", genesis_hash="ab" * 32,
            initiator_identity=self.alice, responder_identity=self.bob,
            initiator_ephemeral=self.alice_eph, responder_ephemeral=self.bob_eph,
            initiator_nonce=self.inonce, responder_nonce=self.rnonce,
        )
        self.assertFalse(verify_transcript(self.alice, signature, changed))

    def test_derived_channels_encrypt_both_directions(self):
        alice = derive_secure_channels(
            ephemeral_private=self.alice_eph_private,
            peer_ephemeral_public=self.bob_eph, transcript=self.transcript,
            is_initiator=True,
        )
        bob = derive_secure_channels(
            ephemeral_private=self.bob_eph_private,
            peer_ephemeral_public=self.alice_eph, transcript=self.transcript,
            is_initiator=False,
        )
        self.assertEqual(bob.open(alice.seal(b"hello from Alice")), b"hello from Alice")
        self.assertEqual(alice.open(bob.seal(b"hello from Bob")), b"hello from Bob")

    def test_replay_reordering_and_tampering_are_rejected(self):
        alice = derive_secure_channels(
            ephemeral_private=self.alice_eph_private,
            peer_ephemeral_public=self.bob_eph, transcript=self.transcript,
            is_initiator=True,
        )
        bob = derive_secure_channels(
            ephemeral_private=self.bob_eph_private,
            peer_ephemeral_public=self.alice_eph, transcript=self.transcript,
            is_initiator=False,
        )
        first = alice.seal(b"first")
        second = alice.seal(b"second")
        with self.assertRaisesRegex(ValueError, "sequence"):
            bob.open(second)
        self.assertEqual(bob.open(first), b"first")
        with self.assertRaisesRegex(ValueError, "sequence"):
            bob.open(first)
        fresh_alice = derive_secure_channels(
            ephemeral_private=self.alice_eph_private,
            peer_ephemeral_public=self.bob_eph, transcript=self.transcript,
            is_initiator=True,
        )
        fresh_bob = derive_secure_channels(
            ephemeral_private=self.bob_eph_private,
            peer_ephemeral_public=self.alice_eph, transcript=self.transcript,
            is_initiator=False,
        )
        tampered = bytearray(fresh_alice.seal(b"secret"))
        tampered[-1] ^= 1
        with self.assertRaisesRegex(ValueError, "authentication"):
            fresh_bob.open(bytes(tampered))

    def test_invalid_ephemeral_public_key_is_rejected(self):
        with self.assertRaises(ValueError):
            derive_secure_channels(
                ephemeral_private=self.alice_eph_private,
                peer_ephemeral_public="bad", transcript=self.transcript,
                is_initiator=True,
            )


if __name__ == "__main__":
    unittest.main()
