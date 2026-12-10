#!/usr/bin/env python3
"""인스타그램용 "이번 주 발매 LP" 카드 이미지(1080x1350)를 만든다.

site/data/releases.json 에서 이번 주(월~일) 발매분을 골라 HTML 카드를 만들고,
Chrome 헤드리스로 PNG로 찍는다. 결과는 social/out/<주 시작일>/ 에 저장된다.

사용법:
    python3 social/make_cards.py                 # 오늘이 속한 주
    python3 social/make_cards.py --date 2026-12-21
    python3 social/make_cards.py --no-covers     # 앨범 커버 없이 글자만
    python3 social/make_cards.py --light         # 밝은 배경 (파일명 끝에 -light)
"""
import argparse
import html
import json
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "site" / "data" / "releases.json"
OUT = ROOT / "social" / "out"
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHROME = MAC_CHROME if Path(MAC_CHROME).exists() else (shutil.which("google-chrome") or shutil.which("chromium") or MAC_CHROME)
SANDBOX = [] if sys.platform == "darwin" else ["--no-sandbox"]  # 리눅스(자동 실행 환경)에서 필요
KST = timezone(timedelta(hours=9))
DOW = "월화수목금토일"
PER_CARD = 4
IMPORT_PICKS = 8

THEMES = {
    "dark": "--bg:#131211; --ink:#f3efe7; --sub:#b9b2a6; --line:#3b3834; --hl:#f0c84b;",
    "light": "--bg:#efe9dd; --ink:#171513; --sub:#5d564c; --line:#171513; --hl:#b3261a;",
}

# 제목용 무료 글꼴 (모두 SIL 오픈 폰트 라이선스, 구글 폰트에서 불러온다). 못 불러오면 기본 고딕체로 나온다.
TITLE_FONTS = {
    "blackhan": ("Black Han Sans", "Black+Han+Sans", "font-weight: 400; letter-spacing: -0.01em;", ""),
    "serif": ("Noto Serif KR", "Noto+Serif+KR:wght@900", "font-weight: 900; letter-spacing: -0.04em;", "h1 { font-size: 150px; line-height: 1.08; margin-top: 30px; } h2 { font-size: 70px; line-height: 1.15; margin-top: 22px; }"),
    "none": None,
}

CSS = """
* { box-sizing: border-box; margin: 0; }
html, body { width: 1080px; height: 1350px; }
body {
  background: var(--bg); color: var(--ink); padding: 56px 64px 48px;
  font-family: "Apple SD Gothic Neo", "Noto Sans CJK KR", sans-serif;
  display: flex; flex-direction: column; -webkit-font-smoothing: antialiased;
}
.brand { display: flex; justify-content: space-between; align-items: baseline;
  font-size: 28px; font-weight: 700; padding-bottom: 16px; border-bottom: 6px solid var(--ink); }
.brand span:last-child { font-weight: 500; }
h1 { font-size: 168px; line-height: 1.0; letter-spacing: -0.05em; font-weight: 900; margin-top: 44px; }
.range { font-size: 58px; font-weight: 300; letter-spacing: -0.02em; margin-top: 30px; }
.counts { display: flex; margin-top: 28px; border-top: 2px solid var(--line); border-bottom: 2px solid var(--line); }
.counts div { flex: 1; padding: 16px 0; font-size: 32px; color: var(--sub); display: flex; align-items: baseline; gap: 16px; }
.counts div + div { border-left: 2px solid var(--line); padding-left: 28px; }
.counts b { color: var(--ink); font-size: 50px; font-weight: 800; }
.covers { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-top: auto; }
.covers img { width: 100%; aspect-ratio: 1; object-fit: cover; display: block; }
h2 { font-size: 78px; letter-spacing: -0.04em; font-weight: 900; margin-top: 26px; display: flex; align-items: baseline; }
h2 small { font-size: 30px; font-weight: 500; color: var(--sub); margin-left: 18px; letter-spacing: 0; }
h2 i { font-style: normal; margin-left: auto; font-size: 30px; font-weight: 500; color: var(--sub); letter-spacing: 0; }
.list { margin-top: 18px; display: flex; flex-direction: column; flex: 1; min-height: 0; border-top: 2px solid var(--line); }
.row { flex: 1; min-height: 0; max-height: 262px; display: flex; gap: 30px; align-items: center; border-bottom: 2px solid var(--line); }
.row img, .row .noimg { flex: none; width: 196px; height: 196px; object-fit: cover; }
.noimg { display: flex; align-items: center; justify-content: center; font-weight: 900; font-size: 96px; border: 2px solid var(--line); }
.txt { min-width: 0; flex: 1; }
.day { font-size: 27px; font-weight: 800; color: var(--hl); }
.day span { color: var(--sub); font-weight: 500; margin-left: 12px; }
.artist { font-size: 41px; line-height: 1.17; font-weight: 800; letter-spacing: -0.025em; margin-top: 4px;
  display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; word-break: keep-all; }
.album { font-size: 30px; line-height: 1.25; margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.meta { display: flex; align-items: baseline; gap: 20px; margin-top: 4px; font-size: 27px; color: var(--sub); }
.fmt { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.price { flex: none; margin-left: auto; color: var(--ink); font-weight: 800; font-size: 34px; }
footer { margin-top: 20px; font-size: 24px; color: var(--sub); display: flex; justify-content: space-between; align-items: baseline; gap: 20px; }
footer b { color: var(--ink); font-weight: 800; font-size: 28px; }
"""


