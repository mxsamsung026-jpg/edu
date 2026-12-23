# 문제 3 원인 분석 — 받으면 안 되는 픽업 예약이 들어온다

분석만 했다. 앱 코드는 고치지 않았다. 측정값은 `harness/results/3/measure-repro.json`(2026-12-23, 커밋 `71a01f2`)이고, 분석 때 다시 잰 값(`--label analysis-check`)도 같다(규칙과 같은 경우 2/5).

## 결론

**서로 다른 원인 두 개**다. 둘 다 `reservations/views.py:reservation_new`의 판단 코드에 있다.

1. 휴무 요일: `strftime("%w")`(0=일요일)를 `closed_weekday`(0=월요일)와 비교한다(`views.py:51`).
2. 하루 한도: 「이미 예약」을 `pickup_at=pickup_at`, 곧 날짜와 시각이 모두 같은 예약으로만 더한다(`views.py:66`).

## 요청이 지나가는 길

1. 주소: `bakery/urls.py:5` `reservations/` → `reservations/urls.py:8` `new/`
2. 뷰: `reservations/views.py:18` `reservation_new`
   - `:30-39` 입력 해석
   - `:41-43` 지금 시각, 픽업 일시(서울 시각), 매장 픽업 설정
   - `:47-52` 수량 → 날짜 범위 → 휴무
   - `:54-61` 영업시간 → 2시간
   - `:63-70` 한도
   - `:78-83` 예약 1건, 알림 1건 저장
3. 템플릿: 거절 `templates/reservations/new.html:5`, 완료 `done.html:5`, 현황 표 `_status.html`(`new.html:23` · `done.html:11`)
4. 모델 · 설정: `reservations/models.py:8-44`, `bakery/settings.py:72-76`, 시간대 `settings.py:59-61`(`Asia/Seoul`, `USE_TZ=True`)
5. 현황 표 계산: `reservations/status.py:15-40` (판단에는 쓰지 않는다)

## 1. 원인 ① 휴무 요일

`views.py:51`: `int(pickup_date.strftime("%w")) == setting.closed_weekday`

- `%w`는 0=일 … 6=토다.
- `closed_weekday`는 0=월 … 6=일이다(`models.py:14`). 본점은 0(`seeding.py:13`).
- 안내의 요일 글자는 `WEEKDAYS[setting.closed_weekday]`(`views.py:15,52`)라 어느 날이 걸리든 「월」로 나온다.

| 픽업 | `%w` | `== 0` | 지금 결과 | 규칙 | `weekday()` |
|---|---|---|---|---|---|
| 12-07(월) 11:00 | 1 | 아니오 | 뒤 검사를 통과해 「예약 완료」 | 휴무 거절 | 0 |
| 12-06(일) 11:00 | 0 | 예 | 「선택한 날(월요일)은 본점 휴무일입니다.」 | 예약 완료 | 6 |

`%w`는 `(weekday()+1) % 7`이라, 모든 매장에서 설정한 휴무일의 **하루 전 요일**이 거절된다. 설정값으로 계산하면 강남점(6=일)은 토요일, 판교점(1=화)은 월요일, 일산점(2=수)은 화요일이 걸린다(코드 계산이며 화면으로 해 보지는 않았다).

같은 화면의 다른 두 곳은 0=월 기준을 바르게 쓴다: 매장 선택의 휴무 표시(`models.py:18`), 현황 표의 요일(`status.py:30`, `weekday()`).

## 2. 원인 ② 하루 한도

`views.py:65-69`:

    already = Reservation.objects.filter(store=store, product=product, pickup_at=pickup_at)…Sum("quantity") or 0
    if already + quantity > daily_limit:

한도 12는 `DailyCapacity`(`views.py:63-64`, `seeding.py:23` 본점 호두 깜빠뉴)에서 바르게 읽는다.

| 순서 | 이번 예약 | `already` | 판단 | 그날 합계 |
|---|---|---|---|---|
| 1 | 12-02 11:00, 10개 | 0 | 10 ≤ 12 접수 | 10 |
| 2 | 12-02 12:00, 10개 | 0 (11:00 예약은 `pickup_at`이 다르다) | 10 ≤ 12 접수 | **20** |
| 참고(측정) | 12-02 12:00, 3개 (11:00에 10개) | 0 | 3 ≤ 12 접수 | 13 (규칙: 「남은 수량 2개」 거절) |

- 시각마다 12개까지 따로 받으므로 그날 합계에는 사실상 위 끝이 없다.
- 같은 시각에 몰리면 막는다. 그래서 「같은 시각」 시험만으로는 드러나지 않는다.
- 현황 표는 서울 날짜로 묶어 더하므로(`status.py:25-26`) 합계 20 > 12, 「한도 초과」가 보인다(`status.py:39`, `_status.html:12`).
- 측정의 「딱 채움(10+2)」과 「다른 날」이 지금도 맞는 것은 `already=0`이어도 결과가 같기 때문이다.

