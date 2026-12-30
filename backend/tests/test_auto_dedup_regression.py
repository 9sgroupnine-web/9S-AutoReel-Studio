import asyncio
from pathlib import Path
import subprocess
import sys
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.main import create_app
from app.modules.content.models import ContentItem, ContentSource
from app.modules.studio import auto_pipeline
from app.modules.studio.models import StudioAutoItem, StudioAutoJob, StudioPreset
from app.modules.studio.schemas import AutoPipelineResumeRequest


def _make_tiny_video(path: Path) -> None:
    cfg = get_settings()
    path.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            cfg.ffmpeg_path,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x1e293b:s=360x640:d=0.6",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo",
            "-t",
            "0.6",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr


def test_single_link_single_preset_never_duplicates_content_on_resume_or_orphan_recovery(
    tmp_path: Path, monkeypatch
):
    db_file = tmp_path / "dedup.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    # Ensure resume_auto_pipeline_item uses our test DB session
    monkeypatch.setattr(auto_pipeline, "SessionLocal", TestingSession)

    src_vid = tmp_path / "source.mp4"
    out_dir = tmp_path / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    _make_tiny_video(src_vid)

    with TestingSession() as db:
        preset = StudioPreset(name="UD")
        db.add(preset)
        db.flush()
        pid = preset.id

        # Deliberately pass duplicated preset_ids [pid, pid] to test defensive dedup
        job = StudioAutoJob(
            batch_slug="auto-test-dedup-001",
            status="waiting_input",
            preset_ids_json=f"[{pid}, {pid}]",
            output_dir=str(out_dir),
            total_items=1,
            waiting_items=1,
            max_concurrency=1,
        )
        db.add(job)
        db.flush()
        job_id = job.id

        item = StudioAutoItem(
            job_id=job_id,
            index_number=1,
            reels_url="https://web.facebook.com/reel/3691235644378020",
            status="waiting_chapter_url",
            checkpoint_stage="scrape",
            downloaded_video_path=str(src_vid),
            reels_caption="1.5M views · 30K reactions | Accept Peaceful Roads on Reels",
            story_url="https://storybox.example.com/stories/test",
            story_title="The Name I Tried to Forget",
            first_chapter_url="https://dailydramaud.zaply.live/1534467-chapter-1",
            total_chapters=15,
        )
        db.add(item)
        db.commit()
        item_id = item.id

    async def _run_check() -> None:
        # 1. Start non-inline resume (registers per-item task so orphan recovery leaves it running)
        with TestingSession() as db:
            await auto_pipeline.resume_auto_pipeline_item(
                db,
                item_id,
                AutoPipelineResumeRequest(
                    first_chapter_url="https://dailydramaud.zaply.live/1534467-chapter-1",
                    skip_scrape=True,
                ),
                inline=False,
            )

        # Immediately trigger orphan recovery — active item MUST NOT be flipped to 'paused'
        with TestingSession() as db:
            recovered = auto_pipeline.recover_orphaned_auto_jobs(db, force_all=False)
            assert recovered == 0, "Orphan recovery hijacked an active resumed item!"

        # Concurrent duplicate resume attempt must be rejected with HTTP 409
        with TestingSession() as db:
            raised_409 = False
            try:
                await auto_pipeline.resume_auto_pipeline_item(
                    db,
                    item_id,
                    AutoPipelineResumeRequest(
                        first_chapter_url="https://dailydramaud.zaply.live/1534467-chapter-1",
                        skip_scrape=True,
                    ),
                    inline=False,
                )
            except Exception as exc:
                raised_409 = getattr(exc, "status_code", None) == 409
            assert raised_409, "Expected 409 Conflict for duplicate resume while item is running"

        # Wait for the background item task to finish cleanly
        task = auto_pipeline._auto_item_tasks_by_id.get(item_id)
        if task is not None:
            await task

        # Calling resume again after completion must also return 409
        with TestingSession() as db:
            raised_done_409 = False
            try:
                await auto_pipeline.resume_auto_pipeline_item(
                    db,
                    item_id,
                    AutoPipelineResumeRequest(
                        first_chapter_url="https://dailydramaud.zaply.live/1534467-chapter-1",
                        skip_scrape=True,
                    ),
                    inline=True,
                )
            except Exception as exc:
                raised_done_409 = getattr(exc, "status_code", None) == 409
            assert raised_done_409, "Expected 409 Conflict when resuming an already completed item"

    asyncio.run(_run_check())

    with TestingSession() as db:
        content_rows = db.execute(select(ContentItem)).scalars().all()
        source_rows = db.execute(select(ContentSource)).scalars().all()
        item_after = db.get(StudioAutoItem, item_id)
        job_after = db.get(StudioAutoJob, job_id)
        assert len(source_rows) == 1
        assert len(content_rows) == 1, f"Expected exactly 1 ContentItem, got {len(content_rows)}"
        assert item_after is not None and item_after.status == "completed"
        assert job_after is not None and job_after.status == "completed"
        # Output video files on disk (excluding source_reels/) must be exactly 1
        rendered_files = [p for p in out_dir.glob("*.mp4") if p.is_file()]
        assert len(rendered_files) == 1, f"Expected 1 rendered video, got {rendered_files}"
