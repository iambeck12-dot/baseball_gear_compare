# ⚾ 야구용품 최저가 비교 (baseball_gear_compare)

야구 전문몰 3곳(**짱베이스볼**, **야구메타**, **스타디움샵**)의 **야구화**·**배팅장갑** 가격을
매일 아침 자동으로 모아, **배송비까지 포함한 최종 예상가** 순으로 비교해 주는 개인용 웹앱입니다.

- 웹앱: https://iambeck12-dot.github.io/baseball_gear_compare/
- 수집 작업(Actions): https://github.com/iambeck12-dot/baseball_gear_compare/actions/workflows/update.yml

## 구성

| 경로 | 설명 |
|---|---|
| `index.html` | 모바일 우선 웹앱 (정적 페이지, `data/*.json`을 읽어 표시) |
| `scraper/collector.py` | 고도몰 3사 수집기 (Python, requests + beautifulsoup4) |
| `data/gear.json` | 최신 상품 목록 (가격·배송비·옵션·품절·특가 정보) |
| `data/status.json` | 몰별/품목별 수집 성공 여부·건수·수집 시각(KST)·오류 메시지 |
| `data/history.json` | 직전 대비 가격 하락 계산용 이력 (상품별 최근값·최저가·일별 시계열) |
| `.github/workflows/update.yml` | 매일 07:37 KST(+예비 08:17) 수집 → 커밋 → GitHub Pages 배포 |

## 수집 방식

- 3곳 모두 고도몰(NHN커머스) 기반이라 같은 파서를 사용합니다.
  - 검색 목록: `/goods/goods_search.php?keyword=야구화|배팅장갑[&page=N]`
  - 상세: `/goods/goods_view.php?goodsNo=...`
- 품목당 몰별 최대 20개 상품을 수집하며, 검색 결과에 섞이는 관리용품(클리너·보호대·양말 등)은 제외합니다.
  20개가 안 채워지면 다음 검색 페이지에서 보충합니다.
- 상세 페이지에서 판매가·정가·브랜드·배송비(무료배송 기준)·사이즈 옵션·품절 옵션·추가옵션(추가금)을 읽습니다.
- 요청 사이에는 1.0~1.5초 간격을 두고, 실패 시 2회까지 재시도합니다.
- robots.txt: 3곳 모두 일반 크롤러 허용입니다. 다만 스타디움샵은 AI 크롤러 이름(ClaudeBot, GPTBot 등)을 막아 두었으므로
  수집기는 일반 브라우저 User-Agent로만 요청하고 하루 1~2회만 실행합니다.
- 한 몰(또는 한 몰의 한 품목)이 실패해도 나머지는 저장되며, 실패한 품목은 직전 성공 데이터를 유지합니다.
  0건/0원은 실패로 간주합니다.

## 특가(가격 하락) 기준

- 직전 성공 수집의 `total`(상품가 + 배송비)보다 이번 `total`이 낮으면 `is_deal: true`
  (`drop_amount`, `drop_pct` 기록).
- 지금까지 저장된 `total` 중 가장 낮으면 `is_lowest: true`.
- 첫 수집에는 비교 대상이 없으므로 특가/역대 최저 표시가 없습니다.

## 데이터 필드 (`data/gear.json` items)

| 필드 | 설명 |
|---|---|
| `id` | `{몰}:{상품번호}` |
| `mall`, `mall_name`, `goods_no`, `category`, `category_key` | 몰/품목 식별 |
| `name`, `brand`, `url`, `image` | 상품명·브랜드·상품 페이지·썸네일 |
| `price`, `list_price`, `discount_pct` | 판매가·정가·할인율 |
| `shipping_fee`, `shipping_base_fee`, `free_threshold`, `shipping_note` | 단품 1개 기준 배송비·기본 배송료·무료배송 기준금액·안내 문구 |
| `total` | `price + shipping_fee` (배송비 포함 최종 예상가) |
| `options`, `soldout_options`, `sold_out` | 판매 가능한 옵션 이름 목록, 품절 옵션, 전체 품절 여부 |
| `has_option_surcharge`, `option_surcharge_min`, `extra_options` | 옵션·추가상품 추가금 여부와 최소 추가금 |
| `is_deal`, `drop_amount`, `drop_pct`, `prev_total`, `prev_price`, `prev_date` | 직전 수집 대비 가격 하락(특가) 정보 |
| `is_lowest`, `lowest_total` | 역대 최저가 여부 |
| `stale` | 이번 수집 실패로 직전 성공 데이터를 그대로 보여 주는 상품인지 |
| `collected_at` | 수집 시각 (KST, ISO 8601) |

## 웹앱에서 저장하는 값 (브라우저 localStorage, 모두 `gear:` 접두어)

- `gear:profile` — 발 크기(mm), 배팅장갑 사이즈, 측정일
- `gear:wishlist` — 찜한 상품과 찜 당시 가격
- `gear:prefs` — 탭·정렬·브랜드·특가만/품절 숨김/내 아이 사이즈 토글
- ⚙ 사이즈 설정의 **JSON 내보내기/불러오기**로 백업할 수 있습니다.

## 로컬 실행

```bash
pip install -r requirements.txt
python scraper/collector.py --delay 1.2 --limit 20
python -m http.server 8000   # http://localhost:8000 에서 index.html 확인
```

## 주의

- 개인용 최저가 비교 도구입니다. 가격·배송비·품절 정보는 수집 시점 기준이며, 실제 결제 금액은 옵션·배송지·쿠폰에 따라 달라질 수 있습니다.
- 쇼핑몰 구조가 바뀌면 파서를 수정해야 합니다. `data/status.json`의 몰별 `ok`/`error`를 확인하세요.
- 공개 저장소이므로 개인정보(아이 이름 등)는 담지 않습니다.
