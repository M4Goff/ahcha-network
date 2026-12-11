import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from transactions import CoinbaseTransaction, OutPoint, Transaction, TxInput, TxOutput, UTXOLedger, public_key_hex


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.alice = Ed25519PrivateKey.generate()
        self.bob = Ed25519PrivateKey.generate()
        self.carol = Ed25519PrivateKey.generate()
        self.funding = OutPoint("a" * 64, 0)
        self.initial = {self.funding: TxOutput(public_key_hex(self.alice), 100)}

    def signed_payment(self, recipient_key, amount=90):
        tx = Transaction((TxInput(self.funding),), (TxOutput(public_key_hex(recipient_key), amount),))
        return tx.sign_input(0, self.alice)

    def test_transaction_id_is_deterministic_and_signature_does_not_change_it(self):
        tx = Transaction((TxInput(self.funding),), (TxOutput(public_key_hex(self.bob), 90),))
        signed = tx.sign_input(0, self.alice)
        self.assertEqual(tx.txid, signed.txid)
        self.assertEqual(len(tx.txid), 64)

    def test_duplicate_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            Transaction((TxInput(self.funding), TxInput(self.funding)),
                        (TxOutput(public_key_hex(self.bob), 90),))

    def test_non_positive_output_is_rejected(self):
        with self.assertRaises(ValueError):
            TxOutput(public_key_hex(self.bob), 0)

    def test_signed_payment_updates_balances_and_returns_fee(self):
        ledger = UTXOLedger(self.initial)
        tx = Transaction((TxInput(self.funding),),
                         (TxOutput(public_key_hex(self.bob), 70), TxOutput(public_key_hex(self.alice), 20)))
        fee = ledger.apply(tx.sign_input(0, self.alice))
        self.assertEqual(fee, 10)
        self.assertEqual(ledger.balance(public_key_hex(self.bob)), 70)
        self.assertEqual(ledger.balance(public_key_hex(self.alice)), 20)

    def test_overspending_does_not_mutate_ledger(self):
        ledger = UTXOLedger(self.initial)
        tx = Transaction((TxInput(self.funding),), (TxOutput(public_key_hex(self.bob), 101),))
        with self.assertRaises(ValueError):
            ledger.apply(tx.sign_input(0, self.alice))
        self.assertEqual(ledger.balance(public_key_hex(self.alice)), 100)
        self.assertEqual(len(ledger.utxos), 1)

    def test_double_spend_is_rejected(self):
        ledger = UTXOLedger(self.initial)
        ledger.apply(self.signed_payment(self.bob))
        with self.assertRaises(ValueError):
            ledger.apply(self.signed_payment(self.carol))

    def test_missing_input_is_rejected(self):
        ledger = UTXOLedger()
        tx = Transaction((TxInput(self.funding),), (TxOutput(public_key_hex(self.bob), 1),))
        with self.assertRaises(ValueError):
            ledger.apply(tx.sign_input(0, self.alice))

    def test_wrong_key_cannot_spend_output(self):
        ledger = UTXOLedger(self.initial)
        tx = Transaction((TxInput(self.funding),), (TxOutput(public_key_hex(self.bob), 90),))
        with self.assertRaises(ValueError):
            ledger.apply(tx.sign_input(0, self.carol))
        self.assertEqual(ledger.balance(public_key_hex(self.alice)), 100)

    def test_multi_input_payment_requires_each_owner_signature(self):
        alice_out = OutPoint("b" * 64, 0)
        bob_out = OutPoint("c" * 64, 0)
        ledger = UTXOLedger({
            alice_out: TxOutput(public_key_hex(self.alice), 100),
            bob_out: TxOutput(public_key_hex(self.bob), 100),
        })
        tx = Transaction(
            (TxInput(alice_out), TxInput(bob_out)),
            (TxOutput(public_key_hex(self.carol), 150), TxOutput(public_key_hex(self.alice), 40)),
        )
        signed = tx.sign_input(0, self.alice).sign_input(1, self.bob)
        self.assertEqual(ledger.apply(signed), 10)
        self.assertEqual(ledger.balance(public_key_hex(self.carol)), 150)
        self.assertEqual(ledger.balance(public_key_hex(self.alice)), 40)

    def test_invalid_signature_in_multi_input_payment_is_atomic(self):
        alice_out = OutPoint("d" * 64, 0)
        bob_out = OutPoint("e" * 64, 0)
        initial = {
            alice_out: TxOutput(public_key_hex(self.alice), 100),
            bob_out: TxOutput(public_key_hex(self.bob), 100),
        }
        ledger = UTXOLedger(initial)
        tx = Transaction(
            (TxInput(alice_out), TxInput(bob_out)),
            (TxOutput(public_key_hex(self.carol), 150),),
        )
        signed = tx.sign_input(0, self.alice).sign_input(1, self.carol)
        with self.assertRaises(ValueError):
            ledger.apply(signed)
        self.assertEqual(ledger.utxos, initial)


    def test_coinbase_creates_spendable_utxos(self):
        ledger = UTXOLedger()
        coinbase = CoinbaseTransaction(
            1, (TxOutput(public_key_hex(self.alice), 60),
                TxOutput(public_key_hex(self.bob), 40))
        )
        subsidy, fees = ledger.apply_coinbase(coinbase, subsidy_limit=100)
        self.assertEqual((subsidy, fees), (100, 0))
        self.assertEqual(ledger.balance(public_key_hex(self.alice)), 60)
        self.assertEqual(ledger.balance(public_key_hex(self.bob)), 40)
        self.assertEqual(len(ledger.utxos), 2)


    def test_coinbase_output_can_be_spent_with_owner_signature(self):
        ledger = UTXOLedger()
        coinbase = CoinbaseTransaction(
            1, (TxOutput(public_key_hex(self.alice), 100),)
        )
        ledger.apply_coinbase(coinbase, subsidy_limit=100)
        reward_outpoint = OutPoint(coinbase.txid, 0)
        spend = Transaction(
            (TxInput(reward_outpoint),),
            (TxOutput(public_key_hex(self.bob), 90),),
        ).sign_input(0, self.alice)
        fee = ledger.apply(spend)
        self.assertEqual(fee, 10)
        self.assertEqual(ledger.balance(public_key_hex(self.alice)), 0)
        self.assertEqual(ledger.balance(public_key_hex(self.bob)), 90)

    def test_coinbase_separates_existing_fees_from_new_subsidy(self):
        ledger = UTXOLedger()
        coinbase = CoinbaseTransaction(
            2, (TxOutput(public_key_hex(self.alice), 115),)
        )
        subsidy, fees = ledger.apply_coinbase(
            coinbase, subsidy_limit=100, available_fees=15
        )
        self.assertEqual((subsidy, fees), (100, 15))

    def test_coinbase_cannot_create_more_than_subsidy_and_fees(self):
        ledger = UTXOLedger()
        coinbase = CoinbaseTransaction(
            1, (TxOutput(public_key_hex(self.alice), 116),)
        )
        with self.assertRaises(ValueError):
            ledger.apply_coinbase(coinbase, subsidy_limit=100, available_fees=15)
        self.assertEqual(ledger.utxos, {})

    def test_coinbase_cannot_be_applied_twice(self):
        ledger = UTXOLedger()
        coinbase = CoinbaseTransaction(
            1, (TxOutput(public_key_hex(self.alice), 50),)
        )
        ledger.apply_coinbase(coinbase, subsidy_limit=50)
        with self.assertRaises(ValueError):
            ledger.apply_coinbase(coinbase, subsidy_limit=50)

    def test_coinbase_requires_valid_height_and_outputs(self):
        with self.assertRaises(ValueError):
            CoinbaseTransaction(0, (TxOutput(public_key_hex(self.alice), 1),))
        with self.assertRaises(ValueError):
            CoinbaseTransaction(1, ())

    def test_modified_output_invalidates_signature(self):
        ledger = UTXOLedger(self.initial)
        tx = Transaction((TxInput(self.funding),), (TxOutput(public_key_hex(self.bob), 90),)).sign_input(0, self.alice)
        altered = Transaction(tx.inputs, (TxOutput(public_key_hex(self.carol), 90),))
        with self.assertRaises(ValueError):
            ledger.apply(altered)


if __name__ == "__main__":
    unittest.main()
