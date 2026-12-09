#!/usr/bin/env python3
"""예스24 LP(Vinyl) 전문관의 신상품·베스트셀러·스테디셀러를 수집해 site/data/releases.json 으로 저장한다.

- 표준 라이브러리만 사용 (pip 설치 불필요)
- 목록 페이지에서 가격·판매 상태를 갱신하고, 처음 보는 상품만 상세 페이지를 열어
  정확한 발매일과 장르를 가져온다. (요청 사이에 DELAY 초씩 쉼)

사용법:
    python3 scraper/collect.py            # 신상품 목록 전체(최대 600개) 확인
    python3 scraper/collect.py --pages 1  # 최신 120개만
"""
import argparse
import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE = "https://www.yes24.com"
LP_CATEGORY = "003001033"  # LP(Vinyl) 전문관
_Q = "categoryNumber=" + LP_CATEGORY + "&pageNumber={page}&pageSize=120"
NEW_URL = BASE + "/product/category/newproduct?" + _Q + "&sortTp=01"  # 신상품, 01 = 등록일순
BEST_URL = BASE + "/product/category/bestseller?" + _Q               # 베스트셀러
STEADY_URL = BASE + "/product/category/steadyseller?" + _Q           # 스테디셀러
GOODS_URL = BASE + "/product/goods/{no}"
USER_AGENT = "Mozilla/5.0 (compatible; LPCalendarBot/0.1; personal LP release calendar)"
DELAY = 2.0  # 요청 간격(초). 줄이지 말 것.
KST = timezone(timedelta(hours=9))

OUT = Path(__file__).resolve().parent.parent / "site" / "data" / "releases.json"

# 목록의 data-statgb 값
STATUS = {"01": "예약판매", "02": "판매중", "04": "일시품절"}
NOT_GENRE = {"컬러", "픽쳐디스크"}
REISSUE_HINT = re.compile(r"재발매|리이슈|re-?issue|리마스터|remaster|주년|anniversary", re.I)
# 아티스트 이름 뒤에 붙는 역할 표기("아이유 노래", "... 작곡 외 3명")
ROLE_SUFFIX = re.compile(r"\s(노래|연주|밴드|작곡|작사|편곡|지휘)(\s외 \d+명)?$")

_last_request = 0.0


def fetch(url):
    """DELAY 간격을 지키며 페이지를 받아온다."""
    global _last_request
    wait = DELAY - (time.time() - _last_request)
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "ko"})
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return res.read().decode("utf-8", errors="replace")
    finally:
        _last_request = time.time()


