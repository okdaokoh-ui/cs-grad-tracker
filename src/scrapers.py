import hashlib
import html
import json
import re
import ssl
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from urllib.parse import urljoin

# Earliest 116 master-exam result release across the 6 schools (NCU 2027-02-18).
# Any "遞補 / 備取報到 / 新生放棄 / 錄取名單" posted BEFORE this date is 推甄 (recommendation), not 考試入學!
EXAM_RESULTS_START = date(2027, 2, 15)

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
}

EXCLUDE_KEYWORDS = [
    "甄試",
    "推甄",
    "甄選",
    "提前入學",
    "EMBA",
    "博士學位",
    "逕修讀博士",
    "學士班",
    "大學部",
    "轉學考",
    "繁星",
    "特殊選才",
    "僑生",
    "陸生",
    "大陸地區",
    "外國學生",
    "新住民",
    "運動績優",
    "四技二專",
    "出國交換",
    "替代役",
    "書卷獎",
    "獲獎",
    "恭賀",
    "演講",
    "徵聘",
    "徵才",
    "實習",
    "獎學金",
    "雙聯學位",
    "產業碩士",
    "科技犯罪",
    "台聯大",
    "台灣聯合大學",
    "臺灣聯合大學",
    "原住民專班",
    "國際金融學院",
    "ROTC",
    "TIGP",
    "Campus Hire",
    "座談會",
    "英語班",
]

# Already completed registration & payment -> exclude pre-deadline application boilerplate
POST_REG_EXCLUDE = [
    "補登網路報名",
    "網路報名專用碼",
    "繳費帳號",
    "繳費期限",
    "繳交報名費",
    "報名費",
    "低收入戶",
    "中低收入戶",
    "網路報名訊息",
    "報名說明",
    "報名日期",
    "報名方式",
    "報名須上傳",
    "報名系統簡易參考流程",
    "報名登錄（含個人報名進度清單）",
    "照片上傳（亦可自報名系統上傳）",
    "推薦函",
    "工作經歷表",
    "考生背景資料調查表",
    "報名資格審查認定申請書",
    "玉山銀行",
    "外國大學參考名冊",
    "退費申請表",
    "切結書",
    "放棄聲明書",
    "學位證書延後繳交",
    "招生Q&A",
    "相關QA",
    "整本簡章",
    "實際招生名額以教育部核定為準",
    "核定名額分配表",
]

PRE_RESULT_RECOMMENDATION_TERMS = [
    "遞補",
    "新生放棄",
    "備取生",
    "新生報到",
    "錄取名單",
    "錄取榜單",
    "正備取",
    "報到事宜",
    "報到注意事項",
    "掛號單號",
]

OLD_YEARS = [
    "115學年度", "114學年度", "113學年度", "112學年度",
    "111學年度", "110學年度", "109學年度", "108學年度", "107學年度",
]

RELEVANT_DEPT_KEYWORDS = [
    "116",
    "考試入學",
    "碩士班考試",
    "碩士班招生",
    "准考證",
    "考場",
    "試場",
    "座位",
    "放榜",
    "榜單",
    "錄取",
    "報到",
    "遞補",
    "備取",
    "簡章",
    "報名",
    "成績",
    "複查",
    "上網確認",
    "審核",
    "招生",
]


def clean_text(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw)
    txt = html.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def fetch_text(url: str, timeout: int = 22) -> tuple[str, str]:
    last_err = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                data = resp.read()
                for enc in ("utf-8", "cp950", "big5"):
                    try:
                        return resp.geturl(), data.decode(enc)
                    except UnicodeDecodeError:
                        continue
                return resp.geturl(), data.decode("utf-8", errors="replace")
        except Exception as exc:
            last_err = exc
    raise last_err


def make_id(school_id: str, title: str, url: str) -> str:
    base = f"{school_id}|{title.strip()}|{url.strip()}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]


