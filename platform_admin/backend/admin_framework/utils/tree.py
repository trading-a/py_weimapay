from __future__ import annotations

from typing import Any, Iterable


def build_tree(
    items: Iterable[dict[str, Any]],
    id_key: str = "id",
    parent_key: str = "parent_id",
    root_parent: Any = None,
    children_key: str = "children",
) -> list[dict[str, Any]]:
    """Build a deterministic tree, rejecting duplicate IDs and parent cycles."""
    nodes: dict[Any, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    for item in items:
        node = dict(item)
        node.pop(children_key, None)
        node_id = node[id_key]
        if node_id in nodes:
            raise ValueError(f"树节点 ID 重复: {node_id}")
        nodes[node_id] = node
        ordered.append(node)

    roots: list[dict[str, Any]] = []
    for node in ordered:
        parent_id = node.get(parent_key)
        parent = nodes.get(parent_id)
        if parent is not None and parent is not node:
            parent.setdefault(children_key, []).append(node)
        elif parent_id == root_parent or parent is None or parent is node:
            if parent is node:
                raise ValueError(f"树节点不能以自身为父级: {node[id_key]}")
            roots.append(node)

    reachable: set[Any] = set()
    stack = list(roots)
    while stack:
        node = stack.pop()
        node_id = node[id_key]
        if node_id in reachable:
            continue
        reachable.add(node_id)
        stack.extend(node.get(children_key, []))
    unreachable = set(nodes) - reachable
    if unreachable:
        raise ValueError(f"树结构存在父级环: {sorted(unreachable, key=str)}")

    stack = [roots]
    while stack:
        children = stack.pop()
        children.sort(key=lambda n: (n.get("sort", 0) or 0, n.get(id_key, 0) or 0))
        for child in children:
            nested = child.get(children_key)
            if nested:
                stack.append(nested)
    return roots
