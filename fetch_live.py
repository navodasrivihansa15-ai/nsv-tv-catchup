import concurrent.futures
import json
import re
import time
import urllib.request
from datetime import datetime, timezone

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

# Used ONLY when 0 working IPTV streams exist for a Sri Lankan channel
SL_YT_FALLBACKS = [
    {"name": "TV Derana", "youtube_live": "https://www.youtube.com/@TVDeranaOfficial/live"},
    {"name": "Ada Derana 24", "youtube_live": "https://www.youtube.com/@AdaDeranaNews/live"},
    {"name": "Hiru TV", "youtube_live": "https://www.youtube.com/@HiruTVOfficial/live"},
    {"name": "Hiru News", "youtube_live": "https://www.youtube.com/@HiruNewsOfficial/live"},
    {"name": "Sirasa TV", "youtube_live": "https://www.youtube.com/@SirasaOfficial/live"},
    {"name": "Swarnavahini", "youtube_live": "https://www.youtube.com/@swarnavahinitv/live"},
    {"name": "ITN Sri Lanka", "youtube_live": "https://www.youtube.com/@ITNSriLanka/live"},
    {"name": "Rupavahini", "youtube_live": "https://www.youtube.com/@srilankarupavahinitv/live"},
    {"name": "Siyatha TV", "youtube_live": "https://www.youtube.com/@siyathatvofficial/live"},
    {"name": "Shraddha TV", "youtube_live": "https://www.youtube.com/@shraddhatv/live"},
]


