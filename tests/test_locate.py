"""Cheapest stage first; stop at the first hit; never trust an address the post did not contain."""

import pytest

from clients.ai_client import Candidate
from clients.instagram import PostMedia
from core.errors import UpstreamError
from services.locate import google_query, locate
from tests.fakes import CAPTION_HIT, SAMPLE_CAPTION, FakeFinder

FRAME_HIT = Candidate(
    name="FAGO異法餐盒", address=None, evidence="FAGO異法餐盒開來南高雄囉", frame_index=3
)


def media(caption: str = SAMPLE_CAPTION, frames: int = 2) -> PostMedia:
    return PostMedia(shortcode="C-jfnszynMf", caption=caption, frames=[b"\xff\xd8"] * frames)


def stages(result) -> list[tuple[str, bool, bool]]:
    return [(s.stage, s.ran, s.hit) for s in result.stages]


def test_caption_hit_skips_the_paid_vision_call() -> None:
    finder = FakeFinder(caption=CAPTION_HIT, frames=FRAME_HIT)

    result = locate(media(), finder)

    assert result.found_by == "caption"
    assert result.candidate == CAPTION_HIT
    assert finder.calls == ["caption"]
    assert stages(result) == [
        ("caption", True, True),
        ("frames", False, False),
    ]


def test_frames_are_checked_when_caption_has_nothing() -> None:
    finder = FakeFinder(caption=None, frames=FRAME_HIT)

    result = locate(media(), finder)

    assert result.found_by == "frames"
    assert result.candidate is not None and result.candidate.frame_index == 3
    assert finder.calls == ["caption", "frames"]


def test_skip_caption_runs_only_the_frames_stage() -> None:
    finder = FakeFinder(caption=CAPTION_HIT, frames=FRAME_HIT)

    result = locate(media(), finder, skip_caption=True)

    assert result.found_by == "frames"
    assert finder.calls == ["frames"]
    assert stages(result) == [("caption", False, False), ("frames", True, True)]


def test_all_stages_miss() -> None:
    finder = FakeFinder()

    result = locate(media(), finder)

    assert result.candidate is None
    assert result.found_by is None
    assert stages(result) == [
        ("caption", True, False),
        ("frames", True, False),
    ]


def test_empty_caption_is_skipped_and_frames_still_run() -> None:
    finder = FakeFinder(frames=FRAME_HIT)

    result = locate(media(caption="  "), finder)

    assert finder.calls == ["frames"]
    assert result.found_by == "frames"
    assert stages(result) == [("caption", False, False), ("frames", True, True)]


def test_post_without_frames_skips_the_vision_stage() -> None:
    finder = FakeFinder()

    result = locate(media(frames=0), finder)

    assert finder.calls == ["caption"]
    assert stages(result) == [("caption", True, False), ("frames", False, False)]


def test_fabricated_address_is_dropped_but_grounded_name_is_kept() -> None:
    invented = Candidate(
        name="FAGO異法餐盒苓雅店", address="台北市信義區市府路1號", evidence="📍..."
    )
    finder = FakeFinder(caption=invented)

    result = locate(media(), finder)

    assert result.found_by == "caption"
    assert result.candidate is not None
    assert result.candidate.address is None
    assert "市府路" not in google_query(result.candidate)


def test_fully_fabricated_caption_answer_falls_through_to_frames() -> None:
    invented = Candidate(name="鼎泰豐", address="台北市信義區市府路1號", evidence="")
    finder = FakeFinder(caption=invented, frames=FRAME_HIT)

    result = locate(media(), finder)

    assert result.found_by == "frames"
    assert stages(result)[0] == ("caption", True, False)


def test_grounding_ignores_spacing_and_tai_variants() -> None:
    caption = "地址：臺北市 中正區 重慶南路一段 122 號"
    found = Candidate(name=None, address="台北市中正區重慶南路一段122號", evidence="地址")
    finder = FakeFinder(caption=found)

    result = locate(media(caption=caption), finder)

    assert result.candidate is not None
    assert result.candidate.address == "台北市中正區重慶南路一段122號"


def test_google_query_joins_name_and_address() -> None:
    assert google_query(CAPTION_HIT) == "FAGO異法餐盒苓雅店 高雄市苓雅區光華一路164號"
    assert google_query(FRAME_HIT) == "FAGO異法餐盒"


def test_too_vague_caption_match_is_not_a_hit() -> None:
    vague = Candidate(name="高雄", address="高雄市", evidence="高雄美食")
    finder = FakeFinder(caption=vague)

    result = locate(media(frames=0), finder)

    assert result.candidate is None
    assert stages(result)[0] == ("caption", True, False)


def test_a_failed_caption_stage_does_not_stop_the_frames_stage() -> None:
    finder = FakeFinder(frames=FRAME_HIT)
    finder.stage_errors["caption"] = UpstreamError("openrouter", 200)

    result = locate(media(), finder)

    assert result.found_by == "frames"
    assert finder.calls == ["caption", "frames"]
    assert stages(result) == [("caption", True, False), ("frames", True, True)]


def test_an_outage_is_raised_when_no_later_stage_finds_anything() -> None:
    finder = FakeFinder()
    finder.stage_errors["caption"] = UpstreamError("openrouter", 200)

    with pytest.raises(UpstreamError):
        locate(media(), finder)

    assert finder.calls == ["caption", "frames"]


def test_a_hit_wins_over_a_failure_in_the_stage_that_ran_after_it() -> None:
    finder = FakeFinder(caption=CAPTION_HIT)
    finder.stage_errors["frames"] = UpstreamError("openrouter", 500)

    result = locate(media(), finder)

    assert result.found_by == "caption"
    assert finder.calls == ["caption"]
