import json
import os
import urllib.request


def _safe_uri(url: str, fallback: str) -> str:
    if url and (url.startswith("https://") or url.startswith("http://")):
        return url
    return fallback


def _get_target_ids() -> list[str]:
    raw_ids = []
    for env_key in ("LINE_TARGET_IDS", "LINE_USER_ID", "LINE_GROUP_ID"):
        val = os.environ.get(env_key, "").strip()
        if val:
            raw_ids.extend(x.strip() for x in val.replace(";", ",").split(",") if x.strip())
    # Deduplicate while preserving order
    seen = set()
    targets = []
    for tid in raw_ids:
        if tid not in seen:
            seen.add(tid)
            targets.append(tid)
    return targets


def send_line_flex(
    *,
    headline: str,
    updated_at_display: str,
    report_url: str,
    new_items: list[dict],
    urgent_deadlines: list[dict],
) -> tuple[bool, str]:
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    targets = _get_target_ids()
    if not token or not targets:
        return False, "Skipped LINE push: LINE_CHANNEL_ACCESS_TOKEN or target IDs not set."

    fallback_url = report_url if report_url.startswith("http") else "https://exam.nycu.edu.tw/ma-me.html"

    body_contents = []

    if urgent_deadlines:
        body_contents.append(
            {
                "type": "text",
                "text": "⏰ 近期重要期限提醒",
                "weight": "bold",
                "size": "sm",
                "color": "#DC2626",
                "margin": "sm",
            }
        )
        for d in urgent_deadlines[:4]:
            dl = d["days_left"]
            dtype = d.get("date_type", "open")
            imp = "🔴最高重要" if d.get("importance") == "critical" else "🟠重要"
            if dtype == "open":
                when = "今天起開放" if dl == 0 else f"{dl}天後開始開放(非截止)"
            elif dtype == "deadline":
                when = "⚠️今天截止！" if dl == 0 else f"⚠️截止倒數{dl}天"
            elif dtype == "window":
                when = "🚨今天起限期確認" if dl == 0 else f"🚨{dl}天後限期確認"
            else:
                when = "✍️今天筆試" if dl == 0 else f"✍️筆試倒數{dl}天"
            body_contents.append(
                {
                    "type": "box",
                    "layout": "vertical",
                    "margin": "sm",
                    "paddingAll": "8px",
                    "backgroundColor": "#FEF2F2" if d.get("importance") == "critical" else "#FFFBEB",
                    "cornerRadius": "8px",
                    "action": {"type": "uri", "uri": _safe_uri(d.get("url", ""), fallback_url)},
                    "contents": [
                        {
                            "type": "text",
                            "text": f"{imp}｜{d['school_name']}・{when}",
                            "size": "xs",
                            "weight": "bold",
                            "color": "#B91C1C" if d.get("importance") == "critical" else "#B45309",
                        },
                        {
                            "type": "text",
                            "text": d["title"][:60],
                            "size": "sm",
                            "wrap": True,
                            "color": "#111827",
                            "margin": "xs",
                        },
                    ],
                }
            )

    if new_items:
        body_contents.append(
            {
                "type": "text",
                "text": f"📢 最新官方公告（共 {len(new_items)} 則）",
                "weight": "bold",
                "size": "sm",
                "color": "#1D4ED8",
                "margin": "md",
            }
        )
        for it in sorted(new_items, key=lambda x: x["priority"])[:5]:
            body_contents.append(
                {
                    "type": "box",
                    "layout": "vertical",
                    "margin": "sm",
                    "paddingAll": "8px",
                    "backgroundColor": "#F8FAFC",
                    "cornerRadius": "8px",
                    "action": {"type": "uri", "uri": _safe_uri(it.get("url", ""), fallback_url)},
                    "contents": [
                        {
                            "type": "text",
                            "text": f"[{it['school_name']}] {it['badge']}",
                            "size": "xs",
                            "weight": "bold",
                            "color": "#2563EB",
                        },
                        {
                            "type": "text",
                            "text": it["title"][:70],
                            "size": "sm",
                            "wrap": True,
                            "color": "#111827",
                            "margin": "xs",
                        },
                    ],
                }
            )
        if len(new_items) > 5:
            body_contents.append(
                {
                    "type": "text",
                    "text": f"…其餘 {len(new_items) - 5} 則請點下方按鈕查看完整網頁",
                    "size": "xs",
                    "color": "#64748B",
                    "margin": "sm",
                }
            )

    if not body_contents:
        body_contents.append(
            {
                "type": "text",
                "text": "本次巡檢 6 所學校皆無新增公告或急迫期限。",
                "size": "sm",
                "wrap": True,
                "color": "#334155",
            }
        )

    flex_bubble = {
        "type": "bubble",
        "size": "mega",
        "header": {
            "type": "box",
            "layout": "vertical",
            "backgroundColor": "#0F172A",
            "paddingAll": "16px",
            "contents": [
                {
                    "type": "text",
                    "text": "116 資工所六校考情追蹤",
                    "color": "#38BDF8",
                    "size": "xs",
                    "weight": "bold",
                },
                {
                    "type": "text",
                    "text": headline,
                    "color": "#FFFFFF",
                    "size": "md",
                    "weight": "bold",
                    "wrap": True,
                    "margin": "xs",
                },
                {
                    "type": "text",
                    "text": f"更新時間：{updated_at_display}",
                    "color": "#94A3B8",
                    "size": "xxs",
                    "margin": "xs",
                },
            ],
        },
        "body": {
            "type": "box",
            "layout": "vertical",
            "spacing": "xs",
            "contents": body_contents,
        },
        "footer": {
            "type": "box",
            "layout": "vertical",
            "contents": [
                {
                    "type": "button",
                    "style": "primary",
                    "color": "#2563EB",
                    "height": "sm",
                    "action": {
                        "type": "uri",
                        "label": "查看完整詳細資訊 ↗",
                        "uri": fallback_url,
                    },
                }
            ],
        },
    }

    base_url = fallback_url.rstrip("/")
    flex_bubble["footer"]["contents"].append(
        {
            "type": "box",
            "layout": "horizontal",
            "spacing": "sm",
            "margin": "sm",
            "contents": [
                {
                    "type": "button",
                    "style": "secondary",
                    "height": "sm",
                    "action": {"type": "uri", "label": "📊 報考人數表", "uri": f"{base_url}/stats.html"},
                },
                {
                    "type": "button",
                    "style": "secondary",
                    "height": "sm",
                    "action": {"type": "uri", "label": "🔗 准考證入口", "uri": f"{base_url}/links.html"},
                },
            ],
        }
    )

    results = []
    all_ok = True
    for tid in targets:
        payload = {
            "to": tid,
            "messages": [
                {
                    "type": "flex",
                    "altText": headline[:380],
                    "contents": flex_bubble,
                }
            ],
        }
        req = urllib.request.Request(
            "https://api.line.me/v2/bot/message/push",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                results.append(f"{tid[:6]}...:HTTP {resp.status}")
        except Exception as exc:
            all_ok = False
            results.append(f"{tid[:6]}...:ERR({exc})")

    return all_ok, "LINE push results -> " + ", ".join(results)
