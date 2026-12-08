from rozugrush.services import select_winners


def _parts(n):
    return [{"user_id": i, "username": f"u{i}", "full_name": f"U{i}"} for i in range(n)]


async def test_respects_count_and_subscription():
    async def check(uid):
        return uid % 2 == 0

    winners = await select_winners(_parts(10), 3, check)
    assert len(winners) == 3
    assert all(w["user_id"] % 2 == 0 for w in winners)
    assert len({w["user_id"] for w in winners}) == 3


async def test_fewer_subscribed_than_needed():
    async def check(uid):
        return uid < 2

    winners = await select_winners(_parts(10), 5, check)
    assert {w["user_id"] for w in winners} == {0, 1}


async def test_none_subscribed():
    async def check(uid):
        return False

    assert await select_winners(_parts(5), 2, check) == []


async def test_empty_participants():
    async def check(uid):
        return True

    assert await select_winners([], 3, check) == []


async def test_count_larger_than_pool():
    async def check(uid):
        return True

    winners = await select_winners(_parts(2), 10, check)
    assert len(winners) == 2


async def test_excluded_previous_winners_redraw():
    async def check(uid):
        return True

    winners = await select_winners(_parts(5), 2, check, frozenset({0, 1}))
    assert len(winners) == 2
    assert all(w["user_id"] not in {0, 1} for w in winners)


async def test_all_excluded():
    async def check(uid):
        return True

    assert await select_winners(_parts(3), 2, check, frozenset({0, 1, 2})) == []


async def test_excluded_and_unsubscribed_combined():
    async def check(uid):
        return uid != 2

    winners = await select_winners(_parts(4), 3, check, frozenset({0}))
    assert {w["user_id"] for w in winners} == {1, 3}
