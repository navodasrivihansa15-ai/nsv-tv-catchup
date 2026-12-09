import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

API_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()
if not API_KEY:
    raise SystemExit("ERROR: YOUTUBE_API_KEY secret is missing!")

# Verified official YouTube handles for major Sri Lankan TV channels
CHANNELS = [
    {"name": "TV Derana", "handle": "@TVDeranaOfficial", "default_cat": "Programs"},
    {"name": "TV Derana", "handle": "@AdaDeranaNews", "default_cat": "News"},
    {"name": "Hiru TV", "handle": "@HiruTVOfficial", "default_cat": "Programs"},
    {"name": "Hiru TV", "handle": "@HiruNewsOfficial", "default_cat": "News"},
    {"name": "Sirasa TV", "handle": "@SirasaOfficial", "default_cat": "Programs"},
    {"name": "Swarnavahini", "handle": "@swarnavahinitv", "default_cat": "Programs"},
    {"name": "Swarnavahini", "handle": "@swarnavahininewsofficial", "default_cat": "News"},
    {"name": "ITN Sri Lanka", "handle": "@ITNSriLanka", "default_cat": "Programs"},
    {"name": "Rupavahini", "handle": "@srilankarupavahinitv", "default_cat": "Programs"},
    {"name": "Siyatha TV", "handle": "@siyathatvofficial", "default_cat": "Programs"},
    {"name": "Shraddha TV", "handle": "@shraddhatv", "default_cat": "Programs"},
]

HOURS_WINDOW = 72
MIN_DURATION_SECONDS = 180  # Skip Shorts & promos under 3 minutes


def api_get(endpoint, params):
    params["key"] = API_KEY
    url = f"https://www.googleapis.com/youtube/v3/{endpoint}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "NSV-TV-Catchup-Bot/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_duration_seconds(iso_dur):
    match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_dur or "")
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def format_duration(total_seconds):
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def categorize_video(title, default_cat):
    t = title.lower()
    news_kw = ["news", "පුවත්", "ප්‍රවෘත්ති", "bulletin", "headline", "ada derana", "hiru news"]
    drama_kw = ["episode", "ep ", "ep.", "teledrama", "කොටස", "ටෙලිනාට්‍ය", "drama"]
    if default_cat == "News" or any(k in t for k in news_kw):
        return "News"
    if any(k in t for k in drama_kw):
        return "Teledramas"
    return "Programs"


def main():
    cutoff = datetime.now(timezone.utc) - timedelta(hours=HOURS_WINDOW)
    grouped = {}
    seen_ids = set()

    for ch in CHANNELS:
        ch_name = ch["name"]
        handle = ch["handle"]
        default_cat = ch["default_cat"]
        try:
            ch_data = api_get("channels", {"part": "contentDetails", "forHandle": handle})
            items = ch_data.get("items", [])
            if not items:
                print(f"Skipping {handle}: channel not found")
                continue
            uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]

            pl_data = api_get("playlistItems", {
                "part": "snippet",
                "playlistId": uploads_id,
                "maxResults": 30,
            })

            recent_ids = []
            for item in pl_data.get("items", []):
                snippet = item.get("snippet", {})
                vid = snippet.get("resourceId", {}).get("videoId")
                pub_str = snippet.get("publishedAt")
                if not vid or not pub_str or vid in seen_ids:
                    continue
                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                if pub_dt >= cutoff:
                    recent_ids.append(vid)

            if not recent_ids:
                continue

            # Fetch durations in one batch call
            vid_data = api_get("videos", {
                "part": "snippet,contentDetails",
                "id": ",".join(recent_ids[:50]),
            })

            for v in vid_data.get("items", []):
                vid = v["id"]
                if vid in seen_ids:
                    continue
                dur_sec = parse_duration_seconds(v.get("contentDetails", {}).get("duration", ""))
                if dur_sec < MIN_DURATION_SECONDS:
                    continue

                snippet = v.get("snippet", {})
                title = snippet.get("title", "").strip()
                thumbs = snippet.get("thumbnails", {})
                thumb_url = (
                    thumbs.get("high", {}).get("url")
                    or thumbs.get("medium", {}).get("url")
                    or thumbs.get("default", {}).get("url")
                    or ""
                )

                entry = {
                    "video_id": vid,
                    "title": title,
                    "channel": ch_name,
                    "category": categorize_video(title, default_cat),
                    "published_at": snippet.get("publishedAt", ""),
                    "duration_sec": dur_sec,
                    "duration_text": format_duration(dur_sec),
                    "thumbnail": thumb_url,
                    "youtube_url": f"https://www.youtube.com/watch?v={vid}",
                }

                grouped.setdefault(ch_name, []).append(entry)
                seen_ids.add(vid)
                
            print(f"OK: {handle} -> {ch_name}")
        except Exception as e:
            print(f"Error fetching {handle}: {e}")

    # Sort each channel's videos newest first
    for ch_name in grouped:
        grouped[ch_name].sort(key=lambda x: x["published_at"], reverse=True)

    output = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "window_hours": HOURS_WINDOW,
        "total_videos": sum(len(v) for v in grouped.values()),
        "channels": grouped,
    }

    with open("catchup.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Saved catchup.json with {output['total_videos']} videos across {len(grouped)} channels.")


if __name__ == "__main__":
    main()
