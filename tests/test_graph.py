from app.graph import compute_effective_groups, get_effective_groups, invalidate_cache
from app.models import Group, User


def test_nested_group_inheritance(session):
    root = Group(name="All")
    mid = Group(name="Eng", parents=[root])
    leaf = Group(name="Backend", parents=[mid])
    user = User(username="u1", email="u1@x.com", groups=[leaf])
    session.add_all([root, mid, leaf, user])
    session.commit()

    result = {eg.group_id: eg.depth for eg in compute_effective_groups(session, user.id)}
    assert result == {leaf.id: 0, mid.id: 1, root.id: 2}


def test_cycle_does_not_hang(session):
    a = Group(name="A")
    b = Group(name="B")
    session.add_all([a, b])
    session.commit()
    a.parents.append(b)
    b.parents.append(a)
    session.commit()

    user = User(username="u2", email="u2@x.com", groups=[a])
    session.add(user)
    session.commit()

    result = compute_effective_groups(session, user.id)
    group_ids = {eg.group_id for eg in result}
    assert group_ids == {a.id, b.id}


def test_membership_cache_invalidation(session):
    g1 = Group(name="G1")
    g2 = Group(name="G2")
    user = User(username="u3", email="u3@x.com", groups=[g1])
    session.add_all([g1, g2, user])
    session.commit()

    first = {eg.group_id for eg in get_effective_groups(session, user.id)}
    assert g2.id not in first

    user.groups.append(g2)
    session.commit()
    invalidate_cache()

    second = {eg.group_id for eg in get_effective_groups(session, user.id)}
    assert g2.id in second
