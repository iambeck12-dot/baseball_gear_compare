# ⚾ 야구용품 최저가 비교 (baseball_gear_compare)

야구 전문몰 3곳(**짱베이스볼**, **야구메타**, **스타디움샵**)의 **야구화**·**배팅장갑** 가격을
매일 아침 자동으로 모아, **같은 상품(모델)끼리 한 카드로 묶어 몰별 가격을 나란히 비교**해 주는 개인용 웹앱입니다.
카드에는 최저가(몰 이름 포함)와 `N개 몰 비교` 뱃지가 표시되고, 카드 안에서 몰별 최종 예상가(상품가 + 배송비)를 최저가 순으로 볼 수 있습니다.

- 웹앱: https://iambeck12-dot.github.io/baseball_gear_compare/
- 수집 작업(Actions): https://github.com/iambeck12-dot/baseball_gear_compare/actions/workflows/update.yml

## 구성

| 경로 | 설명 |
|---|---|
| `index.html` | 모바일 우선 웹앱 (정적 페이지, `data/*.json`을 읽어 표시) |
| `scraper/collector.py` | 고도몰 3사 수집기 (Python, requests + beautifulsoup4) |
| `data/gear.json` | 최신 상품 목록 (가격·배송비·옵션·품절·특가 정보·`group_id`·`match_stats`) |
| `data/status.json` | 몰별/품목별 수집 성공 여부·건수·수집 시각(KST)·오류 메시지 |
| `data/history.json` | 직전 대비 가격 하락 계산용 이력 (상품별 최근값·최저가·일별 시계열) |
| `.github/workflows/update.yml` | 매일 07:37 KST(+예비 08:17) 수집 → 커밋 → GitHub Pages 배포 |

## 수집 방식

- 3곳 모두 고도몰(NHN커머스) 기반이라 같은 파서를 사용합니다.
  - 검색 목록: `/goods/goods_search.php?keyword=야구화|배팅장갑[&page=N]`
  - 상세: `/goods/goods_view.php?goodsNo=...`
- 품목당 몰별 최대 40개 상품을 수집하며, 검색 결과에 섞이는 관리용품(클리너·보호대·양말 등)은 제외합니다.
  40개가 안 채워지면 다음 검색 페이지에서 보충합니다(검색 1~3페이지).
  워크플로는 기존처럼 `--limit 20`으로 실행되며, 수집기가 30 미만의 `--limit`을 40으로 보정해 40개를 수집합니다.
- 상세 페이지에서 판매가·정가·브랜드·배송비(무료배송 기준)·사이즈 옵션·품절 옵션·추가옵션(추가금)을 읽습니다.
- 요청 사이에는 1.0~1.5초 간격을 두고, 실패 시 2회까지 재시도합니다.
- robots.txt: 3곳 모두 일반 크롤러 허용입니다. 다만 스타디움샵은 AI 크롤러 이름(ClaudeBot, GPTBot 등)을 막아 두었으므로
  수집기는 일반 브라우저 User-Agent로만 요청하고 하루 1~2회만 실행합니다.
- 한 몰(또는 한 몰의 한 품목)이 실패해도 나머지는 저장되며, 실패한 품목은 직전 성공 데이터를 유지합니다.
  0건/0원은 실패로 간주합니다.

## 같은 상품(모델) 묶기

카드 1개 = 상품 1개입니다. 수집기가 `group_id`를 붙이고 웹앱은 같은 `group_id`를 한 카드로 묶습니다.

1. **1순위 — 모델코드/품번 일치**: 상품명의 영숫자 코드(예: `GW0283`, `L4040…`, `IO1757-517` → `IO1757517`)를 공백·하이픈을 뗀 형태로 비교합니다.
   - `M3000 8F3` ↔ `M30008F3`처럼 공백이 들어간 표기나 `6009955 002` ↔ `6009955-002`도 같은 코드로 봅니다.
   - `1EJEA58045` ↔ `58045`처럼 앞자리가 생략된 품번은 그 짧은 코드가 데이터에서 **유일하게 한 코드에만** 대응할 때만 같은 상품으로 봅니다(모호하면 합치지 않음).
   - 정확히 같은 코드면 브랜드 표기 차이(예: 짱베이스볼 `BMC 강스스튜디오` ↔ 스타디움샵 `강스스튜디오`)도 같은 상품으로 묶습니다. 숫자만 있는 코드는 브랜드가 같을 때만 묶습니다.
   - `3000V8` 같은 모델 라인 표기와 `PROEDGE` 같은 영문 단어는 코드로 보지 않습니다.
2. **2순위 — 브랜드 + 핵심 모델명 토큰**: 코드가 양쪽 다 없는 상품끼리만 브랜드(아디다스/ADIDAS, 미즈노/MIZUNO, 뉴발란스, 언더아머, 골드이스트, 원에이티, 사사키→SSK 등 정규화)와 핵심 모델명 토큰(품목·일반 명사 제거), 색상이 모두 같을 때만 묶습니다.
3. 브랜드만 같거나 코드가 서로 다르면(예: `6012380-100` ↔ `6009955-100`) 합치지 않습니다(보수적).

`gear.json`의 `match_stats`에 전체 그룹 수, 2개 이상 몰 비교 그룹 수, 3개 몰 그룹 수가 기록됩니다.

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
| `name`, `brand`, `brand_norm`, `url`, `image` | 상품명·브랜드·표준 브랜드명(예: 사사키→SSK)·상품 페이지·썸네일 |
| `group_id` | 같은 상품(모델) 묶음 id. 같은 값이면 한 카드로 묶여 몰별 가격이 비교됨 |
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
- `gear:wishlist` — 찜한 상품(그룹 `group_id`)과 찜 당시 최저가. 예전 상품 id 기준 찜은 불러올 때 자동으로 그룹 id로 옮겨집니다.
- `gear:prefs` — 탭·정렬(비교 많은 순/최저가순/상품가 낮은순)·브랜드·특가만/품절 숨김/내 아이 사이즈 토글
- ⚙ 사이즈 설정의 **JSON 내보내기/불러오기**로 백업할 수 있습니다.

## 로컬 실행

```bash
pip install -r requirements.txt
python scraper/collector.py --delay 1.2 --limit 40
python -m http.server 8000   # http://localhost:8000 에서 index.html 확인
```

## 주의

- 개인용 최저가 비교 도구입니다. 가격·배송비·품절 정보는 수집 시점 기준이며, 실제 결제 금액은 옵션·배송지·쿠폰에 따라 달라질 수 있습니다.
- 쇼핑몰 구조가 바뀌면 파서를 수정해야 합니다. `data/status.json`의 몰별 `ok`/`error`를 확인하세요.
- 공개 저장소이므로 개인정보(아이 이름 등)는 담지 않습니다.
