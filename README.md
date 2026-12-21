# ⚾ 야구용품 최저가 비교 (baseball_gear_compare)

야구 전문몰·브랜드 공식몰 **15곳**(**짱베이스볼**, **야구메타**, **스타디움샵**, **야구랜드**, **야구매니아**, **왔베이스볼**, **야구홀릭**, **이데스포츠**, **스카이라인레포츠**, **골드볼파크**, **베이스볼엠**, **야구일번지**, **야구백화점**, **윌슨 코리아**(공식몰), **미즈노 코리아**(공식몰·온라인 야구 상품 없음으로 건너뜀))의
**7개 품목**(**야구화**·**배팅장갑**·**글러브**·**배트**·**헬멧**·**보호대**·**기타용품**) 가격을
매일 새벽 4시·오후 4시 두 번 자동으로 모아, **같은 상품(모델)끼리 한 카드로 묶어 몰별 가격을 비교**해 주는 개인용 웹앱(PWA)입니다.

- 웹앱: https://iambeck12-dot.github.io/baseball_gear_compare/
- 수집 작업(Actions): https://github.com/iambeck12-dot/baseball_gear_compare/actions/workflows/update.yml

> **야수베이스볼**은 네이버 스마트스토어만 확인되고(자사몰 도메인 미확인) 스마트스토어 `robots.txt`가 `Disallow: /`에 429로 차단되므로 억지로 우회하지 않고 수집에서 제외합니다. **미즈노 코리아**는 공식 온라인몰 카탈로그에 야구 카테고리·상품이 없어(전 키워드 검색 0건, `/category/야구/` 404, 2026-12-21 확인) `MALLS`에 두되 요청 없이 `skipped`로 기록합니다. 이 사실은 `data/status.json`·`data/gear.json`의 `excluded_malls`와 앱 출처 패널·푸터에 표시합니다.
>
> **공식몰 배지**: 윌슨 코리아·미즈노 코리아 상품은 `is_official: true`로 표시하고 카드·상세 몰 행·출처 패널에 `공식몰` 배지를 붙입니다. 공식몰 가격은 **공식몰 판매가 기준(회원가·쿠폰·적립금 미반영)**이며, 공식몰 상품은 코드(SKU·윌슨 `A2000-1789` 라인-패턴) 매칭으로만 다른 몰과 묶습니다(이름 토큰 매칭 제외).
>
> **출처(몰별 수집 건수)는 상단 접힘 1줄 토글**(`출처 · N개 몰 ▾`)로 확인합니다.

## 이번 개편(2026-12-21) 화면

- **품목 탭 8개**: 야구화 · 배팅장갑 · 글러브 · 배트 · 헬멧 · 보호대 · 기타용품 · ❤️ 찜 목록. 한 줄 가로 스크롤이며 찜 탭은 오른쪽에 고정됩니다.
- **슬림 목록 카드**: 최저가 한 줄만 깔끔하게 표시합니다(썸네일 72px, `N개 몰 비교`, 상품명 2줄, 브랜드·품목·유소년 배지, 속성 칩 최대 2개, `최저가 금액 + 몰 배지`, 우측 상단 ♡, 하단 `몰별 가격·차트 보기 ›`). **카드에는 쇼핑몰로 바로 가는 링크가 없습니다.**
- **상세 비교 바텀시트**: 카드(이미지·제목·카드 전체)를 누르면 열립니다.
  - 헤더(썸네일·브랜드·품목·연령·속성 칩) → 최저가 요약 → **전체 쇼핑몰 금액 리스트(최저가순)**: 몰 배지·최종 예상가(배송비 포함)·차액(`+N원`)·상품가+배송비·배송 안내·옵션 추가금·옵션/사이즈 목록(품절 옵션 취소선)·상태 배지(특가/역대 최저/품절/이전 수집/내 사이즈/배송비 미확인). **각 몰의 `이 몰에서 보기 ↗` 버튼을 눌렀을 때만** 해당 몰로 이동합니다. 찜 버튼도 여기서 동작합니다.
  - **일별 최저가 추이**: 인라인 SVG 꺾은선 차트 + 추세 배지(`▼ N원 (x%) 내림세` / `▲ N원 (+x%) 오름세` / `― 변동 없음 (유지)` / `첫 수집`). 이력이 1일치뿐이면 오늘 가격 포인트와 "내일 수집부터 일별 추이가 쌓입니다" 안내를 보여 줍니다.
