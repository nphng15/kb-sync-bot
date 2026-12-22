import pytest

from bot.chunks import estimate_chunks
from bot.delta import LocalDoc, RemoteDoc, content_hash, plan_delta


def local(aid, text="v1"):
    return LocalDoc(article_id=aid, filename=f"{aid}.md", content=text)


def remote(aid, fid, text="v1"):
    return RemoteDoc(article_id=aid, remote_id=fid, content_hash=content_hash(text))


def test_classifies_new_changed_and_unchanged():
    d = plan_delta([local("1"), local("2", "v2"), local("3")],
                   [remote("2", "f2", "v1"), remote("3", "f3")], prune=True)
    assert [x.article_id for x in d.added] == ["1"]
    assert [(n.article_id, o.remote_id) for n, o in d.updated] == [("2", "f2")]
    assert [x.article_id for x in d.skipped] == ["3"]
    assert d.removed == []


def test_prune_deletes_missing_only_on_full_runs():
    r = [remote("9", "f9")]
    assert [x.remote_id for x in plan_delta([], r, prune=True).removed] == ["f9"]
    assert plan_delta([], r, prune=False).removed == []


def test_duplicate_copies_from_interrupted_run_are_cleaned_up():
    d = plan_delta([local("1")], [remote("1", "old", "v0"), remote("1", "good")], prune=False)
    assert [x.article_id for x in d.skipped] == ["1"]
    assert [x.remote_id for x in d.removed] == ["old"]


def test_unindexed_remote_copy_is_reuploaded():
    bad = RemoteDoc(article_id="1", remote_id="f1", content_hash="")  # status != completed
    d = plan_delta([local("1")], [bad], prune=False)
    assert [(n.article_id, o.remote_id) for n, o in d.updated] == [("1", "f1")]


@pytest.mark.parametrize("tokens,expected", [(0, 0), (1, 1), (600, 1), (601, 2), (1050, 2), (1051, 3)])
def test_static_chunk_estimate(tokens, expected):
    # 600-token windows advancing 450 tokens: [0,600) [450,1050) [900,1500) ...
    assert estimate_chunks(tokens, 600, 150) == expected


def test_overlap_must_be_smaller_than_size():
    with pytest.raises(ValueError):
        estimate_chunks(10, 100, 100)
