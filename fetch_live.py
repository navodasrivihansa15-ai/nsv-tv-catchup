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
    return n or re.sub(r"[^a-z0-9]", "", name.lower())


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
            if "viulk" in line.lower():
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
                "weight": base_weight + (20 if is_sl else 0),
            })
            cur_meta = {}
            cur_headers = {}
    return entries


def probe_stream(url, headers):
    if "youtube.com" in url or "youtu.be" in url:
        return True, 9999
    req_headers = {"User-Agent": "Mozilla/5.0 (Linux; Android 9) AppleWebKit/537.36"}
    req_headers.update(headers or {})
    start = time.monotonic()
    try:
        req = urllib.request.Request(url, headers=req_headers)
        with urllib.request.urlopen(req, timeout=4.5) as resp:
            code = resp.getcode()
            chunk = resp.read(512).decode("utf-8", errors="ignore")
            latency_ms = int((time.monotonic() - start) * 1000)
            if code in (200, 206, 301, 302) and len(chunk) > 10:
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
            print(f"Loaded {len(parsed)} from {src['url']}")
        except Exception as e:
            print(f"Failed source {src['url']}: {e}")

    try:
        ch_api = json.loads(fetch_text(IPTV_ORG_CHANNELS_API, timeout=20))
        st_api = json.loads(fetch_text(IPTV_ORG_STREAMS_API, timeout=20))
        lk_channels = {c["id"]: c for c in ch_api if c.get("country") == "LK"}
        for s in st_api:
            cid = s.get("channel")
            surl = s.get("url", "")
            if cid in lk_channels and surl.startswith("http") and "viulk" not in surl.lower():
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
                    "weight": 115,
                })
    except Exception as e:
        print(f"iptv-org API warning: {e}")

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
                "candidates": {},
            }
        else:
            if not grouped[key]["logo"] and item["logo"]:
                grouped[key]["logo"] = item["logo"]
            if item["is_sl"]:
                grouped[key]["is_sl"] = True
                grouped[key]["group"] = "Sri Lanka"

        u = item["url"]
        if u not in grouped[key]["candidates"]:
            grouped[key]["candidates"][u] = {
                "url": u,
                "headers": item["headers"],
                "weight": item["weight"],
            }

    for sl_item in SL_ROSTER_FALLBACKS:
        key = normalize_name(sl_item["name"])
        if key not in grouped:
            grouped[key] = {
                "name": sl_item["name"],
                "tvg_id": key,
                "logo": sl_item["logo"],
                "group": "Sri Lanka",
                "is_sl": True,
                "candidates": {},
            }
        elif not grouped[key]["logo"] and sl_item["logo"]:
            grouped[key]["logo"] = sl_item["logo"]

        if sl_item["youtube_live"]:
            yt_u = sl_item["youtube_live"]
            grouped[key]["candidates"][yt_u] = {
                "url": yt_u,
                "headers": {},
                "weight": 10,
            }

    sl_keys = [k for k, v in grouped.items() if v["is_sl"]]
    other_keys = [k for k, v in grouped.items() if not v["is_sl"]][:250]
    active_keys = sl_keys + other_keys

    to_probe = {}
    for k in active_keys:
        for u, cobj in grouped[k]["candidates"].items():
            if u not in to_probe:
                to_probe[u] = cobj["headers"]

    probe_results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=24) as ex:
        fut_map = {ex.submit(probe_stream, u, h): u for u, h in to_probe.items()}
        for fut in concurrent.futures.as_completed(fut_map):
            u = fut_map[fut]
            probe_results[u] = fut.result()

    final_channels = []
    for k in active_keys:
        ch = grouped[k]
        ranked_servers = []
        for u, cobj in ch["candidates"].items():
            ok, lat = probe_results.get(u, (False, 99999))
            if ok or ch["is_sl"]:
                score = (10000 if ok else 0) + cobj["weight"] - min(lat // 50, 200)
                ranked_servers.append({
                    "url": u,
                    "headers": cobj["headers"],
                    "online": ok,
                    "latency_ms": lat,
                    "score": score,
                })

        ranked_servers.sort(key=lambda x: x["score"], reverse=True)
        top_3 = ranked_servers[:3]
        if not top_3:
            continue

        servers_payload = []
        for idx, srv in enumerate(top_3, start=1):
            label = "Server 1 (Primary)" if idx == 1 else f"Server {idx} (Standby {idx - 1})"
            servers_payload.append({
                "rank": idx,
                "label": label,
                "url": srv["url"],
                "headers": srv["headers"],
                "online": srv["online"],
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