- **정렬**: 비교 많은 순(기본) / 낮은 가격순(최저가) / 높은 가격순 / 인기순 / 상품가 낮은순.
- **인기순**: 고도몰 3사(짱베이스볼·야구메타·스타디움샵)의 판매인기순 검색(`sort=sellcnt`) 결과 순번을 `popular_rank`로 저장해 그룹의 최솟값으로 정렬합니다. 판매순위 정렬을 제공하지 않는 야구랜드·야구일번지·야구백화점 상품은 순위가 `null`로 뒤에 표시되며, 정렬 안내 문구에 이를 명시합니다.
- **성인용 / 유소년용 필터**: 툴바의 `전체 · 성인용 · 유소년용` 세그먼트. 분류 기준은 아래 ‘성인/유소년 분류’ 참고.
- **툴바/필터**: `[정렬][전체|성인용|유소년용][☰ 필터 (적용 개수)]` 한 줄 + 적용 필터 칩(×로 해제). `☰ 필터` 패널 안에 특가만·품절 숨김·내 아이 사이즈·사이즈 설정·브랜드·가격대·품목별 세부 필터가 있습니다.
- **PWA**: `manifest.webmanifest`, `sw.js`, `icons/*.png`와 `update.yml`의 `_site` 복사 단계를 유지합니다(서비스워커는 앱 껍데기만 네트워크 우선 캐시, `data/*.json`은 캐시하지 않음).

## 구성

| 경로 | 설명 |
|---|---|
| `index.html` | 모바일 우선 웹앱 (정적 페이지, `data/*.json`을 읽어 표시) |
| `manifest.webmanifest` | PWA 매니페스트 (`야구용품 비교`, `standalone`, 아이콘 연결) |
| `sw.js` | 서비스워커 (앱 껍데기만 네트워크 우선 캐시, `data/*.json`은 캐시하지 않음) |
| `icons/` | 홈 화면 아이콘 |
| `scraper/collector.py` | 15개 몰 수집기 (Python, requests + beautifulsoup4) |
| `data/gear.json` | 최신 상품 목록 (가격·배송비·옵션·품절·특가·`group_id`·`age_group`·`popular_rank`·`attrs`·`match_stats`) |
| `data/status.json` | 몰별/품목별 수집 성공 여부·건수·수집 시각(KST)·오류·제외 몰(`excluded_malls`) |
| `data/history.json` | 상품별 최근값·최저가·일별 시계열(`series`: `{d, p, t}` 90일) — 특가 계산과 가격 추이 차트에 사용 |
| `.github/workflows/update.yml` | 매일 04:05 · 16:05 KST 수집(+예비 04:45 · 16:45, 해당 회차가 이미 성공했으면 건너뜀) → 커밋 → GitHub Pages 배포 (timeout 30분, 6몰 병렬 수집으로 5~10분) |
| `tests/` | 수집기·프론트 로직 골든 테스트 (`python3 -m unittest discover -s tests`) |

## 수집 방식

### 몰 15곳과 수집 유형

