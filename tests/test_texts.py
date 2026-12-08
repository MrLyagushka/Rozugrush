import pytest

from rozugrush.db import Database
from rozugrush.texts import (
    DEFAULT_TEXTS,
    KEY_GROUP,
    TEXT_GROUPS,
    TEXT_LABELS,
    get_text,
    placeholders,
)


@pytest.fixture
async def db(tmp_path):
    d = Database(str(tmp_path / "t.db"))
    await d.connect()
    yield d
    await d.close()


def test_catalog_integrity():
    grouped = [k for keys in TEXT_GROUPS.values() for k in keys]
    assert len(grouped) == len(set(grouped))
    assert set(grouped) == set(DEFAULT_TEXTS)
    assert set(grouped) == set(TEXT_LABELS)
    assert set(KEY_GROUP) == set(DEFAULT_TEXTS)


def test_placeholders():
    assert placeholders("prize_dm") == ["amount", "title"]
    assert placeholders("join_ok") == ["count"]
    assert placeholders("menu_main") == []


async def test_get_text_default(db):
    assert await get_text(db, "join_ok", count=5) == "✅ Вы участвуете! Участников: 5"


async def test_get_text_override_and_reset(db):
    await db.set_text("join_ok", "Ура! {count}")
    assert await get_text(db, "join_ok", count=3) == "Ура! 3"
    assert await db.list_text_keys() == ["join_ok"]
    await db.set_text("join_ok", "Ещё раз {count}")
    assert await get_text(db, "join_ok", count=4) == "Ещё раз 4"
    await db.reset_text("join_ok")
    assert await db.get_text("join_ok") is None
    assert await db.list_text_keys() == []


async def test_broken_override_falls_back(db):
    await db.set_text("join_ok", "{unknown} {count")
    assert await get_text(db, "join_ok", count=2) == DEFAULT_TEXTS["join_ok"].format(count=2)


async def test_bedolaga_test_description_editable(db):
    assert await get_text(db, "bedolaga_test_description") == "Rozugrush /test"
    await db.set_text("bedolaga_test_description", "Мой тест")
    assert await get_text(db, "bedolaga_test_description") == "Мой тест"


async def test_disabled_text_empty_and_btn_fallback(db):
    from rozugrush.texts import btn

    await db.set_text_disabled("result_no_winners", True, DEFAULT_TEXTS["result_no_winners"])
    assert await get_text(db, "result_no_winners") == ""
    await db.set_text_disabled("btn_join", True, DEFAULT_TEXTS["btn_join"])
    assert await btn(db, "btn_join") == DEFAULT_TEXTS["btn_join"]


async def test_btn_formats_merged_template(db):
    from rozugrush.texts import btn

    text = await btn(
        db,
        "card_giv",
        id=1,
        title="G",
        prize="P",
        count=2,
        start="s",
        end="e",
        status="🟢 активен",
        balance_line="",
        post_line="Пост: #1",
        series_line="",
        participants_line="",
        prizes_block="",
    )
    assert "🎁 Розыгрыш #1: G" in text
    assert "{balance_line}" not in text
    await db.set_text_disabled("card_giv", True, DEFAULT_TEXTS["card_giv"])
    assert await btn(
        db,
        "card_giv",
        id=1,
        title="G",
        prize="P",
        count=2,
        start="s",
        end="e",
        status="x",
        balance_line="",
        post_line="",
        series_line="",
        participants_line="",
        prizes_block="",
    ) == DEFAULT_TEXTS["card_giv"].format(
        id=1, title="G", prize="P", count=2, start="s", end="e", status="x",
        balance_line="", post_line="", series_line="", participants_line="", prizes_block="",
    )


async def test_removed_keys_cleanup_on_connect(tmp_path):
    path = str(tmp_path / "m.db")
    d = Database(path)
    await d.connect()
    await d.set_text("result_prize", "старое")
    await d.set_text("confirm_title", "старое {title}")
    await d.set_text("join_ok", "моё {count}")
    await d.close()

    d2 = Database(path)
    await d2.connect()
    assert await d2.get_text("result_prize") is None
    assert await d2.get_text("confirm_title") is None
    assert await d2.get_text("join_ok") == "моё {count}"
    await d2.close()


async def test_set_text_reenables(db):
    await db.set_text_disabled("join_ok", True, DEFAULT_TEXTS["join_ok"])
    assert await get_text(db, "join_ok", count=1) == ""
    await db.set_text("join_ok", "Новый {count}")
    assert await get_text(db, "join_ok", count=1) == "Новый 1"


async def test_disable_preserves_override(db):
    await db.set_text("join_ok", "Мой {count}")
    await db.set_text_disabled("join_ok", True, DEFAULT_TEXTS["join_ok"])
    row = await db.get_text_row("join_ok")
    assert row["value"] == "Мой {count}"
    assert row["disabled"] == 1
    await db.set_text_disabled("join_ok", False, DEFAULT_TEXTS["join_ok"])
    assert await get_text(db, "join_ok", count=2) == "Мой 2"
