import unittest

from peer_auth import (
    PeerIdentity, ReplayGuard, generate_identity, identity_from_private_bytes,
    new_challenge, sign_challenge, verify_challenge,
)


class PeerAuthenticationTests(unittest.TestCase):
    NETWORK = "ahcha-local-test"
    GENESIS = "ab" * 32

    def setUp(self):
        self.alice_private, self.alice = generate_identity()
        self.bob_private, self.bob = generate_identity()

    def test_identity_fingerprint_is_stable_and_public_only(self):
        self.assertEqual(len(self.alice.public_key), 64)
        self.assertEqual(len(self.alice.fingerprint), 64)
        self.assertEqual(self.alice.fingerprint, self.alice.fingerprint)
        self.assertFalse(hasattr(self.alice, "private_key"))

    def test_private_key_restore_derives_same_identity(self):
        from cryptography.hazmat.primitives import serialization
        raw = self.alice_private.private_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PrivateFormat.Raw,
            encryption_algorithm=serialization.NoEncryption(),
        )
        _restored, identity = identity_from_private_bytes(raw)
        self.assertEqual(identity, self.alice)

    def test_challenge_proof_authenticates_peer(self):
        challenge = new_challenge()
        signature = sign_challenge(
            self.alice_private, network_id=self.NETWORK,
            genesis_hash=self.GENESIS, challenge=challenge,
            verifier_public_key=self.bob.public_key,
        )
        self.assertTrue(verify_challenge(
            self.alice, signature, network_id=self.NETWORK,
            genesis_hash=self.GENESIS, challenge=challenge,
            verifier_public_key=self.bob.public_key,
        ))

    def test_mutual_authentication_uses_independent_challenges(self):
        alice_challenge, bob_challenge = new_challenge(), new_challenge()
        alice_proof = sign_challenge(
            self.alice_private, network_id=self.NETWORK,
            genesis_hash=self.GENESIS, challenge=bob_challenge,
            verifier_public_key=self.bob.public_key,
        )
        bob_proof = sign_challenge(
            self.bob_private, network_id=self.NETWORK,
            genesis_hash=self.GENESIS, challenge=alice_challenge,
            verifier_public_key=self.alice.public_key,
        )
        self.assertTrue(verify_challenge(
            self.alice, alice_proof, network_id=self.NETWORK,
            genesis_hash=self.GENESIS, challenge=bob_challenge,
            verifier_public_key=self.bob.public_key,
        ))
        self.assertTrue(verify_challenge(
            self.bob, bob_proof, network_id=self.NETWORK,
            genesis_hash=self.GENESIS, challenge=alice_challenge,
            verifier_public_key=self.alice.public_key,
        ))

    def test_proof_fails_if_network_genesis_challenge_or_verifier_changes(self):
        challenge = new_challenge()
        signature = sign_challenge(
            self.alice_private, network_id=self.NETWORK,
            genesis_hash=self.GENESIS, challenge=challenge,
            verifier_public_key=self.bob.public_key,
        )
        cases = [
            dict(network_id="other-network"),
            dict(genesis_hash="cd" * 32),
            dict(challenge=new_challenge()),
            dict(verifier_public_key=self.alice.public_key),
        ]
        for override in cases:
            args = dict(
                network_id=self.NETWORK, genesis_hash=self.GENESIS,
                challenge=challenge, verifier_public_key=self.bob.public_key,
            )
            args.update(override)
            self.assertFalse(verify_challenge(self.alice, signature, **args))

    def test_wrong_identity_and_tampered_signature_fail(self):
        challenge = new_challenge()
        signature = sign_challenge(
            self.alice_private, network_id=self.NETWORK,
            genesis_hash=self.GENESIS, challenge=challenge,
            verifier_public_key=self.bob.public_key,
        )
        self.assertFalse(verify_challenge(
            self.bob, signature, network_id=self.NETWORK,
            genesis_hash=self.GENESIS, challenge=challenge,
            verifier_public_key=self.bob.public_key,
        ))
        altered = ("00" if signature[:2] != "00" else "01") + signature[2:]
        self.assertFalse(verify_challenge(
            self.alice, altered, network_id=self.NETWORK,
            genesis_hash=self.GENESIS, challenge=challenge,
            verifier_public_key=self.bob.public_key,
        ))

    def test_replay_guard_rejects_reuse_and_is_bounded(self):
        guard = ReplayGuard(max_entries=2)
        first, second, third = new_challenge(), new_challenge(), new_challenge()
        self.assertTrue(guard.consume(first))
        self.assertFalse(guard.consume(first))
        self.assertTrue(guard.consume(second))
        self.assertTrue(guard.consume(third))
        self.assertFalse(guard.consume(third))
        self.assertTrue(guard.consume(first))  # evicted by bounded retention

    def test_malformed_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            PeerIdentity("not-a-key")
        with self.assertRaises(ValueError):
            identity_from_private_bytes(b"short")
        self.assertFalse(verify_challenge(
            self.alice, "bad", network_id=self.NETWORK,
            genesis_hash=self.GENESIS, challenge="bad",
            verifier_public_key=self.bob.public_key,
        ))
        with self.assertRaises(ValueError):
            sign_challenge(
                self.alice_private, network_id="Bad Network",
                genesis_hash=self.GENESIS, challenge=new_challenge(),
                verifier_public_key=self.bob.public_key,
            )


if __name__ == "__main__":
    unittest.main()
