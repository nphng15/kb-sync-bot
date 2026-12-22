import pytest

from bot import uploader
from bot.delta import LocalDoc
from bot.sync import sync
from bot.uploader import FileSearchStore
from tests.fake_genai import FakeGenAI

SIZE, OVERLAP = 512, 128


@pytest.fixture(autouse=True)
def no_poll_delay(monkeypatch):
    monkeypatch.setattr(uploader, "POLL_SECONDS", 0)


def docs(**contents):
    return [LocalDoc(article_id=k, filename=f"{k}.md", content=v, updated_at="t",
                     url=f"https://support.example.com/articles/{k}")
            for k, v in contents.items()]


def setup(fail=()):
    client = FakeGenAI(fail_filenames=set(fail))
    return client, FileSearchStore.ensure(client, None, "kb")


def run(store, local):
    return sync(local, store, SIZE, OVERLAP, prune=True)


def article_ids(client):
    return sorted(next(m.string_value for m in d.custom_metadata if m.key == "article_id")
                  for d in client.docs.values())


def test_store_is_reused_by_display_name():
    client, store = setup()
    assert FileSearchStore.ensure(client, None, "kb").id == store.id
    assert len(client.stores) == 1


def test_first_run_uploads_everything_with_metadata_and_chunking():
    client, store = setup()
    report = run(store, docs(a="A", b="B"))
    assert (report["added"], report["updated"], report["skipped"]) == (2, 0, 0)
    assert report["files_embedded"] == 2 and report["chunks_embedded_estimate"] == 2
    assert report["store_document_counts"] == {"active": 2, "pending": 0, "failed": 0}
    d = next(iter(client.docs.values()))
    assert {m.key for m in d.custom_metadata} == {
        "article_id", "content_hash", "filename", "updated_at", "url", "format_version"}
    # The URL is the citation title of every chunk, not just the first one.
    assert d.display_name == "https://support.example.com/articles/a"
    assert d.chunking_config == {"white_space_config": {"max_tokens_per_chunk": SIZE,
                                                        "max_overlap_tokens": OVERLAP}}


def test_second_run_with_same_content_uploads_nothing():
    client, store = setup()
    run(store, docs(a="A", b="B"))
    report = run(store, docs(a="A", b="B"))
    assert (report["added"], report["updated"], report["skipped"]) == (0, 0, 2)
    assert len(client.uploaded_bytes) == 2


def test_changed_article_replaces_old_doc_and_missing_one_is_deleted():
    client, store = setup()
    run(store, docs(a="A", b="B", c="C"))
    report = run(store, docs(a="A", b="B2"))
    assert (report["added"], report["updated"], report["skipped"], report["deleted"]) == (0, 1, 1, 1)
    assert article_ids(client) == ["a", "b"]
    assert client.uploaded_bytes[-1] == b"B2"


def test_docs_from_older_format_version_are_reuploaded_once(monkeypatch):
    client, store = setup()
    monkeypatch.setattr(uploader, "FORMAT_VERSION", "1")
    run(store, docs(a="A", b="B"))
    monkeypatch.setattr(uploader, "FORMAT_VERSION", "2")

    report = run(store, docs(a="A", b="B"))
    assert (report["added"], report["updated"], report["skipped"]) == (0, 2, 0)
    assert article_ids(client) == ["a", "b"]  # old copies replaced, not duplicated
    assert all(any(m.key == "format_version" and m.string_value == "2" for m in d.custom_metadata)
               for d in client.docs.values())

    report = run(store, docs(a="A", b="B"))
    assert (report["updated"], report["skipped"]) == (0, 2)


def test_failed_reindex_keeps_previous_version_and_cleans_failed_doc():
    client, store = setup()
    run(store, docs(a="A"))
    client.fail_filenames = {"https://support.example.com/articles/a"}  # matched on display_name
    report = run(store, docs(a="A2"))
    assert report["failed"] == 1 and report["updated"] == 0
    assert article_ids(client) == ["a"]              # old copy still searchable
    assert [d.state for d in client.docs.values()] == ["STATE_ACTIVE"]
