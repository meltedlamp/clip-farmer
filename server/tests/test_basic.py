"""Offline checks: python -m pytest tests  (or: python tests/test_basic.py)"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.errors import BlockedError, UnavailableError, classify_ytdlp_error  # noqa: E402
from app.parser import parse_rules  # noqa: E402
from app.editor import build_ass  # noqa: E402


def test_parser():
    r = parse_rules("funniest moments from Kai Cenat's latest stream", None, "bold", "auto")
    assert r.creator == "Kai Cenat" and r.latest and r.content == "stream" and r.mood == "funny"
    r = parse_rules("3 clips from MrBeast's newest video", None, "bold", "auto")
    assert r.creator == "MrBeast" and r.count == 3 and r.content == "video"
    r = parse_rules("give me two hype clips of IShowSpeed", None, "bold", "auto")
    assert r.creator == "IShowSpeed" and r.count == 2
    r = parse_rules("clip the craziest part of the GTA 6 trailer", None, "bold", "auto")
    assert r.creator is None and r.search_query == "GTA 6 trailer"
    r = parse_rules("make a short from https://youtu.be/abc123", None, "bold", "auto")
    assert r.url == "https://youtu.be/abc123"


def test_classifier():
    assert isinstance(classify_ytdlp_error("ERROR: [youtube] x: Sign in to confirm you're not a bot"), BlockedError)
    assert classify_ytdlp_error("HTTP Error 403: Forbidden").reason_code == "forbidden"
    assert classify_ytdlp_error("HTTP Error 429: Too Many Requests").reason_code == "rate_limited"
    assert classify_ytdlp_error("Sign in to confirm your age").reason_code == "age_restricted"
    assert isinstance(classify_ytdlp_error("ERROR: Private video. Sign in if you've been granted access"), UnavailableError)


def test_ass():
    words = [{"start": 0.1, "end": 0.4, "word": "no"}, {"start": 0.5, "end": 0.8, "word": "way"},
             {"start": 0.9, "end": 1.3, "word": "bro!"}, {"start": 2.5, "end": 2.9, "word": "what"}]
    a = build_ass(words, "bold", "fit", "He actually did it", 5)
    assert "Dialogue" in a and "NO" in a and "Hook" in a


if __name__ == "__main__":
    test_parser(); test_classifier(); test_ass(); print("all ok")
