import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from line_notify import send_line_flex
from report_builder import build_report
from scrapers import scrape_all
from summarizer import build_digest_summary, enrich_item

TZ_TW = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
DOCS_DIR = ROOT / "docs"
STATE_PATH = DATA_DIR / "state.json"


def load_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def compute_deadlines(deadlines_cfg: dict, today_tw, notified_deadlines: dict, force: bool):
    remind_days = set(deadlines_cfg.get("remind_days_before", [3, 1, 0]))
    upcoming = []
    urgent = []

    for m in deadlines_cfg.get("milestones", []):
        dt = datetime.strptime(m["date"], "%Y-%m-%d").date()
        end_dt = datetime.strptime(m["end_date"], "%Y-%m-%d").date() if m.get("end_date") else dt
        days_left = (dt - today_tw).days
        item = dict(m)
        item["days_left"] = days_left
        item["is_ongoing"] = days_left < 0 <= (end_dt - today_tw).days
        if days_left >= 0 or item["is_ongoing"]:
            upcoming.append(item)
        if days_left in remind_days:
            key = f"{m['id']}|d{days_left}"
            if force or key not in notified_deadlines:
                urgent.append(item)

    upcoming.sort(key=lambda x: (0 if x["is_ongoing"] else 1, x["days_left"]))
    urgent.sort(key=lambda x: x["days_left"])
    return urgent, upcoming


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="116 資工所六校考情追蹤器")
    parser.add_argument("--force-notify", action="store_true", help="即使無新公告也強制產生通知與推播測試")
    parser.add_argument("--dry-run", action="store_true", help="不更新 state.json，僅預覽結果")
    args = parser.parse_args()

    now_tw = datetime.now(TZ_TW)
    today_tw = now_tw.date()
    updated_display = now_tw.strftime("%Y-%m-%d %H:%M")
    updated_iso = now_tw.isoformat(timespec="seconds")

    sources_cfg = load_json(CONFIG_DIR / "sources.json", {})
    deadlines_cfg = load_json(CONFIG_DIR / "deadlines_116.json", {})
    my_groups_cfg = load_json(CONFIG_DIR / "my_groups.json", {})
    state = load_json(
        STATE_PATH,
        {
            "initialized": False,
            "seen_ids": [],
            "notified_deadlines": {},
            "last_notification_id": "",
            "last_run": "",
        },
    )

    print(f"[{updated_display}] 開始巡檢 6 所資工所官方網站...")
    raw_items, errors = scrape_all(sources_cfg)
    hl_kws = my_groups_cfg.get("highlight_keywords", {})
    all_items = [enrich_item(it, hl_kws) for it in raw_items]
    print(f"共抓取 {len(all_items)} 則相關公告（連線異常：{len(errors)} 個來源）")
    for e in errors:
        print(f"  [WARN] {e}")

    seen_set = set(state.get("seen_ids", []))
    initialized = bool(state.get("initialized", False))

    if not initialized:
        # First baseline run: don't flood 40 old announcements; highlight only recent/imminent items if force-notify
        print("偵測為首次基準初始化執行：將現有公告建檔為基準，避免重複通知歷史公告。")
        new_items = all_items[:6] if args.force_notify else []
    else:
        new_items = [it for it in all_items if it["id"] not in seen_set]

    urgent_deadlines, upcoming_deadlines = compute_deadlines(
        deadlines_cfg, today_tw, state.get("notified_deadlines", {}), force=args.force_notify
    )

    if args.force_notify and not new_items and not urgent_deadlines:
        # Populate manual test notification with next upcoming milestones and newest exam items
        urgent_deadlines = [d for d in upcoming_deadlines if d["days_left"] >= 0][:3]
        new_items = all_items[:3]

    has_updates = bool(new_items or urgent_deadlines or args.force_notify)
    headline, summary_body = build_digest_summary(new_items, urgent_deadlines)

    # Preserve existing notification_id if nothing changed so Windows notifier won't re-pop
    if has_updates:
        notification_id = now_tw.strftime("%Y%m%d-%H%M%S")
    else:
        notification_id = state.get("last_notification_id") or now_tw.strftime("%Y%m%d-init")

    report_url = os.environ.get("REPORT_URL", "").strip()
    if not report_url:
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        if "/" in repo:
            owner, name = repo.split("/", 1)
            report_url = f"https://{owner}.github.io/{name}/"
        else:
            report_url = (DOCS_DIR / "index.html").resolve().as_uri()

    build_report(
        DOCS_DIR,
        notification_id=notification_id,
        updated_at_display=updated_display,
        updated_at_iso=updated_iso,
        headline=headline,
        summary_body=summary_body,
        has_updates=has_updates,
        report_url=report_url,
        schools=sources_cfg["schools"],
        my_groups=my_groups_cfg,
        new_items=new_items,
        urgent_deadlines=urgent_deadlines,
        upcoming_deadlines=upcoming_deadlines,
        all_milestones=deadlines_cfg.get("milestones", []),
        all_items=all_items,
        errors=errors,
    )
    print(f"已更新詳細報告：{DOCS_DIR / 'index.html'}")
    print(f"通知大綱標題：{headline}")

    if has_updates:
        ok, msg = send_line_flex(
            headline=headline,
            updated_at_display=updated_display,
            report_url=report_url,
            new_items=new_items,
            urgent_deadlines=urgent_deadlines,
        )
        print(f"LINE 推播狀態：{msg}")
    else:
        print("本次無新公告或到期提醒，依設定不發送推播通知。")

    if not args.dry_run:
        new_seen = list(seen_set | {it["id"] for it in all_items})
        notified_dl = dict(state.get("notified_deadlines", {}))
        for d in urgent_deadlines:
            notified_dl[f"{d['id']}|d{d['days_left']}"] = updated_iso

        save_json(
            STATE_PATH,
            {
                "initialized": True,
                "seen_ids": sorted(new_seen),
                "notified_deadlines": notified_dl,
                "last_notification_id": notification_id,
                "last_run": updated_iso,
            },
        )
        print(f"已更新追蹤狀態：{STATE_PATH}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
