"""Latest videos from the TippyTube YouTube channel, for the public home page.

Reads the channel's public RSS feed (no API key needed). If the feed is down, it falls back to the
video ids on the channel's /videos page. The list is cached in memory so the home page does not wait
on YouTube for every visitor; a failure is cached briefly too and the section is simply hidden.
"""
import random
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET

from flask import current_app

FEED_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
      "media": "http://search.yahoo.com/mrss/"}
VIDEO_ID = re.compile(r"^[0-9A-Za-z_-]{11}$")
CACHE_SECONDS = 6 * 3600
RETRY_SECONDS = 10 * 60
TIMEOUT = 4

_lock = threading.Lock()
_cache = {"videos": [], "expires": 0.0}


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; OPELSS)", "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read()


def _from_feed(channel_id):
    root = ET.fromstring(_get(FEED_URL.format(channel_id)))
    videos = []
    for entry in root.findall("a:entry", NS):
        vid = entry.findtext("yt:videoId", default="", namespaces=NS)
        if VIDEO_ID.match(vid):
            videos.append({"id": vid, "title": (entry.findtext("a:title", default="", namespaces=NS) or "").strip()})
    return videos


def _from_channel_page(handle):
    html = _get(f"https://www.youtube.com/{handle}/videos").decode("utf-8", "replace")
    seen, videos = set(), []
    for vid in re.findall(r'"videoId":"([0-9A-Za-z_-]{11})"', html):
        if vid not in seen:
            seen.add(vid)
            videos.append({"id": vid, "title": ""})
    return videos


def _load():
    cfg = current_app.config
    try:
        videos = _from_feed(cfg["YOUTUBE_CHANNEL_ID"]) if cfg.get("YOUTUBE_CHANNEL_ID") else []
    except Exception as exc:  # network, 5xx, bad XML
        current_app.logger.warning("TippyTube feed failed: %s", exc)
        videos = []
    if not videos and cfg.get("YOUTUBE_CHANNEL_HANDLE"):
        try:
            videos = _from_channel_page(cfg["YOUTUBE_CHANNEL_HANDLE"])
        except Exception as exc:
            current_app.logger.warning("TippyTube channel page failed: %s", exc)
    return videos


def all_videos():
    now = time.time()
    with _lock:
        if now < _cache["expires"]:
            return _cache["videos"]
    videos = _load()
    with _lock:
        if videos:
            _cache.update(videos=videos, expires=now + CACHE_SECONDS)
        else:  # keep the last good list if we had one; try again in a few minutes
            _cache["expires"] = now + RETRY_SECONDS
        return _cache["videos"]


def random_videos(count=6):
    """count videos picked at random on every call, each with its thumbnail and watch link."""
    videos = all_videos()
    picked = random.sample(videos, min(count, len(videos)))
    return [{**v, "thumb": f"https://i.ytimg.com/vi/{v['id']}/hqdefault.jpg",
             "url": f"https://www.youtube.com/watch?v={v['id']}"} for v in picked]