| 몰 | id | 유형 | 목록 | 상세 | 비고 |
|---|---|---|---|---|---|
| 짱베이스볼 | `jjangbaseball` | `godomall` | `/goods/goods_search.php?keyword=…&sort=sellcnt` | `/goods/goods_view.php?goodsNo=…` | 판매인기순 순위 수집 |
| 야구메타 | `baseballmeta` | `godomall` | 위와 같음 | 위와 같음 | 판매인기순 순위 수집 |
| 스타디움샵 | `yagooshop` | `godomall` | 위와 같음 | 위와 같음 | AI 크롤러 차단 규칙 있음 → 일반 UA·하루 1~2회만 |
| 야구랜드 | `yaguland` | `cafe24_mobile` | `https://m.yaguland.com/product/search.html?keyword=…` (모바일 도메인 + Android Chrome UA) | `/product/detail.html?product_no=…` | PC 도메인은 카페24 챌린지로 막혀 모바일로만 수집. 판매인기순 정렬 미지원 |
| 야구일번지 | `yaguno1` | `makeshop` | `https://www.yaguno1.com/shop/shopbrand.html?type=X&xcode=…` (EUC-KR) | `/shop/shopdetail.html?branduid=…` | 키워드 검색 불가 → 카테고리 코드로 수집. 판매인기순 미지원 |
| 야구백화점 | `baseballds` | `makeshop` | `https://www.baseballds.com/shop/shopbrand.html?type=X&xcode=…` (EUC-KR) | `/shop/shopdetail.html?branduid=…` | 카테고리 코드로 수집. **배송비 정보가 상품 페이지에 없음 → `shipping_unknown: true`, `shipping_note: "배송비 미표시(상품 페이지에 배송비 정보 없음)"`로 정직하게 표기** |
| 야구매니아 | `yagumania` | `cafe24_mobile` | `https://m.yagumania.net/product/search.html?keyword=…` (모바일 UA) | `/product/detail.html?product_no=…` | 키워드 검색. `limit_scale 0.6`, `max_pages 3`. 배송비 `3,000원 · 70,000원 이상 무료` 반영 |
| 왔베이스볼 | `whatbaseball` | `cafe24_mobile` (prdList) | `https://m.whatbaseball.com/product/search.html?keyword=…` | 위와 같음 | `ul.prdList > li`, 스펙 라벨(판매가·소비자가·제조사) 판독. 배송비 `2,500원 · 48,000원 이상 무료` |
| 야구홀릭 | `yaguholic` | `cafe24_mobile` (prdList) | `https://m.yaguholic.com/product/search.html?keyword=…` | 위와 같음 | 2단 옵션(색상+사이즈) → 사이즈를 `options`, 색상은 `option_groups`로 분리. `배송 비용 : 무료` 문구 대응 |
| 이데스포츠 | `ideesports` | `cafe24_category` | `https://m.ideesports.com/product/list_thumb.html?cate_no=…` | `/product/detail.html?product_no=…` | 키워드 검색이 1건뿐이라 카테고리 목록으로 수집. 버튼형 옵션(`ul.ec-product-button`), `SOLD OUT` 버튼 품절. 배송비 `3,500원 · 100,000원 이상 무료` |
| 스카이라인레포츠 | `skyline` | `cafe24_category` | `https://skylinebaseball.com/product/list.html?cate_no=…` | 위와 같음 | 카테고리 코드: 야구화 655·배팅장갑 644·글러브 618·배트 603·헬멧/보호대 612·기타 636/649/640. `배송 비용 : 3,000원` |
| 골드볼파크 | `goldballpark` | `godomall` (고도몰5 mplshop_C) | `/goods/goods_search.php?keyword=…` | `/goods/goods_view.php?goodsNo=…` | 가시 가격이 JS 렌더 → `input[name=set_goods_price]` fallback. 배송비 `3,000원 · 50,000원 이상 무료` |
| 베이스볼엠 | `baseballm` | `firstmall` | `/goods/search_list?searchMode=catalog&category=…&page=…&per=40&sorting=ranking` (XHR) | `/goods/view?no=…` | 카탈로그 JS 렌더 → 목록 AJAX 직접 호출(1.0초 간격·캐시). 카테고리 코드: 야구화 0004·배팅장갑 0016·글러브 0003·배트 0002·헬멧/보호대 0008·스포츠보호대 0020·기타 0006/0014. 판매인기순 순위 있음 |
| 윌슨 코리아 | `wilson` | `wilson` (공식몰) | `https://kr.wilson.com/shop/big_section.php?cno1=1072` + AJAX 더보기(`/main/exec.php`) | `/shop/detail.php?pno=…` | 목록을 몰당 1번만 받아 캐시 → 상품명 키워드로 7품목 분류(글러브 61·보호대 11·가방 5·배트 1). `.box.out` 품절. 전 상품 무료배송(사이트 고지). `is_official: true` |
| 미즈노 코리아 | `mizuno` | `unavailable` (공식몰) | — | — | 온라인 카탈로그에 야구 카테고리·상품 없음(검색 0건·`/category/야구/` 404) → 요청 없이 `skipped`. `is_official: true` |