def text(fragment):
    """HTML 조각에서 태그를 걷어내고 공백을 정리한다."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def clean_artist(s):
    """"임현정 , 신윤철 노래/ 정동환 연주/ ..." -> "임현정, 신윤철" (첫 역할 묶음만 남긴다)."""
    s = ROLE_SUFFIX.sub("", s.split("/")[0].strip())
    return re.sub(r"\s+,", ",", s)


def first(pattern, s, flags=re.S):
    m = re.search(pattern, s, flags)
    return m.group(1) if m else None


def to_int(s):
    return int(s.replace(",", "")) if s else None


def parse_list(page_html):
    """신상품 목록 한 쪽에서 상품 기본 정보를 뽑는다."""
    items = []
    for block in re.split(r'(?=<li class="[^"]*" data-goods-no=")', page_html)[1:]:
        no = first(r'data-goods-no="(\d+)"', block)
        title = first(r'class="gd_name"[^>]*>([^<]+)', block)
        if not no or not title:
            continue
        artist_block = first(r'class="authPub info_auth"[^>]*>(.*?)(?:<span class="moreAuthArea"|</span>\s*<span class="authPub)', block) or ""
        statgb = first(r'data-statgb="(\d+)"', block) or ""
        title = text(title)
        features = [text(f) for f in re.findall(r'class="feature">([^<]+)', block)]
        items.append({
            "id": "yes24-" + no,
            "store": "YES24",
            "url": GOODS_URL.format(no=no),
            "image": "https://image.yes24.com/goods/%s/L" % no,
            "title": title,
            "artist": clean_artist(text(artist_block)),
            "label": text(first(r'class="authPub info_pub"[^>]*>(.*?)</span>', block) or ""),
            "release_month": first(r'info_date">\s*(\d{4}년 \d{2}월)', block),
            "price": to_int(first(r'class="yes_b">([\d,]+)', block)),
            "list_price": to_int(first(r'class="yes_m">([\d,]+)', block)),
            "sales_index": to_int(first(r"판매지수\s*([\d,]+)", block)) or 0,  # 예스24 판매지수(인기순 정렬용)
            "status": STATUS.get(statgb, "구매불가"),
            "imported": "iconC import" in block,
            "features": features,
            "reissue_hint": bool(REISSUE_HINT.search(title + " " + " ".join(features))),
        })
    return items


def parse_detail(page_html):
    """상품 상세에서 정확한 발매일·장르·한정 여부를 뽑는다."""
    out = {}
    m = re.search(r"발매일</th>\s*<td[^>]*>\s*(\d{4})년 (\d{1,2})월 (\d{1,2})일", page_html)
    if m:
        out["release_date"] = "%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3)))
    # 관련분류 중 "LP(Vinyl) 전문관 > 가요 LP > ..." 경로에서 장르를 얻는다.
    # 같은 전문관 아래 "컬러", "픽쳐디스크" 같은 형태 분류도 있어서 그건 건너뛴다.
    for genre in re.findall(r'display/%s">[^<]*</a>\s*<em[^>]*>&gt;</em>\s*<a[^>]*>([^<]+)</a>' % LP_CATEGORY, page_html):
        genre = re.sub(r"\s*LP$", "", text(genre))
        if genre not in NOT_GENRE:
            out["genre"] = genre
            break
    i = page_html.find('gd_actionContGrp')
    out["limited"] = i >= 0 and "한정판매" in page_html[i:i + 1500]
    return out


def fetch_list(name, url, pages):
    """목록을 여러 쪽 받아 순서대로 돌려준다. (순서 = 그 목록에서의 순위)"""
    out = []
    for page in range(1, pages + 1):
        found = parse_list(fetch(url.format(page=page)))
        print("%s %d쪽: %d개" % (name, page, len(found)), flush=True)
        if not found:
            break
        out.extend(found)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=5, help="신상품 목록 쪽수 (1쪽 = 120개, 최대 5쪽)")
    ap.add_argument("--rank-pages", type=int, default=1, help="베스트셀러·스테디셀러 목록 쪽수 (1쪽 = 120위까지)")
    ap.add_argument("--max-details", type=int, default=300, help="한 번에 새로 여는 상세 페이지 최대 수")
    args = ap.parse_args()

    known = {}
    if OUT.exists():
        known = {it["id"]: it for it in json.loads(OUT.read_text(encoding="utf-8"))["items"]}

    now = datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    new_list = fetch_list("신상품", NEW_URL, args.pages)
    best_list = fetch_list("베스트셀러", BEST_URL, args.rank_pages)
    steady_list = fetch_list("스테디셀러", STEADY_URL, args.rank_pages)
    if not new_list:
        sys.exit("신상품 목록에서 상품을 하나도 찾지 못했습니다. 페이지 구조가 바뀌었는지 확인하세요.")

    # 여러 목록에 같이 나온 상품은 하나로 합친다.
    listed = {}
    for item in new_list + best_list + steady_list:
        listed.setdefault(item["id"], item)
    new_ids = {it["id"] for it in new_list}
    best_rank = {it["id"]: i for i, it in enumerate(best_list, 1)}
    steady_rank = {it["id"]: i for i, it in enumerate(steady_list, 1)}

    details = 0
    for item in listed.values():
        old = known.get(item["id"])
        if old:
            # 발매일·장르 등 상세 정보는 유지하고 가격·상태만 새로 덮어쓴다.
            for key in ("release_date", "genre", "limited", "first_seen", "in_new"):
                if key in old:
                    item[key] = old[key]
        else:
            item["first_seen"] = today
        if item["id"] in new_ids:
            item["in_new"] = True  # 신상품 목록에 올라온 적 있는 상품
        if "release_date" not in item and details < args.max_details:
            try:
                item.update(parse_detail(fetch(item["url"])))
            except Exception as e:  # 한 상품 실패로 전체를 멈추지 않는다
                print("  상세 실패 %s: %s" % (item["id"], e), flush=True)
            details += 1
            if details % 20 == 0:
                print("  상세 %d개 확인" % details, flush=True)
        known[item["id"]] = item

    # 순위는 매번 새로 매긴다. (이번 목록에 없으면 순위 없음)
    for item in known.values():
        item["best_rank"] = best_rank.get(item["id"])
        item["steady_rank"] = steady_rank.get(item["id"])
        item.setdefault("in_new", False)

    items = sorted(known.values(), key=lambda it: (it.get("release_date") or "9999", it["title"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "updated_at": now.strftime("%Y-%m-%d %H:%M"),
        "source": "YES24 LP(Vinyl) 전문관 신상품·베스트셀러·스테디셀러",
        "items": items,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장: %s (전체 %d개, 새로 확인한 상세 %d개)" % (OUT, len(items), details))


if __name__ == "__main__":
    main()
