"""内容寻址素材与 SQLite 台账测试。"""

from aigc_director.assets.registry import AssetRegistry
from aigc_director.domain.enums import AssetKind, JobStatus
from aigc_director.domain.models import Asset, JobRecord, StoryInput
from aigc_director.storage.sqlite import JobStore


def test_asset_dedup_and_verify(tmp_path):
    reg = AssetRegistry(tmp_path / "assets")
    a1 = reg.store_bytes(b"hello video frame", AssetKind.FRAME, ".png", {"shot": 1})
    a2 = reg.store_bytes(b"hello video frame", AssetKind.FRAME, ".png", {"shot": 1})
    assert a1.digest == a2.digest and a1.path == a2.path
    assert reg.verify(a1)
    dst = reg.copy_to(a1, tmp_path / "copied.png")
    assert dst.read_bytes() == b"hello video frame"


def test_asset_corruption_detected(tmp_path):
    reg = AssetRegistry(tmp_path / "assets")
    asset = reg.store_bytes(b"original", AssetKind.FRAME, ".png")
    dst = reg.copy_to(asset, tmp_path / "mutated.png")
    dst.write_bytes(b"tampered")
    corrupted = Asset(
        digest=asset.digest, kind=AssetKind.FRAME, path=str(dst),
        size_bytes=dst.stat().st_size, mime="image/png",
    )
    assert not reg.verify(corrupted)


def test_job_checkpoint_events_and_assets(tmp_path):
    with JobStore(tmp_path / "test.db") as store:
        job = JobRecord(job_id="j-1", input=StoryInput(theme="t", summary="s"))
        job.transition(JobStatus.PLANNED, note="planned ok")
        store.save_job(job)
        # 幂等重复保存
        store.save_job(job)
        loaded = store.load_job("j-1")
        assert loaded is not None and loaded.status is JobStatus.PLANNED
        assert len(store.events("j-1")) == 1
        assert len(store.list_jobs()) == 1

        reg = AssetRegistry(tmp_path / "assets")
        asset = reg.store_bytes(b"abc", AssetKind.SUBTITLE, ".srt")
        store.register_asset(asset)
        assert store.get_asset(asset.digest) is not None
        assert len(store.list_assets(AssetKind.SUBTITLE)) == 1
