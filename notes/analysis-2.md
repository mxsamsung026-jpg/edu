# 문제 2 원인 분석 — 골드 회원 금액이 화면마다 다르다

분석만 했다. 앱 코드는 고치지 않았다. 측정값은 `harness/results/2/measure-repro.json`(2026-12-23, 커밋 `71a01f2`, 작업 폴더 변경 있음).

## 결론

골드 회원가를 화면마다 따로 계산한다. 상세 · 목록은 설정의 할인율로 계산해 10원 미만을 버리고, 장바구니는 `0.9`를 직접 적고 10원 단위로 반올림한다.

## 요청이 지나가는 길

| 화면 | 주소 (`catalog/urls.py`) | 뷰 · 함수 | 템플릿 |
|---|---|---|---|
| 목록 | `:9` `products/` | `catalog/views.py` `product_list` | `product_list.html:22` → `catalog/templatetags/member.py:14-18` |
| 상세 | `:10` | `catalog/shop_views.py:14-28` `product_detail` | `product_detail.html:9` |
| 장바구니 | `:12` `cart/` | `shop_views.py:59-75` `cart_view` | `cart.html:13-20` |
| 주문 | `:15` `order/` | `shop_views.py:79-101` `order_create` (단가를 DB에 저장) | — |
| 주문 완료 | `:16` `order/<id>/` | `shop_views.py:104-106` `order_complete` (저장값 표시) | `order_complete.html:12-19` |
| 헤더 배너 | 모든 화면 | `catalog/context_processors.py:6-13` `member` | `base.html:57` → `partials/header_extra.html:11` |

등급은 세션 `member_tier`(`shop_views.py:31-37`), 장바구니는 세션 `cart`에 있다. 서명 쿠키 세션이다(`bakery/settings.py:31`). 설정값은 `bakery/settings.py:69` `{"basic": 0, "gold": 10}`.

## 1. 두 금액이 나오는 계산

정가 4,350원: `catalog/seeding.py:35` (호두 깜빠뉴, `walnut-campagne`).

| 화면 | 코드 | 계산 | 결과 | 측정 |
|---|---|---|---|---|
| 상세 | `shop_views.py:17-19` | 4350 × (100 − 10) // 100 = 3915 → 3915 − 3915 % 10 | 3,910원 | 3,910원 |
| 목록 | `member.py:16-18` | 상세와 같은 식 | 3,910원 | 3,910원 |
| 장바구니 | `shop_views.py:70` | `Decimal(4350 * 0.9)` = 3915 → `quantize(Decimal("1E1"), ROUND_HALF_UP)` = 3920 | 3,920원 | 3,920원 |
| 장바구니 합계 | `shop_views.py:73-74` | 3920 × 2 | 7,840원 | 7,840원 |
| 주문 | `shop_views.py:92-97` | int(4350 × 0.9) // 10 × 10 = 3910, × 2 | 7,820원 | 7,820원 |
| 배너 | `header_extra.html:11` | 글자 「골드 회원 10% 할인」 | 10% | 10% |

- 규칙 P2 값은 3,910원이므로 틀린 쪽은 장바구니다.
- 원인은 반올림(`ROUND_HALF_UP`)이다. `0.9`를 직접 적은 것만으로는 지금 금액이 달라지지 않는다(주문은 `0.9`를 쓰지만 버려서 3,910원). `0.9`는 15%로 바꿀 때 문제가 된다.
- 장바구니는 할인 뒤 금액의 일의 자리가 5 이상인 상품에서 규칙보다 10원 비싸진다.

## 2. 할인율을 15%로 바꾸려면 — 지금 4곳

| # | 파일:줄 | 지금 내용 |
|---|---|---|
| 1 | `bakery/settings.py:69` | `MEMBER_DISCOUNT_RATES` gold 10 (상세 · 목록은 여기만 바꾸면 따라온다) |
| 2 | `catalog/shop_views.py:70` | 장바구니 `product.price * 0.9` |
| 3 | `catalog/shop_views.py:92` | 주문 `product.price * 0.9` |
| 4 | `templates/partials/header_extra.html:11` | 배너 글자 「10%」 |

- 주석 `shop_views.py:69` · `:92`의 「10%」는 동작에 영향이 없어 세지 않았다.
- 측정도 같다: 설정 반영 화면 2/5, 설정 참조 2곳(`shop_views.py:17`, `member.py:16`), 하드코딩 3곳(`shop_views.py:70`, `:92`, `header_extra.html:11`), 15%로 바꿀 곳 4.
- 반올림은 15%에서도 따로 남는다. `0.9`를 `0.85`로만 바꾸면 3697.5 → 3,700원이 되어 규칙 값 3,690원과 다르다.

## 3. 고칠 방법 두 가지

### 방법 A — 새 모듈 `catalog/pricing.py` 한 곳 (추천)

- `pricing.py`: 할인율 읽기(설정 참조는 여기 한 곳)와 회원가 계산. 할인율 0이면 정가 그대로, 아니면 10원 미만 버림.
- `shop_views.py`: 상세 · 장바구니 · 주문이 이 함수를 쓴다. `member.py` 필터도 이 함수를 부른다.
- `context_processors.py`: 할인율을 넘기고, `header_extra.html`이 그 값을 표시한다.