def esc(s):
    return html.escape(str(s or ""))


def split_title(item):
    """ "넬 (Nell) - 9집 : Moments [화이트 컬러 2LP]" -> (아티스트, 앨범, 형태) """
    title = item["title"]
    fmt = ""
    m = re.search(r"\s*\[([^\]]+)\]\s*$", title)
    if m:
        fmt, title = m.group(1), title[:m.start()]
    if " - " in title:
        artist, album = title.split(" - ", 1)
    else:
        # 클래식·OST처럼 "아티스트 - 앨범" 꼴이 아니면 제목을 큰 글씨로, 작곡가·연주자를 아래 줄로 둔다.
        artist, album = title, item.get("artist") or ""
    return artist.strip(), album.strip(), fmt


def day_text(iso):
    d = date.fromisoformat(iso)
    return "%d월 %d일 (%s)" % (d.month, d.day, DOW[d.weekday()])


def clean_name(s):
    """ "Billy Joel (빌리 조엘)" 처럼 괄호 병기가 붙은 이름이 길면 괄호 부분을 뗀다. """
    short = re.sub(r"\s*\([^)]*\)?\s*$", "", s).strip()
    return short if short and len(s) > 26 else s


def row(item, covers, n):
    artist, album, fmt = split_title(item)
    img = ('<img src="%s">' % esc(item["image"])) if covers else '<div class="noimg">%d</div>' % n
    price = '<span class="price">%s원</span>' % format(item["price"], ",") if item.get("price") else ""
    lim = "<span>한정반</span>" if item.get("limited") else ""
    return """<div class="row">%s<div class="txt">
      <div class="day">%s 발매%s</div>
      <div class="artist">%s</div><div class="album">%s</div>
      <div class="meta"><span class="fmt">%s</span>%s</div></div></div>""" % (
        img, day_text(item["release_date"]), lim, esc(clean_name(artist)), esc(album), esc(fmt), price)


