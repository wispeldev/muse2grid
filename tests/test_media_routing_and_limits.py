"""Unit tests for smart media routing, media/quota limit detection, and multi-clip attachment capture."""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import Config
from engine import MuseEngine
from store import Store


def test_pick_account_prefer_lowest_quota():
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Config(base_dir=tmp)
        st = Store(cfg)
        a_high = st.add_account("high@example.com", {"session": "1"})
        a_mid = st.add_account("mid@example.com", {"session": "2"})
        a_low = st.add_account("low@example.com", {"session": "3"})

        # Give high-usage account the oldest last_used so standard LRU would pick it first.
        st.update_account(a_high["id"], last_used=100.0, use_count=0,
                          quota={"found": True, "weekly_used_pct": 72})
        st.update_account(a_mid["id"], last_used=200.0, use_count=2,
                          quota={"found": True, "weekly_used_pct": 35})
        st.update_account(a_low["id"], last_used=300.0, use_count=5,
                          quota={"found": True, "weekly_used_pct": 10})

        # Standard chat rotation still uses LRU (oldest last_used -> high).
        picked_lru = st.pick_account(rotate=True, record_use=False, prefer_lowest_quota=False)
        assert picked_lru is not None and picked_lru["id"] == a_high["id"]

        # Media routing prefers lowest weekly_used_pct -> low (10%).
        picked_media = st.pick_account(rotate=True, record_use=False, prefer_lowest_quota=True)
        assert picked_media is not None and picked_media["id"] == a_low["id"]


def test_media_quota_exhausted_detection():
    positives = [
        "You have reached your weekly limit. Resets Dec 23.",
        "Free limit reached for this account.",
        "Too many videos requested. Please wait.",
        "Rate limit exceeded, try again later.",
        "Hesabındaki ücretsiz haftalık limitine ulaştın.",
        "Kota doldu, lütfen daha sonra tekrar dene.",
        "Out of credits for video generation.",
    ]
    for msg in positives:
        assert MuseEngine._media_quota_exhausted(msg), f"Expected quota match for: {msg!r}"

    negatives = [
        "Here is your 10-second cinematic video of a rainy street.",
        "I cannot generate this image due to safety policy restrictions.",
        "The video service is temporarily overloaded (503). Please try again.",
    ]
    for msg in negatives:
        assert not MuseEngine._media_quota_exhausted(msg), f"Unexpected quota match for: {msg!r}"


def test_matching_new_attachments_multi_clip_order():
    eng = object.__new__(MuseEngine)
    fake_atts = [
        {"tid": "hatch-chat-attachment-presentation-video", "hasVideo": False, "src": "https://cdn/old.jpg", "vSrc": ""},
        {"tid": "hatch-chat-attachment-presentation-video", "hasVideo": False, "src": "https://cdn/clip1.jpg", "vSrc": ""},
        {"tid": "hatch-chat-attachment-presentation-video", "hasVideo": False, "src": "https://cdn/clip2.jpg", "vSrc": ""},
        {"tid": "hatch-chat-attachment-presentation-video", "hasVideo": False, "src": "https://cdn/clip3.jpg", "vSrc": ""},
        {"tid": "hatch-chat-attachment-presentation-image", "hasVideo": False, "src": "https://cdn/unrelated.png", "vSrc": ""},
    ]
    eng.attachments = lambda: fake_atts  # type: ignore[assignment]

    matched = eng._matching_new_attachments("video", {"https://cdn/old.jpg"})
    assert [a["src"] for a in matched] == [
        "https://cdn/clip1.jpg",
        "https://cdn/clip2.jpg",
        "https://cdn/clip3.jpg",
    ]