### 방법 B — 지금 있는 `templatetags/member.py`를 공용으로

- `member.py`에 할인율 읽기 함수를 두고 뷰와 context processor가 이 모듈을 가져다 쓴다.

| 항목 | A | B |
|---|---|---|
| 바꾸는 파일 | 5개(새 파일 1) | 4개 |
| 화면 값 | 장바구니 3,920 → 3,910원, 합계 7,840 → 7,820원. 상세 · 목록 · 주문 · 배너 글자는 그대로 | 같다 |
| 예상 측정 | 장바구니 3,910, 반영 5/5, 참조 1, 하드코딩 0, 바꿀 곳 1 | 같다 |
| 제약 2 | 끝자리 규칙이 뷰 · 템플릿 코드 밖에 있다 | 규칙이 템플릿 필터에 남는다(화면 코드로 볼 수 있다 — 해석) |
| 틀리기 쉬운 곳 | 일반 등급(할인율 0)에 10원 버림을 적용해 정가가 깎임, 배너가 설정을 따로 읽어 참조 2곳이 됨 | 같다 + 뷰가 템플릿 태그 모듈에 기댐 |

B가 파일이 1개 적지만, 첫 기준(업무 규칙 · 제약 준수)에서 A가 분명해 A를 추천한다. 예상 측정값은 실행해 보지 않은 예상이다.

## 4. 고치면 어디까지 영향이 가나

`harness/CONTRACT-2.md` 「영향 범위」 표에 적었다. 요약:

- 직접: 목록의 골드 회원가 칸(P2), 상세 회원가 · 정가(P1, P2), 장바구니 단가 · 금액 · 합계(P1~P3), 주문 저장과 주문 완료(P1~P3), 배너 할인율(P4).
- 함께: 상세의 별점 · 재료 · 재고 · 리뷰(같은 함수 `product_detail`), 모든 화면의 등급 선택 · 배너 · 장바구니 개수(`context_processors.py`, `header_extra.html`), 픽업 예약 화면 포함.
- 과거 주문의 저장 금액은 바뀌지 않는다. 모델 · 마이그레이션 변경은 없다.

### 사용처 검색 결과 (`catalog` · `reservations` · `templates` · `bakery` · `harness`)

| 이름 | 정의 | 쓰는 곳 |
|---|---|---|
| `member_price` 필터 | `member.py:14` | `product_list.html:2`(load), `:22` |
| `context_processors.member` | `context_processors.py:6` | `bakery/settings.py:43` (모든 화면) |
| `header_extra.html` | `templates/partials/` | `base.html:57` (모든 화면이 `base.html`을 확장) |
| `product_detail` · `cart_view` · `order_create` | `shop_views.py:14, 59, 79` | `catalog/urls.py:10, 12, 15` |
| `MEMBER_DISCOUNT_RATES` | `bakery/settings.py:69` | `shop_views.py:17`, `member.py:16` |
| `cart_count` · `member_tier_label` | `context_processors.py:10, 12` | `nav_extra.html:1`, `product_list.html:14`, `product_detail.html:9`, `cart.html:5` |

### 건드리지 않을 파일

`bakery/settings.py`(제약 3), `catalog/views.py` · `models.py` · `urls.py`, `templates/base.html`, `templates/catalog/`, `reservations/`, `templates/reservations/`, `harness/*.py`, seed.

### 고칠 때 지킬 것

- `harness/problems/p2_member_price.py:40-42, 65-77`은 `.py`의 `#` 주석만 빼고 센다. docstring이나 템플릿에 「10%」 · `0.9` · `settings.MEMBER_DISCOUNT_RATES`를 적으면 하드코딩 · 참조로 잡힌다.
- 뮤테이션 `extra-literal` · `second-setting-read`(`:162-179`)는 고친 뒤 `shop_views.py` 끝에 코드를 덧붙인다. 「고치기 전」 뮤테이션(`:135-161`)은 지금 코드의 글자를 찾으므로 베이스라인 전에 돌린다.
- `id="member-banner"` · `id="member-price"` 등은 `catalog/tests/pricing_flow.py:47-56`이 읽는다. 바꾸지 않는다(제약 4).
- 일반 등급 테스트에는 일의 자리가 0이 아닌 정가도 넣어야 「정가까지 버림」 실수를 잡는다.

### 지킬 기능 후보 (`notes/keep-2.md`에는 지금 F-PRICING-001 하나만 있다)

- P2 골드 회원가는 10원 미만 버림, 네 화면이 같은 값
- P3 줄 금액 = 단가 × 수량, 합계 = 줄 금액의 합
- P4 배너 할인율 = 실제 할인율
- 새 기능: 골드 회원에게만 목록에 회원가 칸이 보인다(문제 1의 F-PRICING-008이 지킴)
- 새 기능: 회원 등급 선택, 장바구니 개수, 등급 이름 표시
- 새 기능: 상세의 재료 · 매장 재고 · 리뷰(별점은 F-CATALOG-005가 지킴)
