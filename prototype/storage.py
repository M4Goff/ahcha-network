"""SQLite-backed block storage for the AHCHA research prototype.

This stores canonical block data durably. It does not make the prototype
production-ready: consensus parameters must be supplied again when reopening,
and UTXO state is rebuilt by replay rather than trusted from a database cache.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ahcha_node import Block


class SQLiteBlockStore:
    """Append-only SQLite block store with atomic writes and chain-link checks."""

    SCHEMA_VERSION = 1

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS blocks (
                    height INTEGER PRIMARY KEY,
                    block_json TEXT NOT NULL
                )
            """)
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            stored_schema = connection.execute(
                "SELECT value FROM metadata WHERE key='schema_version'"
            ).fetchone()
            if version == 0 and stored_schema == (str(self.SCHEMA_VERSION),):
                # Upgrade stores created before SQLite user_version was recorded.
                connection.execute(f"PRAGMA user_version = {self.SCHEMA_VERSION}")
            elif version not in (0, self.SCHEMA_VERSION):
                raise ValueError("unsupported SQLite user_version")

    @contextmanager
    def _connection(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA synchronous = FULL")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _block_record(block: "Block") -> dict:
        return {
            "height": block.height,
            "timestamp": block.timestamp,
            "previous_hash": block.previous_hash,
            "data": list(block.data),
            "nonce": block.nonce,
            "difficulty": block.difficulty,
            "block_hash": block.block_hash,
        }

    @staticmethod
    def _block_from_record(record: dict) -> "Block":
        from ahcha_node import Block

        expected = {
            "height", "timestamp", "previous_hash", "data",
            "nonce", "difficulty", "block_hash",
        }
        if not isinstance(record, dict) or set(record) != expected:
            raise ValueError("stored block has unexpected or missing fields")
        if not isinstance(record["data"], list) or not all(
            isinstance(item, dict) for item in record["data"]
        ):
            raise ValueError("stored block data must be a list of objects")
        integer_fields = ("height", "timestamp", "nonce", "difficulty")
        if any(
            not isinstance(record[name], int) or isinstance(record[name], bool)
            for name in integer_fields
        ):
            raise ValueError("stored block numeric fields must be integers")
        if not all(isinstance(record[name], str) for name in (
            "previous_hash", "block_hash"
        )):
            raise ValueError("stored block hashes must be strings")
        return Block(
            height=record["height"],
            timestamp=record["timestamp"],
            previous_hash=record["previous_hash"],
            data=tuple(record["data"]),
            nonce=record["nonce"],
            difficulty=record["difficulty"],
            block_hash=record["block_hash"],
        )

    def initialize(self, chain: "Chain") -> None:
        """Atomically persist a complete, already-valid chain into an empty store."""
        from ahcha_node import canonical_json

        if not chain.is_valid():
            raise ValueError("cannot persist an invalid chain")
        with self._connection() as connection:
            existing = connection.execute(
                "SELECT COUNT(*) FROM blocks"
            ).fetchone()[0]
            if existing:
                raise ValueError("block store is already initialized")
            connection.execute(
                "INSERT INTO metadata(key, value) VALUES(?, ?)",
                ("schema_version", str(self.SCHEMA_VERSION)),
            )
            connection.execute(
                "INSERT INTO metadata(key, value) VALUES(?, ?)",
                ("difficulty", str(chain.difficulty)),
            )
            connection.execute(
                "PRAGMA user_version = 1"
            )
            connection.executemany(
                "INSERT INTO blocks(height, block_json) VALUES(?, ?)",
                [
                    (block.height, canonical_json(self._block_record(block)).decode("utf-8"))
                    for block in chain.blocks
                ],
            )

    def append_block(self, block: "Block") -> None:
        """Append one block only if height, proof, difficulty and parent link match."""
        from ahcha_node import calculate_hash, canonical_json, meets_difficulty

        record = self._block_record(block)
        if calculate_hash({
            "height": block.height,
            "timestamp": block.timestamp,
            "previous_hash": block.previous_hash,
            "data": list(block.data),
            "nonce": block.nonce,
            "difficulty": block.difficulty,
        }) != block.block_hash:
            raise ValueError("block hash does not match block contents")
        if not meets_difficulty(block.block_hash, block.difficulty):
            raise ValueError("block does not meet its proof-of-work target")
        with self._connection() as connection:
            metadata = dict(connection.execute(
                "SELECT key, value FROM metadata"
            ).fetchall())
            if metadata.get("schema_version") != str(self.SCHEMA_VERSION):
                raise ValueError("block store schema version is missing or unsupported")
            if block.difficulty != int(metadata["difficulty"]):
                raise ValueError("block difficulty differs from stored chain parameters")
            tip = connection.execute(
                "SELECT height, block_json FROM blocks ORDER BY height DESC LIMIT 1"
            ).fetchone()
            if tip is None:
                raise ValueError("block store has not been initialized")
            previous_record = json.loads(tip[1])
            if block.height != tip[0] + 1:
                raise ValueError("new block height is not the next chain height")
            if block.previous_hash != previous_record["block_hash"]:
                raise ValueError("new block does not extend the stored chain tip")
            connection.execute(
                "INSERT INTO blocks(height, block_json) VALUES(?, ?)",
                (block.height, canonical_json(record).decode("utf-8")),
            )

    def load_blocks(self) -> tuple["Block", ...]:
        """Load blocks in height order, rejecting gaps and malformed records."""
        from ahcha_node import calculate_hash

        with self._connection() as connection:
            metadata = dict(connection.execute(
                "SELECT key, value FROM metadata"
            ).fetchall())
            if metadata.get("schema_version") != str(self.SCHEMA_VERSION):
                raise ValueError("block store schema version is missing or unsupported")
            if connection.execute("PRAGMA user_version").fetchone()[0] != self.SCHEMA_VERSION:
                raise ValueError("SQLite user_version does not match the supported schema")
            rows = connection.execute(
                "SELECT height, block_json FROM blocks ORDER BY height"
            ).fetchall()
        if not rows:
            raise ValueError("block store contains no chain")
        blocks = []
        expected_difficulty = int(metadata["difficulty"])
        previous_hash = None
        for expected_height, (height, raw) in enumerate(rows):
            if height != expected_height:
                raise ValueError("stored block heights are not contiguous")
            try:
                block = self._block_from_record(json.loads(raw))
            except (json.JSONDecodeError, TypeError) as exc:
                raise ValueError("stored block JSON is malformed") from exc
            if block.height != height:
                raise ValueError("stored block height does not match its database key")
            if calculate_hash(block.hash_payload()) != block.block_hash:
                raise ValueError("stored block hash does not match its contents")
            if block.difficulty != expected_difficulty:
                raise ValueError("stored block difficulty differs from chain metadata")
            if previous_hash is not None and block.previous_hash != previous_hash:
                raise ValueError("stored block does not extend the preceding block")
            if expected_height == 0 and block.previous_hash != "0" * 64:
                raise ValueError("stored genesis block has an invalid parent hash")
            previous_hash = block.block_hash
            blocks.append(block)
        return tuple(blocks)

    def verify_integrity(self) -> bool:
        """Run SQLite structural checks and validate every stored block record."""
        with self._connection() as connection:
            result = connection.execute("PRAGMA integrity_check").fetchone()
            foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
        if result is None or result[0] != "ok" or foreign_keys:
            raise ValueError("SQLite database integrity check failed")
        self.load_blocks()
        return True

    def backup_to(self, destination: str | Path) -> None:
        """Create a consistent SQLite backup using SQLite's online backup API."""
        destination_path = str(destination)
        if destination_path == self.path:
            raise ValueError("backup destination must differ from the source database")
        if destination_path != ":memory:":
            Path(destination_path).parent.mkdir(parents=True, exist_ok=True)
        target = sqlite3.connect(destination_path, timeout=10)
        try:
            with self._connection() as source:
                source.backup(target)
            target.execute("PRAGMA integrity_check")
            target.commit()
        finally:
            target.close()
