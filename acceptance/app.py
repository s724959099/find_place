"""The real API with the tests' stand-ins for Instagram, the model and Google: no network, no cost.

`host.mjs` starts it in a folder of its own, so no developer `.env` is read.
"""

import os
from pathlib import Path

import uvicorn

from api.deps import get_services
from clients.ai_client import Candidate
from clients.instagram import PostMedia
from main import app
from services.place_service import Services
from tests.fakes import CAPTION_HIT, SAMPLE_CAPTION, FakeFinder, FakePlaces

CAPTIONS = {"C-jfnszynMf": SAMPLE_CAPTION, "NoPlace01": "今天天氣真好，祝大家週末愉快"}


def fetch(shortcode: str, workdir: Path) -> PostMedia:
    return PostMedia(shortcode=shortcode, caption=CAPTIONS[shortcode], frames=[b"\xff\xd8frame"])


class Finder(FakeFinder):
    def judge_caption(self, caption: str) -> Candidate | None:
        return CAPTION_HIT if caption == SAMPLE_CAPTION else None


if __name__ == "__main__":
    services = Services(fetch=fetch, finder=Finder(), places=FakePlaces())
    app.dependency_overrides[get_services] = lambda: services
    uvicorn.run(app, port=int(os.environ["PORT"]), log_level="warning")