def page(body, label, covers, theme="dark", font="serif"):
    source = "정보·이미지 출처 YES24" if covers else "정보 출처 YES24"
    link = extra = ""
    if TITLE_FONTS.get(font):
        name, query, tweak, sizes = TITLE_FONTS[font]
        link = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=%s&display=block">' % query
        extra = 'h1, h2 { font-family: "%s", "Apple SD Gothic Neo", "Noto Sans CJK KR", sans-serif; %s } h2 small, h2 i { font-family: "Apple SD Gothic Neo", "Noto Sans CJK KR", sans-serif; } %s' % (name, tweak, sizes)
    return """<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">%s<style>:root { %s }%s%s</style></head><body>
<div class="brand"><span>LP 발매 캘린더</span><span>%s</span></div>
%s
<footer><span>%s · 가격은 수집 시점 기준</span><b>전체 목록은 프로필 링크에서</b></footer>
</body></html>""" % (link, THEMES[theme], CSS, extra, esc(label), body, source)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="이 날짜가 속한 주 (YYYY-MM-DD, 기본: 오늘)")
    ap.add_argument("--no-covers", action="store_true", help="앨범 커버 이미지를 쓰지 않는다")
    ap.add_argument("--light", action="store_true", help="밝은 배경으로 만든다")
    ap.add_argument("--out", help="이 폴더에 바로 저장하고 미리보기 index.html 도 만든다 (기본: social/out/<주 시작일>)")
    ap.add_argument("--title-font", choices=sorted(TITLE_FONTS), default="serif", help="제목 글꼴")
    args = ap.parse_args()
    covers = not args.no_covers
    theme = "light" if args.light else "dark"
    suffix = "-light" if args.light else ""

    day = date.fromisoformat(args.date) if args.date else datetime.now(KST).date()
    start = day - timedelta(days=day.weekday())
    end = start + timedelta(days=6)
    items = json.loads(DATA.read_text(encoding="utf-8"))["items"]
    week = [it for it in items if start.isoformat() <= (it.get("release_date") or "") <= end.isoformat()]
    if not week:
        sys.exit("%s ~ %s 발매분이 없습니다." % (start, end))
    key = lambda it: (it["release_date"], -it.get("sales_index", 0))
    domestic = sorted((it for it in week if not it["imported"]), key=key)
    imported = sorted((it for it in week if it["imported"]), key=lambda it: -it.get("sales_index", 0))
    picks = sorted(imported[:IMPORT_PICKS], key=key)
    label = "%d.%d – %d.%d" % (start.month, start.day, end.month, end.day)

    long_label = "%d월 %d일 — %d월 %d일" % (start.month, start.day, end.month, end.day)
    pages = []
    # 1) 표지
    front = (domestic + imported)[:8]
    grid = "".join(('<img src="%s">' % esc(it["image"])) for it in front) if covers else ""
    pages.append(page("""<h1>이번 주<br>발매 LP</h1>
<div class="range">%s</div>
<div class="counts"><div>국내반<b>%d장</b></div><div>수입반<b>%d장</b></div></div>
<div class="covers">%s</div>""" % (long_label, len(domestic), len(imported), grid), "%d년 %d주차" % start.isocalendar()[:2], covers, theme, args.title_font))

    def section(name, note, rows_items):
        total = (len(rows_items) + PER_CARD - 1) // PER_CARD
        for i in range(0, len(rows_items), PER_CARD):
            rows = "".join(row(it, covers, i + n) for n, it in enumerate(rows_items[i:i + PER_CARD], 1))
            num = "<i>%d / %d</i>" % (i // PER_CARD + 1, total) if total > 1 else ""
            pages.append(page('<h2>%s<small>%s</small>%s</h2><div class="list">%s</div>' % (name, note, num, rows), label, covers, theme, args.title_font))

    # 2) 국내반, 3) 수입반 주목작 (한 장에 4개씩)
    section("국내반", "%d장" % len(domestic), domestic)
    section("수입반 주목", "%d장 중 %d장" % (len(imported), len(picks)), picks)

    out = Path(args.out).resolve() if args.out else OUT / start.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("[0-9][0-9]%s.png" % suffix):
        old.unlink()
    for n, doc in enumerate(pages, 1):
        src = out / ("%02d.html" % n)
        png = out / ("%02d%s.png" % (n, suffix))
        src.write_text(doc, encoding="utf-8")
        subprocess.run([CHROME, *SANDBOX, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--window-size=1080,1350", "--force-device-scale-factor=1",
                        "--virtual-time-budget=8000", "--screenshot=%s" % png, src.as_uri()],
                       check=True, capture_output=True, timeout=90)
        src.unlink()
        print("만듦:", png)

    # 같이 올릴 캡션
    lines = ["이번 주 발매 LP (%s)" % label, "", "[국내반]"]
    lines += ["· %s — %s (%s)" % (*split_title(it)[:2], day_text(it["release_date"])) for it in domestic]
    if picks:
        lines += ["", "[수입반 주목]"] + ["· %s — %s" % split_title(it)[:2] for it in picks]
    lines += ["", "전체 %d장은 프로필 링크에서 확인하세요." % len(week), "가격·재고는 판매처에서 확인해 주세요.",
              "", "#LP #바이닐 #vinyl #LP발매 #신보 #레코드 #턴테이블 #LP수집"]
    (out / "caption.txt").write_text("\n".join(lines), encoding="utf-8")
    print("만듦:", out / "caption.txt")

    if args.out:  # 폰에서 열어 이미지를 저장하고 캡션을 복사할 수 있는 미리보기 페이지
        def imgs(names):
            return "".join('<a href="%s" download><img src="%s" alt=""></a>' % (n, n) for n in names)
        dark = sorted(f.name for f in out.glob("[0-9][0-9].png"))
        light = sorted(f.name for f in out.glob("[0-9][0-9]-light.png"))
        (out / "index.html").write_text("""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>이번 주 발매 LP 카드 (%s)</title>
<style>body{font-family:-apple-system,sans-serif;max-width:900px;margin:0 auto;padding:20px;line-height:1.5}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:10px}img{width:100%%;display:block}
pre{white-space:pre-wrap;background:#f1f1f1;color:#111;padding:14px;border-radius:6px;font:inherit}</style></head><body>
<h1>이번 주 발매 LP 카드</h1><p>%s · 이미지를 길게 눌러 저장하세요.</p>
<h2>밝은 배경</h2><div class="g">%s</div><h2>어두운 배경</h2><div class="g">%s</div>
<h2>캡션</h2><pre>%s</pre></body></html>""" % (label, long_label, imgs(light), imgs(dark), esc("\n".join(lines))), encoding="utf-8")
        print("만듦:", out / "index.html")


if __name__ == "__main__":
    main()
