#!/usr/bin/env python3
"""야구용품 최저가 비교 - 야구 전문몰 6곳 가격 수집기.

- 품목(7): 야구화, 배팅장갑, 글러브, 배트, 헬멧, 보호대, 기타용품(가방·유니폼·양말 등)
- 몰(6): 짱베이스볼·야구메타·스타디움샵(고도몰), 야구랜드(카페24 모바일), 야구일번지·야구백화점(메이크샵)
  - 야수베이스볼은 네이버 스마트스토어만 있고 robots.txt Disallow: / · 429 차단으로 수집하지 않는다(상태에 제외 사유 기록).
- 흐름: 목록 수집(고도몰은 판매인기순 sort=sellcnt) -> 관련 상품 필터 -> 상세 페이지에서 가격/배송비/옵션/품절/추가옵션 수집
- 출력: data/gear.json, data/status.json, data/history.json
- 한 몰(또는 한 몰의 한 품목)이 실패해도 나머지는 유지하고, 실패한 품목은 직전 성공 데이터를 보존한다.
- 0건/0원은 실패로 간주한다.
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
from urllib.parse import quote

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

MALLS = {
    "jjangbaseball": {"name": "짱베이스볼", "base": "https://www.jjangbaseball.com", "type": "godomall"},
    "baseballmeta": {"name": "야구메타", "base": "https://baseballmeta.com", "type": "godomall"},
    "yagooshop": {"name": "스타디움샵", "base": "https://www.yagooshop.com", "type": "godomall"},
    # 야구랜드: PC 도메인은 카페24 챌린지로 막혀 모바일 도메인 + 모바일 UA로만 수집한다.
    "yaguland": {
        "name": "야구랜드", "base": "https://m.yaguland.com", "type": "cafe24_mobile",
        "mobile_ua": ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"),
    },
    # 메이크샵 2곳: 키워드 검색이 막혀 있어 카테고리 목록(shopbrand.html)으로 수집한다(EUC-KR).
    "yaguno1": {"name": "야구일번지", "base": "https://www.yaguno1.com", "type": "makeshop", "encoding": "cp949"},
    "baseballds": {"name": "야구백화점", "base": "https://www.baseballds.com", "type": "makeshop", "encoding": "cp949"},
}

# 수집하지 않는 몰(억지 우회 없이 정직하게 상태에 남긴다)
EXCLUDED_MALLS = [
    {"id": "yasubaseball", "name": "야수베이스볼",
     "reason": "네이버 스마트스토어만 확인(자사몰 도메인 미확인) · 스마트스토어 robots.txt Disallow: / 및 429 차단"},
]

# 품목별 '몰당 최대 수집 수'(limit)와 검색어(고도몰·야구랜드), 메이크샵 카테고리 코드(xcode).
CATEGORIES = [
    {"key": "shoes", "label": "야구화", "limit": 20,
     "searches": [{"keyword": "야구화"}],
     "makeshop": {"yaguno1": ["023"], "baseballds": ["003"]}},
    {"key": "gloves", "label": "배팅장갑", "limit": 20,
     "searches": [{"keyword": "배팅장갑"}],
     "makeshop": {"yaguno1": ["021"], "baseballds": ["005"]}},
    # 글러브(야수·투수·포수·1루 미트 포함): 초3 유소년용이 많은 '유소년 글러브'를 먼저,
    # 일반 '글러브'도 함께 수집한다(키 'gloves'는 배팅장갑, 글러브는 'glove').
    {"key": "glove", "label": "글러브", "limit": 30,
     "searches": [{"keyword": "유소년 글러브", "limit": 15}, {"keyword": "글러브", "limit": 15}],
     "makeshop": {"yaguno1": ["022"], "baseballds": ["001"]}},
    {"key": "bat", "label": "배트", "limit": 15,
     "searches": [{"keyword": "야구배트"}],
     "makeshop": {"yaguno1": ["024"], "baseballds": ["002"]}},
    {"key": "helmet", "label": "헬멧", "limit": 15,
     "searches": [{"keyword": "헬멧"}],
     "makeshop": {"yaguno1": ["039"], "baseballds": ["008"]}},
    {"key": "protector", "label": "보호대", "limit": 15,
     "searches": [{"keyword": "보호대"}],
     "makeshop": {"yaguno1": ["025"], "baseballds": ["008"]}},
    {"key": "etc", "label": "기타용품", "limit": 18,
     "searches": [{"keyword": "야구가방", "limit": 8}, {"keyword": "야구유니폼", "limit": 6}, {"keyword": "야구양말", "limit": 4}],
     "makeshop": {"yaguno1": ["026", "028", "030"], "baseballds": ["007", "011"]}},
]

# 품목별 관련성 필터: 검색 결과에 섞이는 용품/관리도구를 제외한다.
INCLUDE_TERMS = {
    "shoes": ["야구화", "인조잔디화", "징스파이크", "징 스파이크", "포인트화", "심판화", "트레이닝화", "징일체형", "일체형징"],
    "gloves": ["배팅장갑", "배팅 장갑", "타자장갑", "타자 장갑", "배팅글러브", "배팅 글러브"],
    "glove": ["글러브", "미트"],
    "bat": ["배트"],
    "helmet": ["헬멧"],
    "protector": ["보호대", "가드", "프로텍터", "보호패드", "보호장비", "보호용품"],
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


def load_json(path: Path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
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
        feats.append({
            "cat": it.get("category_key") or it.get("category", ""),
            "brand": brand_norm,
            "codes": extract_codes(name),  # 시리즈 코드 거르기 전 전체 코드
            "tokens": tokens,
            "colors": colors,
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

    for i in range(n):
        for j in range(i + 1, n):
            fi, fj = feats[i], feats[j]
            if fi["cat"] != fj["cat"]:
                continue
            same_brand = fi["brand"] == fj["brand"]
            ca, cb = fi["codes"], fj["codes"]
            matched = False
            if ca and cb:
                shared = ca & cb
                # 정확히 같은 코드면 브랜드 표기 차이(예: BMC 강스스튜디오 ↔ 강스스튜디오)도 같은 상품으로 본다.
                # 단, 숫자만 있는 코드는 브랜드가 같을 때만 맞춘다.
                if shared and (same_brand or any(any(ch.isalpha() for ch in code) for code in shared)):
                    matched = True
                elif same_brand:
                    cmap = contain_map((fi["cat"], fi["brand"]))
                    for x in ca:
                        for y in cb:
                            if cmap.get(x) == y or cmap.get(y) == x:
                                matched = True
                                break
                        if matched:
                            break
            elif not ca and not cb and same_brand:
                # 2순위: 코드가 없는 상품끼리만, 모델명 토큰과 색상이 모두 같을 때
                if fi["tokens"] and fi["tokens"] == fj["tokens"] and fi["colors"] == fj["colors"]:
                    matched = True
            if matched:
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

class Fetcher:
    def __init__(self, delay: float = 1.2, timeout: float = 25.0, retries: int = 2):
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self.delay = max(1.0, min(1.5, float(delay)))
        self.timeout = timeout
        self.retries = retries
        self.request_count = 0
        self._last_request_at = 0.0

    def _sleep_polite(self):
        # 모든 요청 사이(성공/실패 무관) 1.0~1.5초 간격을 유지한다.
        elapsed = time.time() - self._last_request_at if self._last_request_at else 999
        wait = random.uniform(self.delay, self.delay + 0.3) - elapsed
        if wait > 0:
            time.sleep(wait)

    def get(self, url: str, encoding: str | None = None, headers: dict | None = None) -> str:
        last_error = "unknown"
        for attempt in range(self.retries + 1):
            self._sleep_polite()
            self._last_request_at = time.time()
            self.request_count += 1
            try:
                # 연결 타임아웃은 짧게(8초), 응답 읽기는 25초: 해외 러너에서 특정 몰이 막힐 때 전체 수집이 오래 묶이지 않게
                r = self.session.get(url, timeout=(min(8.0, float(self.timeout)), self.timeout), headers=headers)
                if r.status_code == 200 and len(r.content) > 1500:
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
                last_error = f"HTTP {r.status_code} ({len(r.content)} bytes)"
            except Exception as e:  # noqa: BLE001
                last_error = f"{type(e).__name__}: {e}"
            if attempt < self.retries:
                time.sleep(1.5 + attempt)
        raise RuntimeError(f"요청 실패 {url}: {last_error}")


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
        price = to_int(pe.get_text(" ", strip=True)) if pe else None
        img = cont.select_one("div.item_photo_box img")
        image = (img.get("src") or img.get("data-src") or "").strip() if img else ""
        if image.startswith("//"):
            image = "https:" + image
        br = cont.select_one(".item_brand")
        brand = squash(br.get_text(" ", strip=True)).strip("[] ") if br else ""
        out.append({
            "mall": mall_id,
            "goods_no": goods_no,
            "name": name,
            "url": f"{mall['base']}/goods/goods_view.php?goodsNo={goods_no}",
            "list_price": price,
            "image": image,
            "list_brand": brand,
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
    list_txt = find_dl_text(soup, "정가")
    result["list_price"] = to_int(list_txt) if list_txt else None

    # 브랜드
    result["brand"] = find_dl_text(soup, "브랜드") or ""

    # 옵션 / 추가옵션
    box = soup.select_one("div.item_add_option_box")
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
        "price": None, "list_price": None, "brand": "", "options": [], "soldout_options": [],
        "sold_out": False, "has_option_surcharge": False, "option_surcharge_min": 0, "extra_options": [],
        "shipping_base_fee": None, "free_threshold": None, "shipping_fee": None, "shipping_note": "",
        "shipping_unknown": False, "desc_text": "", "detail_ok": True,
    }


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
        price = to_int(pr_el.get_text(" ", strip=True)) if pr_el else None
        cur_el = it.select_one(".product_custom")
        orig = to_int(cur_el.get_text(" ", strip=True)) if cur_el else None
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
            price = to_int(pr_el.get_text(" ", strip=True)) if pr_el else None
            st = dl.select_one("strike")
            orig = to_int(st.get_text(" ", strip=True)) if st else None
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
        price = to_int(pr_el.get_text(" ", strip=True)) if pr_el else None
        if price is None:
            inp = box.select_one("input[name=product_price]")
            if inp:
                price = to_int(inp.get("value"))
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
    """야구랜드 모바일 상세: 판매가·배송비·옵션(disabled=품절)·추가구성상품."""
    soup = BeautifulSoup(html, "html.parser")
    res = _blank_detail()
    txt = soup.get_text("\n", strip=True)

    # 카페24 상세에는 '판매가' 외에 '할인판매가/즉시할인가' 줄이 있을 수 있어 있으면 그 값을 쓴다.
    m = re.search(r"(?:할인판매가|즉시할인가)\s*\n?\s*([\d,]+)\s*원", txt)
    if m:
        res["price"] = to_int(m.group(1))
    m = re.search(r"판매가\s*\n?\s*([\d,]+)\s*원", txt)
    if m:
        if res["price"] is None:
            res["price"] = to_int(m.group(1))
        elif res["price"] < to_int(m.group(1)):
            res["list_price"] = to_int(m.group(1))
    m = re.search(r"소비자가\s*\n?\s*([\d,]+)\s*원", txt)
    if m:
        res["list_price"] = to_int(m.group(1))

    sm = re.search(r"배송비\s*\n?\s*([^\n]{1,80})", txt)
    note = squash(sm.group(1)) if sm else ""
    res["shipping_note"] = note[:120]
    tm = re.search(r"([\d,]+)\s*원\s*(?:이상|부터)[^\n]{0,20}무료", txt) or re.search(r"([\d,]+)\s*원\s*(?:이상|부터)[^\n]{0,20}무료", note)
    if tm:
        res["free_threshold"] = to_int(tm.group(1))
    if note:
        # 예: '배송비 3,000원 (50,000원 이상 구매 시 무료)', '배송비 무료'
        if "무료" in note and not re.search(r"\d[\d,]*\s*원", note):
            res["shipping_fee"] = 0
        else:
            fm = re.search(r"배송비\s*([\d,]+)\s*원", note)
            if not fm:
                m2 = re.search(r"([\d,]+)\s*원(?!\s*(?:이상|미만))", note)
                fm = m2 if m2 else None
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
            res["shipping_note"] = "고정배송비 기준"
        else:
            res["shipping_unknown"] = True
            res["shipping_fee"] = 0

    sel = soup.select_one("select[name^=option1], select.ProductOption0")
    if sel:
        for o in sel.select("option"):
            v = (o.get("value") or "").strip()
            if not v or v in ("*", "**"):
                continue
            label = squash(o.get_text(" ", strip=True))
            if not label:
                continue
            if o.has_attr("disabled") or "품절" in label:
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

    sold_mark = soup.select_one(".df-prd-action-item_soldout")
    if sold_mark and "displaynone" not in (sold_mark.get("class") or []):
        res["sold_out"] = True
    if res["soldout_options"] and not res["options"]:
        res["sold_out"] = True
    res["desc_text"] = ""
    return res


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
        "total": int(total) if total is not None else None,
        "options": options,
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


def _collect_godomall(fetcher: Fetcher, mall_id: str, mall: dict, cat: dict,
                      limit: int, max_pages: int = 4) -> tuple[list[dict], dict]:
    """고도몰 3사: 검색(goods_search.php?keyword=...&sort=sellcnt) → 상세(goods_view.php)."""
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
        for page in range(1, max_pages + 1):
            url = f"{mall['base']}/goods/goods_search.php?keyword={quote(keyword)}&sort=sellcnt"
            if page > 1:
                url += f"&page={page}"
            html = fetcher.get(url)
            pages_fetched += 1
            rows = parse_search_page(html, mall_id, mall)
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

    fallback_used = False
    if not candidates:
        fallback_used = True
        keyword = searches[0]["keyword"]
        for page in range(1, max_pages + 1):
            url = f"{mall['base']}/goods/goods_search.php?keyword={quote(keyword)}&sort=sellcnt"
            if page > 1:
                url += f"&page={page}"
            html = fetcher.get(url)
            for i, r in enumerate(parse_search_page(html, mall_id, mall)):
                if r["goods_no"] not in seen:
                    seen.add(r["goods_no"])
                    r["popular_rank"] = i + 1
                    candidates.append(r)
            if len(candidates) >= total_limit:
                break

    collected_at = now_kst().isoformat(timespec="seconds")
    items: list[dict] = []
    detail_failed = 0
    for cand in candidates:
        if len(items) >= total_limit:
            break
        try:
            detail = parse_detail_page(fetcher.get(cand["url"]))
        except Exception as e:  # noqa: BLE001
            detail_failed += 1
            print(f"  [warn] detail fail {mall_id} {cand['goods_no']}: {e}", file=sys.stderr)
            continue
        item = _make_item(mall_id, mall, cat, cand, detail, collected_at)
        if item:
            items.append(item)

    if not items:
        raise RuntimeError("유효 상품 0건 (가격 0원 또는 상세 수집 실패)")

    meta = {
        "type": "godomall",
        "popular_supported": True,
        "pages_fetched": pages_fetched,
        "raw_found": raw_found,
        "irrelevant_filtered": irrelevant,
        "fallback_unfiltered": fallback_used,
        "detail_failed": detail_failed,
        "search_keywords": [s["keyword"] for s in searches],
        "search_limits": search_limits,
    }
    return items, meta


def _collect_yaguland(fetcher: Fetcher, mall_id: str, mall: dict, cat: dict,
                      limit: int, max_pages: int = 4) -> tuple[list[dict], dict]:
    """야구랜드: 모바일 도메인(m.yaguland.com) + 모바일 UA 키워드 검색 → 상세."""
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
    hdrs = {"User-Agent": mall["mobile_ua"], "Accept-Language": "ko-KR,ko;q=0.9"}

    candidates: list[dict] = []
    seen: set[str] = set()
    pages_fetched = 0
    raw_found = 0
    irrelevant = 0
    rows_any = 0

    for search, search_limit in zip(searches, search_limits):
        keyword = search["keyword"]
        got = 0
        for page in range(1, max_pages + 1):
            url = f"{mall['base']}/product/search.html?keyword={quote(keyword)}"
            if page > 1:
                url += f"&page={page}"
            html = fetcher.get(url, headers=hdrs)
            pages_fetched += 1
            rows = parse_yaguland_search(html, mall_id, mall)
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
            if len(rows) < 12:
                break
        if len(candidates) >= total_limit:
            break

    if rows_any == 0:
        raise RuntimeError("검색 결과 파싱 0건 (차단 또는 페이지 구조 변경 의심)")
    if not candidates:
        raise RuntimeError("관련 상품 0건 (검색어/필터 확인 필요)")

    collected_at = now_kst().isoformat(timespec="seconds")
    items: list[dict] = []
    detail_failed = 0
    for cand in candidates:
        if len(items) >= total_limit:
            break
        try:
            detail = parse_yaguland_detail(fetcher.get(cand["url"], headers=hdrs))
        except Exception as e:  # noqa: BLE001
            detail_failed += 1
            print(f"  [warn] detail fail {mall_id} {cand['goods_no']}: {e}", file=sys.stderr)
            continue
        item = _make_item(mall_id, mall, cat, cand, detail, collected_at)
        if item:
            items.append(item)

    if not items:
        raise RuntimeError("유효 상품 0건 (가격 0원 또는 상세 수집 실패)")

    meta = {
        "type": "cafe24_mobile",
        "popular_supported": False,
        "pages_fetched": pages_fetched,
        "raw_found": raw_found,
        "irrelevant_filtered": irrelevant,
        "fallback_unfiltered": False,
        "detail_failed": detail_failed,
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
    items: list[dict] = []
    detail_failed = 0
    parse_detail = parse_yaguno1_detail if mall_id == "yaguno1" else parse_baseballds_detail
    for cand in candidates:
        if len(items) >= limit:
            break
        try:
            detail = parse_detail(fetcher.get(cand["url"], encoding=enc))
        except Exception as e:  # noqa: BLE001
            detail_failed += 1
            print(f"  [warn] detail fail {mall_id} {cand['goods_no']}: {e}", file=sys.stderr)
            continue
        item = _make_item(mall_id, mall, cat, cand, detail, collected_at)
        if item:
            items.append(item)

    if not items:
        raise RuntimeError("유효 상품 0건 (가격 0원 또는 상세 수집 실패)")

    meta = {
        "type": "makeshop",
        "popular_supported": False,
        "pages_fetched": pages_fetched,
        "raw_found": raw_found,
        "irrelevant_filtered": irrelevant,
        "fallback_unfiltered": False,
        "detail_failed": detail_failed,
        "search_keywords": [],
        "category_codes": codes,
    }
    return items, meta


def collect_category(fetcher: Fetcher, mall_id: str, mall: dict, cat: dict,
                     limit: int, max_pages: int = 4) -> tuple[list[dict], dict]:
    """한 몰의 한 품목을 수집한다. 몰 유형별로 목록/상세 파서를 고른다."""
    mtype = mall.get("type", "godomall")
    if mtype == "godomall":
        return _collect_godomall(fetcher, mall_id, mall, cat, limit, max_pages)
    if mtype == "cafe24_mobile":
        return _collect_yaguland(fetcher, mall_id, mall, cat, limit, max_pages)
    if mtype == "makeshop":
        return _collect_makeshop(fetcher, mall_id, mall, cat, limit, max_pages)
    raise RuntimeError(f"알 수 없는 몰 유형: {mtype}")


def update_history(history: dict, fresh_items: list[dict], today: str, now_iso: str) -> None:
    latest = history.setdefault("latest", {})
    lowest = history.setdefault("lowest", {})
    series = history.setdefault("series", {})

    for it in fresh_items:
        hid = it["id"]
        prev = latest.get(hid)
        prev_total = prev.get("total") if prev else None
        total = it.get("total")

        it["prev_price"] = prev.get("price") if prev else None
        it["prev_total"] = prev_total
        it["prev_date"] = prev.get("date") if prev else None

        if prev_total and total is not None and total < prev_total:
            drop = prev_total - total
            it["is_deal"] = True
            it["drop_amount"] = int(drop)
            it["drop_pct"] = round(drop / prev_total * 100, 1)
        else:
            it["is_deal"] = False
            it["drop_amount"] = 0
            it["drop_pct"] = 0.0

        low = lowest.get(hid)
        low_total = low.get("total") if low else None
        if total is not None:
            it["lowest_total"] = int(min(low_total, total)) if low_total else int(total)
            it["is_lowest"] = (low_total is None) or (total < low_total) or (low_total is None)
            # 첫 수집은 '역대 최저가'로 과장하지 않는다.
            if low_total is None:
                it["is_lowest"] = False
            latest[hid] = {"price": it["price"], "total": total, "date": today, "at": now_iso}
            if low_total is None or total < low_total:
                lowest[hid] = {"price": it["price"], "total": total, "date": today}
        else:
            it["lowest_total"] = low_total
            it["is_lowest"] = False

        s = series.setdefault(hid, [])
        point = {"d": today, "p": it["price"], "t": total}
        if s and s[-1].get("d") == today:
            s[-1] = point
        else:
            s.append(point)
        if len(s) > 90:
            del s[:-90]

    history["updated_at"] = now_iso


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(Path(__file__).resolve().parent.parent / "data"))
    ap.add_argument("--limit", type=int, default=20, help="품목당 몰별 최대 상품 수(1~60). 품목별 상한(CATEGORIES[].limit)과 작은 값을 쓴다")
    ap.add_argument("--delay", type=float, default=1.2, help="요청 간 최소 간격(초), 1.0~1.5")
    ap.add_argument("--only-mall", default="", help="디버그용: 특정 몰만 수집")
    ap.add_argument("--only-category", default="", help="디버그용: 특정 품목 key만 수집(예: glove)")
    ap.add_argument("--sequential", action="store_true", help="몰별 순차 수집(기본은 6몰 병렬, 각 몰은 자기 세션으로 독립적으로 요청)")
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
    limit = max(1, min(60, args.limit))
    cats = [c for c in CATEGORIES if not args.only_category or c["key"] == args.only_category]
    if not cats:
        print(f"unknown category: {args.only_category}", file=sys.stderr)
        return 2

    fresh_by_key: dict[tuple[str, str], list[dict] | None] = {}
    status_malls: dict[str, dict] = {}
    any_success = False
    any_failure = False

    def collect_mall(mall_id: str):
        """한 몰을 독립된 Fetcher(세션)로 수집해 (몰id, 품목별 결과, status, 요청수)를 돌려준다.

        몰마다 별도 스레드로 병렬 실행하되 각 몰은 자기 호스트에만 초당 1회 미만으로 요청한다.
        """
        mall = MALLS[mall_id]
        t0 = time.time()
        prev_mall = old_status.get("malls", {}).get(mall_id, {})
        cat_status: dict[str, dict] = {}
        mall_ok = True
        local_fresh: dict[tuple[str, str], list[dict] | None] = {}
        local_fetcher = Fetcher(delay=args.delay)
        for cat in cats:
            key = (mall_id, cat["label"])
            cat_cap = min(limit, int(cat.get("limit", limit) or limit))
            try:
                items, meta = collect_category(local_fetcher, mall_id, mall, cat, cat_cap)
                local_fresh[key] = items
                cat_status[cat["label"]] = {"ok": True, "count": len(items), "error": None, "meta": meta}
                print(f"[ok] {mall_id} {cat['label']}: {len(items)} items "
                      f"(pages={meta['pages_fetched']}, detail_fail={meta['detail_failed']})", flush=True)
            except Exception as e:  # noqa: BLE001
                mall_ok = False
                local_fresh[key] = None
                err = f"{type(e).__name__}: {e}"[:300]
                cat_status[cat["label"]] = {"ok": False, "count": 0, "error": err, "meta": None}
                print(f"[fail] {mall_id} {cat['label']}: {err}", file=sys.stderr, flush=True)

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
            "ok": mall_ok,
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
        }
        return mall_id, local_fresh, st, local_fetcher.request_count

    mall_ids = [args.only_mall] if args.only_mall else list(MALLS.keys())
    mall_ids = [m for m in mall_ids if m in MALLS]
    for mid in ([args.only_mall] if args.only_mall else []):
        if mid not in MALLS:
            print(f"unknown mall: {mid}", file=sys.stderr)

    results: dict[str, tuple[dict, dict, int]] = {}
    if len(mall_ids) > 1 and not args.sequential:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=min(6, len(mall_ids))) as ex:
            futs = {ex.submit(collect_mall, mid): mid for mid in mall_ids}
            for fut in as_completed(futs):
                mid, lf, st, req = fut.result()
                results[mid] = (lf, st, req)
                print(f"[mall done] {mid}: ok={st['ok']} count={st['count']} requests={req} ({st['duration_sec']}s)", flush=True)
    else:
        for mid in mall_ids:
            mid2, lf, st, req = collect_mall(mid)
            results[mid2] = (lf, st, req)
            print(f"[mall done] {mid2}: ok={st['ok']} count={st['count']} requests={req} ({st['duration_sec']}s)", flush=True)

    for mid in MALLS:
        if mid not in results:
            continue
        lf, st, _req = results[mid]
        fresh_by_key.update(lf)
        status_malls[mid] = st
        if st["ok"]:
            any_success = True
        if any(not c["ok"] for c in st["categories"].values()):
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
                        if it.get("mall") == mall_id and it.get("category") == cat["label"]]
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

    all_ok = all(st["ok"] for st in status_malls.values()) and len(status_malls) == len(MALLS)
    collected_this_run = any_success

    gear = {
        "version": 2,
        "updated_at": now_iso,
        "collected_date": today if collected_this_run else (old_gear.get("collected_date") or today),
        "categories": [{"key": c["key"], "label": c["label"]} for c in CATEGORIES],
        "malls": [
            {"id": mid, "name": MALLS[mid]["name"], "url": MALLS[mid]["base"], "type": MALLS[mid].get("type", "godomall")}
            for mid in MALLS
        ],
        "excluded_malls": EXCLUDED_MALLS,
        "match_stats": match_stats,
        "items": fresh_items,
    }

    status = {
        "version": 1,
        "date": today,
        "updated_at": now_iso,
        "attempted_at": old_status.get("attempted_at") if args.only_mall else now_iso,
        "all_ok": all_ok,
        "any_success": any_success,
        "any_failure": any_failure,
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
        status["all_ok"] = all(st.get("ok") for st in merged.values()) and len(merged) == len(MALLS)

    save_json(gear_path, gear)
    save_json(status_path, status)
    save_json(history_path, history)

    summary = {
        "total_items": len(fresh_items),
        "all_ok": status["all_ok"],
        "malls": {mid: {"ok": st["ok"], "count": st["count"], "error": st["error"]}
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
