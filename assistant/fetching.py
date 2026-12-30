import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import yaml

from assistant.schemas import Source

USER_AGENT = "italy-student-assistant/0.1 (+https://github.com/ahsan10041/italy-student-assistant)"


class FetchError(RuntimeError):
    pass


def load_sources(path: Path | None = None) -> list[Source]:
    path = path or Path(__file__).with_name("sources.yaml")
    sources = [Source.model_validate(item) for item in yaml.safe_load(path.read_text(encoding="utf-8"))]
    if len({s.id for s in sources}) != len(sources):
        raise ValueError("Source ids must be unique")
    return sources


class Fetcher:
    def __init__(self, client: httpx.Client | None = None, attempts: int = 4, pause: float = 5.0):
        self._client = client or httpx.Client(
            headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=httpx.Timeout(40, connect=15)
        )
        self._attempts = attempts
        self._pause = pause
        self._robots: dict[str, RobotFileParser] = {}

    def fetch(self, url: str) -> tuple[bytes, str]:
        if not self._allowed(url):
            raise FetchError(f"robots.txt does not allow {url}")
        response = self._get(url)
        if response.status_code != 200:
            raise FetchError(f"HTTP {response.status_code} from {url}")
        return response.content, response.headers.get("content-type", "").split(";")[0].strip().lower()

    def _allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            parser = RobotFileParser()
            response = self._get(f"{origin}/robots.txt")
            if response.status_code == 200:
                parser.parse(response.text.splitlines())
            elif 400 <= response.status_code < 500:
                parser.allow_all = True
            else:
                parser.disallow_all = True
            self._robots[origin] = parser
        return self._robots[origin].can_fetch(USER_AGENT, url)

    def _get(self, url: str) -> httpx.Response:
        for attempt in range(1, self._attempts + 1):
            try:
                response = self._client.get(url)
                if response.status_code < 500 or attempt == self._attempts:
                    return response
            except httpx.HTTPError as exc:
                if attempt == self._attempts:
                    raise FetchError(f"{type(exc).__name__} from {url}") from exc
            time.sleep(self._pause * attempt)
        raise AssertionError("unreachable")
