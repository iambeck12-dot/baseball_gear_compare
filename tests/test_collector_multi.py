#!/usr/bin/env python3
"""6개 몰·7개 품목 수집기 골든 테스트.

- 야구랜드(카페24 모바일) 목록/상세 파서
- 야구일번지·야구백화점(메이크샵) 목록/상세 파서
- 7개 품목 관련성 필터(부속품·관리용품 제외)
- 성인용/유소년용 분류, 품목별 세부 속성 추출
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
import collector  # noqa: E402


YAGULAND_LIST = """
<ul>
  <li class="df-prl-item xans-record-" id="anchorBoxId_32114">
    <div class="df-prl-box">
      <div class="df-prl-thumb">
        <span class="df-prl-thumb-soldout displaynone"></span>
        <a class="df-prl-thumb-link" href="/product/detail.html?product_no=32114&cate_no=1086&display_group=1">
          <img alt="" class="thumb" src="//m.yaguland.com/web/product/medium/202612/a.jpg"/>
        </a>
        <span class="df-prl-discountrate">
          <span class="df-prl-data-custom displaynone">646,000</span>
          <span class="df-prl-data-price displaynone">499,130</span>
        </span>
      </div>
      <div class="df-prl-desc">
        <a class="df-prl-name" href="/product/detail.html?product_no=32114&cate_no=1086&display_group=1">러펠스 유소년 어린이용 야구 배트 블랙</a>
        <ul>
          <li class="df-prl-listitem-cell product_custom"><span>646,000원</span></li>
          <li class="df-prl-listitem-cell product_price"><span>499,130원</span></li>
        </ul>
      </div>
    </div>
  </li>
  <li class="df-prl-item">
    <a class="df-prl-name" href="/product/detail.html?product_no=99999">품절 테스트 상품</a>
    <div class="df-prl-thumb"><span class="df-prl-thumb-soldout"></span></div>
    <div class="product_price"><span>10,000원</span></div>
  </li>
</ul>
"""

YAGULAND_DETAIL = """
<html><body>
<div class="xans-product-detail">
  <table class="info">
    <tr><th>상품명</th><td>뉴발란스 3000v8 M30008P7 일체형 징스파이크 (레드)</td></tr>
    <tr><th>판매가</th><td>169,000원</td></tr>
    <tr><th>배송비</th><td>무료</td></tr>
  </table>
  <select name="option1" class="ProductOption0">
    <option value="*">- [필수] 옵션을 선택해 주세요 -</option>
    <option value="250">250</option>
    <option value="255">255</option>
    <option value="260" disabled="disabled">260</option>
  </select>
  <div class="xans-element- xans-product xans-product-addproduct productSet">
    <h2 class="df-lang-title-addproduct">추가구성상품</h2>
    <p>야구화 바르는 아대 작업 15,000원</p>
  </div>
  <span class="df-prd-action-item df-prd-action-item_soldout displaynone">품절</span>
</div>
</body></html>
"""

YAGUNO1_LIST = """
<div class="item-wrap">
  <div class="item-cont">
    <dl class="item-list">
      <dt class="thumb"><a href="/shop/shopdetail.html?branduid=10435800&xcode=023&mcode=004&type=X">
        <img class="MS_prod_img_m" src="/shopimages/HANSINPLUS/0230040000432.jpg"/></a></dt>
      <dd class="prd-info"><ul>
        <li class="prd-brand"><b>SSK</b></li>
        <li class="prd-name"><a href="/shop/shopdetail.html?branduid=10435800&xcode=023&mcode=004&type=X">SSK 사사키 프로엣지 리그업 2.0 블랙 쇠징 야구화 ESF3262RLA</a></li>
        <li class="prd-price"><p class="price-info"><strike>196,000</strike><br><span class="won">￦</span><span class="price">176,000</span></p></li>
      </ul></dd>
    </dl>
  </div>
</div>
"""

YAGUNO1_DETAIL = """
<html><body>
<div class="goods_info">
  브랜드
  SSK
  소비자가격
  196,000원
  판매가격
  176,000원
  배송비
  총 결제금액이 50,000원 미만시 배송비 3,000원이 청구됩니다.
  5만원이상 구매시 무료배송 (일부제품제외)
</div>
<select class="basic_option">
  <option value="">옵션 선택</option>
  <option value="0" title="255" sto_state="SALE" price="0">255</option>
  <option value="1" title="260" sto_state="SOLD" price="0">260</option>
</select>
<select class="addition_option">
  <option value="">옵션 선택</option>
  <option value="0" title="한쪽작업" price="20000">한쪽작업(+20,000)</option>
  <option value="1" title="신발주머니" price="2000">신발주머니(+2,000)</option>
