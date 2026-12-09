"""Group supports by known copy relation. Text similarity is never an input.

Two atoms share an origin when their source bytes are identical (``independence_group``) or a
host-declared repost connects them. An undeclared paraphrase stays separate, so the count means
"distinct sources with no known copy relation", not proven independence. A link through an atom
the caller may not read is ignored, so a hidden report cannot change a visible count.
"""

from collections.abc import Iterable

from norn.canonical.outbox import allocate, publish
from norn.canonical.registry import Registry
from norn.contracts.errors import require

MAX_LINKED = 1024


class Groups:
    """Union-find with path halving."""

    def __init__(self) -> None:
        self._parent: dict[str, str] = {}

    def find(self, node: str) -> str:
        parent = self._parent
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def union(self, left: str, right: str) -> None:
        a, b = self.find(left), self.find(right)
        if a != b:
            # The smaller id wins, so group names do not depend on insertion order.
            self._parent[max(a, b)] = min(a, b)


def origin_groups(registry: Registry, atom_ids: Iterable[str]) -> tuple[dict[str, str], bool]:
    """Map each atom to a group id; atoms with a known copy relation share it.

    The flag says that a link led to an atom this caller may not read and was ignored.
    """
    connection, ns = registry.db.connection, registry.ns
    wanted = sorted(set(atom_ids))
    groups = Groups()
    pending, seen = list(wanted), set()
    unreadable = False
    while pending:
        atom = pending.pop()
        if atom in seen:
            continue
        seen.add(atom)
        require(len(seen) <= MAX_LINKED, "ORIGIN_BUDGET")
        for row in connection.execute(
            "SELECT independence_group FROM atom_support WHERE ns=? AND atom_id=? "
            "AND support_kind='PRIMARY'",
            (ns, atom),
        ):
            groups.union(atom, row[0])
        links = connection.execute(
            "SELECT repeats_atom FROM origin_links WHERE ns=? AND atom_id=? UNION ALL "
            "SELECT atom_id FROM origin_links WHERE ns=? AND repeats_atom=? LIMIT 1025",
            (ns, atom, ns, atom),
        ).fetchall()
        require(len(links) <= MAX_LINKED, "ORIGIN_BUDGET")
        for row in links:
            if not registry.access.eligible("READ", row[0]):
                unreadable = True
                continue
            groups.union(atom, row[0])
            pending.append(row[0])
    return {atom: groups.find(atom) for atom in wanted}, unreadable


def declare_repost(registry: Registry, atom_id: str, repeats_atom: str) -> None:
    """Record that ``atom_id`` repeats ``repeats_atom``; the pair then counts once."""
    require(atom_id != repeats_atom, "INVALID_ORIGIN_LINK")
    with registry.db.transaction() as connection:
        # ADMIN: a declared repost lowers counts and can make an approval stale (ADR-0041).
        registry.access.check("ADMIN")
        registry.source_for_atom(atom_id)
        registry.source_for_atom(repeats_atom)
        known = connection.execute(
            "SELECT 1 FROM origin_links WHERE ns=? AND atom_id=? AND repeats_atom=?",
            (registry.ns, atom_id, repeats_atom),
        ).fetchone()
        if known is not None:
            return
        seq = allocate(connection, registry.ns)
        connection.execute(
            "INSERT INTO origin_links VALUES(?,?,?,?,?)",
            (registry.ns, atom_id, repeats_atom, registry.access.host.principal, seq),
        )
        publish(connection, registry.ns, seq, "ORIGIN_LINK", [atom_id, repeats_atom])