### 품목 7개 · 키워드 · 메이크샵 카테고리 코드

| 품목 | key | 몰당 상한(`limit`) | 고도몰·야구랜드 검색어 | 야구일번지 `xcode` | 야구백화점 `xcode` |
|---|---|---|---|---|---|
| 야구화 | `shoes` | 20 | 야구화 | 023 | 003 |
| 배팅장갑 | `gloves` | 20 | 배팅장갑 | 021 | 005 |
| 글러브 | `glove` | 30 | 유소년 글러브 15 + 글러브 15 | 022 | 001 |
| 배트 | `bat` | 15 | 야구배트 | 024 | 002 |
| 헬멧 | `helmet` | 15 | 헬멧 | 039 | 008 |
| 보호대 | `protector` | 15 | 보호대 | 025 | 008 |
| 기타용품 | `etc` | 18 | 야구가방 8 + 야구유니폼 6 + 야구양말 4 | 026, 028, 030 | 007, 011 |

- 실제 몰당 수집 수는 `min(--limit, 품목 상한)`이고, 신규 몰은 `limit_scale 0.6`을 곱해 조율합니다. 워크플로는 `--limit 20 --delay 1.2`로 실행하며, 15몰은 몰별 독립 세션·호스트로 동시에 돕니다(전체 시간 ≈ 가장 오래 걸리는 몰 하나, 약 4~5분 예상). 실행 마감은 24분(워크플로 30분 − 설치·커밋 여유)이고, 연속 6회 요청 실패 시 그 몰을 `MallAbort`로 중단해 결과 저장·커밋이 반드시 돌게 합니다.
- 한 검색어에서 `limit`을 채우면 다음 페이지로 넘어가고, 한 몰·한 품목이 실패해도 나머지는 저장하며 실패 품목은 직전 성공 데이터(`stale: true`, 최대 72시간)를 유지합니다. 키워드 검색 몰은 0건/0원을 실패로, 카테고리 목록 몰(이데스포츠·스카이라인·베이스볼엠·윌슨)은 그 카테고리에 상품이 원래 없는 경우(0건)를 정상(`empty_category: true`, `ok: true`)으로 봅니다.
- 같은 상품번호가 두 품목 필터에 동시에 걸리면(예: 야구백화점 `xcode=008` → 헬멧·보호대) 먼저 수집된 품목 하나만 남깁니다.
- 요청 간 1.0~1.5초 간격, 실패 시 2회 재시도. `robots.txt`는 **요청 직전 경로별로** 검사합니다(`Fetcher.get`). 4xx는 제한 없음, 5xx·오류는 RFC 9309에 따라 그 몰을 건너뜀(단 지난 확인 결과가 7일 이내면 캐시 사용). 챌린지(카페24 Turnstile·Cloudflare) 감지 시 재시도 없이 그 몰만 `skipped: true`(우회 없음). `skipped`는 실패 배너가 아니라 출처 패널에 `건너뜀 · 사유`로 표시합니다.
- 예비 크론 게이트(`all_ok`)는 성공 몰 또는 **연속 2회 이상 스킵**(일시적 챌린지 아님)이면 통과시키고, 실제 수집 성공 여부는 `all_collected`로 따로 남깁니다.

### 관련성 필터(품목별)

- 공통 `INCLUDE_TERMS`/`EXCLUDE_TERMS_BY_CATEGORY`로 검색·카테고리에 섞여 들어오는 관리용품·부속품을 제외합니다.
  - 배트: `배트 그립·링·가방·커버·스프레이·스틱`, 장비 세트, 헬멧/글러브 등 제외
  - 헬멧: 교체용 패드·내피·익스텐션·커버, `페이스 가드`·안면 가드 단품 제외
  - 보호대: 헬멧·포수 마스크·검투사 가드·오일/스프레이 등 제외
  - 기타용품: 가방·백팩·유니폼·바지·양말·모자·타월 등 포함, 소모품(로진·오일·스프레이·테이프·스티커 등) 제외
  - 배팅장갑: 거치대·건조기·풀세트/선물세트 제외, 야구화: 밴드·고리·바지 제외, 글러브: 기존 규칙 유지

