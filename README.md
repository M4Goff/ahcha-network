# AHCHA-NETWORK

Independent peer-to-peer blockchain ecosystem for AHCHA and its native digital currency ALAP (Ⱥ).

## Project documentation

- [Project specification v0.1](PROJECT_SPEC.md)

## Prototype

The executable experiments are in `prototype/`. They demonstrate deterministic block hashing, a deliberately simple proof-of-work loop, block linking, chain-integrity checks, a UTXO-style ledger, Ed25519 transaction-signature verification, and an isolated issuance-cap accounting helper. Install the prototype dependency with `python -m pip install -r requirements.txt` from the `prototype/` directory.

**Important:** this is an educational prototype only. It is not a functioning currency, does not implement a complete wallet, addresses, consensus-connected issuance, peer-to-peer networking, difficulty adjustment, persistent storage, or production consensus. Its Ed25519 signatures are an experimental building block, not an audited wallet or finalized protocol. SHA-256 and the leading-zero demo difficulty are experimental choices, not finalized protocol decisions. Do not use it to store or transfer value.

## Run tests

Requires Python 3.10 or newer:

```sh
cd prototype
python -m unittest -v
```