## 3. 한 원인인가, 서로 다른 원인인가

**서로 다른 원인**이다.

- 코드 줄이 다르다(`:51` / `:66`).
- 쓰는 데이터가 다르다(날짜의 요일 번호 ↔ `closed_weekday` / 저장된 예약의 `pickup_at`).
- `:51`만 고쳐도 `already`는 그대로 시각별이라 20개가 받아진다.
- `:66`만 고쳐도 `%w` 비교는 그대로라 월요일 접수, 일요일 거절이 남는다.
- 겹치는 것은 순서뿐이다. 휴무 판단을 통과해야 한도 판단에 온다(`:51` → `:53` else).

## 4. 고칠 방법

### 방법 A — 뷰의 두 줄만 바로잡기 (추천)

- `:51` → `pickup_date.weekday() == setting.closed_weekday`
- `:66` → `pickup_at=pickup_at` 대신 `pickup_at__date=pickup_date` (`USE_TZ=True`라 서울 시각의 날짜로 비교한다)

### 방법 B — 판단을 모델 · 현황 코드와 함께 쓰는 함수로 옮기기

- `models.py`에 `PickupSetting.is_closed_on(날짜)`, `status.py`에 「그날 매장 · 상품 합계」 함수를 두고 뷰가 부른다. 날짜 범위는 서울 0시 ~ 다음 날 0시로 거른다.

| 항목 | A | B |
|---|---|---|
| 바꾸는 파일 | 1 (`views.py`) | 3 (`views.py`, `models.py`, `status.py`) |
| 화면 값 | 휴무 · 한도 판단만 바뀐다 | 같다. 다만 현황 표 코드도 손대 값이 달라질 위험이 있다 |
| 예상 측정 | 규칙과 같은 경우 5/5 (실행 전 예상) | 5/5 (실행 전 예상) |
| 틀리기 쉬운 곳 | UTC 날짜(`pickup_at.date()`를 저장값 기준으로 쓰기)로 세면 08시대 예약이 전날로 간다 | 범위의 끝 경계, 현황 표 회귀 |

A를 추천한다. 업무 규칙과 제약 1~3을 지키는 것은 둘 다 같고, 바꾸는 파일 수와 값이 달라질 위험이 A가 작다.

### 고칠 때 지킬 것

- `harness/mutate.py`는 `views.py`에서 아래 글자를 찾아 버그를 넣는다(`harness/problems/p3_pickup.py:94-124`). 그대로 둔다.
  - `elif pickup_at < now + datetime.timedelta(hours=settings.RESERVATION_LEAD_HOURS):`
  - `pickup_time > last_pickup`
  - `pickup_date > now.date() + datetime.timedelta(days=settings.RESERVATION_MAX_DAYS)`
  - `quantity > settings.RESERVATION_MAX_QUANTITY`
  - `if already + quantity > daily_limit:`
  - `Notification.objects.create(`
- 확인 순서(제약 1), 안내 문구와 숫자(제약 3), 저장 코드(제약 2)는 바꾸지 않는다.
- 테스트(제안): 한도에 08:00대와 낮 시각을 섞은 예약을 넣으면 UTC 날짜로 세는 실수가 잡힌다.

## 5. 범위와 영향

| 바꿀 코드 | 영향을 받는 기능 | 쓰는 곳 |
|---|---|---|
| `views.py:reservation_new` 휴무 판단 | C1, OK, RP2 · RP3 · RP6(휴무 판단 뒤에 확인), PRIO | `reservations/urls.py:8`, `new.html:6` |
| `views.py:reservation_new` 한도 합계 | C2, RP6, OK, PRIO | 같음, `views.py:63-70` |
| 위 두 판단 | 「예약 현황」 표에 쌓이는 합계 · 「한도 초과」(새 기능, 코드는 그대로) | `views.py:26,38,74,84` → `status.py:15-40` |

사용처 검색(`.py` · `.html`): `reservation_new`는 `urls.py:8`만 실행에 쓴다(`status.py:3`은 설명). `reservations:new` 링크는 `partials/nav_extra.html:2`, `done.html:10`(주소를 바꾸지 않아 영향 없음). 테스트 · 측정 도구는 `/reservations/new/`에 POST한다(`flow.py:47-49`, `p3_pickup.py:60`).

- 수정 파일: `reservations/views.py`
- 건드리지 않을 파일: `reservations/models.py` · `status.py` · `urls.py` · `seeding.py` · `tests/flow.py`, `templates/`, `catalog/`, `bakery/`, `harness/*.py`
- 함께 영향받는 화면: 다른 화면은 없다.
- 모델 필드를 바꾸지 않아 마이그레이션은 없다.