### 성인/유소년 분류 (`item.age_group`)

1. 상품명에 `유소년·주니어·어린이·키즈·초등·청소년·리틀·티볼·T-BALL·와일드키즈·윈드림·슈퍼프로Z·드림즈·디알루키·DEAR ROOKIE`가 있으면 **유소년**. 단 `성인 유소년`처럼 둘 다 표기한 혼합 상품은 옵션 사이즈로 판단합니다.
2. 글러브 라인·등급(`glove_tier`)이 `티볼·입문` 또는 `유소년·주니어`면 **유소년**.
3. 야구화는 옵션 사이즈(숫자 150~320mm)의 최댓값이 235mm 이하이면 **유소년**.
4. 배팅장갑은 옵션의 영문 사이즈가 모두 `YS/YM/YL/YXL/YXXL/JR`이면 **유소년**.
5. 위에 해당하지 않으면 **성인**. (유소년 표기가 없는 상품은 성인용으로 분류한다는 뜻이며, 앱 안내 문구에도 명시)
- 그룹에 여러 몰 상품이 있으면 어느 회원 상품이든 해당 값을 가지면 그 값으로 필터됩니다.

### 품목별 세부 속성 (`item.attrs`)

| 품목 | 키 | 값 |
|---|---|---|
| 야구화 | `shoes_type` | 징스파이크 · 인조잔디화 · 포인트화 · 심판·트레이닝 · 미표기 |
| 배팅장갑 | `batglove_material` | 천연가죽 · 합성·기능성 · 미표기 |
| 글러브 | `glove_position`, `glove_material`, `glove_tier`, `glove_grade` | 아래 ‘글러브 세부 필터’ |
| 배트 | `bat_type` | 알루미늄 · 나무 · 카본·컴포짓 · 펑고·노크 · 트레이닝 · 미표기 |
| 헬멧 | `helmet_type` | 검투사형 · 양귀형 · 외귀형 · 포수형 · 미표기 |
| 보호대 | `protector_part` | 팔꿈치·암가드 · 정강이·다리 · 손·손목 · 안면·몸통 · 미표기 |
| 기타용품 | `etc_kind` | 가방 · 유니폼·의류 · 양말 · 기타 |

## 같은 상품(모델) 묶기

카드 1개 = 상품 1개입니다. 수집기가 `group_id`를 붙이고 웹앱은 같은 `group_id`를 한 카드로 묶습니다. (기존 규칙 유지)

1. **1순위 — 모델코드/품번 일치**: 공백·하이픈을 뗀 영숫자 코드 비교. `1EJEA58045`↔`58045`처럼 앞자리가 생략된 품번은 데이터에서 유일하게 대응할 때만 같은 상품으로 봅니다. `3000V8`·`PROEDGE`·`2026SS`·`230MM` 같은 라인/단어/시즌/사이즈 표기는 코드가 아닙니다. 한 몰 안에서 같은 코드가 서로 다른 상품 2개 이상에 붙으면 시리즈 표기로 보고 매칭에서 뺍니다. 같은 코드라도 투구손·편수/양손·인치가 다르면 합치지 않으며 같은 몰끼리도 합치지 않습니다.
2. **2순위 — 브랜드 + 핵심 모델명 토큰**: 코드가 양쪽 다 없는 상품끼리만 브랜드(정규화)·핵심 토큰·색상이 모두 같을 때 묶습니다.
3. 브랜드만 같거나 코드가 다르면 합치지 않습니다(보수적).

`gear.json`의 `match_stats`에 그룹 수·2개 이상 몰 그룹 수·3개 몰 이상 그룹 수·충돌로 막힌 쌍(`blocked_pairs`)·몰 간 가격 차 30% 이상 그룹(`price_gap_groups`)을 기록합니다.

## 카드 표시 기준

