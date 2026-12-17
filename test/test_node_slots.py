"""``Node.owner``, ``accounting`` and ``is_link`` share one slot and still behave as ordinary fields."""

from __future__ import annotations

import copy
import dataclasses
import pickle
import sys

import pytest

from je_file_tree.core.node import Node


def test_one_slot_holds_both_and_the_node_is_smaller():
    assert not {"owner", "accounting", "is_link"} & set(Node.__slots__) and "_extra" in Node.__slots__
    assert len(Node.__slots__) == 12
    plain = Node("a", False, 5, 1, 0, 1.5, False, None, 4096, (), None, b"snap")
    assert (plain.owner, plain.accounting, plain.is_link, plain._extra) == (None, None, False, None)
    assert sys.getsizeof(plain) <= 128, "twelve slots: one 128-byte block instead of 144"


@pytest.mark.parametrize("owner", [None, 0, 1000, b"\x01\x05sid"])
@pytest.mark.parametrize("accounting", [None, (0, 0), (10, 4096)])
@pytest.mark.parametrize("link", [False, True])
def test_constructor_setters_replace_copy_and_pickle_keep_all(owner, accounting, link):
    node = Node("a", False, owner=owner, accounting=accounting, is_link=link)
    assert (node.owner, node.accounting, node.is_link) == (owner, accounting, link)
    for copied in (dataclasses.replace(node, name="b"), copy.copy(node), copy.deepcopy(node),
                   pickle.loads(pickle.dumps(node))):  # noqa: S301 - a node this test just made
        assert (copied.owner, copied.accounting, copied.is_link) == (owner, accounting, link)
    flipped = dataclasses.replace(node, is_link=not link)
    assert flipped.is_link is (not link) and (flipped.owner, flipped.accounting) == (owner, accounting)
    assert dataclasses.replace(node, owner=7).accounting == accounting
    assert dataclasses.replace(node, accounting=(1, 2)).owner == owner
    assert dataclasses.replace(node, owner=None).owner is None
    assert dataclasses.replace(node, accounting=None).accounting is None
    node.owner = 42
    assert (node.owner, node.accounting) == (42, accounting)
    node.accounting = (3, 4)
    assert (node.owner, node.accounting) == (42, (3, 4))
    node.accounting = None
    assert (node.owner, node.accounting, node.is_link) == (42, None, link)
    node.is_link = False
    assert (node.owner, node.accounting, node.is_link, node._extra) == (42, None, False, 42)


def test_positional_arguments_defaults_repr_and_identity_are_unchanged():
    parent = Node("root", True, children=[])
    child = Node("f", False, 3, 1, 0, 2.0, False, "err", 4096, (), parent, b"s")
    assert (child.name, child.size, child.file_count, child.modified, child.error, child.allocated,
            child.parent, child.snapshot) == ("f", 3, 1, 2.0, "err", 4096, parent, b"s")
    assert repr(Node("h", False, 0, 0, 0, 0.0, True, owner=1, accounting=(1, 1))) == (
        "Node(name='h', is_dir=False, size=0, file_count=0, dir_count=0, modified=0.0, is_link=True, "
        "error=None, allocated=0, children=())")
    first, second = Node("x", False), Node("x", False)
    assert first != second, "nodes still compare by identity"
    assert [field.name for field in dataclasses.fields(Node)][-1] == "_extra"
    assert child.accounted_size == 3 and Node("y", False, size=9, accounting=(5, 8)).accounted_allocated == 8
