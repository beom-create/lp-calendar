# LP 발매 캘린더

예약 중이거나 곧 발매되는 LP를 발매일 순으로 보여주는 웹페이지.

## 구조

- `scraper/collect.py` — 예스24 LP(Vinyl) 전문관 신상품을 수집해 `site/data/releases.json` 저장 (표준 라이브러리만 사용)
- `site/index.html` — 그 JSON을 읽어 캘린더로 보여주는 정적 페이지

## 실행

```bash
python3 scraper/collect.py
```

```bash
python3 -m http.server 8791 --directory site
```

그다음 http://localhost:8791 를 연다.

## 수집 규칙

- 요청 사이 2초 간격. 처음 보는 상품만 상세 페이지를 열고, 이미 아는 상품은 목록에서 가격·상태만 갱신한다.
- 예스24 robots.txt에서 허용된 경로(`/product/category/`, `/product/goods/`)만 사용한다. 검색·이벤트 페이지는 수집하지 않는다.
- 알라딘은 Open API가 종료됐고(2026-10-30) robots.txt로 일반 봇을 차단하므로 수집하지 않는다.
