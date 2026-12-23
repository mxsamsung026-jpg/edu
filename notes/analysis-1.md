# 문제 1 원인 분석 — 상품 목록이 느리다

분석만 했다. 앱 코드는 고치지 않았다. 측정값은 `harness/results/1/measure-repro.json`(2026-12-23, 커밋 `start`).

## 결론

목록의 상품 한 줄마다 DB 쿼리를 5개씩 따로 보낸다(N+1 쿼리). 코드로 계산한 쿼리 수가 잰 숫자 103 · 603 · 3,002와 맞는다.

## 요청이 지나가는 길

1. 주소: `bakery/urls.py:4` → `catalog/urls.py:9` `products/`
2. 뷰: `catalog/views.py:27-40` `product_list`
   - `:29` 상품 queryset. `select_related` · `prefetch_related`가 없다. `order_by`의 `category__display_order`는 정렬용 JOIN일 뿐 종류 객체를 담아 오지 않는다.
   - `:33` 종류를 골랐을 때만 종류 1건 조회
   - `:37` `category_nav()` — 종류별 상품 수, 쿼리 1번
3. 템플릿: `templates/catalog/product_list.html:17-28` 상품마다 반복
4. 모델: `catalog/models.py:51-72` 속성 3개가 부를 때마다 쿼리를 보낸다

## 1. 왜 느린가 — 쿼리 수 계산

상품 한 줄:

| 템플릿 줄 | 부르는 것 | 코드 | 쿼리 |
|---|---|---|---|
| `product_list.html:20` | `product.category.name` | 외래키를 처음 읽을 때 조회 | 1 |
| `product_list.html:23` | `product.ingredient_names` | `models.py:54` | 1 |
| `product_list.html:24` | `product.stock_total` | `models.py:62` (`{% with %}`라 한 번) | 1 |
| `product_list.html:27` (class) | `product.rating_summary` | `models.py:68` | 1 |
| `product_list.html:27` (글자) | `product.rating_summary` 다시 | `models.py:68` (결과를 담아 두지 않는다) | 1 |
| 합계 | | | **5** |

화면마다 한 번: 상품 목록 1 + 종류 필터 1 + (종류를 골랐을 때) 종류 조회 1.
`{{ products|length }}`(`:5`)와 반복문(`:17`)은 같은 결과를 함께 쓴다. 세션은 서명 쿠키라 쿼리가 없다(`bakery/settings.py:31`).

| 화면 | 식 | 계산 | 측정 |
|---|---|---|---|
| 케이크 | 5 × 20 + 3 | 103 | 103 |
| 식빵·하드빵 | 5 × 120 + 3 | 603 | 603 |
| 전체 | 5 × 600 + 2 | 3,002 | 3,002 |

실행 중인 서버의 `?category=cake&sql=1`로 패턴도 대조했다: 리뷰 40 · 종류(id) 20 · 재료 20 · 재고 20 · 종류(slug) 1 · 그 밖 1 + 1 = 103.

시간(참고): 상품 1개당 약 3.9~4.1ms로 세 목록이 비슷하다. 시간을 쿼리와 화면 그리기로 나누어 재지는 않았으므로, 시간 대부분이 쿼리 때문이라는 것은 **추측**이다.

## 2. 어떻게 고칠까

### 방법 A — 한꺼번에 미리 읽고, 계산은 지금처럼 Python에서 (추천)

- `catalog/views.py`: `select_related("category")` + `prefetch_related(...)`로 재료(이름순), 영업 매장 재고, 숨김 아닌 리뷰를 상품 전체분씩 한 번에 읽는다.
- `catalog/models.py`: 속성 3개가 미리 읽은 값이 있으면 그것으로 계산하고, 없으면(상품 상세) 지금처럼 조회한다.
- 예상 쿼리: 상품 1 + 재료 1 + 재고 1 + 리뷰 1 + 필터 1 = **전체 5개, 종류 선택 6개** (검증 기준 G1의 8개 이하).

### 방법 B — DB에서 합계를 계산해 상품에 붙이기

- `catalog/views.py`: `select_related("category")` + 재고 합 · 리뷰 별점 합 · 리뷰 수를 서브쿼리 `annotate`로 붙이고, 재료만 prefetch.
- `catalog/models.py`: 속성이 붙은 값을 읽는다.
- 예상 쿼리: 전체 3개, 종류 선택 4개.

### 비교

| 항목 | A | B |
|---|---|---|
| 바꾸는 파일 | 2개(`views.py`, `models.py`) | 2개(같은 파일) |
| 화면 값 | 계산식 그대로 | 반올림은 Python 그대로, 합계 계산이 SQL로 옮겨 간다 |
| 쿼리 수 | 5~6 | 3~4 |
| 틀리기 쉬운 곳 | 재료 정렬 · 휴업 매장 · 숨김 리뷰 조건을 prefetch에서 빠뜨림 | 재고와 리뷰를 JOIN으로 함께 합치면 합계가 부풀려짐 |
| 메모리 | 재고 · 리뷰 행을 모두 읽는다(재고 2,792행, 리뷰 2,093행 규모) | 더 적다 |

