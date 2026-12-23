# 문제 1 원인 분석 — 상품 목록이 느리다

코드는 고치지 않았다. 읽은 것: `docs/request-1.md` · `docs/rules-1.md` · `notes/problems.md` · `harness/CONTRACT-1.md` 「문제 기록」.

## 1. 왜 느린가

### 코드를 따라간 순서

1. 주소 `/products/` → `catalog/urls.py:9` → `catalog/views.py:27` `product_list`
2. 뷰: 상품 queryset을 만들 때 관계 데이터를 미리 읽지 않는다(`views.py:29`). 종류를 고르면 종류를 1번 조회하고(`views.py:33`), 종류 필터는 `category_nav`(`views.py:9`)가 1번 조회한다.
3. 템플릿: `templates/catalog/product_list.html`이 행마다 관계 데이터를 부른다.
4. 모델: 부를 때마다 새 쿼리를 낸다(`catalog/models.py`).

| 행마다 나가는 쿼리 | 템플릿 | 모델 | 상품당 |
|---|---|---|---|
| 종류 이름 | `product_list.html:20` `product.category.name` | FK 조회 | 1 |
| 주요 재료 | `:23` `ingredient_names` | `models.py:52` | 1 |
| 재고 합 | `:24` `stock_total` | `models.py:60` | 1 |
| 별점 | `:27` `rating_summary`를 **두 번** 부름 | `models.py:66` | 2 |

### 계산과 잰 숫자 비교

| 화면 | 고정 쿼리 | 코드로 계산 | 잰 값 |
|---|---|---|---|
| 케이크 | 종류 확인 1 + 상품 1 + 종류 필터 1 = 3 | 3 + 5×20 = 103 | 103 |
| 식빵·하드빵 | 3 | 3 + 5×120 = 603 | 603 |
| 전체 | 상품 1 + 종류 필터 1 = 2 | 2 + 5×600 = 3,002 | 3,002 |

세 화면 모두 맞는다. 케이크 화면의 `?sql=1` 패턴도 별점 40 · 종류 20 · 재료 20 · 재고 20으로 맞는다.

시간: 측정 명령 중앙값 1,540.4ms(전체). `notes/problems.md`의 1,654ms와 차이가 있으나 재는 방법이 다르다(추측: 디버그 바 화면 값). 고친 뒤 비교는 측정 명령 값끼리 한다.

## 2. 어떻게 고치나

### 방법 A — 미리 읽고, 모델 속성이 그 값을 쓴다 (추천)

- `views.py`: 종류는 `select_related`, 재료는 가나다순 `Prefetch(to_attr)`, 재고 합 · 별점 합 · 리뷰 수는 `Subquery`
- `models.py`: 속성이 미리 읽은 값이 있으면 쓰고, 없으면 지금처럼 조회한다. 조회 조건(영업 매장, 숨김 제외)도 여기에 둔다.
- 바꾸는 파일 2개: `catalog/models.py` · `catalog/views.py`

### 방법 B — 뷰에서 행의 글자를 만들어 템플릿에 넘긴다

- `views.py`: 미리 읽은 뒤 재료 · 재고 · 별점 글자를 뷰에서 만든다.
- `product_list.html`: 모델 속성 대신 뷰가 만든 값을 읽는다.
- 바꾸는 파일 2개: `catalog/views.py` · `templates/catalog/product_list.html`

### 비교

| 항목 | A | B |
|---|---|---|
| 바꾸는 파일 | 2 | 2 |
| 화면 값 | 그대로 | 그대로(옮겨 적을 때 어긋날 수 있음) |
| 표시 규칙(R3 · R5)의 위치 | 모델 한 곳 | 뷰와 모델 두 곳 |
| 상품 상세에 주는 영향 | 별점 속성을 바꾸므로 확인 필요 | 없음 |

**파일 수는 같다.** A를 추천한다. B는 영향이 좁지만, 반올림 · 재료 줄임 규칙이 두 곳이 되어 목록과 상세의 별점이 갈라질 수 있다.