def is_relevant(title: str, scope: str, item_date: str = "") -> bool:
    t = title.strip()
    if len(t) < 5:
        return False

    # Filter out any old academic year (100-115學年度 or 201x/2020-2025) unless 116 is explicitly mentioned
    if "116" not in t:
        if re.search(r"(?:10\d|11[0-5])學年度", t) or re.search(r"20(?:1\d|2[0-5])", t):
            return False

    # Strictly filter out 推甄 / 甄試 and other irrelevant notices
    for bad in EXCLUDE_KEYWORDS:
        if bad in t:
            # Allow only if explicitly talking about 考試入學 (e.g., 甄試缺額流用至考試入學)
            if bad in ("甄試", "推甄") and "考試入學" in t:
                continue
            return False

    # Exclude already-completed registration, payment, and form-filling boilerplate
    for reg_noise in POST_REG_EXCLUDE:
        if reg_noise in t:
            return False

    # Exclude static brochure download notices unless it's a correction/update (更正/異動)
    if "簡章" in t and not any(k in t for k in ("更正", "異動", "勘誤", "修正", "調整")):
        return False

    # Exclude generic registration-period announcement titles (e.g., "116學年度碩士班考試入學招生公告")
    if re.search(r"考試入學招生公告$", t) or t in ("碩士班(含在職專班)",):
        return False

    # Exclude pure 在職專班 unless it says 含在職專班 / 含碩士在職專班 / 暨碩士在職專班
    if (
        "在職專班" in t
        and "含在職專班" not in t
        and "含碩士在職專班" not in t
        and "暨碩士在職專班" not in t
    ):
        return False

    # Exclude pure 博士班 unless it also covers 碩士
    if "博士班" in t and "碩" not in t:
        return False

    # Date-aware anti-推甄 guard: before exam results exist (2027-02-15),
    # any 遞補/新生放棄/備取/報到/錄取名單 that doesn't explicitly say "考試入學" is 推甄!
    if any(term in t for term in PRE_RESULT_RECOMMENDATION_TERMS) and "考試入學" not in t:
        eff_date = None
        if item_date:
            try:
                eff_date = datetime.strptime(item_date, "%Y-%m-%d").date()
            except ValueError:
                eff_date = None
        check_date = eff_date or date.today()
        if check_date < EXAM_RESULTS_START:
            return False

    # Navigation/menu boilerplate exclusions
    nav_exact = {
        "最新消息",
        "招生公告",
        "碩士班招生",
        "碩士班考試",
        "碩士班考試入學",
        "台聯大碩士班",
        "台聯大系統碩士班",
        "招生資訊",
        "招生相關資訊",
        "招生簡章及附表",
        "填寫報名資料",
        "登入招生資訊系統",
        "網路報名",
        "簡章查詢",
        "複查申請",
        "招生資訊系統",
        "招生相關法規",
        "回首頁",
        "更多...",
        "查看",
    }
    if t in nav_exact:
        return False

    if scope == "dept":
        return any(k in t for k in RELEVANT_DEPT_KEYWORDS)

    # For exam-office feeds, keep 116 or general master exam items
    return any(
        k in t
        for k in [
            "116",
            "碩士",
            "考試",
            "准考證",
            "考場",
            "試場",
            "放榜",
            "榜單",
            "錄取",
            "報到",
            "遞補",
            "備取",
            "簡章",
            "報名",
            "成績",
            "審核",
            "資工",
            "資科",
            "資訊",
            "台聯大",
        ]
    )


