#!/usr/bin/env python3
"""야구용품 최저가 비교 - 야구 전문몰 15곳 가격 수집기(목록 페이지 중심 전체 수집).

- 수집 방식(2026-12-21 전환): 상세페이지를 건별로 열지 않고 **목록 페이지(검색·카테고리)** 에서
  한 번에 여러 상품의 상품명·판매가·정가·썸네일·상품 링크·품절 배지(가능한 몰)를 읽는다.
  그래서 품목·몰별 상한을 크게 늘려(최대 12페이지·항목 상한) 쇼핑몰 상품을 최대한 빠짐없이 모은다.
  상세페이지 전용 정보(옵션·가죽 소재·추가옵션·개별 배송비)는 목록에 없으므로
  옵션은 비우고, 소재 등 속성은 '미표기'(상품명 기반 파싱만), 배송비는 목록 표시값 또는
  몰 기본 배송비 정책(shipping_estimated=true, 노트에 '(몰 기본)')으로 정직하게 채운다.
  기존 상세 파서(parse_*_detail)는 단위 테스트·향후 상세 보완용으로 남겨 둔다.

- 품목(7): 야구화, 배팅장갑, 글러브, 배트, 헬멧, 보호대, 기타용품(가방·유니폼·양말 등)
- 몰(15):
  - 고도몰: 짱베이스볼·야구메타·스타디움샵, 골드볼파크(고도몰5)
  - 카페24 모바일 검색: 야구랜드·야구매니아(df_prl 스킨), 왓베이스볼·야구홀릭(prdList 스킨)
  - 카페24 모바일 카테고리: 이데스포츠·스카이라인레포츠(검색 결과가 없거나 적어 카테고리 목록 사용)
  - 메이크샵: 야구일번지·야구백화점
  - 퍼스트몰: 베이스볼엠(/goods/search_list 목록 + /goods/view 상세)
  - 자체몰: 윌슨 코리아(공식몰, big_section.php?cno1=1072 + AJAX 더보기, 이름 기반 품목 분류)
  - 미즈노 코리아(공식몰): 온라인 카탈로그에 야구 카테고리·상품이 없어 매 실행 '건너뜀(skipped)'으로 상태만 기록
  - 야수베이스볼은 네이버 스마트스토어만 있고 robots.txt Disallow: / · 429 차단으로 수집하지 않는다(상태에 제외 사유 기록).
- 흐름: 목록 수집(고도몰은 판매인기순 sort=sellcnt) -> 관련 상품 필터 -> 목록 데이터로 상품 항목 생성(상세페이지 미접속)
- 출력: data/gear.json, data/status.json, data/history.json
- 한 몰(또는 한 몰의 한 품목)이 실패해도 나머지는 유지하고, 실패한 품목은 직전 성공 데이터를 보존한다.
- 챌린지(Cloudflare·카페24 Turnstile)나 robots.txt 차단을 감지하면 그 몰만 skipped 로 표시하고 전체 실행은 계속한다.
- 0건/0원은 실패로 간주한다(단, 카테고리 목록 자체가 비어 있는 신규 몰은 예외).
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

KST = timezone(timedelta(hours=9))

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
}
# 카페24 모바일 몰 공통 UA(PC 도메인은 카페24 챌린지가 뜨고 모바일 도메인은 열린다)
MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)

# 몰 기본 배송비 정책(2026-12-21 상세 수집 데이터로 확인한 몰별 공통 정책).
#  - 목록 페이지만 수집하면 상품별 배송비가 안 보이므로 아래 정책으로 계산한다.
#  - 계산 결과는 item.shipping_estimated=True, shipping_note 끝에 '(몰 기본)'을 붙여 정직하게 표시한다.
#  - {"free": True}: 전 상품 무료배송 / {"base": n, "free_over": m}: m원 이상 무료(없으면 고정)
#  - {"unknown": True}: 배송비 미표시 / {"list_only": True}: 목록 표시값만 신뢰, 없으면 미확인
#  - mixed: 상품별로 무료·유료가 섬이는 몰(기본 정책으로 계산하되 노트에 '상품별 상이'를 붙임)
SHIPPING_DEFAULTS = {
    "jjangbaseball": {"base": 2800, "free_over": 49000},
    "baseballmeta": {"base": 3000, "free_over": 50000},
    "yagooshop": {"base": 3000, "free_over": 49000},
    "yaguland": {"free": True},
    "yaguno1": {"base": 3000, "free_over": 50000},
    "baseballds": {"unknown": True, "note": "배송비 미표시(상품 페이지에 배송비 정보 없음)"},
    "yagumania": {"base": 3000, "free_over": 70000, "mixed": True},
    "whatbaseball": {"base": 2500, "free_over": 48000, "mixed": True},
    "yaguholic": {"free": True},
    "ideesports": {"base": 3500, "free_over": 100000, "mixed": True},
    "skyline": {"base": 3000},
    "goldballpark": {"base": 3000, "free_over": 50000},
    "baseballm": {"list_only": True},
    "wilson": {"free": True},
}

MALLS = {
    "jjangbaseball": {"name": "짱베이스볼", "base": "https://www.jjangbaseball.com", "type": "godomall",
                     "max_pages": 12, "max_items": 700},
    "baseballmeta": {"name": "야구메타", "base": "https://baseballmeta.com", "type": "godomall",
                    "max_pages": 12, "max_items": 700},
    "yagooshop": {"name": "스타디움샵", "base": "https://www.yagooshop.com", "type": "godomall",
                 "max_pages": 12, "max_items": 700},
    # 야구랜드: PC 도메인은 카페24 챌린지로 막혀 모바일 도메인 + 모바일 UA로만 수집한다.
    "yaguland": {
        "name": "야구랜드", "base": "https://m.yaguland.com", "type": "cafe24_mobile", "skin": "df_prl",
        "mobile_ua": MOBILE_UA, "max_pages": 12, "max_items": 600,
    },
    # 메이크샵 2곳: 키워드 검색이 막혀 있어 카테고리 목록(shopbrand.html)으로 수집한다(EUC-KR).
    "yaguno1": {"name": "야구일번지", "base": "https://www.yaguno1.com", "type": "makeshop", "encoding": "cp949",
               "max_pages": 8, "max_items": 600},
    "baseballds": {"name": "야구백화점", "base": "https://www.baseballds.com", "type": "makeshop", "encoding": "cp949",
                  "max_pages": 8, "max_items": 600},
    # ------------------------------------------------------------------
    # 2026-12-21 신규 9몰 (mall-discovery-2026-12-21.md 검증 결과)
    #   - official: 브랜드 공식몰(정가 기준선) -> item.is_official / UI '공식몰' 배지
    #   - type "cafe24_mobile": 키워드 검색(/product/search.html?keyword=), skin 별 목록 파서
    #   - type "cafe24_category": 검색이 없거나 적어 카테고리 목록(list.html?cate_no=) 사용
    # ------------------------------------------------------------------
    "yagumania": {
        "name": "야구매니아", "base": "https://m.yagumania.net", "type": "cafe24_mobile", "skin": "df_prl",
        "mobile_ua": MOBILE_UA, "max_pages": 12, "max_items": 500,
    },
    "whatbaseball": {
        "name": "왓베이스볼", "base": "https://m.whatbaseball.com", "type": "cafe24_mobile", "skin": "prdlist",
        "mobile_ua": MOBILE_UA, "max_pages": 12, "max_items": 500,
    },
    "yaguholic": {
        "name": "야구홀릭", "base": "https://m.yaguholic.com", "type": "cafe24_mobile", "skin": "prdlist",
        "mobile_ua": MOBILE_UA, "max_pages": 12, "max_items": 500,
    },
    "ideesports": {
        "name": "이데스포츠", "base": "https://m.ideesports.com", "type": "cafe24_category", "skin": "ideesports",
        "mobile_ua": MOBILE_UA, "max_pages": 12, "max_items": 120,
    },
    "skyline": {
        "name": "스카이라인레포츠", "base": "https://skylinebaseball.com", "type": "cafe24_category", "skin": "skyline",
        "mobile_ua": MOBILE_UA, "max_pages": 12, "max_items": 400,
    },
    "mizuno": {
        "name": "미즈노 코리아", "base": "https://kor.mizuno.com", "type": "unavailable", "official": True,
        "skip_reason": "공식몰 온라인 카탈로그에 야구 카테고리·상품이 없음(검색 결과 0건 · /category/야구/ 404)",
    },
    "goldballpark": {
        "name": "골드볼파크", "base": "https://www.goldballpark.co.kr", "type": "godomall",
        "max_pages": 12, "max_items": 500,
    },
    "baseballm": {
        "name": "베이스볼엠", "base": "https://baseballm.com", "type": "firstmall",
        "max_pages": 10, "max_items": 400,
    },
    "wilson": {
        "name": "윌슨 코리아", "base": "https://kr.wilson.com", "type": "wilson", "official": True,
        "max_pages": 5, "max_items": 100,
    },
}
for _mid, _pol in SHIPPING_DEFAULTS.items():
    MALLS[_mid]["shipping"] = _pol

# 수집하지 않는 몰(억지 우회 없이 정직하게 상태에 남긴다)
EXCLUDED_MALLS = [
    {"id": "yasubaseball", "name": "야수베이스볼",
     "reason": "네이버 스마트스토어만 확인(자사몰 도메인 미확인) · 스마트스토어 robots.txt Disallow: / 및 429 차단"},
]

# 품목별 '몰당 최대 수집 수'(limit)와 검색어(고도몰·야구랜드), 메이크샵 카테고리 코드(xcode),
# 카페24 카테고리(cafe24_cate)·퍼스트몰 카테고리(firstmall) 코드.
# 목록 페이지 중심 수집(2026-12-21): 상세페이지를 열지 않으므로 품목별 상한을 100~160개로 크게 늘렸다.
# (실제 최대 수는 몰의 max_items·max_pages, 그리고 main 의 --limit·24분 실행 마감이 함께 제한한다)
CATEGORIES = [
    {"key": "shoes", "label": "야구화", "limit": 100,
     "searches": [{"keyword": "야구화"}],
     "makeshop": {"yaguno1": ["023"], "baseballds": ["003"]},
     "cafe24_cate": {"ideesports": ["346"], "skyline": ["655"]},
     "firstmall": {"baseballm": ["0004"]}},
    {"key": "gloves", "label": "배팅장갑", "limit": 100,
     "searches": [{"keyword": "배팅장갑"}],
     "makeshop": {"yaguno1": ["021"], "baseballds": ["005"]},
     "cafe24_cate": {"ideesports": ["353"], "skyline": ["644"]},
     "firstmall": {"baseballm": ["0016"]}},
    # 글러브(야수·투수·포수·1루 미트 포함): 초3 유소년용이 많은 '유소년 글러브'를 먼저,
    # 일반 '글러브'도 함께 수집한다(키 'gloves'는 배팅장갑, 글러브는 'glove').
    {"key": "glove", "label": "글러브", "limit": 140,
     "searches": [{"keyword": "유소년 글러브", "limit": 50}, {"keyword": "글러브", "limit": 90}],
     "makeshop": {"yaguno1": ["022"], "baseballds": ["001"]},
     "cafe24_cate": {"ideesports": ["404"], "skyline": ["618"]},
     "firstmall": {"baseballm": ["0003"]}},
    {"key": "bat", "label": "배트", "limit": 90,
     "searches": [{"keyword": "야구배트"}],
     "makeshop": {"yaguno1": ["024"], "baseballds": ["002"]},
     "cafe24_cate": {"ideesports": ["291"], "skyline": ["603"]},
     "firstmall": {"baseballm": ["0002"]}},
    {"key": "helmet", "label": "헬멧", "limit": 70,
     "searches": [{"keyword": "헬멧"}],
     "makeshop": {"yaguno1": ["039"], "baseballds": ["008"]},
     "cafe24_cate": {"ideesports": ["599"], "skyline": ["612"]},
     "firstmall": {"baseballm": ["0008"]}},
    {"key": "protector", "label": "보호대", "limit": 70,
     "searches": [{"keyword": "보호대"}],
     "makeshop": {"yaguno1": ["025"], "baseballds": ["008"]},
     "cafe24_cate": {"ideesports": ["599"], "skyline": ["612"]},
     "firstmall": {"baseballm": ["0008", "0020"]}},
    {"key": "etc", "label": "기타용품", "limit": 100,
     "searches": [{"keyword": "야구가방", "limit": 40}, {"keyword": "야구유니폼", "limit": 35}, {"keyword": "야구양말", "limit": 25}],
     "makeshop": {"yaguno1": ["026", "028", "030"], "baseballds": ["007", "011"]},
     "cafe24_cate": {"ideesports": ["172", "598"], "skyline": ["636", "649", "640"]},
     "firstmall": {"baseballm": ["0006", "0014"]}},
]

# 품목별 관련성 필터: 검색 결과에 섞이는 용품/관리도구를 제외한다.
INCLUDE_TERMS = {
    "shoes": ["야구화", "인조잔디화", "징스파이크", "징 스파이크", "포인트화", "심판화", "트레이닝화", "징일체형", "일체형징"],
    "gloves": ["배팅장갑", "배팅 장갑", "타자장갑", "타자 장갑", "배팅글러브", "배팅 글러브"],
    "glove": ["글러브", "미트"],
    "bat": ["배트"],
    "helmet": ["헬멧"],
    "protector": ["보호대", "가드", "프로텍터", "보호패드", "보호장비", "보호용품", "슬라이딩 미트", "슬라이딩미트"],
    "etc": ["가방", "백팩", "더플", "유니폼", "바지", "양말", "모자", "타월", "물통", "보관함", "볼가방", "장비가방"],
}
EXCLUDE_TERMS = [
    "보호용 가드", "보호대", "클리너", "스프레이", "아대", "관리 도구", "관리도구",
    "커버", "주머니", "양말", "인솔", "깔창", "끈", "왁스", "오일", "가방", "모자",
    "헬멧", "배트", "글러브", "로진", "테이프", "파우치", "브러시", "스티커", "방수",
]
# 글러브 검색에는 '글러브'가 당연히 들어가므로 '글러브'만 빼고, 대신 배팅장갑·중고·B품·
# 관리용품·글러브+배트 선물세트·이너글러브/키링·수선 서비스 등을 제외한다.
GLOVE_EXTRA_EXCLUDE = [
    "배팅장갑", "배팅 장갑", "배팅", "타자장갑", "타격장갑",
    "중고", "B품", "리퍼브", "선물세트", "쉐이퍼", "망치", "글러브망치", "안전공",
    "이너", "속장갑", "수비장갑", "키링", "열쇠고리", "미니어처", "미니글러브", "미니 글러브",
    "장식용", "수선", "형잡기", "스팀", "전시상품", "반품",
]
EXCLUDE_TERMS_BY_CATEGORY = {
    "glove": [t for t in EXCLUDE_TERMS if t != "글러브"] + GLOVE_EXTRA_EXCLUDE,
    # '배팅글러브'처럼 표기한 배팅장갑이 '글러브' 제외어에 걸리지 않게 한다.
    # ('선물' 단독은 '선물포장 가능' 문구에 걸릴 수 있어 제외어로 쓰지 않는다)
    "gloves": [t for t in EXCLUDE_TERMS if t != "글러브"] + ["거치", "건조", "풀세트", "선물세트", "3종", "걸이"],
    # 야구화: 밴드·고리·바지 같은 부속/의류를 뺀다.
    "shoes": list(EXCLUDE_TERMS) + ["밴드", "고리", "바지", "건조", "거치"],
    # 배트: 배트 그립·링·가방·커버·스프레이 같은 부속품/관리용품과 장비 세트를 뺀다.
    #  '링'·'그립' 같은 짧은 단어는 '롤링스'·'그립감'에 걸리므로 구체어만 쓴다.
    "bat": ["가방", "배트백", "커버", "배트그립", "배트 그립", "그립테이프", "그립 테이프", "파워그립",
            "배트링", "웨이트링", "도넛링", "스프레이", "스틱", "오일", "테이프", "보관", "거치", "진열",
            "미니", "키링", "파우치", "세트", "브러시", "스티커", "양말", "모자", "헬멧", "글러브",
            "배팅장갑", "보호대", "케이스", "수리", "바늘", "끈", "타월"],
    # 헬멧: 교체용 패드/내피·익스텐션·커버 같은 부속품과 얼굴 가드 단품을 뺀다.
    #  '안면'은 '안면보호 검투사 헬멧' 같은 정상 헬멧을 뺄 수 있어 쓰지 않는다.
    "helmet": ["패드", "내피", "이너패드", "익스텐션", "커버", "가방", "케이스", "스티커", "수리", "교체",
               "클리너", "스프레이", "타월", "키링", "미니", "마우스피스", "페이스가드", "페이스 가드", "안면가드"],
    # 보호대: 헬멧·포수 마스크·검투사 가드와 관리/부속품을 뺀다.
    "protector": ["헬멧", "마스크", "검투사", "커버", "가방", "파우치", "스티커", "스프레이", "테이프", "클리너",
                  "수리", "끈", "오일", "미니", "키링"],
    # 기타용품: 가방·유니폼·양말·모자 등은 남기고 소모품·관리용품만 뺀다.
    "etc": ["클리너", "스프레이", "스티커", "테이프", "로진", "오일", "브러시", "글러브", "헬멧",
            "야구화", "배팅장갑", "보호대", "인솔", "깔창", "끈", "왁스", "방수", "주머니", "키링", "미니"],
}

KNOWN_BRANDS = [
    "뉴발란스", "나이키", "아식스", "미즈노", "아디다스", "언더아머", "SSK", "에스에스케이",
    "프랭클린", "롤링스", "윌슨", "제트", "ZETT", "데상트", "푸마", "골드이스트", "마루치",
    "브렛", "아곤", "모리모토", "브루스볼트", "원에이티", "JAX", "사사키", "이보",
    "루이빌슬러거", "매직스페이스", "비크", "크라운", "스톰", "코스타", "하타케야마",
]


# ---------------------------------------------------------------------------
# 공통 유틸
# ---------------------------------------------------------------------------

def now_kst() -> datetime:
    return datetime.now(KST)


STALE_MAX_HOURS = 72


def _young_enough(it: dict, now: datetime) -> bool:
    """보존(stale) 상품이 너무 오래되지 않았는지(기본 72시간) — 며칠 전 가격이 최저가로 남지 않게."""
    ts = it.get("collected_at")
    if not ts:
        return False
    try:
        return (now - datetime.fromisoformat(ts)).total_seconds() < STALE_MAX_HOURS * 3600
    except (ValueError, TypeError):
        return False


def to_int(text) -> int | None:
    """'104,000원' -> 104000."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return int(text)
    m = re.search(r"([\d,]+)", str(text))
    if not m:
        return None
    digits = m.group(1).replace(",", "")
    return int(digits) if digits.isdigit() else None


def squash(text) -> str:
    return " ".join((text or "").replace("\xa0", " ").split())


MIN_SANE_PRICE = 1000


def parse_price_amounts(text) -> list[int]:
    """텍스트에서 1,000원 이상 금액을 순서대로 뽑는다.

    - '12.5%' 같은 할인율 표기는 금액으로 읽지 않도록 먼저 지운다.
    - '35% 3,900원' → [3900], '6,000원' → [6000].
    """
    t = re.sub(r"\d+(?:\.\d+)?\s*%", " ", squash(str(text or "")))
    out: list[int] = []
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", t):
        digits = m.group(0).replace(",", "").split(".")[0]
        if digits.isdigit():
            v = int(digits)
            if v >= MIN_SANE_PRICE:
                out.append(v)
    return out


def element_price(el) -> int | None:
    """가격 요소에서 취소선(del/s/strike)·할인율 퍼센트를 빼고 판매가 금액을 읽는다.

    예: <strong class="item_price"><del>50,000</del> 43,750원</strong> → 43750
    실패용 HTML: <strong><span class="jj_pct">35%</span> 3,900원</strong> → 3900
    """
    if el is None:
        return None
    frag = BeautifulSoup(str(el), "html.parser")
    for tag in frag.select("del, s, strike, .jj_pct, .item_dc_per, .discount_rate, .percent, .per"):
        tag.decompose()
    vals = parse_price_amounts(frag.get_text(" ", strip=True))
    return vals[0] if vals else None


def element_original_price(el) -> int | None:
    """취소선 정가 요소에서 금액을 읽는다(없으면 None)."""
    if el is None:
        return None
    vals = parse_price_amounts(el.get_text(" ", strip=True))
    return vals[0] if vals else None