파일 1개로는 값을 그대로 두고 고칠 수 없다. 뷰만 바꾸면 모델 속성의 `filter` · `aggregate` · `order_by`가 미리 읽은 값을 무시하고 다시 조회한다. 모델만 바꾸면 뷰가 미리 읽지 않는다(기본 manager를 바꾸는 방법은 장바구니 · 주문까지 영향이 간다).

A의 예상 쿼리 수(추측, 구현 전): 종류 목록 4, 전체 3. G1 기준 8 이하.

제외: 페이지 나누기 · 화면 캐시(제약 1 · 2), 재고와 리뷰를 한 쿼리에서 JOIN(합계가 부풀려진다).

## 3. 어디까지 영향이 가나 (방법 A)

### 화면

- 상품 목록 `/products/`, `/products/?category=<slug>`
- 상품 상세 `/products/<slug>/`의 리뷰 별점(`product_detail.html:21`)
- 영향 없음: 홈(`category_nav`는 바꾸지 않음), 장바구니 · 주문, 픽업 예약

### 테스트로 지킬 기능

| 기능 | 번호 |
|---|---|
| 판매 중인 상품만 보인다 | R1 |
| 종류 순서 → 상품명 순서 | R2 |
| 재료 가나다순 3개, 「외 N개」(3개와 4개 경계) | R3 |
| 영업 매장 재고만 더하고 0이면 「품절」 | R4 |
| 숨김 리뷰를 뺀 평균(4.25 → 4.3), 「리뷰 없음」 | R5 |
| 상품명 → 상세 링크 | R6 |
| 재고 · 리뷰 변경이 다음 요청에 보인다 | R7 |
| 상품 상세의 별점 | 새 기능 |
| 종류 필터(선택한 종류만, 없는 종류는 404) | 새 기능 |
| 제목 옆 상품 개수 | 새 기능 |
| 종류 칸의 이름 | 새 기능 |
| 골드 회원의 회원가 칸이 지금 값 그대로 | 새 기능(값의 옳고 그름은 문제 2) |

### 쓰는 곳 검색 결과 — 왜 `views.py`와 `models.py`인가

검색어: `ingredient_names|stock_total|rating_summary|product_list|category_nav`, `product.category|.ingredients|.stocks|.reviews|Product.objects` (테스트 · seed의 데이터 생성 코드는 표에서 뺐다)

| 코드 | 정의 | 쓰는 곳 | 결론 |
|---|---|---|---|
| 목록 상품 조회 | `views.py:29` | `urls.py:9`가 `product_list`를 부름 | 미리 읽기를 여기에 넣는다 → `views.py` 수정 |
| `ingredient_names` | `models.py:52` (쿼리 `:54`) | `product_list.html:23` | `models.py` 수정 |
| `stock_total` | `models.py:60` (쿼리 `:62`) | `product_list.html:24` | `models.py` 수정 |
| `rating_summary` | `models.py:66` (쿼리 `:68`) | `product_list.html:27`, `product_detail.html:21` | `models.py` 수정, 상세 별점 확인 |
| `product.category.name` | FK | `product_list.html:20`, `product_detail.html:8`, `reservations/new.html:15` | 뷰에서 `select_related`. 템플릿 수정 없음 |
| 다른 `Product.objects` | `views.py:18`, `shop_views.py:62,82`, `reservations/views.py:21,32` | 위 속성을 쓰지 않음 | 영향 없음 |
| `category_nav` | `views.py:9` | `views.py:22`(홈), `:37`(목록) | 바꾸지 않음 |

`product_list` 주소를 거는 링크(`base.html:54`, `home.html:11,13`, `order_complete.html:20`, `product_detail.html:5`)는 주소만 쓰므로 영향이 없다.

### 건드리지 않을 파일

`templates/catalog/product_list.html` · `templates/catalog/product_detail.html` · `catalog/shop_views.py` · `catalog/templatetags/member.py` · `catalog/context_processors.py` · `reservations/`
