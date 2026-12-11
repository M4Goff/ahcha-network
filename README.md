# AHCHA-NETWORK

Independent peer-to-peer blockchain ecosystem for AHCHA and its native digital currency ALAP (Ⱥ).

## Project documentation

- [Project specification v0.4](PROJECT_SPEC.md)

## Prototype

The executable experiments are in `prototype/`. They demonstrate deterministic block hashing, a deliberately simple proof-of-work loop, block linking, chain-integrity checks, a UTXO-style ledger, Ed25519 transaction-signature verification, an isolated issuance-cap accounting helper, and an experimental versioned Bech32m address codec for 32-byte public keys. The address codec requires an explicitly supplied network prefix; no production prefix has been chosen. Install the prototype dependency with `python -m pip install -r requirements.txt` from the `prototype/` directory.

**Important:** this is an educational prototype only. It is not a functioning currency and does not implement complete consensus, consensus-connected issuance, peer-to-peer networking, difficulty adjustment, persistent storage, username resolution, or a production wallet. The address codec is not integrated into transactions or node validation. Ed25519 signatures and the address codec are experimental building blocks, not an audited wallet or finalized protocol. SHA-256 and the leading-zero demo difficulty are experimental choices, not finalized protocol decisions. Do not use it to store or transfer value.

## Run tests

Requires Python 3.10 or newer:

```sh
cd prototype
python -m unittest -v
```
