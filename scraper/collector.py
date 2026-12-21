#!/usr/bin/env python3
"""야구용품 최저가 비교 - 고도몰 3사(짱베이스볼, 야구메타, 스타디움샵) 가격 수집기.

- 품목: 야구화, 배팅장갑
- 흐름: 검색 목록 수집 -> 관련 상품 필터 -> 상세 페이지에서 가격/배송비/옵션/품절/추가옵션 수집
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
    "jjangbaseball": {"name": "짱베이스볼", "base": "https://www.jjangbaseball.com"},
    "baseballmeta": {"name": "야구메타", "base": "https://baseballmeta.com"},
    "yagooshop": {"name": "스타디움샵", "base": "https://www.yagooshop.com"},
}

CATEGORIES = [
    {"key": "shoes", "label": "야구화", "searches": [{"keyword": "야구화"}]},
    {"key": "gloves", "label": "배팅장갑", "searches": [{"keyword": "배팅장갑"}]},
    # 글러브(야수·투수·포수·1루 미트 포함): 초3 유소년용이 많은 '유소년 글러브'를 먼저,
    # 일반 '글러브'도 검색당 30개씩 함께 수집한다(키 'gloves'는 배팅장갑, 글러브는 'glove').
    {"key": "glove", "label": "글러브", "searches": [
        {"keyword": "유소년 글러브", "limit": 40},
        {"keyword": "글러브", "limit": 30},
    ]},
]

# 품목별 관련성 필터: 검색 결과에 섞이는 용품/관리도구를 제외한다.
INCLUDE_TERMS = {
    "shoes": ["야구화", "인조잔디화", "징스파이크", "징 스파이크", "포인트화", "심판화", "트레이닝화", "징일체형", "일체형징"],
    "gloves": ["배팅장갑", "배팅 장갑", "타자장갑", "타자 장갑", "배팅글러브", "배팅 글러브"],
    "glove": ["글러브", "미트"],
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
    "gloves": [t for t in EXCLUDE_TERMS if t != "글러브"],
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

    def get(self, url: str) -> str:
        last_error = "unknown"
        for attempt in range(self.retries + 1):
            self._sleep_polite()
            self._last_request_at = time.time()
            self.request_count += 1
            try:
                r = self.session.get(url, timeout=self.timeout)
                if r.status_code == 200 and len(r.content) > 1500:
                    if not r.encoding or r.encoding.lower() == "iso-8859-1":
                        r.encoding = r.apparent_encoding or "utf-8"
                    return r.text
                last_error = f"HTTP {r.status_code} ({len(r.content)} bytes)"
            except Exception as e:  # noqa: BLE001
                last_error = f"{type(e).__name__}: {e}"
            if attempt < self.retries:
                time.sleep(1.5 + attempt)
        raise RuntimeError(f"요청 실패 {url}: {last_error}")


# ---------------------------------------------------------------------------
# 검색 목록 파싱
# ---------------------------------------------------------------------------

def is_relevant(name: str, cat_key: str) -> bool:
    n = squash(name)
    excludes = EXCLUDE_TERMS_BY_CATEGORY.get(cat_key, EXCLUDE_TERMS)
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


CATEGORY_ATTR_EXTRACTORS = {
    "glove": extract_glove_attrs,
    # "shoes": extract_shoes_attrs,     # 야구화 세부 필터 확장 시
    # "gloves": extract_gloves_attrs,   # 배팅장갑 세부 필터 확장 시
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

def collect_category(fetcher: Fetcher, mall_id: str, mall: dict, cat: dict,
                     limit: int, max_pages: int = 4) -> tuple[list[dict], dict]:
    """한 몰의 한 품목을 수집한다. 실패 시 예외를 던진다.

    품목마다 searches(검색어 목록)를 돌며 검색어별 limit(없으면 limit)까지 모은다.
    여러 검색어에 같은 상품(goodsNo)이 중복되면 한 번만 담는다.
    """
    searches = cat.get("searches") or [{"keyword": cat["keyword"]}]
    search_limits = [min(limit, int(s.get("limit", limit) or limit)) for s in searches]
    total_limit = sum(search_limits)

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
            url = f"{mall['base']}/goods/goods_search.php?keyword={quote(keyword)}"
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
        # 필터가 너무 빡빡해 0건이면 필터 없는 원본 결과를 사용한다.
        fallback_used = True
        keyword = searches[0]["keyword"]
        for page in range(1, max_pages + 1):
            url = f"{mall['base']}/goods/goods_search.php?keyword={quote(keyword)}"
            if page > 1:
                url += f"&page={page}"
            html = fetcher.get(url)
            for r in parse_search_page(html, mall_id, mall):
                if r["goods_no"] not in seen:
                    seen.add(r["goods_no"])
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
            dhtml = fetcher.get(cand["url"])
            detail = parse_detail_page(dhtml)
        except Exception as e:  # noqa: BLE001
            detail_failed += 1
            print(f"  [warn] detail fail {mall_id} {cand['goods_no']}: {e}", file=sys.stderr)
            continue

        price = detail["price"] or cand["list_price"]
        if not price or price <= 0:
            continue
        name = cand["name"]
        list_price = detail["list_price"] or price
        shipping = detail["shipping_fee"]
        total = price + shipping if shipping is not None else None
        surcharge_min = detail["option_surcharge_min"] if detail["has_option_surcharge"] else 0
        attrs = extract_category_attrs(cat["key"], name, detail.get("desc_text", ""))
        items.append({
            "id": f"{mall_id}:{cand['goods_no']}",
            "mall": mall_id,
            "mall_name": mall["name"],
            "goods_no": cand["goods_no"],
            "category": cat["label"],
            "category_key": cat["key"],
            "name": name,
            "brand": clean_brand(detail["brand"] or cand["list_brand"], name),
            "url": cand["url"],
            "image": cand["image"],
            "price": int(price),
            "list_price": int(list_price),
            "discount_pct": int(round((list_price - price) / list_price * 100)) if list_price > price else 0,
            "shipping_fee": int(shipping),
            "shipping_base_fee": int(detail["shipping_base_fee"] or 0),
            "free_threshold": detail["free_threshold"],
            "shipping_note": detail["shipping_note"],
            "total": int(total) if total is not None else None,
            "options": detail["options"],
            "soldout_options": detail["soldout_options"],
            "sold_out": bool(detail["sold_out"]),
            "has_option_surcharge": bool(detail["has_option_surcharge"]),
            "option_surcharge_min": int(surcharge_min),
            "extra_options": detail["extra_options"][:12],
            "attrs": attrs,
            "collected_at": collected_at,
        })

    if not items:
        raise RuntimeError("유효 상품 0건 (가격 0원 또는 상세 수집 실패)")

    meta = {
        "pages_fetched": pages_fetched,
        "raw_found": raw_found,
        "irrelevant_filtered": irrelevant,
        "fallback_unfiltered": fallback_used,
        "detail_failed": detail_failed,
        "search_keywords": [s["keyword"] for s in searches],
        "search_limits": search_limits,
    }
    return items, meta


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
    ap.add_argument("--limit", type=int, default=40, help="품목당 몰별 최대 상품 수 (30~40 권장, 30 미만은 40으로 보정)")
    ap.add_argument("--delay", type=float, default=1.2, help="요청 간 최소 간격(초), 1.0~1.5")
    ap.add_argument("--only-mall", default="", help="디버그용: 특정 몰만 수집")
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
    # 기존 GitHub Actions 워크플로(.github/workflows/update.yml)가 --limit 20 으로 실행한다.
    # 워크플로 파일은 수정하지 않고도 품목당 30~40개를 수집하도록, 30 미만 값은 40으로 보정한다.
    limit = 40 if args.limit < 30 else max(1, min(60, args.limit))

    fresh_by_key: dict[tuple[str, str], list[dict] | None] = {}
    status_malls: dict[str, dict] = {}
    any_success = False
    any_failure = False

    mall_ids = [args.only_mall] if args.only_mall else list(MALLS.keys())
    for mall_id in mall_ids:
        if mall_id not in MALLS:
            print(f"unknown mall: {mall_id}", file=sys.stderr)
            continue
        mall = MALLS[mall_id]
        t0 = time.time()
        prev_mall = old_status.get("malls", {}).get(mall_id, {})
        cat_status: dict[str, dict] = {}
        mall_ok = True

        for cat in CATEGORIES:
            key = (mall_id, cat["label"])
            try:
                items, meta = collect_category(fetcher, mall_id, mall, cat, limit)
                fresh_by_key[key] = items
                any_success = True
                cat_status[cat["label"]] = {
                    "ok": True,
                    "count": len(items),
                    "error": None,
                    "meta": meta,
                }
                print(f"[ok] {mall_id} {cat['label']}: {len(items)} items "
                      f"(pages={meta['pages_fetched']}, detail_fail={meta['detail_failed']})", flush=True)
            except Exception as e:  # noqa: BLE001
                mall_ok = False
                any_failure = True
                fresh_by_key[key] = None
                err = f"{type(e).__name__}: {e}"[:300]
                cat_status[cat["label"]] = {"ok": False, "count": 0, "error": err, "meta": None}
                print(f"[fail] {mall_id} {cat['label']}: {err}", file=sys.stderr, flush=True)

        prev_cats = prev_mall.get("categories") or {}
        prev_collected = None
        for c in prev_cats.values():
            if c.get("ok") and c.get("collected_at"):
                prev_collected = c.get("collected_at")
        success_cats = [c for c in cat_status.values() if c["ok"]]
        # 실패한 품목은 직전 성공 데이터를 보존하므로 상태에 마지막 성공 시각을 남긴다.
        for label, cs in cat_status.items():
            if cs["ok"]:
                cs["collected_at"] = now_iso
            else:
                cs["collected_at"] = (prev_cats.get(label) or {}).get("collected_at") or prev_collected

        last_success = now_iso if mall_ok else (prev_mall.get("last_success_at") or prev_collected)
        count_kept = sum(
            1 for c in CATEGORIES for it in (fresh_by_key.get((mall_id, c["label"])) or [])
        )
        status_malls[mall_id] = {
            "name": mall["name"],
            "url": mall["base"],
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

    # 실패 품목은 직전 gear.json 의 해당 몰/품목 상품을 보존
    old_items = old_gear.get("items", [])
    preserved_count = 0
    fresh_items: list[dict] = []
    for mall_id in MALLS:
        if args.only_mall and mall_id != args.only_mall:
            # only-mall 디버그 실행에서는 나머지 몰의 기존 데이터를 그대로 유지
            preserved = [it for it in old_items if it.get("mall") == mall_id]
            preserved_count += len(preserved)
            continue
        for cat in CATEGORIES:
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
        "version": 1,
        "updated_at": now_iso,
        "collected_date": today if collected_this_run else (old_gear.get("collected_date") or today),
        "categories": [{"key": c["key"], "label": c["label"]} for c in CATEGORIES],
        "malls": [
            {"id": mid, "name": MALLS[mid]["name"], "url": MALLS[mid]["base"]}
            for mid in MALLS
        ],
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
        "request_count": fetcher.request_count,
        "malls": status_malls,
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
        "requests": fetcher.request_count,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)

    # 모든 몰이 실패했으면 워크플로가 실패로 보이도록 종료 코드 1 (데이터는 보존 상태로 남음)
    if not any_success:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
