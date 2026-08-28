import json
from radix import radix  # type: ignore


def load_tree_from_json(filename: str) -> radix.Radix:
    """
    Load a radix.Radix tree from a JSON file.
    """
    print(f"Loading tree from {filename}")

    with open(filename, "r") as f:
        data = json.load(f)
    tree = radix.Radix()
    for prefix, value in data.items():
        node = tree.add(prefix)  # type: ignore
        if isinstance(value, dict):
            # IRR/ROA data: {"origins": [...], "max_length": N}
            node.data["origins"]: set[int] = set(value["origins"])  # type: ignore
            node.data["max_length"] = int(value["max_length"])  # type: ignore
        elif isinstance(value, list):
            # DFZ data: plain list of origin ASNs
            node.data["origins"] = set(value)  # type: ignore

    print(f"Loaded {len(tree.nodes()):,} prefixes from {filename}")
    return tree
