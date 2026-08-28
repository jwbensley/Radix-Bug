# py-radix `Radix.delete()` bug reproduction

## Symptom

Bulk-deleting prefixes one at a time from a large (~1.4M node) `radix.Radix` tree that mixes IPv4 and IPv6 prefixes causes `delete()` to raise `KeyError('match not found')` for a prefix that was never explicitly deleted and should still be present in the tree at that point (it was silently dropped as a side effect of deleting a different, unrelated prefix earlier in the same run).

See [Notes on reproducibility](#notes-on-reproducibility) for why this is likely a memory-safety bug rather than a simple logic error in the deletion code.

## Environment

- py-radix 1.1.0
- Python 3.13.14
- Linux 6.8.0-52-generic x86_64

Confirmed reproducible in a fresh virtualenv with nothing but `py-radix` installed, no other project dependencies are involved.

## Running it

`uv` will install py-radix 1.1.0 and run the reproduction script:

```text
./reproduce.py
```

The `data/*.json.gz` files are real, public BGP/RIR data, route table snapshots, decompressed automatically on first run.

Expected (bug-free) output: `errors=0` and `remaining == expected`.

Actual output:

```text
$ ./reproduce.py 
Using CPython 3.13.14
Creating virtual environment at: .venv
Installed 1 package in 3ms
Loading tree from /home/bensley/github/Radix-Bug/data/dfz_origins.json
Loaded 1,420,759 prefixes from /home/bensley/github/Radix-Bug/data/dfz_origins.json
phase1: requested=1933 remaining=1418826
phase2: requested=5090 errors=2
  delete('45.42.3.0/24') raised KeyError('match not found')
  delete('45.42.2.0/24') raised KeyError('match not found')
remaining=1413738 expected=1413736

=> BUG REPRODUCED
```

## What the script does

1. Loads `data/dfz_origins.json` (~1.42M BGP prefixes -> origin-ASN-list entries) into a `radix.Radix` tree via `data_loader.load_tree_from_json`.
2. Phase 1: for every node, drops origin ASNs not present in `data/nro-allocated-asns.json`; any node left with zero origins is queued for deletion. Queued prefixes are deleted longest-prefix-first.
3. Phase 2: any remaining node whose prefix isn't covered by `data/nro-allocated-prefixes.json` is queued and deleted the same way.
4. Reports any `KeyError` from `delete()`, plus whether the final node count matches what was actually requested for deletion.

## Notes on reproducibility

This bug is scale- and memory-layout-sensitive:

- It does **not** reproduce with synthetic/randomly-generated trees, even up to 4.2M nodes.
- It does **not** reproduce with only the IPv4 prefixes (~1.15M nodes) or only the IPv6 prefixes (~274K nodes) from this same dataset alone.
- It does **not** reproduce with smaller random subsets that mix both families (tried up to ~700K nodes).
- It does **not** reproduce if `data_loader.py`'s `load_tree_from_json` is inlined into `reproduce.py`.

It only reliably reproduces with this exact, full, real dataset (both address families present) loaded via the `load_tree_from_json` when `load_tree_from_json` is imported from `data_loader.py`. That strongly suggests a memory-safety bug (e.g. a stale pointer, or memory being freed and reused while something still references it) rather than a simple logic error in the deletion/ordering code - which is also why a small hand-written test case could not be constructed. 

Comment out the import of `load_tree_from_json` from `data_loader.py` and uncomment the inlined version in `reproduce.py` to see that the bug no longer reproduces, even with the same dataset.
