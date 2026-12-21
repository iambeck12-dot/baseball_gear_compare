#!/usr/bin/env python3
"""글러브 세부 속성(포지션·소재·라인/등급·가죽 등급) 추출 규칙 골든 테스트.

실제 수집 상품명/상세 스펙 문구에서 뽑은 대표 케이스다. 규칙을 바꿀 때
오분류·누락이 생기지 않는지 `python -m unittest discover -s tests`로 확인한다.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
import collector  # noqa: E402


class GloveAttrTests(unittest.TestCase):
    def attrs(self, name, text=""):
        return collector.extract_glove_attrs(name, text)

    def test_position(self):
        cases = {
            "롤링스 유소년 MLB 투수 올라운드 글러브 10인치 블루": "투수·올라운드",
            "윌슨 A450 유소년 내야 글러브 11인치 H웹": "내야",
            "고릴라 지루시 경식 재팬 스티어 외야 글러브 12.25인치": "외야",
            "모리모토 유소년 시그니처 포수미트 글러브 33인치": "포수미트",
            "스톰 2022 운 1루미트 글러브 13인치": "1루미트",
            "윌슨 2027 A200 EZ 티볼 유소년 글러브 10인치": "티볼",
            "윌슨 2027 A500 유소년 유틸리티 글러브 12인치": "유틸리티",
            "미즈노 유소년 연식 윌드라이브 올라운드 글러브 35610": "올라운드",
            "KBO 유소년 팀코리아 PVC 글러브 10.5인치": "미표기",
            # 확장 표기(향후 데이터)
            "미즈노 캐처미트 유소년 글러브": "포수미트",
            "윌슨 퍼스트 미트 유소년 글러브": "1루미트",
            "내외야 겸용 유소년 글러브": "유틸리티",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.attrs(name)["glove_position"], expected)

    def test_material_from_name(self):
        cases = {
            "데상트 유소년 돈피 글러브 SO421Z": "돈피",
            "SSK 유소년 ALL NINE 소가죽 올라운드 글러브 2633~2636": "소가죽",
            "KBO 유소년 팀코리아 PVC 글러브 11.5인치": "합성가죽",
            "고릴라 지루시 경식 재팬 스티어 내야 글러브 11.5인치": "스티어",
            "알티스 유소년 스티어 내야 글러브 11.25인치": "스티어",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.attrs(name)["glove_material"], expected)

    def test_material_from_spec_text(self):
        cases = [
            ("윌슨 2027 A500 유소년 내야 글러브 11인치", "소재 천연가죽 (윌슨 표기 Top Grain Leather) 색상 레드", "천연가죽"),
            ("미즈노 유소년 와일드키즈 올라운드 글러브 3S", "소재 돼지가죽 (피그스킨) 판매가 98,100원", "돈피"),
            ("미즈노 유소년 윌드라이브 블루 올라운드 글러브", "가죽 공 받는 면 · 손등 모두 크레스트하이드 (천연 소가죽) 구조 AXI", "소가죽"),
            ("SSK 윈드림 유소년 내야 글러브", "가죽 소가죽 (SSK 표기 「윈드림 전용 가죽」, 전체 천연가죽) 용도 연식", "소가죽"),
            ("섀도우 쉥크 내야 글러브 11.75인치", "소재 : 재패니즈 킵 레더 상품상세설명", "킵"),
            ("타마자와 CHALLENGER FIELD 유소년 내야 글러브", "소재 US 스티어 가죽 웹 I웹 II", "스티어"),
            ("제트 프리미어 레플리카 김택연6", "가죽 TM JAPAN STEER HIDE 색상 블랙/옐로우", "스티어"),
            ("모리모토 유소년 시그니처 포수미트 글러브", "소재 천연가죽 (돈피) 사이즈 및 무게 약 595g", "돈피"),
            ("윌슨 2027 A200 EZ 티볼 유소년 글러브", "소재는 가죽 대신 합성수지 TPO를 썼고, 손아귀 힘을", "합성가죽"),
            ("롤링스 주니어 하이퍼테크 R9 포수 미트", "포지션 포수용 색상 인디고 블루 소재 천연 가죽 원산지 베트남", "천연가죽"),
            # 안감(부속 부위)은 대표 소재로 보지 않는다
            ("테스트 글러브", "소재 소가죽 (안감: 돼지가죽) 색상 블랙", "소가죽"),
            # 문장형 비교문은 소재로 인정하지 않는다
            ("테스트 글러브", "천연 가죽을 사용해 소가죽보다 가벼운 소재입니다", "미표기"),
        ]
        for name, text, expected in cases:
            with self.subTest(name=name, text=text):
                self.assertEqual(self.attrs(name, text)["glove_material"], expected)

    def test_material_all_keys_found_within_window(self):
        # 60자 안에 겹치는 다음 '소재' 키도 lookahead로 찾는다(가죽 ... 소재 ...).
        text = "가죽 질감이 부드럽습니다 아주 긴 설명이 이어집니다 그래도 계속 이어집니다 소재 스티어 가죽 색상 블랙"
        self.assertEqual(self.attrs("테스트 글러브", text)["glove_material"], "스티어")

    def test_tier(self):
        cases = {
            "SSK 프로엣지 어드밴스드 유소년 내야 글러브 AJB3": "상급·프로",
            "SSK Proedge 유소년 내야 글러브 11.25인치": "상급·프로",
            "미즈노 프로 오더 연식모델 한정판 내야 글러브": "상급·프로",
            "윌슨 A2000 유소년 내야글러브 11인치": "상급·프로",
            "제트 프리미어 레플리카 김서현5 투수 올라운드": "상급·프로",
            "SSK 슈퍼프로Z 유소년 올라운드 글러브 11.25인치": "티볼·입문",
            "SSK Win Dream 유소년 내야 글러브 네이비 Size M": "티볼·입문",
            "골드 드림즈 유소년 내야 글러브 11.5인치": "티볼·입문",
            "윌슨 A360 유소년 올라운드 글러브 11.5인치": "티볼·입문",
            "윌슨 A500 유소년 내야 글러브 11인치": "티볼·입문",
            "윌슨 2027 A200 EZ 티볼 유소년 글러브 10인치": "티볼·입문",
            "롤링스 유소년 프로 라이트 내야 글러브 SPL110NA": "유소년·주니어",
            "미즈노 유소년 윌드라이브 무브 올라운드 글러브 35510": "유소년·주니어",
            "롤링스 주니어 하이퍼테크 R9 투수 올라운드 글러브": "유소년·주니어",
            "스톰 2024 운 스페셜 내야 글러브 11.75인치": "미표기",
            "고릴라 지루시 경식 재팬 스티어 내야 글러브": "미표기",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.attrs(name)["glove_tier"], expected)

    def test_grade(self):
        cases = [
            ("SSK 슈퍼프로Z 유소년 올라운드 글러브 ZY0309", "가죽 소가죽 (3등급 가죽) 색 네이비 — 끈 초록", "SSK 3등급"),
            ("SSK 프로엣지 어드밴스드 유소년 내야 글러브 AJB3", "가죽 일본산 Seto Steer(세토 스티어) 가죽 · 1등급 가죽 색 블루", "SSK 1등급"),
            ("SSK 프로엣지 유소년 올라운드 글러브 PJB4", "가죽은 일본산 최고등급 소가죽이고, 웹은", "SSK 최고등급"),
            # 여러 등급이 소개된 등급표는 이 상품의 등급이 아니므로 버린다
            ("골드 드림즈 유소년 내야 글러브 11.5인치", "골드 글러브 등급은 다섯 등급입니다. 리미티드 최고 등급. 로얄 중급 라인. 재팬 스티어 가죽을 씁니다.", ""),
            ("윌슨 2027 A500 유소년 내야 글러브", "소재 천연가죽 (윌슨 표기 Top Grain Leather) 색상 레드", ""),
        ]
        for name, text, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(self.attrs(name, text)["glove_grade"], expected)


if __name__ == "__main__":
    unittest.main()