- **최저가**는 품절 상품을 빼고, 이전 수집(`stale`)보다 이번 수집 상품을 우선하며, 내 아이 사이즈 필터가 켜져 있으면 해당 사이즈가 있는 몰을 기준으로 계산합니다.
- 두 몰 이상 최종가가 같으면 모두 `공동 최저가`로 표시하고, 차이가 나면 `다음 몰보다 N원 저렴`을 붙입니다.
- 카드는 대표 정보(썸네일·몰 비교 배지·상품명·브랜드/품목/유소년 배지·속성 칩 2개·최저가 줄·`몰별 가격·차트 보기 ›`·♡ 찜)만 보여 줍니다.
- **쇼핑몰로 가는 링크는 카드가 아니라 상세 비교 창의 `이 몰에서 보기 ↗` 버튼에만 있습니다.**
- 상세 창의 몰 리스트는 최저가 몰 우선 → 품절/이전 수집 뒤 → 최종가 오름차순으로 정렬하며, 최저가 몰 카드에 `최저가` 뱃지와 연한 그린 배경을 줍니다. **야구백화점처럼 배송비가 확인되지 않는 상품은 `배송비 미확인` 뱃지와 `상품가 + 배송비 미확인` 문구로 표시**하며 0원 무료배송으로 표시하지 않습니다.

## 일별 가격 추이 · 특가 기준

- `data/history.json`의 `series[item.id]`는 `{d: 'YYYY-MM-DD', p: 판매가, t: 최종가}` 최근 90일 배열입니다. 같은 날 재수집하면 마지막 포인트를 덮어씁니다.
- 상세 창 차트는 그룹 회원 상품들의 `series`를 날짜별로 합쳐 **그 날짜의 최소 최종가(`t`, 없으면 `p`)**를 그립니다(“일별 최저가, 배송비 포함”).
- 추세 배지는 최근 수집일과 직전 수집일을 비교합니다: 감소 → `▼ N원 (x%) 내림세`, 증가 → `▲ N원 (+x%) 오름세`, 같음 → `― 변동 없음 (유지)`. 첫 수집일(1일치)은 `첫 수집` + “오늘 첫 수집 가격 N원 · 내일 수집부터 일별 추이가 쌓입니다.” 안내.
- 특가(`is_deal`)는 직전 성공 수집의 `total`보다 이번 `total`이 낮을 때, 역대 최저(`is_lowest`)는 저장된 `total` 중 가장 낮을 때 표시합니다. 첫 수집에는 비교 대상이 없으므로 표시하지 않습니다.

## 세부 필터·가격대 필터

- **가격대**(전체 품목 공통): 최종 예상가 기준 `[이상, 미만)` 반열린 구간 — `5만원 미만` / `5만~10만원` / `10만~20만원` / `20만~30만원` / `30만~50만원` / `50만원 이상`.
- **글러브**: 포지션 · 소재(`소가죽 계열` 묶음 옵션 포함) · 라인·등급 · 가죽 등급(뱃지).
  - 포지션: 상품명 표기. 소재: 상품명 + 상세 스펙의 `소재/재질/가죽/원단` 문구(키 뒤 60자, 부속 부위 제외, 문장형 비교문 기각, `Top Grain` → 천연가죽). 라인·등급: 상품명 라인 표기. 가죽 등급: 상세에 명시된 `N등급 가죽` / `최고등급 가죽`만.
- **나머지 품목**: 위 ‘품목별 세부 속성’의 키를 그대로 드롭다운 필터로 사용합니다(`CATEGORY_FILTERS`).
- 모든 필터는 그룹 단위(몰 상품 중 하나라도 값을 가지면)로 적용되고, `⚙ 필터` 패널과 활성 필터 칩(×)으로 다룹니다.
- 새 품목·속성 확장: `scraper/collector.py`의 `CATEGORY_ATTR_EXTRACTORS`에 추출 함수를 등록하고(`item.attrs`에 저장), `index.html`의 `CATEGORY_FILTERS`에 `{ key, label, attr, allLabel, order }`를 추가하면 필터 UI·카드 칩·필터 조건이 자동으로 붙습니다.
- 추출 규칙 골든 테스트: `tests/test_glove_attrs.py`, `tests/test_collector_multi.py`. 프론트 로직 테스트: `tests/test_ui_logic.py`(quickjs + DOM 스텁 — 정렬·연령 필터·상세 모달·차트 변형).

## 데이터 필드 (`data/gear.json` items)

