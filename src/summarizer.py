import json
import os
import urllib.request

ACTION_RULES = [
    ("印准考證", "🔴 最高重要｜印准考證", 0, ["准考證", "應考證"]),
    ("資格確認", "🔴 最高重要｜影響資格", 0, ["補件", "退件", "相片", "審核", "資格", "上網確認", "報到", "意願登記", "驗證", "逾期"]),
    ("重要異動", "🔴 最高重要｜試務異動", 0, ["更正", "異動", "延期", "延長", "調整", "補救", "試場規則"]),
    ("考場座位", "🟠 重要｜考場座位", 2, ["考場", "試場", "座位", "試務", "應考須知", "交通"]),
    ("放榜成績", "🟠 重要｜放榜成績", 1, ["放榜", "榜單", "錄取", "備取", "遞補", "成績", "複查"]),
    ("招生資訊", "🔵 一般｜招生公告", 3, ["簡章", "報名人數", "名額", "公告", "考試", "碩士"]),
]


def classify_item(title: str) -> tuple[str, str, int]:
    """Return (category_key, badge_label, priority_rank)."""
    for key, badge, prio, kws in ACTION_RULES:
        if any(k in title for k in kws):
            return key, badge, prio
    return "招生資訊", "📢 招生公告", 3


def enrich_item(item: dict, highlight_keywords: dict | None = None) -> dict:
    cat, badge, prio = classify_item(item["title"])
    item = dict(item)
    item["category"] = cat
    item["badge"] = badge
    item["priority"] = prio
    kws = (highlight_keywords or {}).get(item["school_id"], [])
    if any(k in item["title"] for k in kws):
        item["group_match"] = True
        item["priority"] = max(0, prio - 1)
        item["badge"] = f"🎯 {badge}"
    else:
        item["group_match"] = False
    item["action_hint"] = _default_action_hint(cat, item["school_name"])
    return item


def _default_action_hint(category: str, school_name: str) -> str:
    hints = {
        "印准考證": f"請至{school_name}報名系統下載列印准考證並核對考場與基本資料。",
        "上網確認": f"需上網確認或辦理手續，請點入查看{school_name}截止時間與操作步驟。",
        "考場座位": f"考場或試務資訊已更新，請確認{school_name}試場大樓與交通路線。",
        "放榜成績": f"{school_name}榜單/成績相關公告，請確認查榜及後續報到/遞補期限。",
        "重要異動": f"{school_name}有簡章或時程異動，請務必點開確認是否影響應考。",
        "招生資訊": f"{school_name}發布新招生訊息，可點擊連結檢視詳細內容。",
    }
    return hints.get(category, "請點擊連結檢視詳細內容。")


def _call_gemini_summary(new_items: list[dict], urgent_deadlines: list[dict]) -> dict | None:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    payload_items = [
        {"school": x["school_name"], "category": x["category"], "title": x["title"], "date": x.get("date", "")}
        for x in new_items[:12]
    ]
    payload_deadlines = [
        {"school": d["school_name"], "days_left": d["days_left"], "date": d["date"], "title": d["title"]}
        for d in urgent_deadlines[:8]
    ]

    prompt = (
        "你是協助台灣資工所考生追蹤考情的秘書。請根據以下新公告與近期到期日程，"
        "產出 JSON（不要包含 markdown code fence）：\n"
        '{"headline": "35字以內的通知標題大綱，開頭加📌，重點突出要印准考證/上網確認/放榜/新公告的學校", '
        '"summary": "80字以內的精簡通知內文，條列最需要立刻注意的行動"}\n\n'
        f"近期到期日程：{json.dumps(payload_deadlines, ensure_ascii=False)}\n"
        f"最新公告：{json.dumps(payload_items, ensure_ascii=False)}"
    )

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.5-flash:generateContent?key={api_key}"
    )
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
        }
    ).encode("utf-8")

    try:
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        return json.loads(text)
    except Exception:
        return None


def _format_deadline_phrase(d: dict) -> str:
    dl = d["days_left"]
    dtype = d.get("date_type", "open")
    if dtype == "open":
        when = "今天起開放" if dl == 0 else ("明天起開放" if dl == 1 else f"{dl}天後開放")
        return f"{d['school_name']}{when}{d['category']}"
    if dtype == "deadline":
        when = "今天截止！" if dl == 0 else ("明天截止！" if dl == 1 else f"{dl}天後截止")
        return f"{d['school_name']}{when}{d['category']}"
    if dtype == "window":
        when = "今天起必確認" if dl == 0 else ("明天起必確認" if dl == 1 else f"{dl}天後必確認")
        return f"{d['school_name']}{when}{d['category']}"
    when = "今天筆試" if dl == 0 else ("明天筆試" if dl == 1 else f"{dl}天後筆試")
    return f"{d['school_name']}{when}"


def build_digest_summary(new_items: list[dict], urgent_deadlines: list[dict]) -> tuple[str, str]:
    """Return (headline_title, short_body_text) for notifications."""
    if not new_items and not urgent_deadlines:
        return (
            "📋 [資工所追蹤] 6 校目前無新增異動",
            "本次巡檢交大、成大、政大、中央、中興、中山資工所，無新公告或近期提醒。",
        )

    ai_res = _call_gemini_summary(new_items, urgent_deadlines)
    if ai_res and ai_res.get("headline") and ai_res.get("summary"):
        return ai_res["headline"][:60], ai_res["summary"][:200]

    # Sort critical (qualification-affecting) deadlines first
    imp_rank = {"critical": 0, "high": 1, "normal": 2}
    sorted_dl = sorted(urgent_deadlines, key=lambda d: (imp_rank.get(d.get("importance", "normal"), 2), d["days_left"]))

    parts = []
    for d in sorted_dl[:2]:
        parts.append(_format_deadline_phrase(d))

    if new_items:
        sorted_new = sorted(new_items, key=lambda x: x["priority"])
        schools = []
        for it in sorted_new:
            if it["school_name"] not in schools:
                schools.append(it["school_name"])
        top = sorted_new[0]
        if len(new_items) == 1:
            parts.append(f"{top['school_name']}{top['category']}新公告")
        else:
            school_str = "、".join(schools[:3]) + ("等" if len(schools) > 3 else "")
            parts.append(f"{school_str}共{len(new_items)}則新公告")

    has_critical = any(d.get("importance") == "critical" for d in sorted_dl) or any(
        x.get("priority", 3) == 0 for x in new_items
    )
    prefix = "🔴 [重要｜資工所] " if has_critical else "📌 [資工所] "
    headline = prefix + "｜".join(parts)
    if len(headline) > 58:
        headline = headline[:55] + "..."

    lines = []
    for d in sorted_dl[:3]:
        imp = "🔴最高重要" if d.get("importance") == "critical" else "🟠重要"
        lines.append(f"• [{imp}｜{_format_deadline_phrase(d)}] {d['title'][:36]}")
    for it in sorted(new_items, key=lambda x: x["priority"])[:4]:
        lines.append(f"• [{it['school_name']}｜{it['category']}] {it['title'][:36]}")
    if len(new_items) > 4:
        lines.append(f"…還有 {len(new_items) - 4} 則，點擊查看完整詳細資訊")

    return headline, "\n".join(lines)
