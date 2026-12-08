"""Group-membership graph traversal.

A user can belong to multiple groups, and groups can inherit from
parent groups (nested groups) -- e.g. "Backend Engineers" -> "Engineering"
-> "All Employees". To evaluate access we need every group a user is
*effectively* a member of, along with how many hops away each one is
(used later to resolve conflicting policies by specificity).

Group hierarchies are graphs, not trees: nothing stops someone from
wiring up a cycle by accident (A parents B, B parents A). The BFS below
tracks the shortest known depth to each group and only re-queues a
group when a strictly shorter path to it is found, so a cycle just
stops expanding instead of looping forever.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import group_memberships, group_parents


@dataclass(frozen=True)
class EffectiveGroup:
    group_id: int
    depth: int  # 0 = direct membership, 1 = parent of a direct group, etc.


class MembershipCache:
    """Per-process cache of effective group membership.

    Real directory services recompute this on every access check
    against a graph with thousands of groups, which gets expensive
    fast. This cache stores the BFS result per user and invalidates
    *everything* with a single version bump whenever membership or the
    group hierarchy changes -- simple, and correct, at the cost of not
    doing fine-grained per-user invalidation. That trade-off is
    deliberate for a project this size; a production system would key
    the cache by (user_id, hierarchy_version) scoped to the parts of
    the graph that actually changed instead of clearing it all.
    """

    def __init__(self) -> None:
        self._version = 0
        self._store: dict[tuple[int, int], list[EffectiveGroup]] = {}

    def bump(self) -> None:
        self._version += 1

    def get_or_compute(self, session: Session, user_id: int) -> list[EffectiveGroup]:
        key = (user_id, self._version)
        if key in self._store:
            return self._store[key]
        result = compute_effective_groups(session, user_id)
        self._store[key] = result
        return result


_cache = MembershipCache()


def invalidate_cache() -> None:
    _cache.bump()


def get_effective_groups(session: Session, user_id: int) -> list[EffectiveGroup]:
    return _cache.get_or_compute(session, user_id)


def compute_effective_groups(session: Session, user_id: int) -> list[EffectiveGroup]:
    """BFS from a user's direct groups outward through the parent graph."""
    direct_group_ids = [
        row.group_id
        for row in session.execute(
            select(group_memberships).where(group_memberships.c.user_id == user_id)
        )
    ]

    visited: dict[int, int] = {}
    queue: deque[tuple[int, int]] = deque((gid, 0) for gid in direct_group_ids)

    while queue:
        group_id, depth = queue.popleft()
        if group_id in visited and visited[group_id] <= depth:
            continue
        visited[group_id] = depth

        parent_rows = session.execute(
            select(group_parents).where(group_parents.c.group_id == group_id)
        )
        for row in parent_rows:
            parent_id = row.parent_id
            if parent_id not in visited or visited[parent_id] > depth + 1:
                queue.append((parent_id, depth + 1))

    return [EffectiveGroup(group_id=gid, depth=d) for gid, d in visited.items()]
