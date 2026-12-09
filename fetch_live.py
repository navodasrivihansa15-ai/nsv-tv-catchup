import concurrent.futures
import json
import re
import time
import urllib.request
from datetime import datetime, timezone

# Strictly NO viulk / zero links
M3U_SOURCES = [
    {"url": "https://iptv-org.github.io/iptv/countries/lk.m3u", "country_hint": "LK", "weight": 100},
    {"url": "https://iptv-org.github.io/iptv/languages/sin.m3u", "country_hint": "LK", "weight": 95},
    {"url": "https://iptv-org.github.io/iptv/languages/tam.m3u", "country_hint": "LK", "weight": 85},
    {"url": "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8", "country_hint": "GLOBAL", "weight": 70},
    {"url": "https://iptv-org.github.io/iptv/categories/sports.m3u", "country_hint": "GLOBAL", "weight": 65},
    {"url": "https://iptv-org.github.io/iptv/categories/news.m3u", "country_hint": "GLOBAL", "weight": 65},
    {"url": "https://iptv-org.github.io/iptv/categories/movies.m3u", "country_hint": "GLOBAL", "weight": 65},
]

IPTV_ORG_CHANNELS_API = "https://iptv-org.github.io/api/channels.json"
IPTV_ORG_STREAMS_API = "https://iptv-org.github.io/api/streams.json"

SL_KEYWORDS = [
    "derana", "hiru", "sirasa", "shakthi", "tv1", "tv 1", "swarnavahini",
    "itn", "rupavahini", "siyatha", "supreme", "tnl", "nethra", "shraddha",
    "buddhist", "rangiri", "dan tv", "vasantham", "channel eye", "eye",
    "didula", "ridee", "ex tv", "extv", "sri lanka", "lanka", "monara",
    "art tv", "hari tv", "charana", "jaya tv", "verbum", "star tamil",
]

# Guaranteed SL Channel Roster + Official Live Standby Fallbacks (Server 3)
SL_ROSTER_FALLBACKS = [
    {"name": "TV Derana", "logo": "", "youtube_live": "https://www.youtube.com/@TVDeranaOfficial/live"},
    {"name": "Ada Derana 24", "logo": "", "youtube_live": "https://www.youtube.com/@AdaDeranaNews/live"},
    {"name": "Hiru TV", "logo": "", "youtube_live": "https://www.youtube.com/@HiruTVOfficial/live"},
    {"name": "Hiru News", "logo": "", "youtube_live": "https://www.youtube.com/@HiruNewsOfficial/live"},
    {"name": "Sirasa TV", "logo": "", "youtube_live": "https://www.youtube.com/@SirasaOfficial/live"},
    {"name": "Swarnavahini", "logo": "", "youtube_live": "https://www.youtube.com/@swarnavahinitv/live"},
    {"name": "ITN Sri Lanka", "logo": "", "youtube_live": "https://www.youtube.com/@ITNSriLanka/live"},
    {"name": "Rupavahini", "logo": "", "youtube_live": "https://www.youtube.com/@srilankarupavahinitv/live"},
    {"name": "Siyatha TV", "logo": "", "youtube_live": "https://www.youtube.com/@siyathatvofficial/live"},
    {"name": "TV 1", "logo": "", "youtube_live": ""},
    {"name": "Shakthi TV", "logo": "", "youtube_live": ""},
    {"name": "Supreme TV", "logo": "", "youtube_live": ""},
    {"name": "Nethra TV", "logo": "", "youtube_live": ""},
    {"name": "Vasantham TV", "logo": "", "youtube_live": ""},
    {"name": "Channel Eye", "logo": "", "youtube_live": ""},
    {"name": "Shraddha TV", "logo": "", "youtube_live": "https://www.youtube.com/@shraddhatv/live"},
    {"name": "The Buddhist", "logo": "", "youtube_live": ""},
    {"name": "Rangiri Sri Lanka", "logo": "", "youtube_live": ""},
    {"name": "TNL TV", "logo": "", "youtube_live": ""},
    {"name": "EX TV", "logo": "", "youtube_live": ""},
    {"name": "Didula TV", "logo": "", "youtube_live": ""},
    {"name": "Ridee TV", "logo": "", "youtube_live": ""},
]


def fetch_text(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 NSV-TV-Bot/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def normalize_name(name):
    n = name.lower().strip()
    n = re.sub(r"\[.*?\]|\(.*?\)", "", n)
    n = re.sub(r"\b(hd|fhd|sd|4k|1080p|720p|live|tv|channel|sri lanka|lk)\b", "", n)
    n = re.sub(r"[^a-z0-9]", "", n)
    return n or re.sub(r"[^a-z