def load_json(path: Path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path: Path, data, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    tmp.replace(path)


def guess_brand(name: str) -> str:
    upper = name.upper()
    for b in KNOWN_BRANDS:
        if b.upper() in upper:
            return b
    token = re.sub(r"^[\[\(]+|[\[\]\(\)]+$", "", name.split(" ")[0]).strip()
    return token[:20] if token else "기타"


def clean_brand(raw: str | None, name: str) -> str:
    if raw:
        b = re.sub(r"\(.*?\)", "", raw).strip().strip("[]").strip()
        if b:
            return b[:30]
    return guess_brand(name)


# ---------------------------------------------------------------------------
# 동일 상품(모델) 묶기
#   카드 1개 = 상품 1개. 같은 상품(같은 모델·컬러 SKU)이 여러 몰에 있으면 한 카드로 묶어
#   몰별 가격을 나란히 비교한다.
#   1순위: 상품명의 모델코드/품번 일치(공백·하이픈 등 표기 차이와 1EJEA58045↔58045 같은
#          앞자리 생략은 애매하지 않을 때만 같은 코드로 본다)
#   2순위: 코드가 없는 상품끼리만 브랜드 + 핵심 모델명 토큰 + 색상이 모두 같을 때
#   브랜드만 같거나 다른 코드면 합치지 않는다(보수적).
# ---------------------------------------------------------------------------

BRAND_ALIASES = [
    ("뉴발란스", "뉴발란스"), ("NEW BALANCE", "뉴발란스"), ("NEWBALANCE", "뉴발란스"),
    ("아디다스", "아디다스"), ("ADIDAS", "아디다스"),
    ("미즈노", "미즈노"), ("MIZUNO", "미즈노"),
    ("나이키", "나이키"), ("NIKE", "나이키"),
    ("아식스", "아식스"), ("ASICS", "아식스"),
    ("언더아머", "언더아머"), ("UNDER ARMOUR", "언더아머"), ("UNDERARMOUR", "언더아머"),
    ("에스에스케이", "SSK"), ("사사키", "SSK"), ("SSK", "SSK"),
    ("프랭클린", "프랭클린"), ("FRANKLIN", "프랭클린"),
    ("롤링스", "롤링스"), ("RAWLINGS", "롤링스"),
    ("윌슨", "윌슨"), ("WILSON", "윌슨"),
    ("제트", "제트"), ("ZETT", "제트"),
    ("데상트", "데상트"), ("DESCENTE", "데상트"),
    ("푸마", "푸마"), ("PUMA", "푸마"),
    ("골드이스트", "골드이스트"),
    ("마루치", "마루치"), ("MARUCCI", "마루치"),
    ("브렛프로", "브렛"), ("브렛", "브렛"),
    ("아곤", "아곤"),
    ("모리모토", "모리모토"), ("MORIMOTO", "모리모토"),
    ("브루스볼트", "브루스볼트"),
    ("원에이티", "원에이티"),
    ("JAX", "JAX"),
    ("루이빌슬러거", "루이빌슬러거"),
    ("매직스페이스", "매직스페이스"),
    ("하타케야마", "하타케야마"),
    ("스파이더", "스파이더"),
    ("윌비플레이", "윌비플레이"),
    ("장인베이스볼", "장인베이스볼"),
    ("프로스펙스", "프로스펙스"), ("PRO-SPECS", "프로스펙스"),
    ("강스스튜디오", "강스스튜디오"), ("강스", "강스스튜디오"),
    ("BMC", "BMC"),
    ("BBK", "BBK"),
    ("도코마", "도코마"), ("도쿠마", "도코마"),
    ("러펠스", "러펠스"),
    ("리복", "리복"), ("REEBOK", "리복"),
    ("이스턴", "이스턴"), ("EASTON", "이스턴"),
    ("하이골드", "하이골드"),
    ("타마자와", "타마자와"), ("TAMAZAWA", "타마자와"),
    ("버클러", "버클러"), ("BUCKLER", "버클러"),
    ("섀도우", "섀도우"), ("SHADOW", "섀도우"),
    ("글러브스튜디오", "글러브스튜디오"),
    ("고릴라", "고릴라"), ("GORILLA", "고릴라"),
    ("스톰", "스톰"), ("STORM", "스톰"),
    ("인코자바", "인코자바"),
    ("다비드", "다비드"), ("DAVID", "다비드"),
    ("구보타슬러거", "구보타슬러거"),
    ("알티스", "알티스"),
    ("스사노", "스사노"),
    ("YGS", "YGS"),
    ("KBO", "KBO"),
    ("비크", "비크"), ("크라운", "크라운"), ("코스타", "코스타"), ("이보", "이보"),
]
_BRAND_RES = []
for _alias, _canon in sorted(BRAND_ALIASES, key=lambda x: -len(x[0])):
    if re.fullmatch(r"[A-Za-z0-9 \-]+", _alias):
        _pat = re.compile(r"(?<![A-Z0-9])" + re.escape(_alias.upper()) + r"(?![A-Z0-9])")
    else:
        _pat = None
    _BRAND_RES.append((_alias, _canon, _pat))

CODE_RE = re.compile(r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$")
VOWELS = set("AEIOUY")
SERIES_RE = re.compile(r"^\d{3,4}V\d{1,2}$")  # 3000V8, 4040V8 같은 모델 라인 표기(색상 무관)
SIZE_TOKEN_RE = re.compile(
    r"^(?:\d{2,3}(?:MM|CM)|\d{1,2}(?:\.\d{1,2})?(?:IN|INCH)|X{0,3}[SML]|XS|SS|LL|\d?XL|JR"
    r"|(?:19|20)?\d{2}(?:SS|FW|AW|SA))$")  # 사이즈·시즌 표기는 코드가 아님

COLOR_WORDS = [
    "스카이블루", "라이트그레이", "다크스모크그레이", "다크그레이", "브라이트그레이프", "볼트아이스",
    "화이트", "블랙", "네이비", "레드", "블루", "그레이", "핑크", "민트", "옐로우", "옐로", "퍼플",
    "오렌지", "골드", "실버", "베이지", "브라운", "바닐라", "라벤더", "올리브", "카키", "그린",
    "와인", "밀리터리", "스칼렛", "스모크", "아이스", "볼트", "코트", "로얄", "카모",
    "차콜", "크림", "아이보리", "코랄", "버건디", "제트블랙",
]
COLOR_NORM = {"옐로": "옐로우", "다크스모크그레이": "스모크그레이"}

GENERIC_WORDS = [
    "인조잔디화", "인조잔디", "징스파이크화", "징스파이크", "징일체형", "일체형징", "일체형", "일체",
    "포인트화", "트레이닝화", "야구화", "야구", "징화", "스파이크", "징",
    "배팅장갑", "배팅", "장갑", "타자장갑", "타자", "타격장갑", "야구장갑",
    "글러브", "미트", "야구글러브", "포수미트", "1루미트",
    "신형", "구형", "정품", "공식", "국내", "정식", "선수지급용", "지급용", "선수", "모델",
    "한정판", "한정", "양손", "양손용", "편수", "우타자용", "좌타자용",
]

# 속성(투구손·타격손, 편수/양손, 인치) — 같은 코드라도 이런 속성이 다르면 다른 상품으로 본다.
HAND_RES = [("R", re.compile(r"우투|우타|(?<![A-Z])RHT(?![A-Z])")),
            ("L", re.compile(r"좌투|좌타|(?<![A-Z])LHT(?![A-Z])"))]
PACK_RES = [("1", re.compile(r"편수|1개입|한쪽")),
            ("2", re.compile(r"양손|2개입|켤레"))]
INCH_RE = re.compile(r"(\d{1,2}(?:\.\d{1,2})?)\s*(?:인치|INCH|IN(?![A-Z0-9])|\"|″)")
INCH_HALF_RE = re.compile(r"(\d{1,2})\s+1\s*/\s*2\s*(?:인치|INCH|IN(?![A-Z0-9])|\"|″)")


def canonical_brand(name: str, brand_field: str = "") -> str:
    """상품명에서 브랜드를 찾아 표준 이름으로 바꾼다(사사키→SSK, 뉴발란스/New Balance 등)."""
    up = unicodedata.normalize("NFKC", name or "").upper()
    best = None  # (position, -alias_len, canonical)
    for alias, canon, pat in _BRAND_RES:
        if pat is not None:
            m = pat.search(up)
            pos = m.start() if m else -1
        else:
            pos = up.find(alias)
        if pos >= 0:
            cand = (pos, -len(alias), canon)
            if best is None or cand < best:
                best = cand
    if best:
        return best[2]
    bf = (brand_field or "").strip()
    if bf:
        bup = unicodedata.normalize("NFKC", bf).upper()
        for alias, canon, pat in _BRAND_RES:
            if alias.upper() == bup or (pat is not None and pat.search(bup)):
                return canon
        return bf[:30]
    return "기타"


def _code_tokens(name: str) -> list[str]:
    """코드 추출용 토큰화: 대괄호·슬래시·쉼표·_를 공백으로, 한글↔영숫자 경계도 공백으로 끊는다."""
    raw = unicodedata.normalize("NFKC", name or "").upper()
    raw = re.sub(r"[\[\](){}/_,·|+~]", " ", raw)
    raw = re.sub(r"(?<=[가-힣])(?=[A-Z0-9])|(?<=[A-Z0-9])(?=[가-힣])", " ", raw)
    return [t for t in (x.strip(".;:'\"") for x in raw.split()) if t]


def wilson_pattern_codes(name: str) -> set[str]:
    """윌슨 글러브의 '라인-패턴' 복합 코드(예: A2000 1789 → A2000-1789).

    같은 라인(A2000)이라도 패턴(1789·1786·PF88…)마다 다른 SKU이므로 패턴까지 묶었을 때만 코드로 본다.
    인지(11.5·12")·연식(2025·2026)은 패턴이 아니므로 제외한다.
    """
    n = unicodedata.normalize("NFKC", name or "").upper().replace("″", '"')
    out: set[str] = set()
    for line, pat in WILSON_LINE_RE.findall(n):
        if re.fullmatch(r"(?:19|20)\d\d", pat) or re.fullmatch(r"\d{1,2}(?:\.\d)?", pat):
            continue  # 연식·인치는 패턴이 아니다(예: 'A360 12', 'A2K 2026')
        out.add(f"{line}-{pat}")
    return out


WILSON_LINE_RE = re.compile(
    r"(?<![A-Z0-9])(A2000|A2K|A1000|A950|A900|A700|A500|A450|A360|A490)"
    r"(?:\s+(?:KOR|CLASSIC|SC|GM|TEAM|AG))*"
    r"\s*[-\s]?\s*([A-Z]{0,3}\d{1,4}[A-Z]{0,3})(?![A-Z0-9])(?!\.\d)(?!\")"
)


def extract_codes(name: str) -> set[str]:
    """상품명에서 모델코드/품번을 뽑아 공백·하이픈을 뗀 형태로 돌려준다.

    - 'DZ0503-104' → DZ0503104, 'M3000 8F3' → M30008F3, '6009955 002' → 6009955002
    - '58045', '11GM262514' 같은 숫자/영숫자 품번 포함, 'AJB3' 같은 4자 코드 포함
    - '3000V8' 같은 모델 라인 표기, '2026SS'·'230MM' 같은 시즌/사이즈 표기, 'PROEDGE' 같은 영문 단어 제외
    """
    tokens = _code_tokens(name)
    codes: set[str] = set()
    consumed: set[int] = set()
    for i, t in enumerate(tokens):
        if i in consumed or SIZE_TOKEN_RE.fullmatch(t):
            continue
        if i + 1 >= len(tokens) or not CODE_RE.fullmatch(t):
            continue
        nxt = tokens[i + 1]
        if not re.fullmatch(r"[A-Z0-9]{2,4}", nxt):
            continue
        # 'EZ', 'SS', 'RHT' 같은 글자만 있는 꼬리, 사이즈/시즌 표기는 코드에 붙이지 않는다.
        if SIZE_TOKEN_RE.fullmatch(nxt) or not any(ch.isdigit() for ch in nxt):
            continue
        # 숫자 꼬리는 색상코드(002·104·517)처럼 3자리만 붙인다('A500 11인치' 방지).
        if nxt.isdigit() and len(nxt) != 3:
            continue
        c1 = t.replace("-", "")
        c2 = nxt
        cond1 = (any(ch.isalpha() for ch in c1) and any(ch.isdigit() for ch in c1)
                 and 4 <= len(c1) <= 6)
        cond2 = (c1.isdigit() and 5 <= len(c1) <= 8 and
                 (c2.isdigit() or any(ch.isalpha() for ch in c2)))
        combined = c1 + c2
        if (cond1 or cond2) and 6 <= len(combined) <= 14 and any(ch.isdigit() for ch in combined):
            codes.add(combined)
            consumed.add(i)
            consumed.add(i + 1)
    for i, t in enumerate(tokens):
        if i in consumed or SIZE_TOKEN_RE.fullmatch(t) or not CODE_RE.fullmatch(t):
            continue
        compact = t.replace("-", "")
        if SERIES_RE.fullmatch(compact):
            continue
        if 4 <= len(compact) <= 14:
            has_letter = any(ch.isalpha() for ch in compact)
            has_digit = any(ch.isdigit() for ch in compact)
            if has_letter and has_digit:
                codes.add(compact)
            elif has_digit and not has_letter and len(compact) >= 5:
                codes.add(compact)
            elif has_letter and not has_digit and 4 <= len(compact) <= 6 and not (set(compact) & VOWELS):
                codes.add(compact)
    return codes


def item_attrs(name: str) -> dict:
    """투구손/타격손, 편수·양손, 인치 속성. 한 상품명에 두 값이 다 있으면 판단 보류(빈 집합)."""
    up = unicodedata.normalize("NFKC", name or "").upper()
    up = INCH_HALF_RE.sub(lambda m: f"{float(m.group(1)) + 0.5:g}인치", up)

    def one(res):
        hit = {k for k, pat in res if pat.search(up)}
        return hit if len(hit) == 1 else set()

    inches = {f"{float(x):g}" for x in INCH_RE.findall(up)}
    return {"hand": one(HAND_RES), "pack": one(PACK_RES),
            "inch": inches if len(inches) == 1 else set()}


def attrs_conflict(a: dict, b: dict) -> str | None:
    """그룹(root) 단위로 합쳐도 되는지 확인. 같은 몰 리스팅이 겹치거나 속성이 다르면 충돌."""
    if a["malls"] & b["malls"]:
        return "same_mall"
    for k in ("hand", "pack", "inch"):
        if a[k] and b[k] and a[k] != b[k]:
            return k
    return None


def name_signature(name: str) -> tuple[set[str], set[str]]:
    """코드가 없는 상품의 2순위 매칭용: (핵심 모델명 토큰, 색상 토큰)."""
    raw = unicodedata.normalize("NFKC", name or "").upper()
    codes = extract_codes(name)
    # 인치 표기를 하나의 토큰(IN11.5)으로 정규화: 11.5인치 / 11.5 인치 / 11.5" / 11 1/2인치
    raw = INCH_HALF_RE.sub(lambda m: f" IN{float(m.group(1)) + 0.5:g} ", raw)
    raw = INCH_RE.sub(lambda m: f" IN{float(m.group(1)):g} ", raw)
    raw = re.sub(r"[^\w가-힣/()\-]+", " ", raw)
    parts = re.split(r"[\s/]+", raw)
    tokens: set[str] = set()
    colors: set[str] = set()
    for p in parts:
        p = p.strip("[](){}.,;:'\"-")
        if not p:
            continue
        if p.isdigit():
            if len(p) >= 2 and p not in {"2", "3", "4", "7", "8", "9", "10", "11", "25", "26", "27"}:
                tokens.add(p)
            continue
        if p.replace("-", "") in codes:
            continue
        s = p
        # 색상을 브랜드 별칭 제거보다 먼저 뽑는다('아이보리' 안의 '이보', '제트블랙' 안의 '제트' 오탐 방지).
        for cw in sorted(COLOR_WORDS, key=len, reverse=True):
            if cw in s:
                colors.add(COLOR_NORM.get(cw, cw))
                s = s.replace(cw, "")
        s = s.strip("[]()-")
        if not s:
            continue
        for alias, _canon, _pat in _BRAND_RES:
            a = alias.upper().replace(" ", "")
            if a and a in s:
                s = s.replace(a, "")
        s = s.strip("-")
        if not s:
            continue
        for gw in sorted(GENERIC_WORDS, key=len, reverse=True):
            s = s.replace(gw, "")
        s = s.strip("-")
        if not s or s.isdigit():
            continue
        tokens.add(s)
    return tokens, colors


def assign_product_groups(items: list[dict]) -> dict:
    """같은 상품(모델)끼리 묶어 각 item 에 group_id·brand_norm 을 채우고 통계를 돌려준다."""
    n = len(items)
    if not n:
        return {"groups": 0, "multi_mall_groups": 0, "three_mall_groups": 0, "items_in_multi_mall_groups": 0}

    feats: list[dict] = []
    for it in items:
        name = it.get("name", "")
        brand_norm = canonical_brand(name, it.get("brand", ""))
        it["brand_norm"] = brand_norm
        tokens, colors = name_signature(name)
        codes = extract_codes(name)
        if brand_norm == "윌슨":
            # 공식몰(윌슨 코리아)과 편집숍을 안전하게 묶기 위해 '라인-패턴' 복합 코드를 더한다.
            codes = codes | wilson_pattern_codes(name)
        feats.append({
            "cat": it.get("category_key") or it.get("category", ""),
            "brand": brand_norm,
            "codes": codes,  # 시리즈 코드 거르기 전 전체 코드
            "tokens": tokens,
            "colors": colors,
            "official": bool(it.get("is_official")),
        })

    # 시리즈 코드 거르기: 한 몰 안에서 같은 코드가 서로 다른 상품 2개 이상에 붙으면
    # 그 코드는 SKU를 구분하지 못하는 시리즈 표기다(예: 장인베이스볼 2form, 윌슨 A500).
    # 3몰에 하나씩 있는 정상 SKU는 몰당 1개이므로 살아남는다.
    per_mall: dict[tuple[str, str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for f, it in zip(feats, items):
        for c in f["codes"]:
            per_mall[(f["cat"], f["brand"], c)][it.get("mall", "")] += 1
    for f in feats:
        f["codes"] = {
            c for c in f["codes"]
            if max(per_mall[(f["cat"], f["brand"], c)].values()) < 2
        }
        # 시리즈를 걸러낸 뒤, 코드가 여러 개 남으면 가장 긴(구체적인) SKU 코드만 쓴다.
        if len(f["codes"]) > 1:
            longest = max(len(c) for c in f["codes"])
            f["codes"] = {c for c in f["codes"] if len(c) == longest}

    parent = list(range(n))
    # 그룹(root) 단위 속성: 몰 집합, 투구손/타격손, 편수/양손, 인치
    # 속성은 상품명 + 옵션(예: '우투(왼손착용)')을 함께 보고 판단한다.
    rattr: list[dict] = [
        {"malls": {it.get("mall", "")},
         **item_attrs((it.get("name", "") + " " + " ".join(it.get("options") or [])).strip())}
        for it in items
    ]
    blocked: list[tuple[int, int, str]] = []

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> bool:
        ra, rb = find(a), find(b)
        if ra == rb:
            return True
        why = attrs_conflict(rattr[ra], rattr[rb])
        if why:
            blocked.append((a, b, why))
            return False
        parent[rb] = ra
        for k in rattr[ra]:
            rattr[ra][k] |= rattr[rb][k]
        return True

    # 같은 카테고리·브랜드 안에서 '짧은 코드 → 유일하게 대응하는 긴 코드' 표를 만든다.
    # 예: 58045 → 1EJEA58045. 대응 후보가 2개 이상이면 모호하므로 합치지 않는다.
    universe: dict[tuple[str, str], set[str]] = defaultdict(set)
    for i, f in enumerate(feats):
        for code in f["codes"]:
            universe[(f["cat"], f["brand"])].add(code)
    contain_cache: dict[tuple[str, str], dict[str, str]] = {}

    def _contain_ok(short: str, long: str) -> bool:
        """짧은 코드 하나가 긴 코드 하나에 대응한다고 볼 수 있는 보수적 조건.

        - 숫자 품번이 긴 코드 끝에 붙는 표기: 58045 → 1EJEA58045, 262514 → 11GM262514
        - 숫자 기본코드 + 색상 코드: 6000253 → 6000253600
        alnum 코드의 앞/뒤 글자 차이(예: WBK2436BL0111 ↔ WBK2436BL01115)는 다른 SKU로 본다.
        """
        if len(short) < 5 or long == short:
            return False
        diff = len(long) - len(short)
        if diff < 1 or diff > 6:
            return False
        if not short.isdigit():
            return False
        if long.endswith(short) and any(ch.isalpha() for ch in long):
            return True
        if len(short) >= 7 and long.isdigit() and long.startswith(short):
            return True
        return False

    def contain_map(key: tuple[str, str]) -> dict[str, str]:
        if key in contain_cache:
            return contain_cache[key]
        codes = universe.get(key, set())
        cmap: dict[str, str] = {}
        for short in codes:
            if len(short) < 5:
                continue
            longs = {long for long in codes if _contain_ok(short, long)}
            if len(longs) == 1:
                cmap[short] = next(iter(longs))
        contain_cache[key] = cmap
        return cmap

    def _pair_match(i: int, j: int) -> bool:
        fi, fj = feats[i], feats[j]
        if fi["cat"] != fj["cat"]:
            return False
        same_brand = fi["brand"] == fj["brand"]
        ca, cb = fi["codes"], fj["codes"]
        if ca and cb:
            shared = ca & cb
            # 정확히 같은 코드면 브랜드 표기 차이(예: BMC 강스스튜디오 ↔ 강스스튜디오)도 같은 상품으로 본다.
            # 단, 숫자만 있는 코드는 브랜드가 같을 때만 맞춘다.
            if shared and (same_brand or any(any(ch.isalpha() for ch in code) for code in shared)):
                return True
            if same_brand:
                cmap = contain_map((fi["cat"], fi["brand"]))
                for x in ca:
                    for y in cb:
                        if cmap.get(x) == y or cmap.get(y) == x:
                            return True
            return False
        if not ca and not cb and same_brand:
            # 2순위: 코드가 없는 상품끼리만, 모델명 토큰과 색상이 모두 같을 때.
            # 공식몰 상품은 토큰 매칭에서 제외한다(오매칭 시 할인율이 과장돼 보이므로 코드 매칭만 허용).
            if (not fi.get("official") and not fj.get("official")
                    and fi["tokens"] and fi["tokens"] == fj["tokens"] and fi["colors"] == fj["colors"]):
                return True
        return False

    # 후보 쌍을 인덱스로 좁힌다(수천 개 상품에서도 O(n²) 전체 비교를 피하려고).
    #  - code_buckets: 같은 카테고리·같은 코드(브랜드 무관)
    #  - brand_code_buckets: 같은 카테고리·같은 브랜드에서 contain_map(짧은 코드 → 긴 코드)로 이어진 코드.
    #    자기 코드 키와 연결된 긴 코드 키에 모두 넣어 x→y→z 체인도 같은 버킷에 모이게 한다.
    #  - token_buckets: 코드가 없는 비공식몰 상품의 (카테고리, 브랜드, 모델명 토큰, 색상).
    #    같은 몰에 같은 시그니처 상품이 2개 이상이면(예: 야구백화점 ESF 3색 ↔ 스카이라인 ESF 3색)
    #    임의로 짝지어지지 않도록 이름 토큰 매칭에서 뺀다.
    code_buckets: dict[tuple[str, str], list[int]] = defaultdict(list)
    brand_code_buckets: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    token_buckets: dict[tuple, list[int]] = defaultdict(list)
    sig_mall_count: dict[tuple, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for i, f in enumerate(feats):
        cat, brand = f["cat"], f["brand"]
        for c in f["codes"]:
            code_buckets[(cat, c)].append(i)
        if f["codes"]:
            cmap = contain_map((cat, brand))
            for c in f["codes"]:
                brand_code_buckets[(cat, brand, c)].append(i)
                linked = cmap.get(c)
                if linked and linked != c:
                    brand_code_buckets[(cat, brand, linked)].append(i)
        elif not f.get("official") and f["tokens"]:
            sig = (cat, brand, frozenset(f["tokens"]), frozenset(f["colors"]))
            sig_mall_count[sig][items[i].get("mall", "")] += 1
    for i, f in enumerate(feats):
        if f["codes"] or f.get("official") or not f["tokens"]:
            continue
        sig = (f["cat"], f["brand"], frozenset(f["tokens"]), frozenset(f["colors"]))
        if max(sig_mall_count[sig].values() or [0]) >= 2:
            continue  # 같은 몰에 같은 이름·색상 상품이 여러 개 → 임의 짝짓기 방지를 위해 매칭 제외
        token_buckets[sig].append(i)

    pairs: set[tuple[int, int]] = set()
    for bucket in list(code_buckets.values()) + list(brand_code_buckets.values()) + list(token_buckets.values()):
        if len(bucket) < 2:
            continue
        for a in range(len(bucket)):
            for b in range(a + 1, len(bucket)):
                x, y = bucket[a], bucket[b]
                if x != y:
                    pairs.add((x, y) if x < y else (y, x))

    for i, j in sorted(pairs):
        if _pair_match(i, j):
            union(i, j)

    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)

    stats = {
        "groups": len(groups),
        "multi_mall_groups": 0,
        "three_mall_groups": 0,
        "items_in_multi_mall_groups": 0,
        "by_category": {},
    }
    for idxs in groups.values():
        cat_key = feats[idxs[0]]["cat"]
        brand = feats[idxs[0]]["brand"]
        cmap = contain_map((cat_key, brand))
        codes_all = set().union(*(feats[i]["codes"] for i in idxs))
        malls_by_code: dict[str, set[str]] = defaultdict(set)
        for i in idxs:
            mall = items[i].get("mall", "")
            for code in feats[i]["codes"]:
                malls_by_code[code].add(mall)
        best = None  # ((score, has_digit, -len, code), code)
        for code in codes_all:
            linked = set(malls_by_code.get(code, set()))
            for short, long in cmap.items():
                if short == code and long in codes_all:
                    linked |= malls_by_code.get(long, set())
                if long == code and short in codes_all:
                    linked |= malls_by_code.get(short, set())
            key = (len(linked), 1 if any(ch.isdigit() for ch in code) else 0, -len(code), code)
            if best is None or key > best[0]:
                best = (key, code)
        if best is not None:
            group_id = f"{cat_key}:{best[1]}"
        else:
            # 상품 순서와 무관하게 항상 같은 대체 id가 나오도록 정렬 기준으로 고른다.
            first_i = min(idxs, key=lambda i: f"{items[i].get('mall', '')}:{items[i].get('goods_no', '')}")
            first = items[first_i]
            group_id = f"{cat_key}:item:{first.get('mall', '')}:{first.get('goods_no', '')}"
        mall_set = {items[i].get("mall", "") for i in idxs}
        for i in idxs:
            items[i]["group_id"] = group_id
        cat_stat = stats["by_category"].setdefault(cat_key, {"groups": 0, "multi_mall_groups": 0})
        cat_stat["groups"] += 1
        if len(mall_set) >= 2:
            stats["multi_mall_groups"] += 1
            stats["items_in_multi_mall_groups"] += len(idxs)
            cat_stat["multi_mall_groups"] += 1
            if len(mall_set) >= 3:
                stats["three_mall_groups"] += 1

    # 그룹 id 충돌 방지: 속성/같은 몰 충돌로 합쳐지지 않은 서로 다른 그룹이 같은 코드 id를
    # 가질 수 있으므로(예: 우투/좌투 WJG324), 같은 id가 2개 이상이면 결정적 기준의 상품을 붙여 구분한다.
    root_gid: dict[int, str] = {}
    for root, idxs in groups.items():
        root_gid[root] = items[idxs[0]]["group_id"]
    gid_count: dict[str, int] = defaultdict(int)
    for gid in root_gid.values():
        gid_count[gid] += 1
    if any(c > 1 for c in gid_count.values()):
        for root, idxs in groups.items():
            gid = root_gid[root]
            if gid_count[gid] > 1:
                first_i = min(idxs, key=lambda i: f"{items[i].get('mall', '')}:{items[i].get('goods_no', '')}")
                new_gid = f"{gid}:{items[first_i].get('mall', '')}:{items[first_i].get('goods_no', '')}"
                for i in idxs:
                    items[i]["group_id"] = new_gid

    # 진단용: 속성/같은 몰 충돌로 막힌 쌍, 몰 간 가격 차가 30% 넘는 그룹(오매칭 의심 신호)
    stats["blocked_pairs"] = len(blocked)
    for a, b, why in blocked[:20]:
        print(f"[match-blocked:{why}] {items[a].get('name', '')}  <>  {items[b].get('name', '')}",
              file=sys.stderr)
    gap_groups = 0
    for idxs in groups.values():
        if len({items[i].get("mall", "") for i in idxs}) < 2:
            continue
        totals = [items[i].get("total") for i in idxs if items[i].get("total")]
        if len(totals) >= 2 and min(totals) > 0 and max(totals) / min(totals) > 1.3:
            gap_groups += 1
            print(f"[match-gap] {min(totals):,}~{max(totals):,}원 "
                  f"{items[idxs[0]].get('name', '')}", file=sys.stderr)
    stats["price_gap_groups"] = gap_groups
    return stats


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

class MallStop(Exception):
    """몰 단위로 남은 작업을 멈춘다(하위 클래스로 스킵/중단을 구분)."""


class SkipMall(MallStop):
    """해당 몰만 이번 실행에서 건너뛴다(전체 수집 실패로 보지 않는다).

    - 카페24/Cloudflare 챌린지(봇 차단) 감지, robots.txt 차단 등을 만났을 때 던진다.
    - 우회(쿠키 재사용·챌린지 풀기·UA 바꿔치기) 없이 그 몰만 status 에 skipped 로 남긴다.
    """

    def __init__(self, reason: str = "", kind: str = "blocked"):
        super().__init__(reason)
        self.kind = kind  # blocked | robots


class MallAbort(MallStop):
    """연속 실패·실행 시간 예산 초과: 이 몰은 실패로 기록하고 남은 품목은 보존 데이터를 쓴다."""


CHALLENGE_URL_MARKERS = ("veritas-hub.cafe24.com", "challenge-platform")
CF_MARKERS = ("cf-chl", "_cf_chl_opt", "challenges.cloudflare.com",
              "<title>just a moment...</title>", "attention required! | cloudflare")
CAFE24_MARKERS = ("veritas-hub.cafe24.com", "slowaes")


def _challenge_reason(r) -> str | None:
    """응답이 봇 챌린지(카페24 Turnstile / Cloudflare) 페이지인지 살펴본다.

    - 응답 헤더 cf-mitigated: challenge 를 가장 먼저 본다.
    - 본문 마커(cf-chl, slowAES 등)는 차단 상태코드(403·429·503)이거나 응답이 작을 때만 본다.
      정상 상품 페이지의 로그인·리뷰 폼(Turnstile 위젯)이나 설명 문구를 오탐하지 않기 위해서다.
    - 429 단독(마커 없음)은 챌린지가 아니라 '속도 제한'이다: 재시도로 처리하고 반복되면 차단기가 끊는다.
    """
    final_url = r.url or ""
    headers = getattr(r, "headers", None) or {}
    if str(headers.get("cf-mitigated", "")).lower() == "challenge":
        return "Cloudflare 챌린지 감지(cf-mitigated 헤더)"
    if any(m in final_url for m in CHALLENGE_URL_MARKERS):
        return "카페24 봇 챌린지(Turnstile) 감지"
    content = r.content or b""
    status = r.status_code
    if status in (403, 429, 503) or len(content) < 30_000:
        head = content[:12_000].decode("latin-1", errors="ignore").lower()
        if any(m in head for m in CF_MARKERS):
            return f"Cloudflare 봇 챌린지 감지(HTTP {status})"
        if any(m in head for m in CAFE24_MARKERS):
            return "카페24 봇 챌린지(Turnstile) 감지"
    if status == 429:
        return "요청 제한(HTTP 429)"
    if status == 403 and "cloudflare" in content[:2000].decode("latin-1", errors="ignore").lower():
        return "Cloudflare 차단(HTTP 403)"
    return None


class Fetcher:
    def __init__(self, delay: float = 1.2, timeout: float = 25.0, retries: int = 2,
                 deadline: float | None = None, max_consecutive_fail: int = 6):
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self.delay = max(1.0, min(1.5, float(delay)))
        self.timeout = timeout
        self.retries = retries
        self.request_count = 0
        self._last_request_at = 0.0
        self.deadline = deadline  # time.time() 기준 절대 시각(없으면 제한 없음)
        self.max_consecutive_fail = max_consecutive_fail
        self.consecutive_fail = 0
        self.robots = None  # RobotsPolicy | None  (요청 직전 경로별 검사)
        self.cache: dict = {}

    def _sleep_polite(self):
        # 모든 요청 사이(성공/실패 무관) 1.0~1.5초 간격을 유지한다.
        elapsed = time.time() - self._last_request_at if self._last_request_at else 999
        wait = random.uniform(self.delay, self.delay + 0.3) - elapsed
        if wait > 0:
            time.sleep(wait)

    def _check_guards(self, url: str):
        if self.deadline and time.time() > self.deadline:
            raise MallAbort("실행 시간 예산 초과 — 남은 품목은 이전 데이터 유지")
        if self.robots is not None and not self.robots.allowed(url):
            raise SkipMall(f"robots.txt 차단(User-agent: * → {urlparse(url).path})", kind="robots")

    def _decode(self, r, encoding: str | None) -> str:
        # 메이크샵 등 EUC-KR 페이지는 cp949로 직접 디코딩하고, 해독 못 하는 글자는 대체해 몰 전체가 실패하지 않게 한다.
        if encoding:
            enc = "cp949" if encoding.lower() in ("euc-kr", "euckr", "cp949") else encoding
            return r.content.decode(enc, errors="replace")
        if not r.encoding or r.encoding.lower() == "iso-8859-1":
            r.encoding = r.apparent_encoding or "utf-8"
        text = r.text
        if "\ufffd" in text[:2000] and r.apparent_encoding:
            r.encoding = r.apparent_encoding
            text = r.text
        return text

    def get(self, url: str, encoding: str | None = None, headers: dict | None = None,
            min_bytes: int = 1500, cache: bool = False) -> str:
        if cache and url in self.cache:
            return self.cache[url]
        self._check_guards(url)
        last_error = "unknown"
        for attempt in range(self.retries + 1):
            self._sleep_polite()
            self._last_request_at = time.time()
            self.request_count += 1
            try:
                # 연결 타임아웃은 짧게(8초), 응답 읽기는 25초: 해외 러너에서 특정 몰이 막힐 때 전체 수집이 오래 묶이지 않게
                r = self.session.get(url, timeout=(min(8.0, float(self.timeout)), self.timeout), headers=headers)
            except Exception as e:  # noqa: BLE001 ← 네트워크 예외만 여기서 잡는다(SkipMall 이 재시도로 바뀌지 않게)
                last_error = f"{type(e).__name__}: {e}"
            else:
                why = _challenge_reason(r)
                if why and not why.startswith("요청 제한"):
                    # 챌린지는 재시도해도 풀리지 않으므로 그 몰만 바로 건너뛴다(우회 없음).
                    raise SkipMall(f"{why} ({urlparse(url).netloc})")
                if why:  # HTTP 429 단독: 대기를 늘려 재시도
                    last_error = "HTTP 429"
                elif r.status_code == 200 and len(r.content) >= min_bytes:
                    self.consecutive_fail = 0
                    text = self._decode(r, encoding)
                    if cache:
                        self.cache[url] = text
                    return text
                else:
                    last_error = f"HTTP {r.status_code} ({len(r.content)} bytes)"
                    if r.status_code == 404:
                        break
            if attempt < self.retries:
                time.sleep((5 if "429" in last_error else 1.5) + attempt)
        self.consecutive_fail += 1
        if self.consecutive_fail >= self.max_consecutive_fail:
            raise MallAbort(f"연속 {self.consecutive_fail}회 요청 실패 — 몰 응답 없음/차단 의심 ({last_error})")
        raise RuntimeError(f"요청 실패 {url}: {last_error}")

    def fetch_raw(self, url: str, headers: dict | None = None) -> tuple[int, str]:
        """robots.txt 처럼 1,500바이트 미만의 작은 응답도 그대로 받는다(최대 2회, robots 검사 우회)."""
        last_error = "unknown"
        for attempt in range(2):
            self._sleep_polite()
            self._last_request_at = time.time()
            self.request_count += 1
            try:
                r = self.session.get(url, timeout=(min(8.0, float(self.timeout)), self.timeout), headers=headers)
            except Exception as e:  # noqa: BLE001
                last_error = f"{type(e).__name__}: {e}"
            else:
                why = _challenge_reason(r)
                if why and not why.startswith("요청 제한"):
                    raise SkipMall(f"{why} ({urlparse(url).netloc})")
                if r.status_code == 429:
                    last_error = "HTTP 429"
                else:
                    return r.status_code, r.content.decode("utf-8", errors="replace")
            if attempt == 0:
                time.sleep(1.5)
        raise RuntimeError(f"요청 실패 {url}: {last_error}")


ROBOTS_PROBE_PATHS = {
    "godomall": "/goods/goods_search.php",
    "cafe24_mobile": "/product/search.html",
    "cafe24_category": "/product/list.html",
    "makeshop": "/shop/shopbrand.html",
    "firstmall": "/goods/catalog",
    "wilson": "/shop/big_section.php",
}
ROBOTS_CACHE_DAYS = 7


class RobotsPolicy:
    """몰 robots.txt 정책(User-agent: *). rp 가 None 이면 제한 없음(허용)."""

    def __init__(self, rp: RobotFileParser | None, status: str):
        self.rp = rp
        self.status = status

    def allowed(self, url: str) -> bool:
        return True if self.rp is None else self.rp.can_fetch("*", url)


def load_robots_policy(fetcher: Fetcher, mall: dict, prev: dict | None = None) -> tuple[RobotsPolicy, dict]:
    """robots.txt 를 세션으로 받아(urllib 의 read() 대신) 정책을 만든다.

    - 4xx → robots.txt 없음으로 보고 제한 없음(허용).
    - 200 → 규칙 적용(모든 요청 직전 경로별 검사는 Fetcher.get 에서 한다).
    - 5xx·네트워크 오류 → RFC 9309 상 도달 불가 = 이번 실행 건너뜀. 단 지난 확인 결과가
      7일 이내면 그 내용을 캐시로 쓴다.
    """
    base = mall["base"].rstrip("/")
    robots_url = base + "/robots.txt"
    try:
        status, text = fetcher.fetch_raw(robots_url)
    except MallStop:
        raise
    except Exception:  # noqa: BLE001
        status, text = None, ""
    if status is not None and 400 <= status < 500:
        return RobotsPolicy(None, f"없음(HTTP {status})"), {"status": f"none({status})", "checked_at": now_kst().isoformat(timespec="seconds")}
    source = "live"
    if status == 200:
        raw = text  # 빈 본문(HTTP 200, 0바이트)도 '제한 없음'으로 유효(예: 베이스볼맴)
    else:
        raw = ""
        prev = prev or {}
        checked = prev.get("checked_at")
        fresh = False
        if checked:
            try:
                fresh = (now_kst() - datetime.fromisoformat(checked)).total_seconds() < ROBOTS_CACHE_DAYS * 86400
            except Exception:  # noqa: BLE001
                fresh = False
        if fresh and prev.get("raw") is not None:
            raw = prev["raw"]
            source = "cache"
        else:
            raise SkipMall(f"robots.txt 확인 불가(HTTP {status or '오류'}) — 표준(RFC 9309)에 따라 이번 실행 건너뜀", kind="robots")
    rp = RobotFileParser()
    rp.set_url(robots_url)
    rp.parse(raw.splitlines())
    rp.modified()
    st = {"status": "rules", "source": source,
          "checked_at": now_kst().isoformat(timespec="seconds"), "raw": raw[:4000]}
    return RobotsPolicy(rp, "규칙 적용"), st


def robots_allows(fetcher: Fetcher, mall: dict, prev: dict | None = None) -> tuple[bool, str]:
    """몰 robots.txt 정책을 만들고 대표 수집 경로가 허용되는지 확인한다(True/False, 사유)."""
    base = mall["base"].rstrip("/")
    probe = mall.get("robots_probe") or (base + ROBOTS_PROBE_PATHS.get(mall.get("type", ""), "/"))
    try:
        pol, _ = load_robots_policy(fetcher, mall, prev)
    except SkipMall as e:
        return False, str(e)
    if pol.allowed(probe):
        return True, ""
    return False, f"robots.txt 차단(User-agent: * → {urlparse(probe).path})"


# ---------------------------------------------------------------------------
# 검색 목록 파싱
# ---------------------------------------------------------------------------

BAG_WORDS = ("가방", "백팩", "더플", "장비가방", "볼가방", "배트가방")


def is_relevant(name: str, cat_key: str) -> bool:
    n = squash(name)
    excludes = EXCLUDE_TERMS_BY_CATEGORY.get(cat_key, EXCLUDE_TERMS)
    # '글러브·헬멧 수납 방수 장비가방'처럼 정상 가방이 다른 품목 제외어에 걸리지 않게 한다.
    if cat_key == "etc" and any(w in n for w in BAG_WORDS):
        excludes = [t for t in excludes if t not in ("글러브", "헬멧", "야구화", "배팅장갑", "보호대", "방수", "주머니")]
    if any(x in n for x in excludes):
        return False
    terms = INCLUDE_TERMS.get(cat_key, [])
    return any(t in n for t in terms)


def parse_search_page(html: str, mall_id: str, mall: dict) -> list[dict]:
    """고도몰 검색 결과 목록(div.item_cont).

    - 판매가: strong.item_price 안의 '35%' 할인율 같은 퍼센트 표기를 빼고 금액을 읽는다.
      (짱베이스볼 스킨은 <span class="jj_pct">35%</span> <span>3,900원</span> 구조)
    - 정가: item_money_box 안의 del/jj_old(취소선) 금액. 없으면 None.
    - 품절 배지: .item_icon_box img[alt*=품절] · li.item_soldout · .item_soldout_bg
    """
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for cont in soup.select("div.item_cont"):
        nm = cont.select_one("strong.item_name")
        if not nm:
            continue
        name = squash(nm.get_text(" ", strip=True))
        if not name:
            continue
        goods_no = None
        for a in cont.select('a[href*="goods_view.php"]'):
            m = re.search(r"goodsNo=(\d+)", a.get("href", ""))
            if m:
                goods_no = m.group(1)
                break
        if not goods_no:
            m = re.search(r"goodsNo=(\d+)", str(cont))
            if m:
                goods_no = m.group(1)
        if not goods_no:
            continue
        pe = cont.select_one("strong.item_price")
        price = element_price(pe)
        orig = None
        for osel in (".item_money_box .jj_old", ".item_money_box del"):
            oe = cont.select_one(osel)
            if oe is not None:
                orig = element_original_price(oe)
                if orig:
                    break
        img = cont.select_one("div.item_photo_box img")
        image = (img.get("src") or img.get("data-src") or "").strip() if img else ""
        if image.startswith("//"):
            image = "https:" + image
        br = cont.select_one(".item_brand")
        brand = squash(br.get_text(" ", strip=True)).strip("[] ") if br else ""
        li = cont.find_parent("li")
        sold_out = bool(cont.select_one('.item_icon_box img[alt*="품절"]') or
                        cont.select_one(".item_soldout_bg") or
                        (li is not None and "item_soldout" in (li.get("class") or [])))
        out.append({
            "mall": mall_id,
            "goods_no": goods_no,
            "name": name,
            "url": f"{mall['base']}/goods/goods_view.php?goodsNo={goods_no}",
            "list_price": price,
            "list_price_orig": orig,
            "image": image,
            "list_brand": brand,
            "sold_out": sold_out,
            "popular_rank": None,
        })
    return out


# ---------------------------------------------------------------------------
# 상세 페이지 파싱
# ---------------------------------------------------------------------------

def split_option_value(value: str):
    """고도몰 옵션 value 형식: '옵션번호||옵션가||...||재고^|^옵션명'"""
    head, _, tail = (value or "").partition("^|^")
    parts = head.split("||")
    sno = parts[0] if parts else ""
    opt_price = 0.0
    if len(parts) > 1 and parts[1]:
        try:
            opt_price = float(parts[1])
        except ValueError:
            opt_price = 0.0
    stock = None
    if len(parts) > 3 and parts[3].strip().isdigit():
        stock = int(parts[3].strip())
    name = squash(tail)
    return sno, opt_price, stock, name


def parse_add_goods_option(value: str):
    """추가상품(추가옵션) value 형식: '추가상품번호||가격^|^이름^|^이미지...'"""
    chunks = (value or "").split("^|^")
    parts = chunks[0].split("||") if chunks else []
    price = 0.0
    if len(parts) > 1 and parts[1]:
        try:
            price = float(parts[1])
        except ValueError:
            price = 0.0
    name = squash(chunks[1]) if len(chunks) > 1 else ""
    return name, price


def find_dl_text(soup, label: str):
    for dt in soup.find_all("dt"):
        if squash(dt.get_text(" ", strip=True)) == label:
            dd = dt.find_next_sibling("dd")
            if dd:
                return squash(dd.get_text(" ", strip=True))
    return None


# ---------------------------------------------------------------------------
# 카테고리별 세부 속성(필터) — 확장 지점
#   각 item["attrs"]에 카테고리별 속성을 "키: 값"으로 저장하고, index.html의
#   CATEGORY_FILTERS에 같은 attr 키로 필터 정의를 추가하면 수집기와 UI가 함께 확장된다.
#   - 지금: 글러브(glove)만 구현 (glove_position, glove_material, glove_tier, glove_grade)
#   - 야구화(shoes) 예정: shoes_toe(포인트/징/찍찍이 등), shoes_spike(징 일체형/분리형 등)
#   - 배팅장갑(gloves) 예정: gloves_side(양손/편수), gloves_material(소재) 등
#   extract_<category>_attrs(name, desc_text)를 만들어 CATEGORY_ATTR_EXTRACTORS에 등록한다.
# ---------------------------------------------------------------------------

GLOVE_MISSING = "미표기"

GLOVE_MATERIAL_RULES = [
    ("돈피", re.compile(r"돈피|돼지\s*가죽|피그\s*스킨|PIG\s*SKIN|PIGSKIN", re.I)),
    ("합성가죽", re.compile(r"합성\s*피혁|합성\s*가죽|합성수지|합피|인조\s*가죽|PVC|TPO|TPU|폴리우레탄", re.I)),
    ("스티어", re.compile(r"스티어|STEER", re.I)),
    ("킵", re.compile(r"킵\s*가죽|킵\s*레더|(?<![A-Z0-9])KIP(?![A-Z0-9])", re.I)),
    # 톱 그레인(Top Grain)은 동물 종별이 아닌 가죽 층 구분이므로 '소가죽'이 아닌 '천연가죽'으로 둔다.
    ("소가죽", re.compile(r"소\s*가죽|크레스트하이드|CRESTHIDE", re.I)),
    ("천연가죽", re.compile(r"천연\s*가죽|천연\s*피혁|천연피혁|톱\s*그레인|TOP\s*GRAIN", re.I)),
]

# 상세페이지의 스펙 문구에서 '소재/재질/가죽' 키 뒤의 값만 짧게 떼어 낸다.
# (본문의 비유·타 제품 비교 문구에서 다른 소재를 잘못 읽지 않기 위함)
# lookahead로 값을 미리 보기만 해서, 60자 안에 겹치는 다음 키(가죽/소재 등)도 빠짐없이 찾는다.
GLOVE_SPEC_KEY = re.compile(r"(?:^|[\s·|/,])(?:소재|재질|가죽|원단)(?:은|는|이|가)?\s*[:：]?\s*(?=(.{1,60}))")
GLOVE_SPEC_STOP = re.compile(
    r"[\s·|/,](?:색상|색|원산지|웹|사이즈|판매가|정가|브랜드|품번|모델명|구조|착용|제조국|제조사|가격|무게|"
    r"패턴|안감|대상|종류|포지션|구성품|길들이기|발매|라벨|스티치|상품명|품명|용도|특징|배색|모델번호|"
    r"크기|판매|무료배송|정품|제품구성|끈|레이스|패드|라이닝)"
)
# 안감·끈·레이스 같은 부속 부위 설명은 대표 소재가 아니므로 분류 전에 지운다.
GLOVE_SUBPART = re.compile(
    r"[\(\[]?\s*(?:안감|라이닝|LINING|끈|레이스|LACE|패드)\s*[:：]?\s*[^\)\],·/]*[\)\]]?", re.I
)
# 스펙 값의 앞부분에 소재가 나와야 인정한다(문장형 비교문 차단).
GLOVE_MATERIAL_HEAD = 30
GLOVE_MATERIAL_PROSE = re.compile(r"보다|사용해|소개|관리|오일|아니라|아닌")

GLOVE_TIER_RULES = [
    # 근거: 상품명의 라인·등급 표기 (상세 스펙에 근거가 있는 것만 매핑)
    #  - 프로엣지/어드밴스드/프로 오더/A2000·A2K/프리미어 레플리카/프로 엘리트: 상급·프로 라인
    ("상급·프로", re.compile(r"프로엣지|프로\s*엣지|PROEDGE|어드밴스드|어드벤스드|ADVANCED|프로\s*오더|A2K|A2000|프리미어\s*레플리카|프로\s*엘리트", re.I)),
    #  - 티볼/첫 글러브 라인: 와일드키즈, 디알루키, 윈드림(입문자 권장), 슈퍼프로Z(3등급·입문자 권장),
    #    드림즈(골드 등급표 맨 아래 입문 라인), 윌슨 A200/A360/A450/A500(유소년 입문~6~10세 라인)
    ("티볼·입문", re.compile(
        r"티볼|T-?BALL|와일드키즈|WILD\s*KIDS|디알루키|DEAR\s*ROOKIE|WIN\s*DREAM|윈드림|슈퍼프로\s*Z|SUPERPRO|"
        r"드림즈|A200(?!0)|A360|A450|A500", re.I)),
    #  - 일반 유소년/주니어 라인 표기(품질 등급을 뜻하지 않음)
    ("유소년·주니어", re.compile(r"유소년|주니어|JUNIOR|YOUTH", re.I)),
]


def extract_detail_text(soup) -> str:
    """상세페이지 본문 텍스트(관련 상품 목록 이전까지). 이미지 전용 상세는 빈 문자열에 가깝다.
    soup의 script/style을 제거하므로 parse_detail_page의 다른 파싱이 모두 끝난 뒤에 부른다."""
    dc = soup.select_one(".detail_cont")
    if not dc:
        return ""
    for tag in dc.find_all(["script", "style", "noscript"]):
        tag.decompose()
    return squash(dc.get_text(" ", strip=True)).split("관련 상품")[0]


def glove_material_snippets(desc_text: str) -> list[str]:
    out: list[str] = []
    for m in GLOVE_SPEC_KEY.finditer(desc_text or ""):
        val = m.group(1)
        stop = GLOVE_SPEC_STOP.search(val)
        if stop:
            val = val[: stop.start()]
        out.append(val.strip())
    return out


def classify_glove_material(text: str, head: int | None = GLOVE_MATERIAL_HEAD) -> str | None:
    t = GLOVE_SUBPART.sub(" ", text or "")
    t = re.split(r"[.。!?…]", t)[0]
    if head:
        probe = t[: head + 10]
        if GLOVE_MATERIAL_PROSE.search(probe):
            return None
        t = t[:head]
    for label, rx in GLOVE_MATERIAL_RULES:
        if rx.search(t):
            return label
    return None


def extract_glove_position(name: str) -> str:
    n = re.sub(r"\s+", "", name or "").upper()
    if "포수" in n or "캐처" in n or "CATCHER" in n:
        return "포수미트"
    if "1루" in n or "퍼스트" in n or "FIRST" in n:
        return "1루미트"
    if "티볼" in n or "T-BALL" in n or "TBALL" in n:
        return "티볼"
    if "내외야" in n or "유틸리티" in n or "UTILITY" in n:
        return "유틸리티"
    if "투수" in n and "올라운드" in n:
        return "투수·올라운드"
    if "투수" in n:
        return "투수"
    if "올라운드" in n:
        return "올라운드"
    if "내야" in n:
        return "내야"
    if "외야" in n:
        return "외야"
    return GLOVE_MISSING


def extract_glove_tier(name: str) -> str:
    for label, rx in GLOVE_TIER_RULES:
        if rx.search(name or ""):
            return label
    return GLOVE_MISSING


def extract_glove_grade(desc_text: str, name: str = "") -> str:
    """상세페이지에 명시된 가죽 등급만 읽는다 (예: SSK 3등급 가죽, 최고등급). 없으면 빈 문자열."""
    for snip in glove_material_snippets(desc_text):
        m = re.search(r"([1-5])\s*등급", snip)
        if m:
            grade = m.group(1) + "등급"
            break
        if re.search(r"최고\s*등급\s*(?:소\s*)?가죽", snip):
            grade = "최고등급"
            break
    else:
        # 스펙 값 밖에서도 한 가지 등급만 나오면 인정(등급표·타 제품 비교문은 2개 이상이라 버림)
        found = set(re.findall(r"([1-5])\s*등급\s*가죽", desc_text or ""))
        grade = (found.pop() + "등급") if len(found) == 1 else ""
    if grade and re.search(r"SSK|사사키|에스에스케이", name or "", re.I):
        grade = "SSK " + grade
    return grade


def extract_glove_attrs(name: str, desc_text: str) -> dict:
    material = classify_glove_material(name or "", head=None)
    if not material:
        for snip in glove_material_snippets(desc_text):
            material = classify_glove_material(snip)
            if material:
                break
    return {
        "glove_position": extract_glove_position(name),
        "glove_material": material or GLOVE_MISSING,
        "glove_tier": extract_glove_tier(name),
        "glove_grade": extract_glove_grade(desc_text, name),
    }


# ---------------- 7개 품목 공통: 연령 구분(성인용/유소년용) ----------------
# 규칙(애매한 상품 기준을 명확히):
#  1) 상품명에 유소년·주니어·어린이·키즈·초등·티볼·와일드키즈·윈드림·슈퍼프로Z·드림즈·디알루키 등
#     유소년 표기가 있으면 '유소년'
#  2) 글러브는 라인·등급이 '티볼·입문' 또는 '유소년·주니어'면 '유소년'
#  3) 야구화는 옵션 사이즈가 모두 235mm 이하이면 '유소년'
#  4) 배팅장갑은 옵션이 모두 YL·YM·YS·YXL·JR 같은 유소년 사이즈면 '유소년'
#  5) 위에 해당하지 않으면 '성인' (유소년 표기가 없는 상품은 성인용으로 분류)
YOUTH_NAME_RE = re.compile(
    r"유소년|주니어|어린이|키즈|초등|청소년|리틀|티볼|T-?BALL|와일드\s*키즈|WILD\s*KIDS|"
    r"윈드림|WIN\s*DREAM|슈퍼프로\s*Z|SUPERPRO|드림즈|디알루키|DEAR\s*ROOKIE", re.I)
YOUTH_TIERS = {"티볼·입문", "유소년·주니어"}
YOUTH_GLOVE_TOKENS = {"YS", "YM", "YL", "YXL", "YXXL", "JR"}
SHOE_SMALL_SIZE_RE = re.compile(r"(?<!\d)(19\d|2[0-2]\d|23[0-5])(?!\d)")
GLOVE_SIZE_RE = re.compile(r"(?<!\d)(19\d|2[0-2]\d|23[0-5])(?!\d)")


def extract_age_group(name: str, cat_key: str, options: list | None = None, attrs: dict | None = None) -> str:
    """'유소년' 또는 '성인' (규칙에 대한 근거는 위 주석 참고)."""
    nm = name or ""
    both = ("성인" in nm) and bool(re.search(r"유소년|주니어|어린이", nm))
    # '켄 그리피 주니어' 같은 모델명은 유소년 표기로 보지 않는다.
    youth_name = bool(YOUTH_NAME_RE.search(nm)) and not ("그리피" in nm and "주니어" in nm and not re.search(r"유소년|어린이|티볼|주니어\s*(용|모델|글러브|배트|화)", nm))
    if youth_name and not both:
        return "유소년"
    if attrs and attrs.get("glove_tier") in YOUTH_TIERS and not both:
        return "유소년"
    opts = [str(o) for o in (options or [])]
    if cat_key == "shoes" and opts:
        # 기본 옵션에서 읽은 신발 사이즈(5mm 단위)만 본다. 사이즈가 2개 이상 잡혔을 때만 최댓값≤235 규칙 적용.
        sizes = [int(x) for o in opts for x in re.findall(r"(?<!\d)(1[5-9]\d|2\d\d|3[0-2]\d)(?!\d)", o)
                 if int(x) % 5 == 0 and "+" not in o]
        if len(set(sizes)) >= 2 and max(sizes) <= 235:
            return "유소년"
    if cat_key == "gloves" and opts:
        toks = set()
        for o in opts:
            m = re.match(r"\s*([A-Za-z]{1,4})", o)
            if m:
                toks.add(m.group(1).upper())
        if toks and toks <= YOUTH_GLOVE_TOKENS:
            return "유소년"
    return "성인"


def extract_shoes_attrs(name: str, desc_text: str = "") -> dict:
    n = re.sub(r"\s+", "", name or "")
    if "포인트화" in n:
        t = "포인트화"
    elif "인조잔디" in n:
        t = "인조잔디화"
    elif "징스파이크" in n or "일체형징" in n or "징일체형" in n or "스파이크" in n or "징" in n:
        t = "징스파이크"
    elif "심판" in n or "코치" in n or "트레이닝" in n:
        t = "심판·트레이닝"
    else:
        t = "미표기"
    return {"shoes_type": t}


def extract_bat_attrs(name: str, desc_text: str = "") -> dict:
    n = re.sub(r"\s+", "", name or "")
    if "펑고" in n or "노크" in n:
        t = "펑고·노크"
    elif "트레이닝" in n:
        t = "트레이닝"
    elif "알루미늄" in n or "알로이" in n or "알로이" in n:
        t = "알루미늄"
    elif "나무" in n or "우드" in n:
        t = "나무"
    elif "카본" in n or "컴포짓" in n:
        t = "카본·컴포짓"
    else:
        t = "미표기"
    return {"bat_type": t}


def extract_helmet_attrs(name: str, desc_text: str = "") -> dict:
    n = re.sub(r"\s+", "", name or "")
    if "검투사" in n or "마우스가드" in n:
        t = "검투사형"
    elif "양귀" in n:
        t = "양귀형"
    elif "외귀" in n:
        t = "외귀형"
    elif "포수" in n:
        t = "포수형"
    else:
        t = "미표기"
    return {"helmet_type": t}


def extract_protector_attrs(name: str, desc_text: str = "") -> dict:
    n = re.sub(r"\s+", "", name or "")
    if any(x in n for x in ("암가드", "팔꿈치", "엘보")):
        t = "팔꿈치·암가드"
    elif any(x in n for x in ("정강이", "신가드", "풋가드", "레그", "무릎", "닥터")):
        t = "정강이·다리"
    elif any(x in n for x in ("엄지", "손가락", "손등", "핸드", "손목")):
        t = "손·손목"
    elif any(x in n for x in ("안면", "얼굴", "가슴", "흉곽", "어깨")):
        t = "안면·몸통"
    else:
        t = "미표기"
    return {"protector_part": t}


def extract_batglove_attrs(name: str, desc_text: str = "") -> dict:
    n = re.sub(r"\s+", "", name or "")
    if any(x in n for x in ("양피", "천연양피", "고트스킨", "양가죽", "천연가죽", "소가죽", "스티어")):
        m = "천연가죽"
    elif any(x in n for x in ("합피", "합성", "인조", "폴리", "PVC", "TPU", "메쉬")):
        m = "합성·기능성"
    else:
        m = "미표기"
    return {"batglove_material": m}


def extract_etc_attrs(name: str, desc_text: str = "") -> dict:
    n = re.sub(r"\s+", "", name or "")
    if any(x in n for x in ("가방", "백팩", "더플", "볼가방")):
        t = "가방"
    elif "양말" in n:
        t = "양말"
    elif any(x in n for x in ("유니폼", "바지", "티셔츠", "점퍼", "모자", "상의", "하의", "저지")):
        t = "유니폼·의류"
    else:
        t = "기타"
    return {"etc_kind": t}


CATEGORY_ATTR_EXTRACTORS = {
    "glove": extract_glove_attrs,
    "shoes": extract_shoes_attrs,
    "gloves": extract_batglove_attrs,
    "bat": extract_bat_attrs,
    "helmet": extract_helmet_attrs,
    "protector": extract_protector_attrs,
    "etc": extract_etc_attrs,
}


def extract_category_attrs(cat_key: str, name: str, desc_text: str) -> dict:
    fn = CATEGORY_ATTR_EXTRACTORS.get(cat_key)
    return fn(name, desc_text) if fn else {}


def parse_detail_page(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    result: dict = {
        "price": None,
        "list_price": None,
        "brand": "",
        "options": [],
        "soldout_options": [],
        "sold_out": False,
        "has_option_surcharge": False,
        "option_surcharge_min": 0,
        "extra_options": [],
        "shipping_base_fee": None,
        "free_threshold": None,
        "shipping_fee": None,
        "shipping_note": "",
        "detail_ok": True,
    }

    # 판매가 / 정가
    price_dd = soup.select_one("dl.item_price dd")
    if price_dd:
        result["price"] = to_int(price_dd.get_text(" ", strip=True))
    if result["price"] is None:
        og = soup.select_one('meta[property="og:price:amount"]')
        if og:
            result["price"] = to_int(og.get("content"))
    if result["price"] is None:
        # 고도몰5(mplshop_C, 골드볼파크): 판매가가 JS로 그려져서 숨은 입력값(set_goods_price)에서 읽는다.
        sp = soup.select_one('input[name="set_goods_price"]')
        if sp:
            result["price"] = to_int(sp.get("value"))
    list_txt = find_dl_text(soup, "정가")
    result["list_price"] = to_int(list_txt) if list_txt else None
    if result["list_price"] is None:
        fixed = soup.select_one('input[id="set_goods_fixedPrice"], input[name="set_goods_fixedPrice"]')
        if fixed:
            fixed_price = to_int(fixed.get("value"))
            if fixed_price and result["price"] and fixed_price > result["price"]:
                result["list_price"] = fixed_price

    # 브랜드
    result["brand"] = find_dl_text(soup, "브랜드") or ""

    # 옵션 / 추가옵션
    box = (soup.select_one("div.item_add_option_box") or soup.select_one("form[name=frmView]")
           or soup.select_one("form[name=form1]"))
    opt_prices: list[float] = []
    option_stocks: list[int | None] = []
    avail_names: list[str] = []
    soldout_names: list[str] = []
    if box:
        for inp in box.select("input[name=optionSnoInput]"):
            val = inp.get("value", "")
            if not val:
                continue
            _sno, opt_price, stock, name = split_option_value(val)
            label = inp.find_parent("label")
            label_classes = (label.get("class") or []) if label else []
            is_sold = "soldout" in label_classes or "zero" in label_classes
            text = squash(label.get_text(" ", strip=True)) if label else ""
            if "품절" in text:
                is_sold = True
            name = name or inp.get("alt") or text.split(":")[0].strip()
            if not name:
                continue
            option_stocks.append(stock)
            if is_sold:
                soldout_names.append(name)
            else:
                avail_names.append(name)
            if opt_price > 0:
                opt_prices.append(opt_price)

        for sel in box.select("select[name=optionSnoInput]"):
            for o in sel.select("option"):
                val = o.get("value", "")
                if not val:
                    continue
                _sno, opt_price, stock, name = split_option_value(val)
                text = squash(o.get_text(" ", strip=True))
                name = name or squash(o.get("alt") or "") or text.split(":")[0].strip()
                if not name:
                    continue
                is_sold = o.has_attr("disabled") or "품절" in text or "soldout" in (o.get("class") or [])
                option_stocks.append(stock)
                if is_sold:
                    soldout_names.append(name)
                else:
                    avail_names.append(name)
                if opt_price > 0:
                    opt_prices.append(opt_price)

        # 재고가 실제로 표기되는 상점(짱베이스볼/야구메타)에서 재고 0인 옵션은 품절로 본다.
        tracked = any(s is not None and s > 0 for s in option_stocks)
        if tracked and option_stocks:
            # 다시 훑어 재고 0인 '가용' 옵션을 품절로 옮긴다.
            avail_names2 = []
            for inp in box.select("input[name=optionSnoInput]"):
                val = inp.get("value", "")
                if not val:
                    continue
                _sno, _p, stock, name = split_option_value(val)
                if stock == 0 and name in avail_names:
                    soldout_names.append(name)
                    avail_names.remove(name)
            for sel in box.select("select[name=optionSnoInput]"):
                for o in sel.select("option"):
                    val = o.get("value", "")
                    if not val:
                        continue
                    _sno, _p, stock, name = split_option_value(val)
                    if stock == 0 and name in avail_names:
                        soldout_names.append(name)
                        avail_names.remove(name)

        # 추가상품(추가옵션)
        extra_prices: list[float] = []
        for sel in box.select("select[name^=addGoodsInput]"):
            dt = sel.find_previous("dt")
            group = squash(dt.get_text(" ", strip=True)) if dt else ""
            group_min = None
            group_count = 0
            for o in sel.select("option"):
                val = o.get("value", "")
                if not val:
                    continue
                _name, price = parse_add_goods_option(val)
                group_count += 1
                if price > 0:
                    extra_prices.append(price)
                    group_min = price if group_min is None else min(group_min, price)
            if group_count:
                result["extra_options"].append({
                    "group": group,
                    "count": group_count,
                    "min_price": int(group_min) if group_min is not None else 0,
                })

    result["options"] = avail_names
    result["soldout_options"] = soldout_names
    if avail_names or soldout_names:
        result["sold_out"] = len(avail_names) == 0

    surcharges = opt_prices + extra_prices if box else []
    if surcharges:
        result["has_option_surcharge"] = True
        result["option_surcharge_min"] = int(min(surcharges))

    # 배송비 정책
    abort_text = soup.select_one("div.delivery_cont")
    tab_text = squash(abort_text.get_text(" ", strip=True)) if abort_text else ""
    base_fee = None
    threshold = None
    m = re.search(r"기본배송료(?:는)?\s*([\d,]+)\s*원", tab_text)
    if m:
        base_fee = to_int(m.group(1))
    m = re.search(r"([\d,]+)\s*원\s*이상\s*(?:구매\s*시)?\s*무료\s*배송", tab_text)
    if m:
        threshold = to_int(m.group(1))
    if threshold is None:
        m = re.search(r"([\d,]+)\s*원\s*이상.{0,10}무료", tab_text)
        if m:
            threshold = to_int(m.group(1))

    tiers = []
    layer = soup.select_one("div.delivery_layer")
    if layer is None:
        lid = soup.select_one("#lyDelivery")
        if lid and "delivery_zone_layer" not in str(lid.get("class", "")):
            layer = lid
    if layer:
        for li in layer.select("li"):
            t = squash(li.get_text(" ", strip=True))
            m = re.search(r"([\d,]+)\s*원\s*이상\s*~\s*([\d,]+)\s*원\s*미만.*?([\d,]+)\s*원", t)
            if m:
                tiers.append((to_int(m.group(1)), to_int(m.group(2)), to_int(m.group(3))))
                continue
            m = re.search(r"([\d,]+)\s*원\s*이상.{0,10}?([\d,]+)\s*원", t)
            if m:
                tiers.append((to_int(m.group(1)), None, to_int(m.group(2))))
    for lo, hi, fee in tiers:
        if fee == 0 and (threshold is None or lo > threshold):
            threshold = lo

    dl = soup.select_one("dl.item_delivery dd")
    dl_fee = None
    if dl:
        strong = dl.find("strong")
        dl_txt = squash(strong.get_text(" ", strip=True)) if strong else squash(dl.get_text(" ", strip=True))
        if "무료" in dl_txt:
            dl_fee = 0
        else:
            dl_fee = to_int(dl_txt)

    price = result["price"]
    fee = None
    if tiers and price:
        for lo, hi, f in tiers:
            if lo is not None and price >= lo and (hi is None or price < hi):
                fee = f
                break
    if fee is None and base_fee is not None and threshold is not None and price:
        fee = 0 if price >= threshold else base_fee
    if fee is None and dl_fee is not None:
        fee = dl_fee
    if fee is None and base_fee is not None:
        fee = base_fee
    if fee is None:
        fee = 0

    result["shipping_base_fee"] = base_fee if base_fee is not None else (fee if fee else 0)
    result["free_threshold"] = threshold
    result["shipping_fee"] = int(fee)

    if fee == 0 and threshold:
        note = f"{threshold:,}원 이상 무료배송"
    elif threshold and (base_fee or fee):
        note = f"기본 {int(base_fee or fee):,}원 · {threshold:,}원 이상 무료배송"
    elif fee == 0:
        note = "무료배송"
    else:
        note = f"배송비 {int(fee):,}원"
    result["shipping_note"] = note
    # 카테고리별 속성 추출용 본문 텍스트(저장하지 않음). 다른 파싱이 끝난 뒤 읽는다.
    result["desc_text"] = extract_detail_text(soup)
    return result


# ---------------------------------------------------------------------------
# 수집
# ---------------------------------------------------------------------------

def _blank_detail() -> dict:
    return {
        "price": None, "list_price": None, "brand": "", "options": [], "soldout_options": [], "option_groups": [],
        "sold_out": False, "has_option_surcharge": False, "option_surcharge_min": 0, "extra_options": [],
        "shipping_base_fee": None, "free_threshold": None, "shipping_fee": None, "shipping_note": "",
        "shipping_unknown": False, "shipping_estimated": False, "shipping_mixed": False, "desc_text": "", "detail_ok": True,
        "spec_source": "detail",
    }


def _resolve_list_shipping(mall: dict, cand: dict, price: int | None) -> dict:
    """목록 페이지 데이터만으로 배송비를 정한다(상세페이지 미접속).

    1) 목록에 배송비 안내가 있으면 그것을 쓴다(베이스볼엠 .besong '무료배송' 등).
    2) 없으면 몰 기본 배송비 정책(SHIPPING_DEFAULTS)으로 계산하고 shipping_estimated=True,
       shipping_note 끝에 '(몰 기본)'을 붙여 상세 기준이 아님을 정직하게 드러낸다.
    3) 정책이 없거나 목록 전용 몰(baseballm 유료 상품)이면 shipping_unknown=True.
    """
    out = {"shipping_fee": 0, "shipping_base_fee": 0, "free_threshold": None,
           "shipping_note": "", "shipping_unknown": False, "shipping_estimated": False, "shipping_mixed": False}
    txt = squash(cand.get("list_shipping") or cand.get("besong") or "")
    if txt:
        if "무료" in txt and not re.search(r"[\d,]+\s*원", txt):
            out["shipping_note"] = "무료배송"
            return out
        fm = re.search(r"([\d,]+)\s*원", txt)
        if fm and "무료" not in txt:
            fee = to_int(fm.group(1))
            if fee is not None:
                out["shipping_fee"] = fee
                out["shipping_base_fee"] = fee
                out["shipping_note"] = f"배송비 {fee:,}원"
                return out
    pol = mall.get("shipping") or {}
    if pol.get("free"):
        out["shipping_note"] = "무료배송(몰 기본)"
        out["shipping_estimated"] = True
        return out
    if pol.get("unknown"):
        out["shipping_unknown"] = True
        out["shipping_note"] = pol.get("note") or "배송비 미표시"
        return out
    base = pol.get("base")
    if base is not None:
        thr = pol.get("free_over")
        fee = 0 if (thr and price and price >= thr) else base
        out["shipping_base_fee"] = base
        out["free_threshold"] = thr
        out["shipping_fee"] = fee
        out["shipping_mixed"] = bool(pol.get("mixed"))
        mixed = ", 상품별 상이" if pol.get("mixed") else ""
        if thr and fee == 0:
            out["shipping_note"] = f"{thr:,}원 이상 무료(몰 기본{mixed})"
        elif thr:
            out["shipping_note"] = f"기본 {base:,}원 · {thr:,}원 이상 무료(몰 기본{mixed})"
        else:
            out["shipping_note"] = f"배송비 {base:,}원(몰 기본{mixed})"
        out["shipping_estimated"] = True
        return out
    out["shipping_unknown"] = True
    out["shipping_note"] = "배송비 미표시(상품 페이지 확인)"
    return out


def _list_detail(mall_id: str, mall: dict, cand: dict) -> dict:
    """목록 페이지만으로 만든 '상세 자리표시'. 상세페이지는 열지 않는다.

    - 판매가·정가: 목록에서 읽은 list_price / list_price_orig
    - 옵션·추가옵션·소재 설명: 목록에 없으므로 비워 둠(attrs 는 상품명 기반 파싱만 사용)
    - 배송비: _resolve_list_shipping
    """
    d = _blank_detail()
    d["spec_source"] = "list"
    price = cand.get("list_price")
    d["price"] = price
    orig = cand.get("list_price_orig")
    if orig and price and orig > price:
        d["list_price"] = orig
    d.update(_resolve_list_shipping(mall, cand, price))
    return d


def parse_yaguland_search(html: str, mall_id: str, mall: dict) -> list[dict]:
    """야구랜드 모바일(카페24) 검색 결과 목록."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for it in soup.select(".df-prl-item"):
        a = it.select_one("a.df-prl-name") or it.select_one("a.df-prl-thumb-link")
        if not a:
            continue
        href = a.get("href", "")
        m = re.search(r"product_no=(\d+)", href)
        if not m:
            continue
        nm = it.select_one(".df-prl-name") or a
        name = squash(nm.get_text(" ", strip=True))
        if not name:
            continue
        pr_el = it.select_one(".product_price")
        price = element_price(pr_el)
        cur_el = it.select_one(".product_custom")
        orig = element_original_price(cur_el)
        img = it.select_one(".df-prl-thumb img")
        image = (img.get("src") or img.get("data-src") or "").strip() if img else ""
        if image.startswith("//"):
            image = "https:" + image
        elif image.startswith("/"):
            image = mall["base"] + image
        sold_el = it.select_one(".df-prl-thumb-soldout")
        sold_out = bool(sold_el) and "displaynone" not in (sold_el.get("class") or [])
        url = href if href.startswith("http") else mall["base"].rstrip("/") + "/" + href.lstrip("/")
        out.append({
            "mall": mall_id, "goods_no": m.group(1), "name": name, "url": url,
            "list_price": price, "list_price_orig": orig, "image": image,
            "list_brand": "", "sold_out": sold_out, "popular_rank": None,
        })
    return out


def parse_makeshop_search(html: str, mall_id: str, mall: dict) -> list[dict]:
    """메이크샵(야구일번지·야구백화점) 카테고리 목록. 스킨이 달라 두 구조를 모두 읽는다."""
    soup = BeautifulSoup(html, "html.parser")
    base = mall["base"].rstrip("/")
    out = []

    def abs_url(href: str) -> str:
        return href if href.startswith("http") else base + "/" + href.lstrip("/")

    def abs_img(src: str) -> str:
        if src.startswith("//"):
            return "https:" + src
        if src.startswith("/"):
            return base + src
        return src

    if soup.select("dl.item-list"):
        # 야구일번지 스킨: dl.item-list
        for dl in soup.select("dl.item-list"):
            a = dl.select_one(".prd-name a") or dl.select_one("dt.thumb a")
            if not a:
                continue
            m = re.search(r"branduid=(\d+)", a.get("href", ""))
            if not m:
                continue
            name = squash((dl.select_one(".prd-name") or a).get_text(" ", strip=True))
            if not name:
                continue
            pr_el = dl.select_one(".price")
            price = element_price(pr_el)
            st = dl.select_one("strike")
            orig = element_original_price(st)
            br = dl.select_one(".prd-brand")
            brand = squash(br.get_text(" ", strip=True)) if br else ""
            img = dl.select_one("dt.thumb img")
            out.append({
                "mall": mall_id, "goods_no": m.group(1), "name": name, "url": abs_url(a.get("href", "")),
                "list_price": price, "list_price_orig": orig,
                "image": abs_img((img.get("src") or "").strip()) if img else "",
                "list_brand": brand, "sold_out": False, "popular_rank": None,
            })
        return out

    # 야구백화점 스킨: div.box > ul.info(li.dsc, li.brand, li.price) + a[href*=shopdetail]
    seen: set[str] = set()
    for box in soup.select("div.box"):
        a = box.find("a", href=re.compile(r"shopdetail\.html\?branduid="))
        dsc = box.select_one("ul.info li.dsc")
        if not a or not dsc:
            continue
        m = re.search(r"branduid=(\d+)", a.get("href", ""))
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        name = squash(dsc.get_text(" ", strip=True))
        if not name:
            continue
        pr_el = box.select_one("ul.info li.price")
        price = element_price(pr_el)
        if price is None:
            inp = box.select_one("input[name=product_price]")
            if inp:
                price = parse_price_amounts(inp.get("value"))[0] if parse_price_amounts(inp.get("value")) else None
        br = box.select_one("ul.info li.brand")
        brand = squash(br.get_text(" ", strip=True)) if br else ""
        img = box.select_one(".thumb img")
        out.append({
            "mall": mall_id, "goods_no": m.group(1), "name": name, "url": abs_url(a.get("href", "")),
            "list_price": price, "list_price_orig": None,
            "image": abs_img((img.get("src") or "").strip()) if img else "",
            "list_brand": brand, "sold_out": False, "popular_rank": None,
        })
    return out


def parse_yaguland_detail(html: str) -> dict:
    """카페24 모바일 상세(야구랜드·야구매니아·왓베이스볼·야구홀릭·이데스포츠·스카이라인).

    - 판매가·할인판매가·소비자가, 배송비(배송비/배송 비용/무료), 옵션(1단·2단 select 모두),
      품절 옵션(disabled·품절 문구), 추가구성상품.
    """
    soup = BeautifulSoup(html, "html.parser")
    res = _blank_detail()
    txt = soup.get_text("\n", strip=True)

    # 카페24 상세에는 '판매가' 외에 '할인판매가/즉시할인가' 줄이 있고, '판매가 : 39,000원'처럼 콜론이 붙기도 한다.
    def _label_price(label_re: str):
        mm = re.search(label_re + r"\s*[:：]?\s*\n?\s*([\d,]+)\s*원", txt)
        return to_int(mm.group(1)) if mm else None

    sale_p = _label_price(r"(?:할인판매가|즉시할인가)")
    base_p = _label_price(r"(?<!할인)(?<!즉시)판매가")  # '할인판매가' 속 '판매가' 제외
    cons_p = _label_price(r"소비자가")
    res["price"] = sale_p or base_p or cons_p
    lp = max([p for p in (base_p, cons_p) if p] or [0])
    if lp:
        res["list_price"] = lp if (not res["price"] or lp > res["price"]) else None

    # 배송비: '배송비 3,000원 (...)', '배송 비용 : 무료', '배송 비용 : 3,000원' 모두 읽는다.
    #  '배송\s*(?:비용|비)' 순서를 지켜 '배송 비용'이 '비'+'용'으로 잘리지 않게 하고,
    #  '반품/교환 배송비' 안내는 건너뛴다.
    note = ""
    for sm in re.finditer(r"배송\s*(?:비용|비)\s*[:：]?\s*\n?\s*([^\n]{1,80})", txt):
        before = txt[max(0, sm.start() - 8):sm.start()]
        if "반품" in before or "교환" in before:
            continue
        val = squash(sm.group(1)).lstrip(":： ").strip()
        if val and val not in ("안내", "정보", "방법"):
            note = val
            break
    tm = re.search(r"([\d,]+)\s*원\s*(?:이상|부터)[^\n]{0,20}무료", txt)
    if tm:
        res["free_threshold"] = to_int(tm.group(1))
    if note:
        # 예: '배송비 3,000원 (50,000원 이상 구매 시 무료)', '배송비 무료', '무료 배송 기간 : 1일 ~ 3일'
        if "무료" in note and not re.search(r"\d[\d,]*\s*원", note):
            res["shipping_fee"] = 0
        else:
            fm = re.search(r"(?:배송\s*(?:비용|비)\s*)?([\d,]+)\s*원(?!\s*(?:이상|미만))", note)
            if fm:
                res["shipping_fee"] = to_int(fm.group(1))
                res["shipping_base_fee"] = res["shipping_fee"]
            elif "무료" in note:
                res["shipping_fee"] = 0
            else:
                res["shipping_unknown"] = True
                res["shipping_fee"] = 0
    else:
        tm2 = re.search(r"고정\s*배송비\s*([\d,]+)\s*원", txt)
        if tm2:
            res["shipping_fee"] = to_int(tm2.group(1))
            res["shipping_base_fee"] = res["shipping_fee"]
        else:
            res["shipping_unknown"] = True
            res["shipping_fee"] = 0
    # 무료배송 기준이 있고 상품가가 그 이상이면 배송비 0원(기본 배송비만 적힌 페이지 보정).
    thr = res["free_threshold"]
    if res["price"] and thr and res["shipping_fee"] and res["price"] >= thr:
        res["shipping_fee"] = 0
    # 배송비 안내 문구를 짧게 정리한다(원문은 길고 줄바꿈이 섞여 있다).
    fee = res["shipping_fee"]
    if res["shipping_unknown"]:
        res["shipping_note"] = "배송비 미확인"
    elif thr and fee == 0:
        res["shipping_note"] = f"{thr:,}원 이상 무료배송"
    elif thr and fee:
        res["shipping_note"] = f"기본 {int(fee):,}원 · {thr:,}원 이상 무료배송"
    elif fee == 0:
        res["shipping_note"] = "무료배송"
    else:
        res["shipping_note"] = f"배송비 {int(fee):,}원"

    # 옵션: option1·option2(2단 옵션: 색상+사이즈) 또는 ProductOption0 모두 읽는다.
    #  추가구성상품(addproduct_*) select 는 옵션이 아니므로 제외한다.
    #  - select 1개(danhwa): disabled = 품절(기존 야구랜드 규칙 유지)
    #  - select 2개 이상: 카페24가 앞 옵션을 골라야 뒤 옵션을 여는 경우가 있어
    #    disabled 를 품절로 단정하지 않고 '품절' 문구·soldout 클래스만 품절로 본다.
    sels = [s for s in soup.select("select")
            if re.match(r"^(?:option\d+|ProductOption\d*)$", (s.get("name") or ""))]
    if not sels:
        po = soup.select_one("select.ProductOption0")
        if po:
            sels = [po]
    multi_opt = len(sels) > 1
    size_re = re.compile(r"^\s*(?:\d{2,3}(?:\.\d)?|[2-3]\d{2}|X{0,3}[SML]|XL|\d{1,2}(?:\.\d{1,2})?\s*(?:인치|\"))\b")

    def _size_score(labels: list[str]) -> float:
        if not labels:
            return 0.0
        return sum(1 for x in labels if size_re.match(x)) / len(labels)

    groups: list[tuple[list[str], list[str]]] = []
    for sel in sels:
        avail, sold = [], []
        for o in sel.select("option"):
            v = (o.get("value") or "").strip()
            if not v or v in ("*", "**"):
                continue
            label = squash(o.get_text(" ", strip=True))
            if not label or len(label) > 30 or label in avail or label in sold:
                continue
            is_sold = ("품절" in label) or ("soldout" in (o.get("class") or []))
            if not multi_opt and o.has_attr("disabled"):
                is_sold = True
            (sold if is_sold else avail).append(label)
        if avail or sold:
            groups.append((avail, sold))
    seen_opts: set[str] = set(res["options"]) | set(res["soldout_options"])
    if len(groups) == 1:
        res["options"], res["soldout_options"] = list(groups[0][0]), list(groups[0][1])
        seen_opts = set(res["options"]) | set(res["soldout_options"])
    elif groups:
        # 2단 옵션(색상+사이즈 등): 사이즈가 주 옵션인 그룹을 options 로, 나머지는 option_groups 로 둔다.
        main_i = max(range(len(groups)), key=lambda i: _size_score(groups[i][0] + groups[i][1]))
        res["options"] = list(groups[main_i][0])
        res["soldout_options"] = list(groups[main_i][1])
        res["option_groups"] = [g[0] + g[1] for i, g in enumerate(groups) if i != main_i]
        seen_opts = set(res["options"]) | set(res["soldout_options"]) | {x for g in res["option_groups"] for x in g}

    # 버튼형 옵션(이데스포츠 등): ul.ec-product-button li[option_value]
    for li in soup.select("ul.ec-product-button li[option_value]"):
        label = squash(li.get_text(" ", strip=True)) or str(li.get("option_value") or "").strip()
        if not label or len(label) > 30 or label in seen_opts:
            continue
        seen_opts.add(label)
        cls = " ".join(li.get("class") or [])
        if "soldout" in cls or "disabled" in cls or "품절" in label:
            res["soldout_options"].append(label)
        else:
            res["options"].append(label)

    add = soup.select_one(".xans-product-addproduct")
    if add:
        atxt = add.get_text(" ", strip=True)
        prices = [p for p in (to_int(x) for x in re.findall(r"([\d,]+)\s*원", atxt)) if p and p > 0]
        if prices:
            res["has_option_surcharge"] = True
            res["option_surcharge_min"] = min(prices)
            res["extra_options"] = [{"group": "추가구성상품", "count": len(prices), "min_price": min(prices)}]

    # 품절 표시: df_prl 스킨(.df-prd-action-item_soldout), prdList 스킨(div.ec-base-button.soldout),
    #  버튼 영역(.btnArea)에 SOLD OUT·품절 버튼이 보이는 경우
    for css in (".df-prd-action-item_soldout", "div.ec-base-button.soldout"):
        mark = soup.select_one(css)
        if mark and "displaynone" not in (mark.get("class") or []):
            res["sold_out"] = True
    for area in soup.select(".btnArea"):
        if "displaynone" in (area.get("class") or []):
            continue
        at = squash(area.get_text(" ", strip=True)).upper()
        if "SOLD OUT" in at:
            res["sold_out"] = True
            break
    if res["soldout_options"] and not res["options"]:
        res["sold_out"] = True
    res["desc_text"] = ""
    return res


# 기존 이름 호환(야구랜드가 같은 카페24 모바일 상세 파서를 쓴다)
parse_cafe24_detail = parse_yaguland_detail


def parse_yaguno1_detail(html: str) -> dict:
    """야구일번지(메이크샵) 상세: 판매가/소비자가/브랜드/배송비/기본옵션(sto_state)/추가옵션(price)."""
    soup = BeautifulSoup(html, "html.parser")
    res = _blank_detail()
    txt = soup.get_text("\n", strip=True)

    m = re.search(r"판매가격\s*\n?\s*([\d,]+)\s*원", txt)
    if m:
        res["price"] = to_int(m.group(1))
    m = re.search(r"소비자가격\s*\n?\s*([\d,]+)\s*원", txt)
    if m:
        res["list_price"] = to_int(m.group(1))
    bm = re.search(r"브랜드\s*\n\s*([^\n]{1,30})\n\s*소비자가격", txt)
    if bm:
        res["brand"] = squash(bm.group(1))[:30]

    sm = re.search(r"배송비\s*\n?\s*([^\n]{1,120})", txt)
    note = squash(sm.group(1)) if sm else ""
    res["shipping_note"] = note[:120]
    if note:
        tm = re.search(r"([\d,]+)\s*원\s*미만", note) or re.search(r"([\d,]+)\s*원\s*이상", txt)
        if tm:
            res["free_threshold"] = to_int(tm.group(1))
        fm = re.search(r"배송비\s*([\d,]+)\s*원", note) or re.search(r"청구[^\d]{0,10}([\d,]+)\s*원", note)
        if fm:
            res["shipping_base_fee"] = to_int(fm.group(1))
            res["shipping_fee"] = res["shipping_base_fee"]
        elif "무료" in note and "미만" not in note:
            res["shipping_fee"] = 0
        else:
            res["shipping_unknown"] = True
            res["shipping_fee"] = 0
    else:
        res["shipping_unknown"] = True
        res["shipping_fee"] = 0

    for sel in soup.select("select.basic_option"):
        for o in sel.select("option"):
            if o.get("sto_state") is None:
                continue
            title = squash(o.get("title") or o.get_text(" ", strip=True))
            if not title:
                continue
            state = (o.get("sto_state") or "").upper()
            if state == "SALE" and not o.has_attr("disabled"):
                res["options"].append(title)
            else:
                res["soldout_options"].append(title)
    if res["soldout_options"] and not res["options"]:
        res["sold_out"] = True

    prices = []
    for sel in soup.select("select.addition_option"):
        for o in sel.select("option"):
            try:
                p = float(o.get("price") or 0)
            except ValueError:
                p = 0
            if p > 0:
                prices.append(p)
    if prices:
        res["has_option_surcharge"] = True
        res["option_surcharge_min"] = int(min(prices))
        res["extra_options"] = [{"group": "추가옵션", "count": len(prices), "min_price": int(min(prices))}]
    return res


def parse_baseballds_detail(html: str) -> dict:
    """야구백화점(메이크샵) 상세: 판매가격/옵션(MK_p_s_*). 배송비는 상품 페이지에 없어 '미표시'로 정직하게 기록한다."""
    soup = BeautifulSoup(html, "html.parser")
    res = _blank_detail()
    txt = soup.get_text("\n", strip=True)
    m = re.search(r"판매가격\s*\n?\s*([\d,]+)\s*원", txt)
    if m:
        res["price"] = to_int(m.group(1))

    res["shipping_fee"] = 0
    res["shipping_unknown"] = True
    res["shipping_note"] = "배송비 미표시(상품 페이지에 배송비 정보 없음)"

    selects = sorted(soup.select("select[id^=MK_p_s_]"),
                     key=lambda s: int(re.sub(r"\D", "", s.get("id") or "0") or 0))
    extras = []
    for i, sel in enumerate(selects):
        titles = []
        prices = []
        for o in sel.select("option"):
            t = squash(o.get("opt_title") or o.get_text(" ", strip=True))
            if not t or t.startswith("--") or "옵션 선택" in t:
                continue
            try:
                op = float(o.get("opt_price") or 0)
            except ValueError:
                op = 0
            if i == 0:
                titles.append(t)
            if op > 0:
                prices.append(op)
        if i == 0:
            res["options"].extend(titles)
        if prices:
            extras.append({"group": "추가옵션", "count": len(prices), "min_price": int(min(prices))})
    if extras:
        res["has_option_surcharge"] = True
        res["option_surcharge_min"] = min(x["min_price"] for x in extras)
        res["extra_options"] = extras
    return res


# ---------------------------------------------------------------------------
# 신규 몰 목록/상세 파서 (2026-12-21 확장)
# ---------------------------------------------------------------------------

def _abs_img(src: str, base: str) -> str:
    src = (src or "").strip()
    if src.startswith("//"):
        return "https:" + src
    if src.startswith("/"):
        return base.rstrip("/") + src
    return src


def parse_cafe24_prdlist_search(html: str, mall_id: str, mall: dict) -> list[dict]:
    """카페24 모바일 prdList 스킨(왔베이스볼·야구홀릭) 검색 결과 목록.

    - 링크: /product/detail.html?product_no=… 또는 SEO URL /product/<slug>/<no>/category/…
    - 가격·브랜드는 ul.spec li 의 라벨(판매가·소비자가·제조사) 옆 값을 읽는다.
    """
    soup = BeautifulSoup(html, "html.parser")
    base = mall["base"].rstrip("/")
    out: list[dict] = []
    seen: set[str] = set()
    for li in soup.select("ul.prdList > li"):
        a = li.select_one("strong.name a") or li.select_one("p.name a") or li.select_one(".name a")
        if not a:
            continue
        href = a.get("href") or ""
        m = re.search(r"product_no=(\d+)", href) or re.search(r"/(\d+)/category/", href)
        if not m:
            m = re.search(r"anchorBoxId_(\d+)", li.get("id") or "")
        if not m or m.group(1) in seen:
            continue
        goods_no = m.group(1)
        seen.add(goods_no)
        name = squash(a.get_text(" ", strip=True)).lstrip(": ").strip()
        if not name:
            continue
        price = orig = None
        brand = ""
        for row in li.select("ul.spec > li, ul.xans-search-listitem > li"):
            title_el = row.select_one("strong.title")
            label = squash(title_el.get_text(" ", strip=True)).strip(": ") if title_el else ""
            full = squash(row.get_text(" ", strip=True))
            val = (full.replace(label, "", 1) if label else full).lstrip(": ").strip()
            if "판매가" in label:
                vals = parse_price_amounts(val)
                price = vals[0] if vals else None
            elif "소비자가" in label:
                vals = parse_price_amounts(val)
                orig = vals[0] if vals else None
            elif "제조사" in label or "브랜드" in label:
                brand = val[:30]
        # 판매가 라벨이 없으면 li 전체 글자에서 읽지 않는다(회원공개·쿠폰·적립금을 가격으로 오인 방지).
        img = li.select_one(".thumbnail img, .prdImg img")
        image = _abs_img((img.get("src") or img.get("data-src") or "") if img else "", base)
        url = urljoin(base + "/", href) if href else f"{base}/product/detail.html?product_no={goods_no}"
        sold_out = bool(li.select_one('img[alt="품절"]') or li.select_one('.icon_img[alt="품절"]'))
        out.append({
            "mall": mall_id, "goods_no": goods_no, "name": name, "url": url,
            "list_price": price, "list_price_orig": orig, "image": image,
            "list_brand": brand, "sold_out": sold_out, "popular_rank": None,
        })
    return out


def _parse_ideesports_list(html: str, mall_id: str, mall: dict) -> list[dict]:
    """이데스포츠(카페24 모바일 list_thumb.html) 카테고리 목록."""
    soup = BeautifulSoup(html, "html.parser")
    base = mall["base"].rstrip("/")
    out: list[dict] = []
    seen: set[str] = set()
    for li in soup.select("ul.grid2 > li"):
        a = li.select_one('a[href*="product_no="]')
        nm = li.select_one("p.name a") or li.select_one("p.name")
        if not a or not nm:
            continue
        m = re.search(r"product_no=(\d+)", a.get("href") or "")
        if not m or m.group(1) in seen:
            continue
        goods_no = m.group(1)
        name = squash(nm.get_text(" ", strip=True))
        if not name:
            continue
        seen.add(goods_no)
        price = None
        for pel in li.select("p.price"):
            if "displaynone" in (pel.get("class") or []):
                continue
            v = to_int(pel.get_text(" ", strip=True))
            if v:
                price = v
                break
        img = li.select_one(".thumbnail img")
        sold_out = bool(li.select_one('img[alt="품절"]'))
        out.append({
            "mall": mall_id, "goods_no": goods_no, "name": name,
            "url": urljoin(base + "/", a.get("href") or ""),
            "list_price": price, "list_price_orig": None,
            "image": _abs_img((img.get("src") or "") if img else "", base),
            "list_brand": "", "sold_out": sold_out, "popular_rank": None,
        })
    return out


def _parse_skyline_list(html: str, mall_id: str, mall: dict) -> list[dict]:
    """스카이라인레포츠(카페24 모바일 list.html) 카테고리 목록."""
    soup = BeautifulSoup(html, "html.parser")
    base = mall["base"].rstrip("/")
    out: list[dict] = []
    seen: set[str] = set()
    for li in soup.select("ul.prdList > li"):
        a = li.select_one("strong.name a") or li.select_one(".name a")
        if not a:
            continue
        href = a.get("href") or ""
        m = re.search(r"anchorBoxId_(\d+)", li.get("id") or "") or re.search(r"/(\d+)/category/", href)
        if not m or m.group(1) in seen:
            continue
        goods_no = m.group(1)
        name = squash(a.get_text(" ", strip=True)).lstrip(": ").strip()
        name = re.sub(r"^(?:상품명|상품\s*명)\s*:\s*", "", name).strip()
        if not name:
            continue
        seen.add(goods_no)
        desc_el = li.select_one(".description[ec-data-price]")
        price = to_int(desc_el.get("ec-data-price")) if desc_el else None
        if not price:
            for row in li.select("ul.spec li"):
                t = row.get_text(" ", strip=True)
                if "판매가" in t:
                    price = to_int(t)
                    break
        orig = None
        for row in li.select("ul.spec li"):
            t = row.get_text(" ", strip=True)
            if "소비자가" in t:
                orig = to_int(t)
                break
        img = li.select_one(".thumbnail img")
        sold_out = bool(li.select_one('img[alt="품절"]'))
        out.append({
            "mall": mall_id, "goods_no": goods_no, "name": name,
            "url": urljoin(base + "/", href), "list_price": price, "list_price_orig": orig,
            "image": _abs_img((img.get("src") or img.get("data-src") or "") if img else "", base),
            "list_brand": "", "sold_out": sold_out, "popular_rank": None,
        })
    return out


def parse_cafe24_category_list(html: str, mall_id: str, mall: dict) -> list[dict]:
    """카페24 모바일 카테고리 목록: skin(ideesports|skyline) 별 파서를 고른다."""
    if mall.get("skin") == "skyline":
        return _parse_skyline_list(html, mall_id, mall)
    return _parse_ideesports_list(html, mall_id, mall)


# 카페24 카테고리 목록 페이지에 목록 컨테이너가 실제로 있는지(비어 있는 카테고리와 차단을 구분)
CAFE24_LIST_CONTAINERS = {
    "ideesports": ("xans-product-listnormal", "grid2"),
    "skyline": ("prdList", "xans-product-listnormal"),
}


def parse_firstmall_list(html: str, mall_id: str, mall: dict) -> list[dict]:
    """베이스볼엠(퍼스트몰) /goods/search_list HTML 조각 목록."""
    soup = BeautifulSoup(html, "html.parser")
    base = mall["base"].rstrip("/")
    out: list[dict] = []
    seen: set[str] = set()
    for li in soup.select("li.goods_list_style1"):
        a = li.select_one('a[href*="/goods/view?no="]')
        if not a:
            continue
        m = re.search(r"[?&]no=(\d+)", a.get("href") or "")
        if not m or m.group(1) in seen:
            continue
        goods_no = m.group(1)
        nm = li.select_one(".goods_name_area .name") or li.select_one(".goods_name_area a .name") or li.select_one(".name")
        name = squash(nm.get_text(" ", strip=True)) if nm else ""
        if not name:
            continue
        seen.add(goods_no)
        br = li.select_one(".brand_name")
        sp = li.select_one(".sale_price .num")
        cp = li.select_one(".consumer_price .num")
        img = li.select_one(".item_img_area img")
        bs = li.select_one(".besong")
        st = li.select_one(".status_style")
        sold_out = bool(st) and "SOLD OUT" in squash(st.get_text(" ", strip=True)).upper()
        out.append({
            "mall": mall_id, "goods_no": goods_no, "name": name,
            "url": urljoin(base + "/", a.get("href") or ""),
            "list_price": to_int(sp.get_text(" ", strip=True)) if sp else None,
            "list_price_orig": to_int(cp.get_text(" ", strip=True)) if cp else None,
            "image": _abs_img((img.get("src") or "") if img else "", base),
            "list_brand": squash(br.get_text(" ", strip=True)) if br else "",
            "besong": squash(bs.get_text(" ", strip=True)) if bs else "",
            "sold_out": sold_out, "popular_rank": None,
        })
    return out


def parse_firstmall_detail(html: str) -> dict:
    """베이스볼엠(퍼스트몰) 상세: 판매가·정가·옵션(품절 class)·배송비·브랜드."""
    soup = BeautifulSoup(html, "html.parser")
    res = _blank_detail()
    sp = soup.select_one(".sale_price .num")
    if sp:
        res["price"] = to_int(sp.get_text(" ", strip=True))
    cp = soup.select_one(".dst_th_size s .num, .dst_th_size .num")
    if cp:
        res["list_price"] = to_int(cp.get_text(" ", strip=True))

    seen: set[str] = set()
    for sel in soup.select('select[name="viewOptions[]"]'):
        for o in sel.select("option"):
            v = (o.get("value") or "").strip()
            if not v:
                continue
            label = squash(o.get_text(" ", strip=True)).replace("(품절)", "").strip()
            if not label or label in seen:
                continue
            seen.add(label)
            if "soldout" in (o.get("class") or []) or "품절" in o.get_text():
                res["soldout_options"].append(label)
            else:
                res["options"].append(label)
    if res["soldout_options"] and not res["options"]:
        res["sold_out"] = True

    std = soup.select_one(".shipping_set_area .std")
    if std:
        st = squash(std.get_text(" ", strip=True))
        if "무료" in st:
            res["shipping_fee"] = 0
            res["shipping_base_fee"] = 0
            res["shipping_note"] = "무료배송"
        else:
            fee = to_int(st)
            if fee:
                res["shipping_fee"] = fee
                res["shipping_base_fee"] = fee
                res["shipping_note"] = f"배송비 {fee:,}원"
            else:
                res["shipping_unknown"] = True
                res["shipping_fee"] = 0
    else:
        res["shipping_unknown"] = True
        res["shipping_fee"] = 0

    for li in soup.find_all("li", class_="th"):
        if squash(li.get_text(" ", strip=True)) == "브랜드":
            nxt = li.find_next_sibling("li")
            if nxt:
                res["brand"] = squash(nxt.get_text(" ", strip=True))[:30]
            break

    desc = soup.select_one(".goods_description")
    if desc:
        for tag in desc.find_all(["script", "style", "noscript"]):
            tag.decompose()
        res["desc_text"] = squash(desc.get_text(" ", strip=True))[:4000]
    return res


# 윌슨 코리아 상품명 → 7품목 분류(사이트에는 글러브/보호장비/배트 및 가방 3개 카테고리뿐)
WILSON_CATEGORY_RULES = [
    ("etc", ("가방", "백팩", "더플", "휠백", "주머니", "파우치")),
    ("helmet", ("헬멧",)),
    ("gloves", ("배팅장갑", "배팅 장갑", "타자장갑", "타격장갑")),
    ("protector", ("이보쉴드", "슬라이딩 미트", "슬라이딩미트", "암가드", "풋가드", "보호대", "프로텍터")),
    ("glove", ("글러브", "미트", "캐처")),
    ("bat", ("배트",)),
    ("shoes", ("야구화", "스파이크", "징", "포인트화", "인조잔디화", "트레이닝화")),
]


def wilson_category_of(name: str) -> str | None:
    """윌슨 상품명을 7품목 키로 분류한다(어디에도 안 맞으면 None)."""
    n = squash(name)
    for key, words in WILSON_CATEGORY_RULES:
        if any(w in n for w in words):
            return key
    return None


def parse_wilson_list(html: str, mall_id: str, mall: dict) -> list[dict]:
    """윌슨 코리아 big_section(또는 AJAX 더보기 content) 목록.

    - 상품 코드: .box[data-product-code], 품절: .box.out 클래스(내부 .soldout div는 CSS 로 숨김)
    - 가격: .prc_after .sell(판매가), .prc_before .sell(정가)
    - AJAX 더보기 응답은 <li> 조각이라 box 의 부모 li 가 바깥 컨테이너일 수 있다.
    """
    soup = BeautifulSoup(html, "html.parser")
    out: list[dict] = []
    seen: set[str] = set()
    for box in soup.select(".box[data-product-code]"):
        goods_no = str(box.get("data-product-code") or "").strip()
        if not goods_no or goods_no in seen:
            continue
        li = box.find_parent("li") or box.parent or box
        a = li.select_one(".name a")
        if not a:
            continue
        name = squash(a.get_text(" ", strip=True))
        if not name:
            continue
        seen.add(goods_no)
        sell = li.select_one(".prc_after .sell")
        before = li.select_one(".prc_before .sell")
        img = li.select_one(".prdimg .chg img, .prdimg img")
        out.append({
            "mall": mall_id, "goods_no": goods_no, "name": name,
            "url": a.get("href") or "",
            "list_price": to_int(sell.get_text(" ", strip=True)) if sell else None,
            "list_price_orig": to_int(before.get_text(" ", strip=True)) if before else None,
            "image": (img.get("src") or "").strip() if img else "",
            "list_brand": "", "sold_out": "out" in (box.get("class") or []),
            "popular_rank": None,
        })
    return out


def parse_wilson_detail(html: str) -> dict:
    """윌슨 코리아 detail.php 상세: 가격·옵션(.text_option li a)·무료배송·소재 정보."""
    soup = BeautifulSoup(html, "html.parser")
    res = _blank_detail()
    sell = soup.select_one(".price_top .price .sell strong, .price_top .price .sell")
    if sell:
        res["price"] = to_int(sell.get_text(" ", strip=True))
    disc = soup.select_one(".price_top .price .discount strong, .price_top .price .discount")
    if disc:
        dv = to_int(disc.get_text(" ", strip=True))
        if dv and res["price"] and dv > res["price"]:
            res["list_price"] = dv

    seen: set[str] = set()
    for a in soup.select(".opt_detail .text_option li a, .text_option li a"):
        label = squash(a.get_text(" ", strip=True))
        if not label or label in seen:
            continue
        seen.add(label)
        if "soldout" in (a.get("class") or []):
            res["soldout_options"].append(label)
        else:
            res["options"].append(label)
    if res["soldout_options"] and not res["options"]:
        res["sold_out"] = True

    # 사이트 고지: '배송 전 상품이 무료로 배송됩니다' (전 상품 무료배송)
    res["shipping_fee"] = 0
    res["shipping_base_fee"] = 0
    res["shipping_note"] = "무료배송"

    desc_parts = []
    for css in (".detail_info", ".prd_detail_info"):
        for el in soup.select(css)[:2]:
            desc_parts.append(squash(el.get_text(" ", strip=True)))
    res["desc_text"] = " ".join(desc_parts)[:4000]
    return res


def _make_item(mall_id: str, mall: dict, cat: dict, cand: dict, detail: dict, collected_at: str) -> dict | None:
    price = detail.get("price") or cand.get("list_price")
    if not price or price <= 0:
        return None
    price = int(price)
    name = cand["name"]
    list_price = detail.get("list_price") or cand.get("list_price_orig") or price
    list_price = max(int(list_price), price)
    shipping = detail.get("shipping_fee")
    total = price + shipping if shipping is not None else None
    attrs = extract_category_attrs(cat["key"], name, detail.get("desc_text", ""))
    options = detail.get("options") or []
    age_group = extract_age_group(name, cat["key"], options, attrs)
    surcharge_min = detail.get("option_surcharge_min") if detail.get("has_option_surcharge") else 0
    rank = cand.get("popular_rank")
    return {
        "id": f"{mall_id}:{cand['goods_no']}",
        "mall": mall_id,
        "mall_name": mall["name"],
        "is_official": bool(mall.get("official", False)),
        "goods_no": cand["goods_no"],
        "category": cat["label"],
        "category_key": cat["key"],
        "name": name,
        "brand": clean_brand(detail.get("brand") or cand.get("list_brand"), name),
        "url": cand["url"],
        "image": cand.get("image", ""),
        "price": price,
        "list_price": list_price,
        "discount_pct": int(round((list_price - price) / list_price * 100)) if list_price > price else 0,
        "shipping_fee": int(shipping) if shipping is not None else 0,
        "shipping_base_fee": int(detail.get("shipping_base_fee") or 0),
        "free_threshold": detail.get("free_threshold"),
        "shipping_note": detail.get("shipping_note") or "",
        "shipping_unknown": bool(detail.get("shipping_unknown", False)),
        "shipping_estimated": bool(detail.get("shipping_estimated", False)),
        "shipping_mixed": bool(detail.get("shipping_mixed", False)),
        "spec_source": detail.get("spec_source") or "detail",
        "total": int(total) if total is not None else None,
        "options": options,
        "option_groups": detail.get("option_groups") or [],
        "soldout_options": detail.get("soldout_options") or [],
        "sold_out": bool(detail.get("sold_out") or cand.get("sold_out")),
        "has_option_surcharge": bool(detail.get("has_option_surcharge")),
        "option_surcharge_min": int(surcharge_min),
        "extra_options": (detail.get("extra_options") or [])[:12],
        "attrs": attrs,
        "age_group": age_group,
        "popular_rank": int(rank) if rank is not None else None,
        "popular_source": "sellcnt" if rank is not None else None,
        "collected_at": collected_at,
    }


def _slim_item(it: dict) -> dict:
    """gear.json 저장용 항목 다이어트: 빈 배열·빈 문자열·None·기본값 false/0 필드를 덜어낸다.

    - UI·계약에 꼭 필요한 값(price·total·list_price·shipping_fee·discount_pct·attrs 등)은 값이 0이어도 남긴다.
    - 나머지는 falsy 기본값이면 생략해도 index.html이 `|| []`·falsy 검사로 그대로 동작한다.
    """
    keep_false = ("is_official", "has_option_surcharge", "sold_out", "shipping_unknown",
                  "shipping_estimated", "shipping_mixed", "stale", "is_deal", "is_lowest")
    keep_zero = ("option_surcharge_min", "drop_amount", "drop_pct", "shipping_base_fee")
    always = ("price", "list_price", "shipping_fee", "total", "discount_pct", "attrs")
    out: dict = {}
    for k, v in it.items():
        if k in always:
            out[k] = v
            continue
        if v is None or v == "" or v == [] or v == {}:
            continue
        if v is False and k in keep_false:
            continue
        if v == 0 and k in keep_zero:
            continue
        out[k] = v
    return out


def _items_from_candidates(mall_id: str, mall: dict, cat: dict, candidates: list[dict],
                           limit: int, collected_at: str) -> tuple[list[dict], int, int]:
    """목록 후보를 상세페이지 없이 바로 상품 항목으로 만든다(목록 페이지 중심 수집).

    - 가격·정가·이미지·링크·품절 배지는 목록에서 읽은 값을 쓰고, 옵션·소재 설명은 비운다.
    - 가격을 읽지 못한 후보(price_missing)와, 1,000원 미만이거나 정가 대비 85% 초과 할인된
      의심 가격(price_suspect — 예: '회원공개'·쿠폰 문구 오독)은 세어서 버린다.
    """
    items: list[dict] = []
    price_missing = 0
    price_suspect = 0
    for cand in candidates:
        if len(items) >= limit:
            break
        detail = _list_detail(mall_id, mall, cand)
        price = detail.get("price")
        orig = detail.get("list_price")
        if price is None or price <= 0:
            price_missing += 1
            continue
        if price < MIN_SANE_PRICE or (orig and orig >= MIN_SANE_PRICE and price < orig * 0.15):
            price_suspect += 1
            continue
        item = _make_item(mall_id, mall, cat, cand, detail, collected_at)
        if item:
            items.append(item)
        else:
            price_missing += 1
    return items, price_missing, price_suspect


def _collect_godomall(fetcher: Fetcher, mall_id: str, mall: dict, cat: dict,
                      limit: int, max_pages: int = 4) -> tuple[list[dict], dict]:
    """고도몰 3사: 검색(goods_search.php?keyword=...&sort=sellcnt) 목록만 수집(상세 미접속)."""
    searches = cat.get("searches") or [{"keyword": cat["keyword"]}]
    search_limits = [min(limit, int(s.get("limit", limit) or limit)) for s in searches]
    total_limit = limit
    # 검색어별 상한 합이 품목 상한보다 크면 비율대로 나눠 배분한다(앞 검색어가 상한을 다 먹지 않게).
    if len(search_limits) > 1 and sum(search_limits) > total_limit:
        ssum = sum(search_limits)
        alloc = [max(1, total_limit * x // ssum) for x in search_limits]
        rem = total_limit - sum(alloc)
        i = 0
        while rem > 0 and alloc:
            alloc[i % len(alloc)] += 1
            rem -= 1
            i += 1
        search_limits = alloc

    candidates: list[dict] = []
    seen: set[str] = set()
    pages_fetched = 0
    raw_found = 0
    irrelevant = 0
    rows_any = 0

    for search, search_limit in zip(searches, search_limits):
        keyword = search["keyword"]
        got = 0          # 이 검색어에서 관련성 필터를 통과한 순번(인기순 순위)
        rank_in_search = 0
        prev_page_ids = None
        for page in range(1, max_pages + 1):
            url = f"{mall['base']}/goods/goods_search.php?keyword={quote(keyword)}&sort=sellcnt"
            if page > 1:
                url += f"&page={page}"
            html = fetcher.get(url)
            pages_fetched += 1
            rows = parse_search_page(html, mall_id, mall)
            page_ids = {r["goods_no"] for r in rows}
            if page > 1 and page_ids == prev_page_ids:
                break  # 페이지 번호를 무시하고 같은 목록을 돌려주면 반복 요청을 멈춘다
            prev_page_ids = page_ids
            if page == 1 and not rows:
                if keyword == searches[0]["keyword"]:
                    raise RuntimeError("검색 결과 파싱 0건 (차단 또는 페이지 구조 변경 의심)")
                break
            if not rows:
                break
            rows_any += len(rows)
            raw_found += len(rows)
            for r in rows:
                if r["goods_no"] in seen:
                    continue
                seen.add(r["goods_no"])
                if is_relevant(r["name"], cat["key"]):
                    rank_in_search += 1
                    r["popular_rank"] = rank_in_search
                    candidates.append(r)
                    got += 1
                else:
                    irrelevant += 1
            if got >= search_limit or len(candidates) >= total_limit:
                break
            if len(rows) < 10:
                break
        if len(candidates) >= total_limit:
            break

    if rows_any == 0:
        raise RuntimeError("검색 결과 파싱 0건 (차단 또는 페이지 구조 변경 의심)")
    if not candidates:
        raise RuntimeError("관련 상품 0건 (검색어/필터 확인 필요)")

    fallback_used = False
    collected_at = now_kst().isoformat(timespec="seconds")
    items, price_missing, price_suspect = _items_from_candidates(mall_id, mall, cat, candidates, total_limit, collected_at)
    if not items:
        raise RuntimeError("유효 상품 0건 (목록에서 가격을 읽지 못함)")

    meta = {
        "type": "godomall",
        "collect_mode": "list",
        "popular_supported": True,
        "pages_fetched": pages_fetched,
        "raw_found": raw_found,
        "irrelevant_filtered": irrelevant,
        "fallback_unfiltered": fallback_used,
        "detail_failed": 0,
        "detail_fetched": 0,
        "price_missing": price_missing,
        "price_suspect": price_suspect,
        "search_keywords": [s["keyword"] for s in searches],
        "search_limits": search_limits,
    }
    return items, meta


def _collect_cafe24_mobile(fetcher: Fetcher, mall_id: str, mall: dict, cat: dict,
                           limit: int, max_pages: int = 4) -> tuple[list[dict], dict]:
    """카페24 모바일 키워드 검색(/product/search.html?keyword=) → 상세.

    - 야구랜드·야구매니아: skin "df_prl" (li.df-prl-item, 기존 parse_yaguland_search)
    - 왔베이스볼·야구홀릭: skin "prdlist" (ul.prdList > li.item, parse_cafe24_prdlist_search)
    - 둘 다 모바일 도메인 + 모바일 UA로만 열린다(PC 도메인은 카페24 챌린지).
    """
    skin = mall.get("skin") or "df_prl"
    parse_list = parse_yaguland_search if skin == "df_prl" else parse_cafe24_prdlist_search
    page_min = 12 if skin == "df_prl" else 10
    searches = cat.get("searches") or [{"keyword": cat["keyword"]}]
    search_limits = [min(limit, int(s.get("limit", limit) or limit)) for s in searches]
    total_limit = limit
    # 검색어별 상한 합이 품목 상한보다 크면 비율대로 나눠 배분한다(앞 검색어가 상한을 다 먹지 않게).
    if len(search_limits) > 1 and sum(search_limits) > total_limit:
        ssum = sum(search_limits)
        alloc = [max(1, total_limit * x // ssum) for x in search_limits]
        rem = total_limit - sum(alloc)
        i = 0
        while rem > 0 and alloc:
            alloc[i % len(alloc)] += 1
            rem -= 1
            i += 1
        search_limits = alloc
    hdrs = {"User-Agent": mall.get("mobile_ua") or MOBILE_UA, "Accept-Language": "ko-KR,ko;q=0.9"}

    candidates: list[dict] = []
    seen: set[str] = set()
    pages_fetched = 0
    raw_found = 0
    irrelevant = 0
    rows_any = 0

    for search, search_limit in zip(searches, search_limits):
        keyword = search["keyword"]
        got = 0
        prev_page_ids = None
        for page in range(1, max_pages + 1):
            url = f"{mall['base']}/product/search.html?keyword={quote(keyword)}"
            if page > 1:
                url += f"&page={page}"
            html = fetcher.get(url, headers=hdrs)
            pages_fetched += 1
            rows = parse_list(html, mall_id, mall)
            page_ids = {r["goods_no"] for r in rows}
            if page > 1 and page_ids == prev_page_ids:
                break  # 페이지 번호를 무시하고 같은 목록을 돌려주면 반복 요청을 멈춘다
            prev_page_ids = page_ids
            if page == 1 and not rows:
                if keyword == searches[0]["keyword"]:
                    raise RuntimeError("검색 결과 파싱 0건 (차단 또는 페이지 구조 변경 의심)")
                break
            if not rows:
                break
            rows_any += len(rows)
            raw_found += len(rows)
            for r in rows:
                if r["goods_no"] in seen:
                    continue
                seen.add(r["goods_no"])
                if is_relevant(r["name"], cat["key"]):
                    candidates.append(r)
                    got += 1
                else:
                    irrelevant += 1
            if got >= search_limit or len(candidates) >= total_limit:
                break
            if len(rows) < page_min:
                break
        if len(candidates) >= total_limit:
            break

    if rows_any == 0:
        raise RuntimeError("검색 결과 파싱 0건 (차단 또는 페이지 구조 변경 의심)")
    if not candidates:
        raise RuntimeError("관련 상품 0건 (검색어/필터 확인 필요)")

    collected_at = now_kst().isoformat(timespec="seconds")
    items, price_missing, price_suspect = _items_from_candidates(mall_id, mall, cat, candidates, total_limit, collected_at)
    if not items:
        raise RuntimeError("유효 상품 0건 (목록에서 가격을 읽지 못함)")

    meta = {
        "type": "cafe24_mobile",
        "collect_mode": "list",
        "skin": skin,
        "popular_supported": False,
        "pages_fetched": pages_fetched,
        "raw_found": raw_found,
        "irrelevant_filtered": irrelevant,
        "fallback_unfiltered": False,
        "detail_failed": 0,
        "detail_fetched": 0,
        "price_missing": price_missing,
        "price_suspect": price_suspect,
        "search_keywords": [s["keyword"] for s in searches],
        "search_limits": search_limits,
    }
    return items, meta


def _collect_makeshop(fetcher: Fetcher, mall_id: str, mall: dict, cat: dict,
                      limit: int, max_pages: int = 4) -> tuple[list[dict], dict]:
    """메이크샵 2곳(야구일번지·야구백화점): 카테고리 목록(shopbrand.html?type=X&xcode=...) → 상세."""
    codes = (cat.get("makeshop") or {}).get(mall_id) or []
    if not codes:
        raise RuntimeError(f"{mall_id} {cat['label']} 카테고리 코드 없음")
    enc = mall.get("encoding") or "euc-kr"
    per_code = max(1, (limit + len(codes) - 1) // len(codes))

    candidates: list[dict] = []
    seen: set[str] = set()
    pages_fetched = 0
    raw_found = 0
    irrelevant = 0
    rows_any = 0

    for xcode in codes:
        got = 0
        for page in range(1, max_pages + 1):
            url = f"{mall['base']}/shop/shopbrand.html?type=X&xcode={xcode}&page={page}"
            html = fetcher.get(url, encoding=enc)
            pages_fetched += 1
            rows = parse_makeshop_search(html, mall_id, mall)
            if not rows:
                break
            rows_any += len(rows)
            raw_found += len(rows)
            new_this_page = 0
            for r in rows:
                if r["goods_no"] in seen:
                    continue
                seen.add(r["goods_no"])
                new_this_page += 1
                if is_relevant(r["name"], cat["key"]):
                    candidates.append(r)
                    got += 1
                    if got >= per_code or len(candidates) >= limit:
                        break
                else:
                    irrelevant += 1
            if got >= per_code or len(candidates) >= limit or new_this_page == 0:
                break
        if len(candidates) >= limit:
            break

    if rows_any == 0:
        raise RuntimeError("카테고리 목록 파싱 0건 (차단 또는 페이지 구조 변경 의심)")
    if not candidates:
        raise RuntimeError("관련 상품 0건 (카테고리 코드/필터 확인 필요)")

    collected_at = now_kst().isoformat(timespec="seconds")
    items, price_missing, price_suspect = _items_from_candidates(mall_id, mall, cat, candidates, limit, collected_at)
    if not items:
        raise RuntimeError("유효 상품 0건 (목록에서 가격을 읽지 못함)")

    meta = {
        "type": "makeshop",
        "collect_mode": "list",
        "popular_supported": False,
        "pages_fetched": pages_fetched,
        "raw_found": raw_found,
        "irrelevant_filtered": irrelevant,
        "fallback_unfiltered": False,
        "detail_failed": 0,
        "detail_fetched": 0,
        "price_missing": price_missing,
        "price_suspect": price_suspect,
        "search_keywords": [],
        "category_codes": codes,
    }
    return items, meta


def _collect_cafe24_category(fetcher: Fetcher, mall_id: str, mall: dict, cat: dict,
                             limit: int, max_pages: int = 2) -> tuple[list[dict], dict]:
    """카페24 모바일 카테고리 목록(이데스포츠·스카이라인) → 상세.

    - 검색 결과가 0~1건이라 카테고리(list_thumb.html / list.html?cate_no=) 로 수집한다.
    - 카테고리 페이지는 열렸는데 상품이 0건인 경우(빈 카테고리·관련 상품 없음)는
      오류가 아니라 0건 성공으로 돌려준다(상태에 empty_category 기록).
    """
    codes = (cat.get("cafe24_cate") or {}).get(mall_id) or []
    if not codes:
        raise RuntimeError(f"{mall_id} {cat['label']} 카테고리 코드 없음")
    skin = mall.get("skin") or "ideesports"
    list_file = "list_thumb.html" if skin == "ideesports" else "list.html"
    hdrs = {"User-Agent": mall.get("mobile_ua") or MOBILE_UA, "Accept-Language": "ko-KR,ko;q=0.9"}
    per_code = max(1, (limit + len(codes) - 1) // len(codes))

    candidates: list[dict] = []
    seen: set[str] = set()
    pages_fetched = 0
    raw_found = 0
    irrelevant = 0
    rows_any = 0
    container_seen = False
    containers = CAFE24_LIST_CONTAINERS.get(skin, ("prdList",))

    for code in codes:
        got = 0
        for page in range(1, max_pages + 1):
            url = f"{mall['base']}/product/{list_file}?cate_no={code}"
            if page > 1:
                url += f"&page={page}"
            html = fetcher.get(url, headers=hdrs)
            pages_fetched += 1
            if any(c in html for c in containers):
                container_seen = True
            rows = parse_cafe24_category_list(html, mall_id, mall)
            if not rows:
                break
            rows_any += len(rows)
            raw_found += len(rows)
            new_this_page = 0
            for r in rows:
                if r["goods_no"] in seen:
                    continue
                seen.add(r["goods_no"])
                new_this_page += 1
                if is_relevant(r["name"], cat["key"]):
                    candidates.append(r)
                    got += 1
                    if got >= per_code or len(candidates) >= limit:
                        break
                else:
                    irrelevant += 1
            if got >= per_code or len(candidates) >= limit or len(rows) < 10 or new_this_page == 0:
                break
        if len(candidates) >= limit:
            break

    collected_at = now_kst().isoformat(timespec="seconds")
    items, price_missing, price_suspect = _items_from_candidates(mall_id, mall, cat, candidates, limit, collected_at)

    if not items:
        if rows_any == 0 and not container_seen:
            raise RuntimeError("카테고리 목록 파싱 0건 (차단 또는 페이지 구조 변경 의심)")
        if candidates and (price_missing + price_suspect) >= len(candidates):
            raise RuntimeError("유효 상품 0건 (목록에서 가격을 읽지 못함)")

    meta = {
        "type": "cafe24_category",
        "collect_mode": "list",
        "skin": skin,
        "popular_supported": False,
        "pages_fetched": pages_fetched,
        "raw_found": raw_found,
        "irrelevant_filtered": irrelevant,
        "fallback_unfiltered": False,
        "detail_failed": 0,
        "detail_fetched": 0,
        "price_missing": price_missing,
        "price_suspect": price_suspect,
        "search_keywords": [],
        "category_codes": codes,
        "empty_category": len(items) == 0,
    }
    return items, meta


def _collect_firstmall(fetcher: Fetcher, mall_id: str, mall: dict, cat: dict,
                       limit: int, max_pages: int = 2) -> tuple[list[dict], dict]:
    """베이스볼엠(퍼스트몰): 카테고리 목록 AJAX(/goods/search_list) → 상세(/goods/view?no=).

    - 카탈로그 HTML(/goods/catalog)은 빈 깔데기이고 목록을 JS로 불러오므로
      같은 데이터를 주는 /goods/search_list 를 직접 호출한다(40건/페이지).
    """
    codes = (cat.get("firstmall") or {}).get(mall_id) or []
    if not codes:
        raise RuntimeError(f"{mall_id} {cat['label']} 카테고리 코드 없음")
    per_code = max(1, (limit + len(codes) - 1) // len(codes))
    per_page = 40

    candidates: list[dict] = []
    seen: set[str] = set()
    pages_fetched = 0
    raw_found = 0
    irrelevant = 0
    rows_any = 0
    rank = 0

    for code in codes:
        got = 0
        for page in range(1, max_pages + 1):
            qs = urlencode({"searchMode": "catalog", "category": code, "page": page,
                            "per": per_page, "sorting": "ranking"})
            url = f"{mall['base']}/goods/search_list?{qs}"
            hdrs = {"X-Requested-With": "XMLHttpRequest",
                    "Referer": f"{mall['base']}/goods/catalog?code={code}"}
            # 빈 목록(0건)은 작은 응답이 정상이라 min_bytes=0, 같은 코드 반복 요청은 캐시로 줄인다.
            html = fetcher.get(url, headers=hdrs, min_bytes=0, cache=True)
            pages_fetched += 1
            rows = parse_firstmall_list(html, mall_id, mall)
            if page == 1 and not rows:
                break
            if not rows:
                break
            rows_any += len(rows)
            raw_found += len(rows)
            new_this_page = 0
            for r in rows:
                if r["goods_no"] in seen:
                    continue
                seen.add(r["goods_no"])
                new_this_page += 1
                rank += 1
                if is_relevant(r["name"], cat["key"]):
                    r["popular_rank"] = rank
                    candidates.append(r)
                    got += 1
                    if got >= per_code or len(candidates) >= limit:
                        break
                else:
                    irrelevant += 1
            if got >= per_code or len(candidates) >= limit or len(rows) < per_page or new_this_page == 0:
                break
        if len(candidates) >= limit:
            break

    if rows_any == 0:
        raise RuntimeError("카테고리 목록 파싱 0건 (차단 또는 페이지 구조 변경 의심)")
    if not candidates:
        raise RuntimeError("관련 상품 0건 (카테고리 코드/필터 확인 필요)")

    collected_at = now_kst().isoformat(timespec="seconds")
    items, price_missing, price_suspect = _items_from_candidates(mall_id, mall, cat, candidates, limit, collected_at)
    if not items:
        raise RuntimeError("유효 상품 0건 (목록에서 가격을 읽지 못함)")

    meta = {
        "type": "firstmall",
        "collect_mode": "list",
        "popular_supported": True,
        "pages_fetched": pages_fetched,
        "raw_found": raw_found,
        "irrelevant_filtered": irrelevant,
        "fallback_unfiltered": False,
        "detail_failed": 0,
        "detail_fetched": 0,
        "price_missing": price_missing,
        "price_suspect": price_suspect,
        "search_keywords": [],
        "category_codes": codes,
    }
    return items, meta


def _collect_wilson(fetcher: Fetcher, mall_id: str, mall: dict, cat: dict,
                    limit: int, max_pages: int = 4) -> tuple[list[dict], dict]:
    """윌슨 코리아(자체몰): 야구 전체 카테고리(cno1=1072)를 페이지 넘김(AJAX 더보기)으로 읽어
    상품명으로 7품목에 분류한 뒤 그 품목만 상세로 수집한다.
    """
    base = mall["base"].rstrip("/")
    pages_fetched = 0
    raw_found = 0
    rows_any = 0
    skipped_other = 0
    candidates: list[dict] = []
    seen: set[str] = set()

    # 같은 몰의 7품목이 같은 목록을 쓰므로 fetcher(몰별 세션)에 전체 목록을 한 번만 받아 둔다.
    cached = getattr(fetcher, "_wilson_rows", None)
    if cached is None:
        cached = []
        cached_seen: set[str] = set()
        for page in range(1, max_pages + 1):
            if page == 1:
                url = f"{base}/shop/big_section.php?cno1=1072"
                html = fetcher.get(url)
                rows = parse_wilson_list(html, mall_id, mall)
                next_page = 2
            else:
                qs = urlencode({"exec_file": "skin_module/skin_ajax.php", "obj_id": "prd_basic",
                                "_tmp_file_name": "shop/big_section.php", "single_module": "prd_basic",
                                "striplayout": "1", "module_page": page,
                                "document_url": f"{base}/shop/big_section.php?cno1=1072", "cno1": "1072"})
                url = f"{base}/main/exec.php?{qs}"
                raw = fetcher.get(url, headers={"X-Requested-With": "XMLHttpRequest",
                                                "Referer": f"{base}/shop/big_section.php?cno1=1072"}, min_bytes=20)
                content = ""
                end_page = page
                try:
                    obj = json.loads(raw)
                    content = obj.get("content") or ""
                    end_page = int(obj.get("end_page") or page)
                except Exception:  # noqa: BLE001
                    content = ""
                rows = parse_wilson_list(content, mall_id, mall) if content else []
                next_page = page + 1
                if page >= end_page:
                    next_page = None
            pages_fetched += 1
            if page == 1 and not rows:
                raise RuntimeError("카테고리 목록 파싱 0건 (차단 또는 페이지 구조 변경 의심)")
            if not rows:
                break
            for r in rows:
                if r["goods_no"] not in cached_seen:
                    cached_seen.add(r["goods_no"])
                    cached.append(r)
            if next_page is None:
                break
        if not cached:
            raise RuntimeError("카테고리 목록 파싱 0건 (차단 또는 페이지 구조 변경 의심)")
        fetcher._wilson_rows = cached

    rows_any = len(cached)
    raw_found = rows_any
    for r in cached:
        key = wilson_category_of(r["name"])
        if key != cat["key"] or not is_relevant(r["name"], cat["key"]):
            skipped_other += 1
            continue
        if len(candidates) < limit:
            candidates.append(r)

    collected_at = now_kst().isoformat(timespec="seconds")
    items, price_missing, price_suspect = _items_from_candidates(mall_id, mall, cat, candidates, limit, collected_at)
    if not items and candidates:
        raise RuntimeError("유효 상품 0건 (목록에서 가격을 읽지 못함)")

    meta = {
        "type": "wilson",
        "collect_mode": "list",
        "popular_supported": False,
        "pages_fetched": pages_fetched,
        "raw_found": raw_found,
        "irrelevant_filtered": skipped_other,
        "fallback_unfiltered": False,
        "detail_failed": 0,
        "detail_fetched": 0,
        "price_missing": price_missing,
        "price_suspect": price_suspect,
        "search_keywords": [],
        "category_codes": ["1072"],
        "empty_category": len(items) == 0,
    }
    return items, meta


def collect_category(fetcher: Fetcher, mall_id: str, mall: dict, cat: dict,
                     limit: int, max_pages: int = 4) -> tuple[list[dict], dict]:
    """한 몰의 한 품목을 수집한다. 몰 유형별로 목록/상세 파서를 고른다."""
    mtype = mall.get("type", "godomall")
    if mtype == "godomall":
        return _collect_godomall(fetcher, mall_id, mall, cat, limit, max_pages)
    if mtype == "cafe24_mobile":
        return _collect_cafe24_mobile(fetcher, mall_id, mall, cat, limit, max_pages)
    if mtype == "cafe24_category":
        return _collect_cafe24_category(fetcher, mall_id, mall, cat, limit, max_pages)
    if mtype == "makeshop":
        return _collect_makeshop(fetcher, mall_id, mall, cat, limit, max_pages)
    if mtype == "firstmall":
        return _collect_firstmall(fetcher, mall_id, mall, cat, limit, max_pages)
    if mtype == "wilson":
        return _collect_wilson(fetcher, mall_id, mall, cat, limit, max_pages)
    raise RuntimeError(f"알 수 없는 몰 유형: {mtype}")


# 기존 이름 호환
_collect_yaguland = _collect_cafe24_mobile


def _history_basis(it: dict) -> str:
    """가격 이력 비교 기준.

    - detail: 상세페이지에서 실제 배송비를 읽은 수집
    - estimated: 몰 기본 배송비 정책으로 계산한 목록 수집(shipping_estimated)
    - listed: 목록에 표시된 배송비만 쓴 목록 수집(베이스볼엠 무료배송 등)
    - unknown: 배송비 미확인(total=price)
    배송비 기준이 다른 날의 total은 배송비 계산이 달라진 것일 수 있으므로 비교하지 않고
    판매가(price)로 비교한다(2026-12-21 전환 첫날 가짜 특가·역대 최저가 방지).
    """
    if it.get("shipping_unknown"):
        return "unknown"
    if it.get("shipping_estimated"):
        return "estimated"
    if it.get("spec_source") == "list":
        return "listed"
    return "detail"


HISTORY_KEEP_DAYS = 90


def _date_str_old(date_str: str | None, today_str: str) -> bool:
    """date(d2 또는 d)가 today 기준 HISTORY_KEEP_DAYS일을 지났는지."""
    try:
        d = datetime.strptime(str(date_str), "%Y-%m-%d")
        t = datetime.strptime(today_str, "%Y-%m-%d")
        return (t - d).days >= HISTORY_KEEP_DAYS
    except Exception:  # noqa: BLE001
        return False


def update_history(history: dict, fresh_items: list[dict], today: str, now_iso: str) -> None:
    latest = history.setdefault("latest", {})
    lowest = history.setdefault("lowest", {})
    series = history.setdefault("series", {})

    for it in fresh_items:
        hid = it["id"]
        basis = _history_basis(it)
        prev = latest.get(hid)
        prev_basis = (prev or {}).get("basis")
        same_basis = bool(prev) and prev_basis is not None and prev_basis == basis
        # 기준이 같을 때만 배송비 포함 최종가(total)로, 기준이 다르면(전환 첫날·정책 변경일) 판매가(price)로 비교
        cur_val = it.get("total") if same_basis else it.get("price")
        prev_val = None
        if prev:
            prev_val = prev.get("total") if same_basis else prev.get("price")
        it["prev_price"] = prev.get("price") if prev else None
        it["prev_total"] = prev.get("total") if prev else None
        it["prev_date"] = prev.get("date") if prev else None
        if prev_val and cur_val is not None and cur_val < prev_val:
            drop = prev_val - cur_val
            # 1% 이상 또는 1,000원 이상 내렸을 때만 특가(1원 차이·배송비 반올림 찌꺼기 방지)
            if drop / prev_val >= 0.01 or drop >= 1000:
                it["is_deal"] = True
                it["drop_amount"] = int(drop)
                it["drop_pct"] = round(drop / prev_val * 100, 1)
            else:
                it["is_deal"] = False
                it["drop_amount"] = 0
                it["drop_pct"] = 0.0
        else:
            it["is_deal"] = False
            it["drop_amount"] = 0
            it["drop_pct"] = 0.0

        low = lowest.get(hid)
        # 배송비 기준이 바뀐 역대 최저가는 비교 대상에서 뺀다(기준이 다른 최종가가 영구히 남지 않게).
        if low and low.get("basis") != basis:
            low = None
        total = it.get("total")
        if low is None:
            it["lowest_total"] = int(total) if total is not None else None
            it["is_lowest"] = False
        else:
            lv = low.get("total") if low.get("total") is not None else low.get("price")
            cv = total if total is not None else it.get("price")
            it["lowest_total"] = int(min(lv, cv)) if cv is not None else int(lv)
            it["is_lowest"] = bool(cv is not None and cv < lv)
        latest[hid] = {"price": it["price"], "total": total, "date": today, "at": now_iso, "basis": basis}
        if total is not None and (low is None or total < (low.get("total") if low.get("total") is not None else low.get("price"))):
            lowest[hid] = {"price": it["price"], "total": total, "date": today, "basis": basis}

        s = series.setdefault(hid, [])
        pt = {"d": today, "p": it["price"], "t": total, "b": basis, "d2": today}
        if s and s[-1].get("d") == today:
            s[-1] = pt  # 같은 날 재수집은 마지막 점을 교체
        elif (s and s[-1].get("p") == pt["p"] and s[-1].get("t") == pt["t"]
              and (s[-1].get("b") or "detail") == basis):
            # 가격·기준이 그대로면 점을 새로 쌓지 않고 마지막 날짜만 늘린다(d2 구간 → front에서 펌침).
            s[-1]["d2"] = today
        else:
            s.append(pt)
        s[:] = [p for p in s if not _date_str_old(p.get("d2") or p.get("d"), today)]
        if not s:
            series.pop(hid, None)
            latest.pop(hid, None)
            lowest.pop(hid, None)

    # 오늘 수집하지 않은 id도 포함해 90일 지난 기록을 정리한다.
    for hid in list(series):
        s = series.get(hid) or []
        s[:] = [p for p in s if not _date_str_old(p.get("d2") or p.get("d"), today)]
        if not s:
            series.pop(hid, None)
            latest.pop(hid, None)
            lowest.pop(hid, None)
    for hid in list(latest):
        if hid not in series:
            latest.pop(hid, None)
            lowest.pop(hid, None)
    history["updated_at"] = now_iso


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(Path(__file__).resolve().parent.parent / "data"))
    ap.add_argument("--limit", type=int, default=120, help="품목당 몰별 최대 상품 수(1~400). 품목별 상한(CATEGORIES[].limit)과 작은 값을 쓴다")
    ap.add_argument("--delay", type=float, default=1.2, help="요청 간 최소 간격(초), 1.0~1.5")
    ap.add_argument("--only-mall", default="", help="디버그용: 특정 몰만 수집")
    ap.add_argument("--only-category", default="", help="디버그용: 특정 품목 key만 수집(예: glove)")
    ap.add_argument("--sequential", action="store_true", help="몰별 순차 수집(기본은 15몰 병렬, 각 몰은 자기 세션으로 독립적으로 요청)")
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    gear_path = data_dir / "gear.json"
    status_path = data_dir / "status.json"
    history_path = data_dir / "history.json"

    old_gear = load_json(gear_path, {"items": []})
    old_status = load_json(status_path, {"malls": {}})
    history = load_json(history_path, {"version": 1, "latest": {}, "lowest": {}, "series": {}})
    if "latest" not in history:
        history = {"version": 1, "latest": {}, "lowest": {}, "series": {}}

    now = now_kst()
    now_iso = now.isoformat(timespec="seconds")
    today = now.date().isoformat()

    fetcher = Fetcher(delay=args.delay)
    limit = max(1, min(400, args.limit))
    cats = [c for c in CATEGORIES if not args.only_category or c["key"] == args.only_category]
    if not cats:
        print(f"unknown category: {args.only_category}", file=sys.stderr)
        return 2

    fresh_by_key: dict[tuple[str, str], list[dict] | None] = {}
    status_malls: dict[str, dict] = {}
    any_success = False
    any_failure = False
    # 워크플로 타임아웃(30분) 전에 각 몰이 정리되고 JSON 저장·커밋까지 돌도록 24분에 마감한다(설치·커밋 여유 6분).
    run_deadline = time.time() + 24 * 60

    def _gate_ok(st: dict) -> bool:
        """예비 크론 게이트용: 성공했거나, 연속 2회째 이상 스킵(일시적 챌린지가 아님)이면 통과."""
        if st.get("ok"):
            return True
        return bool(st.get("skipped")) and int(st.get("skip_streak") or 0) >= 2

    def _skipped_status(mall_id: str, mall: dict, reason: str, t0: float,
                        kind: str = "blocked", robots_st: dict | None = None) -> dict:
        """건너뛴 몰의 status 항목(이전 성공 시각은 유지, 연속 스킵 횟수 누적)."""
        prev = old_status.get("malls", {}).get(mall_id, {})
        prev_collected = None
        for c in (prev.get("categories") or {}).values():
            if c.get("ok") and c.get("collected_at"):
                prev_collected = c.get("collected_at")
        last_success = prev.get("last_success_at") or prev_collected
        prev_streak = int(prev.get("skip_streak") or 0) if prev.get("skipped") else 0
        streak = prev_streak if args.only_mall else prev_streak + 1
        st = {
            "name": mall["name"],
            "url": mall["base"],
            "type": mall.get("type", "godomall"),
            "official": bool(mall.get("official", False)),
            "ok": False,
            "skipped": True,
            "skip_kind": kind,
            "skip_reason": (reason or "수집 불가")[:300],
            "skip_streak": streak,
            "partial": False,
            "count": 0,
            "categories": {},
            "collected_at": last_success,
            "last_success_at": last_success,
            "last_attempt_at": now_iso,
            "error": None,
            "duration_sec": round(time.time() - t0, 1),
            "requests": 0,
        }
        if robots_st is not None:
            st["robots"] = robots_st
        return st

    def collect_mall(mall_id: str):
        """한 몰을 독립된 Fetcher(세션)로 수집해 (몰id, 품목별 결과, status, 요청수)를 돌려준다.

        몰마다 별도 스레드로 병렬 실행하되 각 몰은 자기 호스트에만 초당 1회 미만으로 요청한다.
        - 수집 불가로 표시된 몰(unavailable)은 요청 없이 skipped 로 기록한다.
        - robots.txt 차단 또는 챌린지(SkipMall)를 만나면 그 몰만 skipped 로 남기고 남은 품목은 시도하지 않는다.
        """
        mall = MALLS[mall_id]
        t0 = time.time()
        if mall.get("type") == "unavailable" or (mall.get("skip_reason") and not mall.get("type")):
            reason = mall.get("skip_reason") or "수집 불가"
            st = _skipped_status(mall_id, mall, reason, t0)
            print(f"[skip] {mall_id}: {reason}", flush=True)
            return mall_id, {}, st, 0

        scale = 1.0
        page_cap = int(mall.get("max_pages", 12) or 12)
        max_items = int(mall.get("max_items", 700) or 700)
        prev_mall = old_status.get("malls", {}).get(mall_id, {})
        cat_status: dict[str, dict] = {}
        mall_ok = True
        local_fresh: dict[tuple[str, str], list[dict] | None] = {}
        local_fetcher = Fetcher(delay=args.delay, deadline=run_deadline)
        skipped_reason = None
        skip_kind = "blocked"
        robots_st = None
        abort_reason = None
        # 품목별 몫을 비율로 먼저 배분한다(몰 상한이 품목 상한 합보다 작아도 뒤 품목이 1개씩만 먹지 않게).
        cat_limits = [min(limit, int(cat.get("limit", limit) or limit)) for cat in cats]
        total_want = sum(cat_limits) or 1
        if total_want > max_items:
            caps = [max(1, int(w * max_items / total_want)) if w else 0 for w in cat_limits]
            while sum(caps) > max_items:
                i = max(range(len(caps)), key=lambda k: caps[k])
                caps[i] -= 1
        else:
            caps = cat_limits[:]
        carry = 0
        try:
            local_fetcher.robots, robots_st = load_robots_policy(local_fetcher, mall, prev_mall.get("robots"))
            for ci, cat in enumerate(cats):
                key = (mall_id, cat["label"])
                cat_cap = max(1, min(max_items, caps[ci] + carry))
                try:
                    items, meta = collect_category(local_fetcher, mall_id, mall, cat, cat_cap, max_pages=page_cap)
                    carry = max(0, carry + caps[ci] - len(items))  # 남은 몫은 다음 품목으로 넘김
                    local_fresh[key] = items
                    cat_status[cat["label"]] = {"ok": True, "count": len(items), "error": None, "meta": meta}
                    print(f"[ok] {mall_id} {cat['label']}: {len(items)} items "
                          f"(pages={meta['pages_fetched']}, price_missing={meta.get('price_missing', 0)}, "
                          f"price_suspect={meta.get('price_suspect', 0)})", flush=True)
                except SkipMall:
                    raise
                except MallAbort as e:
                    # 연속 실패·시간 예산 초과: 이 품목은 실패, 남은 품목은 시도하지 않고 보존 데이터를 쓴다.
                    mall_ok = False
                    local_fresh[key] = None
                    abort_reason = str(e)[:200]
                    cat_status[cat["label"]] = {"ok": False, "count": 0,
                                                  "error": f"MallAbort: {abort_reason}"[:300], "meta": None}
                    print(f"[fail] {mall_id} {cat['label']}: MallAbort: {abort_reason}", file=sys.stderr, flush=True)
                    break
                except Exception as e:  # noqa: BLE001
                    mall_ok = False
                    local_fresh[key] = None
                    err = f"{type(e).__name__}: {e}"[:300]
                    cat_status[cat["label"]] = {"ok": False, "count": 0, "error": err, "meta": None}
                    print(f"[fail] {mall_id} {cat['label']}: {err}", file=sys.stderr, flush=True)
        except SkipMall as e:
            skipped_reason = str(e)[:300]
            skip_kind = getattr(e, "kind", "blocked") or "blocked"
            mall_ok = False
            # 중간에 스킵되면 앞서 성공한 품목은 그대로 쓰고, 남은 품목은 보존(stale)으로 채운다.

        if abort_reason is not None or skipped_reason is not None:
            stop_reason = skipped_reason or abort_reason or ""
            for cat in cats:
                if cat["label"] not in cat_status:
                    cat_status[cat["label"]] = {
                        "ok": False, "count": 0, "error": f"미시도: {stop_reason}"[:300], "meta": None,
                    }
                    local_fresh[(mall_id, cat["label"])] = None

        if skipped_reason is not None:
            st = _skipped_status(mall_id, mall, skipped_reason, t0, skip_kind, robots_st)
            st["partial"] = bool(cat_status) and any(c.get("ok") for c in cat_status.values())
            st["categories"] = cat_status
            st["count"] = sum(len(v or []) for v in local_fresh.values())
            st["requests"] = local_fetcher.request_count
            print(f"[skip] {mall_id}: {skipped_reason}", flush=True)
            return mall_id, local_fresh, st, local_fetcher.request_count

        prev_cats = prev_mall.get("categories") or {}
        prev_collected = None
        for c in prev_cats.values():
            if c.get("ok") and c.get("collected_at"):
                prev_collected = c.get("collected_at")
        success_cats = [c for c in cat_status.values() if c["ok"]]
        for label, cs in cat_status.items():
            if cs["ok"]:
                cs["collected_at"] = now_iso
            else:
                cs["collected_at"] = (prev_cats.get(label) or {}).get("collected_at") or prev_collected
        last_success = now_iso if mall_ok else (prev_mall.get("last_success_at") or prev_collected)
        count_kept = sum(len(v or []) for v in local_fresh.values())
        st = {
            "name": mall["name"],
            "url": mall["base"],
            "type": mall.get("type", "godomall"),
            "official": bool(mall.get("official", False)),
            "ok": mall_ok,
            "skipped": False,
            "skip_kind": None,
            "skip_reason": None,
            "skip_streak": 0,
            "partial": (not mall_ok) and len(success_cats) > 0,
            "count": count_kept,
            "categories": cat_status,
            "collected_at": now_iso if mall_ok else last_success,
            "last_success_at": last_success,
            "last_attempt_at": now_iso,
            "error": None if mall_ok else "; ".join(
                f"{label}: {cs['error']}" for label, cs in cat_status.items() if not cs["ok"]
            )[:500],
            "duration_sec": round(time.time() - t0, 1),
            "requests": local_fetcher.request_count,
        }
        if robots_st is not None:
            st["robots"] = robots_st
        return mall_id, local_fresh, st, local_fetcher.request_count

    mall_ids = [args.only_mall] if args.only_mall else list(MALLS.keys())
    mall_ids = [m for m in mall_ids if m in MALLS]
    if args.only_mall and not mall_ids:
        print(f"unknown mall: {args.only_mall}", file=sys.stderr)
        return 2
    if not mall_ids:
        print("no malls to collect", file=sys.stderr)
        return 2

    results: dict[str, tuple[dict, dict, int]] = {}
    if len(mall_ids) > 1 and not args.sequential:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        # 몰마다 호스트가 달라(자기 호스트에만 1.0~1.5초 간격 유지) 몰 수만큼 동시에 돌려도 된다.
        # 전체 시간은 사실상 가장 오래 걸리는 몰 하나가 결정한다.
        with ThreadPoolExecutor(max_workers=min(len(mall_ids), 16)) as ex:
            futs = {ex.submit(collect_mall, mid): mid for mid in mall_ids}
            for fut in as_completed(futs):
                mid, lf, st, req = fut.result()
                results[mid] = (lf, st, req)
                print(f"[mall done] {mid}: ok={st['ok']} skipped={bool(st.get('skipped'))} count={st['count']} requests={req} ({st['duration_sec']}s)", flush=True)
    else:
        for mid in mall_ids:
            mid2, lf, st, req = collect_mall(mid)
            results[mid2] = (lf, st, req)
            print(f"[mall done] {mid2}: ok={st['ok']} skipped={bool(st.get('skipped'))} count={st['count']} requests={req} ({st['duration_sec']}s)", flush=True)

    for mid in MALLS:
        if mid not in results:
            continue
        lf, st, _req = results[mid]
        fresh_by_key.update(lf)
        status_malls[mid] = st
        if st["ok"]:
            any_success = True
        elif not st.get("skipped"):
            any_failure = True
    request_total = sum(r[2] for r in results.values())

    # 실패 품목은 직전 gear.json 의 해당 몰/품목 상품을 보존
    old_items = old_gear.get("items", [])
    preserved_count = 0
    fresh_items: list[dict] = []
    for mall_id in MALLS:
        if args.only_mall and mall_id != args.only_mall:
            # only-mall 디버그 실행에서는 나머지 몰의 기존 데이터를 그대로 유지(기존 값도 결과에 포함)
            preserved = [it for it in old_items if it.get("mall") == mall_id]
            preserved_count += len(preserved)
            fresh_items.extend(preserved)
            continue
        for cat in cats:
            fresh = fresh_by_key.get((mall_id, cat["label"]))
            if fresh is not None:
                for it in fresh:
                    it["stale"] = False
                    fresh_items.append(it)
            else:
                prev = [dict(it, stale=True) for it in old_items
                        if it.get("mall") == mall_id and it.get("category") == cat["label"]
                        and _young_enough(it, now)]
                preserved_count += len(prev)
                fresh_items.extend(prev)

    # 같은 상품(goodsNo)이 두 품목 필터에 동시에 걸린 경우 먼저 수집된 품목만 남긴다(중복 방지).
    deduped: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()
    for it in fresh_items:
        k = (it.get("mall", ""), it.get("goods_no", ""))
        if k in seen_keys:
            continue
        seen_keys.add(k)
        deduped.append(it)
    fresh_items = deduped

    # 이력/특가 계산 (이번에 새로 수집한 상품만 갱신)
    update_history(history, [it for it in fresh_items if not it.get("stale")], today, now_iso)

    # 같은 상품(모델)끼리 묶기: group_id·brand_norm 채움
    match_stats = assign_product_groups(fresh_items)

    # 실패로 보존한 상품은 status 의 품목 건수/시각을 반영
    for mall_id, st in status_malls.items():
        kept = sum(1 for it in fresh_items if it.get("mall") == mall_id)
        st["count"] = kept
        for label in [c["label"] for c in CATEGORIES]:
            cs = st["categories"].get(label)
            if cs and not cs["ok"]:
                cs["count"] = sum(
                    1 for it in fresh_items
                    if it.get("mall") == mall_id and it.get("category") == label
                )

    # 정렬: 품목 -> 몰 -> 최종가 오름차순 -> 이름
    fresh_items.sort(key=lambda x: (
        x.get("category", ""), x.get("mall", ""),
        (x.get("total") if x.get("total") is not None else 10 ** 12),
        x.get("name", ""),
    ))

    all_ok = all(_gate_ok(st) for st in status_malls.values()) and len(status_malls) == len(MALLS)
    all_collected = all(st["ok"] for st in status_malls.values()) and len(status_malls) == len(MALLS)
    collected_this_run = any_success

    gear = {
        "version": 2,
        "collect_mode": "list",
        "updated_at": now_iso,
        "collected_date": today if collected_this_run else (old_gear.get("collected_date") or today),
        "categories": [{"key": c["key"], "label": c["label"]} for c in CATEGORIES],
        "malls": [
            {"id": mid, "name": MALLS[mid]["name"], "url": MALLS[mid]["base"], "type": MALLS[mid].get("type", "godomall"),
             "official": bool(MALLS[mid].get("official", False))}
            for mid in MALLS
        ],
        "excluded_malls": EXCLUDED_MALLS,
        "match_stats": match_stats,
        "items": [_slim_item(it) for it in fresh_items],
    }

    status = {
        "version": 1,
        "date": today,
        "updated_at": now_iso,
        "attempted_at": old_status.get("attempted_at") if args.only_mall else now_iso,
        "all_ok": all_ok,
        "all_collected": all_collected,
        "any_success": any_success,
        "any_failure": any_failure,
        "skipped_malls": sorted(mid for mid, st in status_malls.items() if st.get("skipped")),
        "preserved_items": preserved_count,
        "total_items": len(fresh_items),
        "request_count": request_total,
        "malls": status_malls,
        "excluded_malls": EXCLUDED_MALLS,
    }
    if args.only_mall:
        # 병합: only-mall 실행은 기존 status 의 다른 몰을 유지
        merged = dict(old_status.get("malls", {}))
        merged.update(status_malls)
        status["malls"] = merged
        status["all_ok"] = all(_gate_ok(st) for st in merged.values()) and len(merged) == len(MALLS)
        status["all_collected"] = all(st.get("ok") for st in merged.values()) and len(merged) == len(MALLS)
        status["skipped_malls"] = sorted(mid for mid, st in merged.items() if st.get("skipped"))

    save_json(gear_path, gear, compact=True)
    save_json(status_path, status)
    save_json(history_path, history, compact=True)

    summary = {
        "total_items": len(fresh_items),
        "all_ok": status["all_ok"],
        "malls": {mid: {"ok": st["ok"], "skipped": bool(st.get("skipped")), "count": st["count"],
                         "skip_reason": st.get("skip_reason"), "error": st["error"]}
                  for mid, st in status_malls.items()},
        "match_stats": match_stats,
        "requests": request_total,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)

    # 모든 몰이 실패했으면 워크플로가 실패로 보이도록 종료 코드 1 (데이터는 보존 상태로 남음)
    if not any_success:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