**파일 수는 같아서 그것으로는 갈리지 않는다.** A를 추천하는 이유는 화면 값을 만드는 계산식을 그대로 두기 때문이다. B는 쿼리가 2개 적지만 합계 방식을 새로 써야 한다.

두 방법 모두 템플릿은 바꾸지 않는다. 뷰 한 파일만 고쳐서는 안 된다: 속성이 부를 때마다 새로 조회하므로 `models.py`도 바꿔야 한다. `select_related("category")`만 넣으면 상품당 5개가 4개가 될 뿐이다.

제외: 화면 캐시(제약 2 · R7 위반), 페이지 나누기(제약 1 위반).

### 고칠 때 지킬 것

`harness/mutate.py`는 `catalog/models.py`에서 `store__is_open=True` · `ROUND_HALF_UP` · `if len(names) <= 3:` 글자를 찾아 버그를 넣는다(`harness/problems/p1_product_list.py:104-151`). 없으면 그 뮤테이션은 실패하고, 첫 번째 한 곳만 바꾼다. 그래서 이 조건들은 `models.py`에 **한 번씩만** 둔다(영업 매장 재고 조건은 미리 읽기와 상세용 조회가 함께 쓰는 함수 하나로).

## 3. 고치면 어디까지 영향이 가나

| 바꿀 코드 | 영향을 받는 기능 | 쓰는 곳 |
|---|---|---|
| `views.py:product_list` | 목록 전체: R1 · R2 · R6, 종류 선택, 종류별 상품 수 · 전체 개수, 골드 회원가 칸 | `catalog/urls.py:9` |
| `models.py:ingredient_names` | 목록의 주요 재료(R3) | `product_list.html:23` |
| `models.py:stock_total` | 목록의 재고 · 품절(R4, R7) | `product_list.html:24` |
| `models.py:rating_summary` | 목록의 평균 별점(R5, R7), **상품 상세의 리뷰 제목 옆 별점**(R5, R7) | `product_list.html:27`, `product_detail.html:21` |

- 함께 바뀌는 다른 화면은 **상품 상세** 하나다. 상세의 재료 · 재고는 `shop_views.py:24-25`에서 따로 조회하므로 영향이 없다.
- 영향 없음: 홈(`category_nav`는 바꾸지 않는다), 장바구니 · 주문, 픽업 예약(`reservations/`는 세 속성을 쓰지 않는다). 모델 필드를 바꾸지 않아 마이그레이션은 없다.

### 사용처 검색 결과

범위: `catalog` · `reservations` · `templates` · `bakery` · `harness`의 `.py` · `.html` (`.venv` 제외)

| 검색한 이름 | 정의 | 실행 중에 쓰는 곳 |
|---|---|---|
| `ingredient_names` | `catalog/models.py:52` | `product_list.html:23` |
| `stock_total` | `catalog/models.py:60` | `product_list.html:24` |
| `rating_summary` | `catalog/models.py:66` | `product_list.html:27`(두 번), `product_detail.html:21` |
| `views.product_list` | `catalog/views.py:27` | `catalog/urls.py:9` |
| `category_nav` (바꾸지 않음) | `catalog/views.py:9` | `views.py:22`(홈), `views.py:37`(목록) |

- `{% url 'catalog:product_list' %}`는 `base.html:54`, `home.html:11,13`, `product_detail.html:5`, `order_complete.html:20`, 목록 자신(`:7,9`)에도 있다. 목록으로 가는 링크일 뿐이고 주소를 바꾸지 않으므로 영향이 없다.
- `harness/`에 나오는 파일 · 함수 이름은 검사 도구의 목록과 뮤테이션 정의다. 화면을 만드는 사용처는 아니다.

### 건드리지 않을 파일

`templates/`, `catalog/shop_views.py`(골드 금액 차이는 문제 2), `catalog/context_processors.py`, `catalog/templatetags/`, `reservations/`, `bakery/`, `harness/*.py`, seed.

### 지킬 기능 후보 (`notes/keep-1.md`에 지금은 「품절」 하나만 있다)

- R1 판매 중지 상품은 안 보인다
- R2 종류 순서, 같은 종류 안에서 가나다순
- R3 재료 3개까지 + 「외 N개」
- R4 영업 매장 재고만 더한다
- R5 숨김 리뷰를 뺀 별점과 리뷰 수 (목록 · 상세 둘 다)
- R6 상품명 → 상세 화면
- R7 재고 · 리뷰 변경이 다음 요청에 보인다
- 새 기능: 종류를 고르면 그 종류만 보이고 개수가 맞는다
- 새 기능: 골드 회원이면 회원가 칸이 지금과 같게 보인다