</select>
</body></html>
"""

BASEBALLDS_LIST = """
<table><tr><td>
  <div class="box">
    <div class="thumb salebox">
      <a href="/shop/shopdetail.html?branduid=1748056&xcode=003&mcode=004&scode=007&type=X">
        <img class="MS_prod_img_m" src="/shopimages/linn7095/0030040006402.png"/></a>
      <input name="product_price" type="hidden" value="148000"/>
    </div>
    <ul class="info">
      <li class="dsc">[SSK] 사사키 PROEDGE GroundMaster 인조잔디화 ESF5260A</li>
      <li class="brand">사사키</li>
      <li class="price">148,000 <span>원</span></li>
    </ul>
  </div>
</td></tr></table>
"""

BASEBALLDS_DETAIL = """
<html><body>
<div class="goods_info">
  판매가격
  148,000원
  적립금
  1%
</div>
<select id="MK_p_s_0">
  <option value="">--옵션 선택--</option>
  <option value="0" price="148000" opt_price="0" opt_title="250">250</option>
  <option value="1" price="148000" opt_price="0" opt_title="255">255</option>
</select>
<select id="MK_p_s_1">
  <option value="">--옵션 선택--</option>
  <option value="0" price="148000" opt_price="0" opt_title="선택안함">선택안함</option>
  <option value="1" price="148000" opt_price="15000" opt_title="오른발작업">오른발작업 (+15,000원)</option>