def extract_date(text: str) -> str:
    # Matches 2026-12-24, 2026/12/24, 115-12-24, 115/12/24
    m = re.search(r"(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.search(r"(11[4-9])[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if m:
        return f"{int(m.group(1)) + 1911:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return ""


def parse_nycu_json(source: dict) -> list[dict]:
    _, raw = fetch_text(source["url"])
    parsed = json.loads(raw)
    if isinstance(parsed, str):
        parsed = json.loads(parsed)

    items = []
    fallback = source.get("fallback_url", source["url"])

    def walk(nodes, year_tag="", section=""):
        for node in nodes or []:
            title = (node.get("Title") or "").strip()
            url = (node.get("Url") or "").strip()
            date = extract_date(node.get("Date") or "")
            children = node.get("items") or []
            attach = node.get("attatchfiles") or node.get("attachfiles") or []

            cur_year = year_tag
            if re.match(r"^\d{3}學年度", title):
                cur_year = title
                if "116" not in cur_year:
                    continue
                walk(children, cur_year, "")
                continue

            if children:
                walk(children, cur_year, title or section)
                # Also record the section itself if it has a direct URL
                if url:
                    full_title = f"[{cur_year}] {title}" if cur_year and cur_year not in title else title
                    items.append({"title": full_title, "url": url, "date": date})
            else:
                if title:
                    prefix = f"{section}：" if section and section not in title else ""
                    full_title = f"{prefix}{title}"
                    if cur_year and "116" not in full_title:
                        full_title = f"{cur_year} {full_title}"
                    link = url or (attach[0].get("Url") if attach and isinstance(attach[0], dict) else "") or fallback
                    items.append({"title": full_title, "url": link, "date": date})

    walk(parsed)
    return items


def parse_rpage(source: dict) -> list[dict]:
    final_url, text = fetch_text(source["url"])
    items = []
    seen = set()

    # RPage typically wraps each announcement row with a link to /p/406-...
    # Try structured row blocks first to capture dates reliably
    row_blocks = re.findall(
        r"<(?:tr|li|div)[^>]*class=[\"'][^\"']*(?:list|row|mtitle|d-item)[^\"']*[\"'][^>]*>(.*?)</(?:tr|li|div)>",
        text,
        re.S | re.I,
    )
    for blk in row_blocks:
        m = re.search(r'<a[^>]+href=["\']([^"\']*406-[^"\']+)["\'][^>]*>(.*?)</a>', blk, re.S | re.I)
        if not m:
            continue
        href, lbl = m.group(1), clean_text(m.group(2))
        if not lbl:
            continue
        full = urljoin(final_url, href)
        if full in seen:
            continue
        seen.add(full)
        items.append({"title": lbl, "url": full, "date": extract_date(blk)})

    # Fallback: all /p/406-... or /var/file/...pdf links on the page
    for href, lbl in re.findall(
        r'<a[^>]+href=["\']([^"\']*(?:406-|/var/file/[^"\']+\.pdf)[^"\']*)["\'][^>]*>(.*?)</a>',
        text,
        re.S | re.I,
    ):
        title = clean_text(lbl)
        if not title:
            continue
        full = urljoin(final_url, href)
        if full in seen:
            continue
        seen.add(full)
        items.append({"title": title, "url": full, "date": ""})

    return items


def parse_nycu_cs(source: dict) -> list[dict]:
    final_url, text = fetch_text(source["url"])
    items = []
    seen = set()
    for m in re.finditer(
        r'<a[^>]+href=["\']([^"\']*announcements/detail/\d+[^"\']*)["\'][^>]*>(.*?)</a>',
        text,
        re.S | re.I,
    ):
        href, raw_lbl = m.group(1), m.group(2)
        title = clean_text(raw_lbl)
        if not title:
            continue
        full = urljoin(final_url, href)
        if full in seen:
            continue
        seen.add(full)
        # Look around the match for a nearby date
        snippet = text[max(0, m.start() - 250) : min(len(text), m.end() + 250)]
        items.append({"title": title, "url": full, "date": extract_date(snippet)})
    return items


def parse_ncku_csie(source: dict) -> list[dict]:
    final_url, text = fetch_text(source["url"])
    items = []
    seen = set()
    for m in re.finditer(
        r'<a[^>]+href=["\']([^"\']*/news/\d+[^"\']*)["\'][^>]*>(.*?)</a>',
        text,
        re.S | re.I,
    ):
        href, raw_lbl = m.group(1), m.group(2)
        title = clean_text(raw_lbl)
        if not title:
            continue
        full = urljoin(final_url, href)
        if full in seen:
            continue
        seen.add(full)
        snippet = text[max(0, m.start() - 250) : min(len(text), m.end() + 250)]
        items.append({"title": title, "url": full, "date": extract_date(snippet)})
    return items


def parse_nccu_cs(source: dict) -> list[dict]:
    final_url, text = fetch_text(source["url"])
    items = []
    seen = set()
    for m in re.finditer(
        r'<a[^>]+href=["\']([^"\']*news_in\.jsp\?[^"\']+)["\'][^>]*>(.*?)</a>',
        text,
        re.S | re.I,
    ):
        href, raw_lbl = m.group(1), m.group(2)
        title = clean_text(raw_lbl)
        if not title:
            continue
        full = urljoin(final_url, href)
        if full in seen:
            continue
        seen.add(full)
        snippet = text[max(0, m.start() - 250) : min(len(text), m.end() + 250)]
        items.append({"title": title, "url": full, "date": extract_date(snippet)})
    return items


def parse_nchu_aspx(source: dict) -> list[dict]:
    final_url, text = fetch_text(source["url"])
    items = []
    seen = set()
    # Match rows in NCHU ASPX announcement list (usually contains date 2026/12/14 + link)
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S | re.I):
        date = extract_date(row)
        m = re.search(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', row, re.S | re.I)
        if not m:
            continue
        href, title = m.group(1), clean_text(m.group(2))
        if not title or href.startswith("#") or href.startswith("javascript"):
            continue
        full = urljoin(final_url, href)
        if (title, full) in seen:
            continue
        seen.add((title, full))
        items.append({"title": title, "url": full, "date": date})

    # Also catch 116-specific links outside tables (e.g., 報名人數查詢 PDF, 考場位置查詢)
    for href, raw_lbl in re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', text, re.S | re.I):
        title = clean_text(raw_lbl)
        if not title or href.startswith("#") or href.startswith("javascript"):
            continue
        if "/116/" in href or "116" in title:
            full = urljoin(final_url, href)
            if (title, full) not in seen:
                seen.add((title, full))
                items.append({"title": f"116 碩士班考試：{title}" if "116" not in title else title, "url": full, "date": ""})
    return items


def parse_generic_links(source: dict) -> list[dict]:
    final_url, text = fetch_text(source["url"])
    # Strip header/nav/footer to keep main content links
    cleaned = re.sub(r"<(nav|header|footer|script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
    items = []
    seen = set()
    for m in re.finditer(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', cleaned, re.S | re.I):
        href, raw_lbl = m.group(1), m.group(2)
        title = clean_text(raw_lbl)
        if not title or href.startswith("#") or href.startswith("javascript") or href.startswith("mailto:"):
            continue
        full = urljoin(final_url, href)
        if full in seen:
            continue
        seen.add(full)
        snippet = cleaned[max(0, m.start() - 200) : min(len(cleaned), m.end() + 200)]
        items.append({"title": title, "url": full, "date": extract_date(snippet)})
    return items


PARSERS = {
    "nycu_json": parse_nycu_json,
    "nycu_cs": parse_nycu_cs,
    "rpage": parse_rpage,
    "ncku_csie": parse_ncku_csie,
    "nccu_cs": parse_nccu_cs,
    "nchu_aspx": parse_nchu_aspx,
    "generic_links": parse_generic_links,
}


def scrape_one_source(school: dict, source: dict) -> tuple[list[dict], str | None]:
    parser_fn = PARSERS.get(source["parser"], parse_generic_links)
    try:
        raw_items = parser_fn(source)
        filtered = []
        seen_ids = set()
        for it in raw_items:
            title = it["title"]
            url = it["url"]
            item_date = it.get("date") or ""
            if not is_relevant(title, source.get("scope", "exam"), item_date):
                continue
            item_id = make_id(school["id"], title, url)
            if item_id in seen_ids:
                continue
            seen_ids.add(item_id)
            filtered.append(
                {
                    "id": item_id,
                    "school_id": school["id"],
                    "school_name": school["name"],
                    "school_color": school["color"],
                    "source_id": source["id"],
                    "source_label": source["label"],
                    "title": title,
                    "url": url,
                    "date": it.get("date") or "",
                }
            )
        return filtered[:20], None
    except Exception as exc:
        return [], f"{school['name']} ({source['label']}): {exc}"


def scrape_all(sources_config: dict) -> tuple[list[dict], list[str]]:
    tasks = []
    for school in sources_config["schools"]:
        for source in school["sources"]:
            tasks.append((school, source))

    all_items = []
    errors = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(scrape_one_source, sch, src): (sch, src) for sch, src in tasks}
        for fut in as_completed(futs):
            items, err = fut.result()
            all_items.extend(items)
            if err:
                errors.append(err)

    # Deduplicate by item id across sources in the same school
    deduped = {}
    for it in all_items:
        if it["id"] not in deduped:
            deduped[it["id"]] = it
        elif not deduped[it["id"]]["date"] and it["date"]:
            deduped[it["id"]]["date"] = it["date"]

    # Sort newest date first, then school order
    school_order = {s["id"]: i for i, s in enumerate(sources_config["schools"])}
    result = sorted(
        deduped.values(),
        key=lambda x: (x["date"] or "0000-00-00", -school_order.get(x["school_id"], 99)),
        reverse=True,
    )
    return result, errors
