import html
import json
from datetime import datetime, timedelta
from pathlib import Path


def _esc(val: str) -> str:
    return html.escape(val or "", quote=True)


def _ics_escape(val: str) -> str:
    return (
        (val or "")
        .replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


def build_ics_calendar(docs_dir: Path, milestones: list[dict], my_groups: dict) -> Path:
    """Generate a standard RFC 5545 .ics calendar file for Google/Apple/Outlook Calendar."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//CS Grad Tracker//116 Master Exam Calendar//ZH-TW",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:116 資工所六校考試入學行事曆",
        "X-WR-TIMEZONE:Asia/Taipei",
    ]
    groups_map = (my_groups or {}).get("groups_by_school", {})
    dtstamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")

    for m in milestones:
        start_d = datetime.strptime(m["date"], "%Y-%m-%d")
        t_str = m.get("time", "")
        end_d_str = m.get("end_date")
        school_groups = "、".join(groups_map.get(m["school_id"], []))
        summary = f"[{m['school_name']}｜{m['category']}] {m['title']}"
        desc_parts = [m.get("note", "")]
        if school_groups:
            desc_parts.append(f"報考組別：{school_groups}")
        if m.get("url"):
            desc_parts.append(f"官方連結：{m['url']}")
        description = "\n".join(p for p in desc_parts if p)

        lines.append("BEGIN:VEVENT")
        lines.append(f"UID:{m['id']}@cs-grad-tracker-116")
        lines.append(f"DTSTAMP:{dtstamp}")

        if end_d_str:
            # Multi-day event -> all-day spanning event
            end_d = datetime.strptime(end_d_str, "%Y-%m-%d") + timedelta(days=1)
            lines.append(f"DTSTART;VALUE=DATE:{start_d.strftime('%Y%m%d')}")
            lines.append(f"DTEND;VALUE=DATE:{end_d.strftime('%Y%m%d')}")
        elif t_str and ":" in t_str:
            hh, mm = t_str.split(":", 1)
            dt_start = start_d.replace(hour=int(hh), minute=int(mm))
            dt_end = dt_start + timedelta(hours=1)
            lines.append(f"DTSTART;TZID=Asia/Taipei:{dt_start.strftime('%Y%m%dT%H%M%S')}")
            lines.append(f"DTEND;TZID=Asia/Taipei:{dt_end.strftime('%Y%m%dT%H%M%S')}")
        else:
            end_d = start_d + timedelta(days=1)
            lines.append(f"DTSTART;VALUE=DATE:{start_d.strftime('%Y%m%d')}")
            lines.append(f"DTEND;VALUE=DATE:{end_d.strftime('%Y%m%d')}")

        lines.append(f"SUMMARY:{_ics_escape(summary)}")
        lines.append(f"DESCRIPTION:{_ics_escape(description)}")
        if m.get("url"):
            lines.append(f"URL:{m['url']}")

        # 1 day before reminder
        lines.extend(
            [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"DESCRIPTION:明天提醒：{_ics_escape(summary)}",
                "TRIGGER:-P1D",
                "END:VALARM",
            ]
        )
        # 2 hours before reminder
        lines.extend(
            [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"DESCRIPTION:即將開始：{_ics_escape(summary)}",
                "TRIGGER:-PT2H",
                "END:VALARM",
            ]
        )
        lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")
    ics_path = docs_dir / "116_cs_exam_calendar.ics"
    ics_path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return ics_path


def build_report(
    docs_dir: Path,
    *,
    notification_id: str,
    updated_at_display: str,
    updated_at_iso: str,
    headline: str,
    summary_body: str,
    has_updates: bool,
    report_url: str,
    schools: list[dict],
    my_groups: dict,
    new_items: list[dict],
    urgent_deadlines: list[dict],
    upcoming_deadlines: list[dict],
    all_milestones: list[dict],
    all_items: list[dict],
    errors: list[str],
) -> None:
    docs_dir.mkdir(parents=True, exist_ok=True)
    build_ics_calendar(docs_dir, all_milestones, my_groups)

    # 1. Write machine-readable JSON for Windows native desktop notifier
    latest_payload = {
        "notification_id": notification_id,
        "updated_at": updated_at_iso,
        "updated_at_display": updated_at_display,
        "has_updates": has_updates,
        "headline": headline,
        "summary_body": summary_body,
        "report_url": report_url,
        "new_count": len(new_items),
        "urgent_deadline_count": len(urgent_deadlines),
        "new_items": [
            {
                "school": x["school_name"],
                "badge": x["badge"],
                "title": x["title"],
                "url": x["url"],
                "date": x.get("date", ""),
                "action_hint": x.get("action_hint", ""),
            }
            for x in new_items[:15]
        ],
        "urgent_deadlines": urgent_deadlines,
    }
    (docs_dir / "latest.json").write_text(
        json.dumps(latest_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Registered groups bar
    groups_map = (my_groups or {}).get("groups_by_school", {})
    group_chips = []
    for s in schools:
        g_list = groups_map.get(s["id"], [])
        g_txt = "、".join(g_list) if g_list else "待確認"
        group_chips.append(
            f'<div class="group-chip"><span class="school-pill" style="background:{_esc(s["color"])}">{_esc(s["name"])}</span><span>{_esc(g_txt)}</span></div>'
        )
    groups_html = "\n".join(group_chips)

    # 2. Urgent cards
    def _timing_badge(d: dict) -> tuple[str, str]:
        dl = d["days_left"]
        dtype = d.get("date_type", "open")
        if d.get("is_ongoing"):
            end_s = d.get("end_date", "")
            end_lbl = f"（至 {end_s[5:]} 考前皆可）" if end_s else ""
            return "tag-ok", f"🟢 已開放進行中{end_lbl}"
        if dtype == "open":
            txt = "今天開始開放" if dl == 0 else f"{dl} 天後開始開放（非截止）"
            return ("tag-warn" if dl <= 3 else "tag-muted"), f"📅 {txt}（{d['date']}）"
        if dtype == "deadline":
            txt = "⚠️ 今天截止！" if dl == 0 else f"⚠️ 截止倒數 {dl} 天"
            return "tag-danger", f"{txt}（{d['date']}）"
        if dtype == "window":
            txt = "🚨 今天起限期確認！" if dl == 0 else f"🚨 {dl} 天後限期確認"
            return "tag-danger", f"{txt}（{d['date']}）"
        txt = "✍️ 今天筆試！" if dl == 0 else f"✍️ 筆試倒數 {dl} 天"
        return ("tag-danger" if dl <= 5 else "tag-warn"), f"{txt}（{d['date']}）"

    def _imp_badge(d: dict) -> str:
        imp = d.get("importance", "normal")
        if imp == "critical":
            return '<span class="tag tag-danger">🔴 最高重要｜影響考試/錄取資格</span>'
        if imp == "high":
            return '<span class="tag tag-warn">🟠 重要｜考場/放榜</span>'
        return '<span class="tag tag-muted">🔵 一般參考</span>'

    urgent_cards_html = ""
    if urgent_deadlines or new_items:
        cards = []
        imp_rank = {"critical": 0, "high": 1, "normal": 2}
        sorted_urgent = sorted(
            urgent_deadlines,
            key=lambda d: (imp_rank.get(d.get("importance", "normal"), 2), d["days_left"]),
        )
        for d in sorted_urgent:
            when_cls, when_lbl = _timing_badge(d)
            cards.append(
                f"""
                <a class="alert-card alert-deadline" href="{_esc(d['url'])}" target="_blank" rel="noopener">
                  <div class="card-top">
                    <span class="school-pill">{_esc(d['school_name'])}</span>
                    {_imp_badge(d)}
                    <span class="tag {when_cls}">{_esc(when_lbl)}</span>
                    <span class="tag tag-cat">{_esc(d['category'])}</span>
                  </div>
                  <div class="card-title">{_esc(d['title'])}</div>
                  <div class="card-hint">{_esc(d.get('note', ''))}</div>
                </a>
                """
            )
        for it in sorted(new_items, key=lambda x: x["priority"]):
            date_str = f" · {it['date']}" if it.get("date") else ""
            cards.append(
                f"""
                <a class="alert-card alert-new" href="{_esc(it['url'])}" target="_blank" rel="noopener">
                  <div class="card-top">
                    <span class="school-pill" style="background:{_esc(it['school_color'])}">{_esc(it['school_name'])}</span>
                    <span class="tag tag-new">NEW</span>
                    <span class="tag tag-cat">{_esc(it['badge'])}</span>
                    <span class="meta-date">{_esc(it['source_label'])}{_esc(date_str)}</span>
                  </div>
                  <div class="card-title">{_esc(it['title'])}</div>
                  <div class="card-hint">💡 {_esc(it.get('action_hint', ''))}</div>
                </a>
                """
            )
        urgent_cards_html = "\n".join(cards)
    else:
        urgent_cards_html = (
            '<div class="empty-box">✅ 本次巡檢 6 所學校考試入學管道皆無新增公告或 3 天內急迫期限，請安心備考！</div>'
        )

    # Calendar timeline (include active ongoing items where days_left < 0 but end_date >= today)
    timeline_rows = []
    for d in upcoming_deadlines:
        badge_cls, dl_txt = _timing_badge(d)
        date_disp = d["date"] + (f" ~ {d['end_date'][5:]}" if d.get("end_date") else "")
        time_disp = f" {d['time']}" if d.get("time") else ""
        timeline_rows.append(
            f"""
            <a class="timeline-item" data-school="{_esc(d['school_id'])}" href="{_esc(d['url'])}" target="_blank" rel="noopener">
              <div class="tl-date">{_esc(date_disp)}<div class="tl-time">{_esc(time_disp)}</div></div>
              <div class="tl-body">
                <div class="tl-head">
                  <span class="school-pill-sm">{_esc(d['school_name'])}</span>
                  {_imp_badge(d)}
                  <span class="tag {badge_cls}">{_esc(dl_txt)}</span>
                  <span class="tag tag-cat">{_esc(d['category'])}</span>
                </div>
                <div class="tl-title">{_esc(d['title'])}</div>
                <div class="tl-note">{_esc(d.get('note', ''))}</div>
              </div>
            </a>
            """
        )
    timeline_html = "\n".join(timeline_rows) or '<div class="empty-box">目前無後續日程。</div>'

    # School filter tabs + full announcement list
    filter_buttons = ['<button class="filter-btn active" data-filter="all">全部 6 校</button>']
    for s in schools:
        cnt = sum(1 for x in all_items if x["school_id"] == s["id"])
        filter_buttons.append(
            f'<button class="filter-btn" data-filter="{_esc(s["id"])}">{_esc(s["name"])} ({cnt})</button>'
        )

    new_ids = {x["id"] for x in new_items}
    item_rows = []
    for it in all_items:
        is_new = '<span class="tag tag-new">NEW</span>' if it["id"] in new_ids else ""
        date_txt = it.get("date") or "116考試"
        item_rows.append(
            f"""
            <a class="news-row" data-school="{_esc(it['school_id'])}" href="{_esc(it['url'])}" target="_blank" rel="noopener">
              <div class="news-meta">
                <span class="school-pill" style="background:{_esc(it['school_color'])}">{_esc(it['school_name'])}</span>
                {is_new}
                <span class="tag tag-cat">{_esc(it['badge'])}</span>
                <span class="meta-date">{_esc(date_txt)} · {_esc(it['source_label'])}</span>
              </div>
              <div class="news-title">{_esc(it['title'])}</div>
            </a>
            """
        )
    news_html = "\n".join(item_rows) or '<div class="empty-box">目前尚無考試入學新公告。</div>'

    err_html = ""
    if errors:
        lis = "".join(f"<li>{_esc(e)}</li>" for e in errors)
        err_html = f'<section class="section warn-box"><h3>⚠️ 部分來源本次連線異常</h3><ul>{lis}</ul></section>'

    page_html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>116 資工所六校考試入學追蹤看板（不含推甄）</title>
  <style>
    :root {{
      --bg: #0f172a;
      --surface: #1e293b;
      --surface-2: #273449;
      --text: #f8fafc;
      --muted: #94a3b8;
      --border: #334155;
      --accent: #38bdf8;
      --danger: #ef4444;
      --warn: #f59e0b;
      --ok: #10b981;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Noto Sans TC", "Microsoft JhengHei", system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.55;
    }}
    .wrap {{ max-width: 980px; margin: 0 auto; padding: 24px 16px 64px; }}
    .hero {{
      background: linear-gradient(135deg, #1e3a8a, #0f172a 70%);
      border: 1px solid #3b82f644;
      border-radius: 16px;
      padding: 22px 24px;
      margin-bottom: 20px;
    }}
    .hero-top {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }}
    .hero-sub {{ color: #93c5fd; font-size: 13px; font-weight: 600; letter-spacing: 0.5px; }}
    .hero h1 {{ margin: 8px 0 10px; font-size: 22px; line-height: 1.35; }}
    .hero-meta {{ color: var(--muted); font-size: 13px; display: flex; flex-wrap: wrap; gap: 12px; }}
    .ics-btn {{
      display: inline-flex; align-items: center; gap: 6px;
      background: #0284c7; color: #fff; text-decoration: none;
      padding: 9px 14px; border-radius: 10px; font-size: 13px; font-weight: 700;
      white-space: nowrap;
    }}
    .ics-btn:hover {{ background: #0369a1; }}
    .groups-grid {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
      gap: 8px; margin-bottom: 24px;
    }}
    .group-chip {{
      display: flex; align-items: center; gap: 8px; font-size: 13px;
      background: var(--surface); border: 1px solid var(--border);
      border-radius: 10px; padding: 8px 12px; color: #e2e8f0;
    }}
    .section {{ margin-bottom: 28px; }}
    .section h2 {{ font-size: 18px; margin: 0 0 12px; display: flex; align-items: center; gap: 8px; }}
    .alert-card, .news-row, .timeline-item {{
      display: block; text-decoration: none; color: inherit;
      background: var(--surface); border: 1px solid var(--border);
      border-radius: 12px; padding: 14px 16px; margin-bottom: 10px;
      transition: transform .12s ease, border-color .12s ease, background .12s ease;
    }}
    .alert-card:hover, .news-row:hover, .timeline-item:hover {{
      transform: translateY(-1px); border-color: var(--accent); background: var(--surface-2);
    }}
    .alert-deadline {{ border-left: 4px solid var(--danger); }}
    .alert-new {{ border-left: 4px solid var(--accent); }}
    .card-top, .news-meta, .tl-head {{
      display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 6px;
    }}
    .school-pill {{
      background: #2563eb; color: #fff; font-size: 12px; font-weight: 700;
      padding: 2px 9px; border-radius: 999px; flex-shrink: 0;
    }}
    .school-pill-sm {{
      background: #334155; color: #f1f5f9; font-size: 12px; font-weight: 700;
      padding: 2px 8px; border-radius: 999px;
    }}
    .tag {{ font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 6px; }}
    .tag-new {{ background: #0284c7; color: #fff; }}
    .tag-danger {{ background: #dc2626; color: #fff; }}
    .tag-warn {{ background: #d97706; color: #fff; }}
    .tag-ok {{ background: #059669; color: #fff; }}
    .tag-muted {{ background: #334155; color: #cbd5e1; }}
    .tag-cat {{ background: #1e293b; border: 1px solid #475569; color: #e2e8f0; }}
    .meta-date {{ color: var(--muted); font-size: 12px; margin-left: auto; }}
    .card-title, .news-title, .tl-title {{ font-size: 15px; font-weight: 600; color: #f8fafc; }}
    .card-hint, .tl-note {{ font-size: 13px; color: #cbd5e1; margin-top: 4px; }}
    .timeline-item {{ display: flex; gap: 14px; align-items: flex-start; }}
    .tl-date {{
      min-width: 118px; font-family: ui-monospace, monospace; font-size: 13px;
      color: var(--accent); font-weight: 700; padding-top: 2px;
    }}
    .tl-time {{ font-size: 12px; color: var(--muted); font-weight: 500; }}
    .tl-body {{ flex: 1; }}
    .filters {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }}
    .filter-btn {{
      background: var(--surface); color: #cbd5e1; border: 1px solid var(--border);
      padding: 6px 12px; border-radius: 999px; cursor: pointer; font-size: 13px; font-weight: 600;
    }}
    .filter-btn.active {{ background: var(--accent); color: #0f172a; border-color: var(--accent); }}
    .empty-box {{
      background: var(--surface); border: 1px dashed var(--border);
      border-radius: 12px; padding: 18px; color: var(--muted); text-align: center;
    }}
    .warn-box {{
      background: #451a0366; border: 1px solid #f59e0b66; border-radius: 12px; padding: 14px 16px;
      font-size: 13px; color: #fde68a;
    }}
    .warn-box h3 {{ margin: 0 0 8px; font-size: 14px; }}
    .hidden {{ display: none !important; }}
    @media (max-width: 600px) {{
      .timeline-item {{ flex-direction: column; gap: 6px; }}
      .meta-date {{ margin-left: 0; width: 100%; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <div class="hero-top">
        <div>
          <div class="hero-sub">116 學年度碩士班【純考試入學】· 六校資工所 24H 雲端追蹤（已排除推甄）</div>
          <h1>{_esc(headline)}</h1>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <a class="ics-btn" style="background:#4f46e5" href="links.html">🔗 准考證與六校入口</a>
          <a class="ics-btn" style="background:#059669" href="stats.html">📊 116 vs 歷屆報考人數</a>
          <a class="ics-btn" href="116_cs_exam_calendar.ics" download>📅 匯入行事曆 (.ics)</a>
        </div>
      </div>
      <div class="hero-meta">
        <span>🕒 最後更新：{_esc(updated_at_display)}（台灣時間）</span>
        <span>🔄 每 12 小時自動巡檢（09:00 / 21:00）</span>
      </div>
    </header>

    <section class="section">
      <h2>🎯 追蹤報考組別</h2>
      <div class="groups-grid">{groups_html}</div>
    </section>

    <section class="section" id="urgent">
      <h2>🔥 本次新公告 & 近期必做提醒</h2>
      {urgent_cards_html}
    </section>

    <section class="section" id="calendar">
      <h2>📅 116 六校官方公開行事曆（上網確認／印准考證／考場／筆試／放榜／報到）</h2>
      <div class="filters" id="cal-filters">{"".join(filter_buttons)}</div>
      <div id="cal-list">{timeline_html}</div>
    </section>

    <section class="section" id="news">
      <h2>🏫 六校官方考試入學公告總覽（點擊直達官網原文）</h2>
      <div class="filters" id="news-filters">{"".join(filter_buttons)}</div>
      <div id="news-list">{news_html}</div>
    </section>

    {err_html}
  </div>

  <script>
    function bindFilter(containerId, itemSelector) {{
      const wrap = document.getElementById(containerId);
      const buttons = wrap.querySelectorAll('.filter-btn');
      const items = document.querySelectorAll(itemSelector);
      buttons.forEach(btn => {{
        btn.addEventListener('click', () => {{
          buttons.forEach(b => b.classList.remove('active'));
          btn.classList.add('active');
          const target = btn.dataset.filter;
          items.forEach(el => {{
            el.classList.toggle('hidden', target !== 'all' && el.dataset.school !== target);
          }});
        }});
      }});
    }}
    bindFilter('cal-filters', '#cal-list .timeline-item');
    bindFilter('news-filters', '#news-list .news-row');
  </script>
</body>
</html>
"""
    (docs_dir / "index.html").write_text(page_html, encoding="utf-8")
