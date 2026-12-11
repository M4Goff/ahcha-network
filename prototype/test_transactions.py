import unittest

from transactions import OutPoint, Transaction, TxInput, TxOutput, UTXOLedger


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.funding = OutPoint("a" * 64, 0)
        self.initial = {self.funding: TxOutput("alice", 100)}

    def test_transaction_id_is_deterministic(self):
        tx = Transaction((TxInput(self.funding),), (TxOutput("bob", 90),))
        self.assertEqual(tx.txid, tx.txid)
        self.assertEqual(len(tx.txid), 64)

    def test_duplicate_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            Transaction((TxInput(self.funding), TxInput(self.funding)),
                        (TxOutput("bob", 90),))

    def test_non_positive_output_is_rejected(self):
        with self.assertRaises(ValueError):
            TxOutput("bob", 0)

    def test_apply_updates_balances_and_returns_fee(self):
        ledger = UTXOLedger(self.initial)
        tx = Transaction((TxInput(self.funding),),
                         (TxOutput("bob", 70), TxOutput("alice", 20)))
        fee = ledger.apply(tx)
        self.assertEqual(fee, 10)
        self.assertEqual(ledger.balance("bob"), 70)
        self.assertEqual(ledger.balance("alice"), 20)

    def test_overspending_does_not_mutate_ledger(self):
        ledger = UTXOLedger(self.initial)
        tx = Transaction((TxInput(self.funding),), (TxOutput("bob", 101),))
        with self.assertRaises(ValueError):
            ledger.apply(tx)
        self.assertEqual(ledger.balance("alice"), 100)
        self.assertEqual(len(ledger.utxos), 1)

    def test_double_spend_is_rejected(self):
        ledger = UTXOLedger(self.initial)
        first = Transaction((TxInput(self.funding),), (TxOutput("bob", 90),))
        ledger.apply(first)
        second = Transaction((TxInput(self.funding),), (TxOutput("carol", 80),))
        with self.assertRaises(ValueError):
            ledger.apply(second)

    def test_missing_input_is_rejected(self):
        ledger = UTXOLedger()
        tx = Transaction((TxInput(self.funding),), (TxOutput("bob", 1),))
        with self.assertRaises(ValueError):
            ledger.apply(tx)


if __name__ == "__main__":
    unittest.main()
