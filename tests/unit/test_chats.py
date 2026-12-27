"""Saved chats: round trip, order, damaged files and unsafe IDs."""

import pytest

from ai_answerme.storage.chats import Chat, ChatStore


@pytest.fixture
def store(tmp_path):
    return ChatStore(tmp_path / "chats")


def test_round_trip_keeps_every_turn(store):
    chat = Chat("Threads", turns=[{"id": "a", "text": "línea 1\nline 2\u2028x"}, {"id": "b"}])
    assert store.save(chat)
    assert store.load(chat.id) == chat


def test_list_is_newest_first_and_renaming_keeps_the_place(store):
    old, new = Chat("old"), Chat("new")
    store.save(old)
    old.updated = "2026-01-01"
    store.save(old, touch=False)
    store.save(new)
    old.title = "renamed"
    store.save(old, touch=False)
    assert [c.title for c in store.list()] == ["new", "renamed"]


def test_delete_removes_the_file(store):
    chat = Chat("x")
    store.save(chat)
    assert store.delete(chat.id) and store.load(chat.id) is None and store.list() == []


def test_damaged_file_is_skipped(store):
    good = Chat("good")
    store.save(good)
    (store.directory / ("0" * 32 + ".jsonl")).write_text("{broken", encoding="utf-8")
    assert [c.title for c in store.list()] == ["good"]
    assert store.load("0" * 32) is None


def test_ids_cannot_point_outside_the_folder(store, tmp_path):
    outside = tmp_path / "keep.jsonl"
    outside.write_text("x", encoding="utf-8")
    assert not store.delete("../keep")
    assert store.load("../keep") is None
    assert not store.save(Chat("x", id="../keep"))
    assert outside.read_text(encoding="utf-8") == "x"


def test_no_folder_yet_means_no_chats(store):
    assert store.list() == []