| 필드 | 설명 |
|---|---|
| `id` | `{몰}:{상품번호}` |
| `mall`, `mall_name`, `goods_no`, `category`, `category_key` | 몰/품목 식별 |
| `name`, `brand`, `brand_norm`, `url`, `image` | 상품명·브랜드·표준 브랜드명·상품 페이지·썸네일 |
| `group_id` | 같은 상품(모델) 묶음 id |
| `price`, `list_price`, `discount_pct` | 판매가·정가·할인율 |
| `shipping_fee`, `shipping_base_fee`, `free_threshold`, `shipping_note`, `shipping_unknown` | 배송비·기본 배송료·무료배송 기준·안내 문구·배송비 미확인 여부(야구백화점) |
| `total` | `price + shipping_fee` (배송비 포함 최종 예상가). 배송비 미확인 몰은 상품가와 같고 UI에서 `배송비 미확인`으로 표시 |
| `options`, `soldout_options`, `sold_out` | 판매 가능 옵션 · 품절 옵션 · 전체 품절 |
| `has_option_surcharge`, `option_surcharge_min`, `extra_options` | 옵션·추가상품 추가금 |
| `attrs` | 품목별 세부 속성 (위 ‘품목별 세부 속성’) |
| `age_group` | `성인` 또는 `유소년` (위 ‘성인/유소년 분류’) |
| `popular_rank` | 고도몰 판매인기순(`sort=sellcnt`) 검색 순번(검색어별 1부터). 미지원 몰은 `null`. 그룹 정렬에는 회원 중 최솟값 사용 |
| `popular_source` | `"sellcnt"` 또는 `null` |
| `is_deal`, `drop_amount`, `drop_pct`, `prev_total`, `prev_price`, `prev_date` | 직전 수집 대비 가격 하락(특가) |
| `is_lowest`, `lowest_total` | 역대 최저가 여부 |
| `stale` | 이번 수집 실패로 직전 성공 데이터를 보여 주는 상품인지 |
| `collected_at` | 수집 시각 (KST, ISO 8601) |

`gear.json` 루트에는 `version: 2`, `categories`(7개), `malls`(15개, `type`·`official` 포함), `excluded_malls`, `match_stats`, `items`가 있습니다.

## 웹앱에서 저장하는 값 (브라우저 localStorage, 모두 `gear:` 접두어)

- `gear:profile` — 발 크기(mm), 배팅장갑 사이즈, 글러브 크기(인치), 측정일
- `gear:wishlist` — 찜한 상품(그룹 `group_id`)과 찜 당시 최저가. 예전 상품 id 기준 찜은 불러올 때 그룹 id로 자동 이동
- `gear:prefs` — version 4: 탭·정렬(`compare/total/total_desc/popular/price`)·연령(`age`: `''/'성인'/'유소년'`)·브랜드·특가만/품절 숨김/내 아이 사이즈·가격대·카테고리별 세부 필터(`catFilters`)
- ⚙ 사이즈 설정의 **JSON 내보내기/불러오기**로 백업할 수 있습니다(연령 필터 포함).

## 로컬 실행 · 테스트

```bash
pip install -r requirements.txt
python3 -m unittest discover -s tests          # 수집기·프론트 로직 테스트 47개
python3 scraper/collector.py --delay 1.2 --limit 20
# 디버그: 한 몰/한 품목만, 적은 수로
python3 scraper/collector.py --only-mall yaguland --only-category helmet --limit 2 --data-dir /tmp/gear-test
python3 -m http.server 8000   # http://localhost:8000 에서 index.html 확인
```

## 주의

- 개인용 최저가 비교 도구입니다. 가격·배송비·품절 정보는 수집 시점 기준이며 실제 결제 금액은 옵션·배송지·쿠폰에 따라 달라질 수 있습니다.
- 야구백화점은 상품 페이지에 배송비 정보가 없어 `배송비 미확인`으로 표시합니다(실제 배송비는 몰에서 확인 필요).
- 쇼핑몰 구조가 바뀌면 파서를 수정해야 합니다. `data/status.json`의 몰별 `ok`/`error`를 확인하세요.
- 공개 저장소이므로 개인정보(아이 이름 등)는 담지 않습니다.