</select>
</body></html>
"""


class NewMallParserTests(unittest.TestCase):
    def test_yaguland_list(self):
        rows = collector.parse_yaguland_search(YAGULAND_LIST, "yaguland", collector.MALLS["yaguland"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["goods_no"], "32114")
        self.assertEqual(rows[0]["name"], "러펠스 유소년 어린이용 야구 배트 블랙")
        self.assertEqual(rows[0]["list_price"], 499130)
        self.assertEqual(rows[0]["list_price_orig"], 646000)
        self.assertTrue(rows[0]["url"].startswith("https://m.yaguland.com/product/detail.html?product_no=32114"))
        self.assertTrue(rows[0]["image"].startswith("https://m.yaguland.com/web/product/medium/"))
        self.assertFalse(rows[0]["sold_out"])
        self.assertTrue(rows[1]["sold_out"])
        self.assertIsNone(rows[0]["popular_rank"])  # 야구랜드는 판매인기순 정렬 미지원

    def test_yaguland_detail(self):
        d = collector.parse_yaguland_detail(YAGULAND_DETAIL)
        self.assertEqual(d["price"], 169000)
        self.assertEqual(d["shipping_fee"], 0)
        self.assertEqual(d["options"], ["250", "255"])
        self.assertEqual(d["soldout_options"], ["260"])
        self.assertTrue(d["has_option_surcharge"])
        self.assertEqual(d["option_surcharge_min"], 15000)
        self.assertFalse(d["sold_out"])

    def test_yaguland_discount_price_and_shipping_threshold(self):
        html = """
        <html><body>
        <div class="xans-product-detail">
          <table>
            <tr><th>소비자가</th><td>199,000원</td></tr>
            <tr><th>판매가</th><td>179,000원</td></tr>
            <tr><th>할인판매가</th><td>169,000원</td></tr>
            <tr><th>배송비</th><td>3,000원 (50,000원 이상 구매 시 무료)</td></tr>
          </table>
          <select name="option1" class="ProductOption0"><option value="250">250</option></select>
        </div>
        </body></html>
        """
        d = collector.parse_yaguland_detail(html)
        self.assertEqual(d["price"], 169000)
        self.assertEqual(d["list_price"], 199000)
        # 169,000원 ≥ 50,000원(무료배송 기준) → 이 상품의 배송비는 0원(기본 배송비 3,000원)
        self.assertEqual(d["shipping_fee"], 0)
        self.assertEqual(d["shipping_base_fee"], 3000)
        self.assertEqual(d["free_threshold"], 50000)
        self.assertEqual(d["shipping_note"], "50,000원 이상 무료배송")
        # 기준 미만 상품은 기본 배송비 3,000원
        low = html.replace("169,000원", "29,000원").replace("179,000원", "49,000원").replace("199,000원", "59,000원")
        d_low = collector.parse_yaguland_detail(low)
        self.assertEqual(d_low["price"], 29000)
        self.assertEqual(d_low["shipping_fee"], 3000)
        self.assertEqual(d_low["shipping_note"], "기본 3,000원 · 50,000원 이상 무료배송")

    def test_yaguno1_list_and_detail(self):
        rows = collector.parse_makeshop_search(YAGUNO1_LIST, "yaguno1", collector.MALLS["yaguno1"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["goods_no"], "10435800")
        self.assertEqual(rows[0]["list_price"], 176000)
        self.assertEqual(rows[0]["list_price_orig"], 196000)
        self.assertEqual(rows[0]["list_brand"], "SSK")
        self.assertTrue(rows[0]["url"].startswith("https://www.yaguno1.com/shop/shopdetail.html"))
        d = collector.parse_yaguno1_detail(YAGUNO1_DETAIL)
        self.assertEqual(d["price"], 176000)
        self.assertEqual(d["list_price"], 196000)
        self.assertEqual(d["brand"], "SSK")
        self.assertEqual(d["shipping_fee"], 3000)
        self.assertEqual(d["shipping_base_fee"], 3000)
        self.assertEqual(d["free_threshold"], 50000)
        self.assertEqual(d["options"], ["255"])
        self.assertEqual(d["soldout_options"], ["260"])
        self.assertEqual(d["option_surcharge_min"], 2000)

    def test_baseballds_list_and_detail(self):
        rows = collector.parse_makeshop_search(BASEBALLDS_LIST, "baseballds", collector.MALLS["baseballds"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["goods_no"], "1748056")
        self.assertEqual(rows[0]["list_price"], 148000)
        self.assertEqual(rows[0]["list_brand"], "사사키")
        d = collector.parse_baseballds_detail(BASEBALLDS_DETAIL)
        self.assertEqual(d["price"], 148000)
        self.assertEqual(d["options"], ["250", "255"])
        self.assertEqual(d["option_surcharge_min"], 15000)
        # 배송비는 페이지에 없으므로 0원으로 속이지 않고 '미확인'으로 기록
        self.assertTrue(d["shipping_unknown"])
        self.assertIn("배송비 미표시", d["shipping_note"])


class RelevanceTests(unittest.TestCase):
    def test_mall_configs(self):
        self.assertEqual(len(collector.MALLS), 15)
        self.assertEqual([c["key"] for c in collector.CATEGORIES],
                         ["shoes", "gloves", "glove", "bat", "helmet", "protector", "etc"])
        self.assertEqual(collector.EXCLUDED_MALLS[0]["name"], "야수베이스볼")
        types = {m["type"] for m in collector.MALLS.values()}
        self.assertEqual(types, {"godomall", "cafe24_mobile", "cafe24_category", "makeshop",
                                 "firstmall", "wilson", "unavailable"})
        # 공식몰 배지 대상: 윌슨·미즈노(미즈노는 온라인 야구 상품 없음으로 건너뜀)
        official = sorted(k for k, m in collector.MALLS.items() if m.get("official"))
        self.assertEqual(official, ["mizuno", "wilson"])
        self.assertEqual(collector.MALLS["mizuno"]["type"], "unavailable")
        self.assertIn("야구", collector.MALLS["mizuno"]["skip_reason"])

    def test_relevance_new_categories(self):
        cases = [
            ("bat", "STORM 고반발 프리미엄 알로이 야구배트", True),
            ("bat", "골드이스트 스나이퍼 야구 배트그립", False),
            ("bat", "야구 배트 케이스 가방", False),
            ("helmet", "골드 2026 G-SHIELD 프로 검투사 각도 조절형 외귀 타자헬멧", True),
            ("helmet", "이지스 시스템 야구헬멧 교체형패드 이너패드", False),
            ("helmet", "모리모토 검투사 페이스 가드", False),
            ("protector", "벨가드 야구 암가드 팔꿈치 보호대", True),
            ("protector", "이보쉴드 X-SRZ 2.0 야구 타자 풋가드 정강이보호대", True),
            ("protector", "검투사 보호대 패드", False),
            ("protector", "포수 마스크", False),
            ("etc", "제트 백팩 BAK-494 (블랙)", True),
            ("etc", "미즈노 야구 양말 장목 스타킹", True),
            ("etc", "미즈노 배트가방 10개입", True),
            ("etc", "제트 로진 ZOP-20", False),
            ("gloves", "스타디움샵 배팅 장갑 최고급 건조기 거치대", False),
            ("gloves", "스포스피릿 야구 배팅장갑 PRO 선수지급용", True),
            ("gloves", "선물포장 가능 프리미엄 배팅장갑", True),
            # Claude 리뷰 지적: 짧은 제외어('링','그립','안면','이너')가 정상 상품을 빼지 않아야 한다
            ("bat", "롤링스 2026 나무 배트 RAWLINGS", True),
            ("bat", "알루미늄 배트 (그립감 좋은 모델)", True),
            ("bat", "배트 그립 테이프", False),
            ("helmet", "안면보호 검투사 헬멧", True),
            ("helmet", "골드 검투사 헬멧 이너패드", False),
            ("etc", "글러브·헬멧 수납 방수 장비가방", True),
            ("etc", "미즈노 배트가방 10개입", True),
        ]
        for cat, name, expected in cases:
            with self.subTest(cat=cat, name=name):
                self.assertEqual(collector.is_relevant(name, cat), expected)


class AgeAndAttrTests(unittest.TestCase):
    def test_age_group(self):
        self.assertEqual(collector.extract_age_group("윌슨 2027 유소년 A200 EZ 티볼 글러브", "glove"), "유소년")
        self.assertEqual(collector.extract_age_group("롤링스 주니어 하이퍼테크 R9 투수 글러브", "glove"), "유소년")
        self.assertEqual(collector.extract_age_group("SSK 프로엣지 유소년 내야 글러브", "glove",
                                                      attrs={"glove_tier": "상급·프로"}), "유소년")
        self.assertEqual(collector.extract_age_group("고릴라 지루시 경식 재팬 스티어 내야 글러브", "glove"), "성인")
        # 야구화: 옵션 사이즈가 모두 235mm 이하이면 유소년, 성인 사이즈가 섞이면 성인
        self.assertEqual(collector.extract_age_group("강스스튜디오 STEP 인조잔디화", "shoes", ["215", "220", "225"]), "유소년")
        self.assertEqual(collector.extract_age_group("모리모토 파이널 에디션2 야구화", "shoes",
                                                      [str(x) for x in range(220, 295, 5)]), "성인")
        self.assertEqual(collector.extract_age_group("모리모토 인조잔디화 성인 유소년", "shoes",
                                                      ["라이트1/블루/200", "라이트1/블루/290"]), "성인")
        # 배팅장갑: 유소년 사이즈(YL/YM)만 있으면 유소년
        self.assertEqual(collector.extract_age_group("마루치 배팅장갑 F5", "gloves", ["YM", "YL"]), "유소년")
        self.assertEqual(collector.extract_age_group("아곤 배팅장갑 고트스킨", "gloves", ["2XS", "XS", "S", "M"]), "성인")
        self.assertEqual(collector.extract_age_group("이스턴 알로이배트 유소년", "bat"), "유소년")
        self.assertEqual(collector.extract_age_group("러펠스 스피어 울트라 알로이 야구배트", "bat"), "성인")
        # '켄 그리피 주니어'는 모델명이지 유소년 표기가 아니다
        self.assertEqual(collector.extract_age_group("롤링스 켄 그리피 주니어 우드 배트", "bat"), "성인")
        # 야구화 사이즈가 1개만 잡히면(색상코드 오인 방지) 유소년으로 단정하지 않는다
        self.assertEqual(collector.extract_age_group("테스트 야구화", "shoes", ["210"]), "성인")
        self.assertEqual(collector.extract_age_group("테스트 야구화", "shoes", ["210", "215", "220", "225"]), "유소년")
        self.assertEqual(collector.extract_age_group("테스트 야구화", "shoes", ["210", "215", "225", "290"]), "성인")

    def test_category_attrs(self):
        self.assertEqual(collector.extract_shoes_attrs("아디다스 아이콘 7 TPU 포인트화")["shoes_type"], "포인트화")
        self.assertEqual(collector.extract_shoes_attrs("뉴발란스 징스파이크 일체형 야구화")["shoes_type"], "징스파이크")
        self.assertEqual(collector.extract_shoes_attrs("미즈노 인조잔디화 야구화")["shoes_type"], "인조잔디화")
        self.assertEqual(collector.extract_bat_attrs("STORM 알로이 야구배트")["bat_type"], "알루미늄")
        self.assertEqual(collector.extract_bat_attrs("미즈노 프로 노크배트 우드")["bat_type"], "펑고·노크")
        self.assertEqual(collector.extract_helmet_attrs("골드 G쉴드 배팅헬멧 양귀 검투사")["helmet_type"], "검투사형")
        self.assertEqual(collector.extract_helmet_attrs("엑스필더 무광 외귀 헬멧")["helmet_type"], "외귀형")
        self.assertEqual(collector.extract_protector_attrs("나이키 암가드 팔꿈치 보호대")["protector_part"], "팔꿈치·암가드")
        self.assertEqual(collector.extract_protector_attrs("이보쉴드 정강이보호대 풋가드")["protector_part"], "정강이·다리")
        self.assertEqual(collector.extract_batglove_attrs("골드 로얄 양피 배팅장갑")["batglove_material"], "천연가죽")
        self.assertEqual(collector.extract_etc_attrs("제트 백팩")["etc_kind"], "가방")
        self.assertEqual(collector.extract_etc_attrs("미즈노 야구 양말")["etc_kind"], "양말")


if __name__ == "__main__":
    unittest.main()
