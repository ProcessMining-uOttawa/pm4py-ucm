"""Read-only process tree for one PM4Py alignment batch.

Import lazily. The aligner hashes (id(node), node) for each state access.
PM4Py hashes all descendants even when the tree has not changed.
"""
from pm4py.objects.process_tree.obj import ProcessTree


class _FrozenNode(ProcessTree):
    """Keep PM4Py equality and compute its hash bottom up exactly once."""

    def __init__(self, node, parent, copies):
        if type(node) is not ProcessTree or id(node) in copies:
            raise ValueError("Custom node or shared subtree")
        if node.label is not None and type(node.label) is not str:
            raise ValueError("Non-string activity")
        super().__init__(operator=node.operator, parent=parent, label=node.label)
        copies[id(node)] = self
        if any(child.parent is not node for child in node.children):
            raise ValueError("Inconsistent parents")
        self.children = tuple(_FrozenNode(c, self, copies) for c in node.children)
        self._hash_value = super().__hash__()

    def __hash__(self):
        return self._hash_value

    def __setattr__(self, name, value):
        if hasattr(self, "_hash_value"):
            raise AttributeError("Read-only alignment tree")
        super().__setattr__(name, value)


def prepare(tree, leaves):
    """Preserve original leaf iteration order, including duplicate labels.

    The tested aligner iterates the input directly. Rebuilding a frozenset
    from fresh ids could reorder equal-cost candidates. State keys inside
    the aligner still use the new nodes' own ids. Return ordinary inputs
    unchanged on unsupported structures.
    """
    if type(tree) is not ProcessTree or tree.parent is not None:
        return tree, leaves
    copies = {}
    try:
        root = _FrozenNode(tree, None, copies)
        ordered = tuple((id(copies[k]), copies[k]) for k, _ in leaves)
    except (ValueError, RecursionError, KeyError, TypeError, AttributeError):
        return tree, leaves
    return root, ordered
