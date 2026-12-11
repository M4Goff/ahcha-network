import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from ahcha_node import Chain
from mining_rewards import MiningRewardSchedule
from storage import SQLiteBlockStore
from transactions import CoinbaseTransaction, TxOutput


class SQLiteBlockStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "ahcha.sqlite3"
        self.schedule = MiningRewardSchedule(100, 2, 200)

    def tearDown(self):
        self.temp_dir.cleanup()

    def make_chain(self):
        return Chain(
            difficulty=1,
            max_supply_units=300,
            reward_schedule=self.schedule,
        )

    def test_save_and_reopen_chain_revalidates_and_replays_utxos(self):
        chain = self.make_chain()
        store = SQLiteBlockStore(self.db_path)
        chain.save_to_store(store)
        reward = CoinbaseTransaction(1, (TxOutput("a" * 64, 75),))
        chain.add_demo_block([reward.to_record()], 2, store=store)

        reopened = Chain.from_store(
            SQLiteBlockStore(self.db_path),
            difficulty=1,
            max_supply_units=300,
            reward_schedule=self.schedule,
        )
        self.assertEqual(reopened.tip.block_hash, chain.tip.block_hash)
        self.assertTrue(reopened.is_valid())
        self.assertEqual(reopened.replay_state().balance("a" * 64), 75)

    def test_failed_persistent_append_rolls_back_in_memory_chain(self):
        store = SQLiteBlockStore(self.db_path)
        stored_chain = self.make_chain()
        stored_chain.save_to_store(store)
        stored_chain.add_demo_block([{"type": "note", "text": "stored"}], 2, store=store)

        stale_chain = self.make_chain()
        with self.assertRaises(ValueError):
            stale_chain.add_demo_block(
                [{"type": "note", "text": "must not be committed"}],
                2,
                store=store,
            )
        self.assertEqual(stale_chain.tip.height, 0)
        self.assertEqual(len(store.load_blocks()), 2)

    def test_store_rejects_wrong_parent_and_does_not_insert(self):
        store = SQLiteBlockStore(self.db_path)
        chain = self.make_chain()
        chain.save_to_store(store)
        with self.assertRaises(ValueError):
            from ahcha_node import mine_block
            wrong_parent = mine_block(
                height=1,
                previous_hash="f" * 64,
                data=[{"type": "note"}],
                difficulty=1,
                timestamp=2,
            )
            store.append_block(wrong_parent)
        self.assertEqual(len(store.load_blocks()), 1)

    def test_tampered_persisted_block_is_detected(self):
        chain = self.make_chain()
        store = SQLiteBlockStore(self.db_path)
        chain.save_to_store(store)
        with sqlite3.connect(self.db_path) as connection:
            raw = connection.execute(
                "SELECT block_json FROM blocks WHERE height=0"
            ).fetchone()[0]
            record = json.loads(raw)
            record["timestamp"] = 99
            connection.execute(
                "UPDATE blocks SET block_json=? WHERE height=0",
                (json.dumps(record),),
            )
        with self.assertRaises(ValueError):
            store.load_blocks()

    def test_reopening_requires_matching_consensus_parameters(self):
        chain = self.make_chain()
        store = SQLiteBlockStore(self.db_path)
        chain.save_to_store(store)
        with self.assertRaises(ValueError):
            Chain.from_store(
                store,
                difficulty=2,
                max_supply_units=300,
                reward_schedule=self.schedule,
            )

    def test_store_cannot_be_initialized_twice(self):
        chain = self.make_chain()
        store = SQLiteBlockStore(self.db_path)
        chain.save_to_store(store)
        with self.assertRaises(ValueError):
            chain.save_to_store(store)



    def test_integrity_check_passes_for_valid_chain(self):
        chain = self.make_chain()
        store = SQLiteBlockStore(self.db_path)
        chain.save_to_store(store)
        self.assertTrue(store.verify_integrity())

    def test_online_backup_can_be_reopened_and_verified(self):
        chain = self.make_chain()
        store = SQLiteBlockStore(self.db_path)
        chain.save_to_store(store)
        reward = CoinbaseTransaction(1, (TxOutput("b" * 64, 60),))
        chain.add_demo_block([reward.to_record()], 2, store=store)
        backup_path = Path(self.temp_dir.name) / "backup.sqlite3"
        store.backup_to(backup_path)
        backup = SQLiteBlockStore(backup_path)
        self.assertTrue(backup.verify_integrity())
        reopened = Chain.from_store(
            backup,
            difficulty=1,
            max_supply_units=300,
            reward_schedule=self.schedule,
        )
        self.assertEqual(reopened.tip.block_hash, chain.tip.block_hash)
        self.assertEqual(reopened.replay_state().balance("b" * 64), 60)

    def test_backup_rejects_same_source_destination(self):
        store = SQLiteBlockStore(self.db_path)
        with self.assertRaises(ValueError):
            store.backup_to(self.db_path)

    def test_old_schema_metadata_gets_user_version_migration(self):
        chain = self.make_chain()
        store = SQLiteBlockStore(self.db_path)
        chain.save_to_store(store)
        with sqlite3.connect(self.db_path) as connection:
            connection.execute("PRAGMA user_version = 0")
        migrated = SQLiteBlockStore(self.db_path)
        self.assertTrue(migrated.verify_integrity())

    def test_load_rejects_broken_parent_link_even_if_json_is_valid(self):
        chain = self.make_chain()
        store = SQLiteBlockStore(self.db_path)
        chain.save_to_store(store)
        reward = CoinbaseTransaction(1, (TxOutput("c" * 64, 50),))
        chain.add_demo_block([reward.to_record()], 2, store=store)
        with sqlite3.connect(self.db_path) as connection:
            raw = connection.execute(
                "SELECT block_json FROM blocks WHERE height=1"
            ).fetchone()[0]
            record = json.loads(raw)
            record["previous_hash"] = "f" * 64
            from ahcha_node import calculate_hash
            payload = {key: value for key, value in record.items() if key != "block_hash"}
            record["block_hash"] = calculate_hash(payload)
            connection.execute(
                "UPDATE blocks SET block_json=? WHERE height=1",
                (json.dumps(record),),
            )
        with self.assertRaises(ValueError):
            store.load_blocks()

if __name__ == "__main__":
    unittest.main()