def fetch_text(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 NSV-TV-Bot/3.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def normalize_name(name):
    n = name.lower().strip()
    n = re.sub(r"\[.*?\]|\(.*?\)", "", n)
    n = re.sub(r"\b(hd|fhd|sd|4k|1080p|720p|live|tv|channel|sri lanka|lk)\b", "", n)
    clean = "".join(ch for ch in n if ch.isalnum())
    return clean if clean else "".join(ch for ch in name.lower() if ch.isalnum())


def is_sri_lankan(name, group, country_hint):
    if country_hint == "LK":
        return True
    combined = f"{name} {group}".lower()
    return any(kw in combined for kw in SL_KEYWORDS)


def parse_m3u(content, country_hint, base_weight):
    entries = []
    lines = [l.strip() for l in content.splitlines() if l.strip()]
    cur_meta = {}
    cur_headers = {}

    for line in lines:
        if line.startswith("#EXTINF:"):
            cur_meta = {}
            cur_headers = {}
            tvg_id = re.search(r'tvg-id="([^"]*)"', line)
            tvg_logo = re.search(r'tvg-logo="([^"]*)"', line)
            group_title = re.search(r'group-title="([^"]*)"', line)
            name_part = line.split(",")[-1].strip()
            cur_meta = {
                "tvg_id": tvg_id.group(1).strip() if tvg_id else "",
                "logo": tvg_logo.group(1).strip() if tvg_logo else "",
                "group": group_title.group(1).strip() if group_title else "General",
                "name": name_part or "Unknown Channel",
            }
        elif line.startswith("#EXTVLCOPT:"):
            opt = line[len("#EXTVLCOPT:"):]
            if opt.lower().startswith("http-referrer="):
                cur_headers["Referer"] = opt.split("=", 1)[1].strip()
            elif opt.lower().startswith("http-user-agent="):
                cur_headers["User-Agent"] = opt.split("=", 1)[1].strip()
        elif not line.startswith("#") and line.startswith("http"):
            low = line.lower()
            if "viulk" in low or "youtube.com" in low or "youtu.be" in low:
                continue
            name = cur_meta.get("name", "Unknown")
            group = cur_meta.get("group", "General")
            is_sl = is_sri_lankan(name, group, country_hint)
            final_group = "Sri Lanka" if is_sl else (group if group else "Global")
            entries.append({
                "name": name,
                "tvg_id": cur_meta.get("tvg_id", ""),
                "logo": cur_meta.get("logo", ""),
                "group": final_group,
                "is_sl": is_sl,
                "url": line,
                "headers": cur_headers.copy(),
                "weight": base_weight,
            })
            cur_meta = {}
            cur_headers = {}
    return entries


def probe_iptv_stream(url, headers):
    req_headers = {"User-Agent": "Mozilla/5.0 (Linux; Android 9) AppleWebKit/537.36"}
    req_headers.update(headers or {})
    start = time.monotonic()
    try:
        req = urllib.request.Request(url, headers=req_headers)
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            code = resp.getcode()
            chunk = resp.read(1024).decode("utf-8", errors="ignore")
            latency_ms = int((time.monotonic() - start) * 1000)
            if code in (200, 206):
                # Prefer real HLS manifests or valid stream payloads
                is_hls = "#EXTM3U" in chunk or ".m3u8" in url.lower()
                if is_hls or len(chunk) > 64:
                    return True, latency_ms
    except Exception:
        pass
    return False, 99999


def main():
    raw_entries = []

    for src in M3U_SOURCES:
        try:
            txt = fetch_text(src["url"], timeout=15)
            parsed = parse_m3u(txt, src["country_hint"], src["weight"])
            raw_entries.extend(parsed)
        except Exception as e:
            print(f"Source warning {src['url']}: {e}")

    try:
        ch_api = json.loads(fetch_text(IPTV_ORG_CHANNELS_API, timeout=20))
        st_api = json.loads(fetch_text(IPTV_ORG_STREAMS_API, timeout=20))
        lk_channels = {c["id"]: c for c in ch_api if c.get("country") == "LK"}
        for s in st_api:
            cid = s.get("channel")
            surl = s.get("url", "")
            low = surl.lower()
            if cid in lk_channels and surl.startswith("http") and "viulk" not in low and "youtube" not in low:
                cinfo = lk_channels[cid]
                hdrs = {}
                if s.get("referrer"):
                    hdrs["Referer"] = s["referrer"]
                if s.get("user_agent"):
                    hdrs["User-Agent"] = s["user_agent"]
                raw_entries.append({
                    "name": cinfo.get("name", cid),
                    "tvg_id": cid,
                    "logo": cinfo.get("logo", ""),
                    "group": "Sri Lanka",
                    "is_sl": True,
                    "url": surl,
                    "headers": hdrs,
                    "weight": 110,
                })
    except Exception as e:
        print(f"API warning: {e}")

    grouped = {}
    for item in raw_entries:
        key = normalize_name(item["name"])
        if not key:
            continue
        if key not in grouped:
            grouped[key] = {
                "name": item["name"],
                "tvg_id": item["tvg_id"],
                "logo": item["logo"],
                "group": item["group"],
                "is_sl": item["is_sl"],
                "iptv_candidates": {},
                "yt_fallback": "",
            }
        else:
            if not grouped[key]["logo"] and item["logo"]:
                grouped[key]["logo"] = item["logo"]
            if item["is_sl"]:
                grouped[key]["is_sl"] = True
                grouped[key]["group"] = "Sri Lanka"

        u = item["url"]
        if u not in grouped[key]["iptv_candidates"]:
            grouped[key]["iptv_candidates"][u] = {"url": u, "headers": item["headers"]}

    # Register YouTube fallback separately (NOT mixed into iptv_candidates)
    for fb in SL_YT_FALLBACKS:
        key = normalize_name(fb["name"])
        if key not in grouped:
            grouped[key] = {
                "name": fb["name"],
                "tvg_id": key,
                "logo": "",
                "group": "Sri Lanka",
                "is_sl": True,
                "iptv_candidates": {},
                "yt_fallback": fb["youtube_live"],
            }
        else:
            grouped[key]["yt_fallback"] = fb["youtube_live"]

    sl_keys = [k for k, v in grouped.items() if v["is_sl"]]
    other_keys = [k for k, v in grouped.items() if not v["is_sl"]][:250]
    active_keys = sl_keys + other_keys

    # Probe ONLY IPTV links in parallel
    to_probe = {}
    for k in active_keys:
        for u, cobj in grouped[k]["iptv_candidates"].items():
            if u not in to_probe:
                to_probe[u] = cobj["headers"]

    probe_results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=28) as ex:
        fut_map = {ex.submit(probe_iptv_stream, u, h): u for u, h in to_probe.items()}
        for fut in concurrent.futures.as_completed(fut_map):
            probe_results[fut_map[fut]] = fut.result()

    final_channels = []
    for k in active_keys:
        ch = grouped[k]
        live_iptv = []
        for u, cobj in ch["iptv_candidates"].items():
            ok, lat = probe_results.get(u, (False, 99999))
            if ok:
                live_iptv.append({
                    "url": u,
                    "headers": cobj["headers"],
                    "latency_ms": lat,
                    "type": "iptv",
                })

        # Sort strictly by lowest latency (fastest server first for minimal buffering)
        live_iptv.sort(key=lambda x: x["latency_ms"])
        top_servers = live_iptv[:3]

        # STRICT RULE: Attach YouTube fallback ONLY if ALL IPTV links are dead
        if not top_servers and ch["yt_fallback"]:
            top_servers = [{
                "url": ch["yt_fallback"],
                "headers": {},
                "latency_ms": 0,
                "type": "youtube_fallback",
            }]

        if not top_servers:
            continue

        servers_payload = []
        for idx, srv in enumerate(top_servers, start=1):
            if srv["type"] == "youtube_fallback":
                label = "YouTube Live (IPTV Offline Fallback)"
            else:
                label = "IPTV Server 1 (Fastest)" if idx == 1 else f"IPTV Server {idx} (Standby)"
            servers_payload.append({
                "rank": idx,
                "label": label,
                "type": srv["type"],
                "url": srv["url"],
                "headers": srv["headers"],
                "latency_ms": srv["latency_ms"],
            })

        final_channels.append({
            "id": k,
            "name": ch["name"],
            "tvg_id": ch["tvg_id"],
            "logo": ch["logo"],
            "group": "Sri Lanka" if ch["is_sl"] else ch["group"],
            "is_sl": ch["is_sl"],
            "servers": servers_payload,
        })

    final_channels.sort(key=lambda x: (0 if x["is_sl"] else 1, x["name"].lower()))

    output = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_channels": len(final_channels),
        "sl_channels_count": sum(1 for c in final_channels if c["is_sl"]),
        "channels": final_channels,
    }

    with open("live_channels.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Saved live_channels.json: {output['sl_channels_count']} SL + {output['total_channels'] - output['sl_channels_count']} Global")


if __name__ == "__main__":
    main()
