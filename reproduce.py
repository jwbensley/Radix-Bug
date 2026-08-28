#!/usr/bin/env -S uv run

"""
Reproduction for a py-radix Radix.delete() bug: bulk-deleting prefixes from
a ~1.4M node tree (that mixes IPv4 and IPv6 prefixes) sometimes drops an
unrelated prefix that was never passed to delete(), and/or delete() raises
KeyError for a prefix that is still legitimately present in the tree.

Environment this was observed on:
  py-radix   1.1.0
  Python     3.13.14
  Linux      6.8.0-52-generic x86_64

Usage:
    python3 reproduce.py

Requires the three JSON files in ./data/ (shipped alongside this script):
  - dfz_origins.json           ~1.42M real BGP prefix -> origin-ASN-list
  - nro-allocated-asns.json    ~122k real allocated ASNs
  - nro-allocated-prefixes.json ~1.3M real allocated prefixes

Expected (bug-free) output: "errors: 0" and remaining count matching exactly
(total_before - phase1_deleted - phase2_deleted).

Actual output on the environment above: 1 KeyError for a prefix
('45.42.2.0/24') that was never explicitly deleted and should have still
been present in the tree at that point.

NOTE ON REPRODUCIBILITY: this is scale- and memory-layout-sensitive. It has
NOT reproduced with synthetic data (tried purely-random trees up to 4.2M
nodes), nor with only-IPv4 or only-IPv6 subsets of this same real data
(tried up to ~1.15M and ~274K nodes respectively), nor with smaller random
subsets that mix both families (tried up to ~700K nodes), nor with a
hand-copied/simplified version of the tree-loading function below. It
DOES reliably reproduce (confirmed 6+ runs, including in a fresh venv with
only `py-radix` installed - no other dependencies needed) with this exact,
full, real dataset (mixing IPv4 and IPv6) loaded via the *verbatim,
unmodified* `load_tree_from_json` function in `data_loader.py` (copied
as-is from the original project). This strongly suggests a memory-safety
bug (e.g. a stale pointer / reused freed memory) rather than a deletion-
order logic bug, since it depends on matching a fairly specific memory
allocation history - do not simplify or rewrite `data_loader.py`, and
don't substitute a smaller/synthetic dataset, when trying to reproduce
this.
"""

import gzip
import json
import os
import shutil

import radix

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

# Imported (not re-defined here) on purpose: a hand-copied/inlined version
# of this function has been observed to NOT reproduce the bug. Only the
# separate, verbatim data_loader.py module does. See README.md.
from data_loader import load_tree_from_json

# def load_tree_from_json(filename: str) -> radix.Radix:
#     """
#     Load a radix.Radix tree from a JSON file.
#     """
#     print(f"Loading tree from {filename}")

#     with open(filename, "r") as f:
#         data = json.load(f)
#     tree = radix.Radix()
#     for prefix, value in data.items():
#         node = tree.add(prefix)  # type: ignore
#         if isinstance(value, dict):
#             # IRR/ROA data: {"origins": [...], "max_length": N}
#             node.data["origins"]: set[int] = set(value["origins"])  # type: ignore
#             node.data["max_length"] = int(value["max_length"])  # type: ignore
#         elif isinstance(value, list):
#             # DFZ data: plain list of origin ASNs
#             node.data["origins"] = set(value)  # type: ignore

#     print(f"Loaded {len(tree.nodes()):,} prefixes from {filename}")
#     return tree


def _ensure_decompressed(filename: str) -> str:
    """Data files ship gzip-compressed to keep this small; unpack once."""
    path = os.path.join(DATA_DIR, filename)
    if not os.path.exists(path):
        with gzip.open(path + ".gz", "rb") as src, open(path, "wb") as dst:
            shutil.copyfileobj(src, dst)
    return path


def main() -> None:
    tree = load_tree_from_json(_ensure_decompressed("dfz_origins.json"))

    with open(_ensure_decompressed("nro-allocated-asns.json")) as f:
        assigned_asns = set(json.load(f))

    with open(_ensure_decompressed("nro-allocated-prefixes.json")) as f:
        allocated_prefixes = json.load(f)
    allocated_tree = radix.Radix()
    for prefix in allocated_prefixes:
        allocated_tree.add(prefix)

    total_before = len(tree.nodes())

    # Phase 1: drop prefixes whose origin ASNs are all unallocated.
    to_delete1 = set()
    for node in tree.nodes():
        for asn in list(node.data["origins"]):
            if asn not in assigned_asns:
                node.data["origins"].remove(asn)
        if len(node.data["origins"]) == 0:
            to_delete1.add(node.prefix)

    # Delete most-specific prefixes first (longest prefix length first).
    for prefix in sorted(
        to_delete1, key=lambda p: int(p.rsplit("/", 1)[1]), reverse=True
    ):
        tree.delete(prefix)

    after_phase1 = len(tree.nodes())
    print(f"phase1: requested={len(to_delete1)} remaining={after_phase1}")

    # Phase 2: drop prefixes that aren't covered by any allocated block.
    to_delete2 = set()
    for node in tree.nodes():
        if allocated_tree.search_best(node.prefix) is None:
            to_delete2.add(node.prefix)

    failures = []
    for prefix in sorted(
        to_delete2, key=lambda p: int(p.rsplit("/", 1)[1]), reverse=True
    ):
        try:
            tree.delete(prefix)
        except KeyError as exc:
            failures.append((prefix, exc))

    remaining = len(tree.nodes())
    expected = total_before - len(to_delete1) - len(to_delete2)

    print(f"phase2: requested={len(to_delete2)} errors={len(failures)}")
    for prefix, exc in failures:
        print(f"  delete({prefix!r}) raised {exc!r}")
    print(f"remaining={remaining} expected={expected}")

    if failures or remaining != expected:
        print("\n=> BUG REPRODUCED")
    else:
        print("\n=> did not reproduce on this run")


if __name__ == "__main__":
    main()
