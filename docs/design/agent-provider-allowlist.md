# 역할 런타임의 enabled와 priority

상태: 이 문서대로 구현되어 있다. 플러그인 버전은 0.14.37이고 `configVersion`은 2다.

이전 초안의 `workers.roleRouting.<역할>.allowedRuntimes`는 넣지 않는다. 켜기/끄기와 순위는 역할 모델 표 안의 런타임 행에 둔다. 표의 위치는 `plugins/chef/templates/user-config.json`과 같은 `workers.roles.<역할>.<런타임>`이다.

## 맞추는 기존 메커니즘

이 필드는 `plugins/chef/chef/workers/role_settings.py`의 역할 preference를 따른다.

- 칸은 `workers.roles.<역할>.<런타임>`이다. 역할은 `researcher`, `dev-small`, `dev-medium`, `verifier`, `code-reviewer`, `reviewer-small`이다. 런타임 키는 `claude`, `codex`, `grok`뿐이다.
- `validate_role`이 허용 키와 값 종류를 검사한다. 모르는 키는 거부한다. `model`과 `effort`는 비어 있지 않은 한 줄 문자열이고, effort는 그 런타임의 허용 집합만 된다.
- `resolve`는 층마다, 그 다음 그 층의 `stages.<initial|followup|escalated>`마다, 있는 키만 덮어쓴다. 없는 키는 아래 값을 남긴다. 키마다 `sources`에 이긴 출처를 남긴다.
- `layers`는 요청에 `roles`가 있으면 거부한다. 모델과 effort는 워커 요청에 적지 않는다.
- 입장할 때 `plugins/chef/chef/workers/controller.py`의 `prepare`가 `resolve` 결과를 `request.resolvedRoleSettings`에 복사한다. 이미 제출된 작업은 그 사본을 쓴다. `plugins/chef/chef/health/service.py`는 제출된 요청의 preference를 고정된 것으로 보고, 이후 preference 수정은 감시하지 않는다. 수정은 새 디스패치부터 적용된다.
- `plugins/chef/chef/roles/projection.py`의 `Preferences`는 그 전역 표의 읽기 전용 스냅샷이다. `render`는 네이티브 헤더에 `model`과 `effort`만 쓴다.

`explicitRolePreferences`는 이 표가 아니다. 입장 때 허용된 런타임마다 `true`를 넣는 표시이고, 값이나 순위를 담지 않는다. 그 표시는 그대로 둔다.

`priority`의 값과 티어 선택은 `workers.profiles.<이름>.priority`와 같다. 검사는 `plugins/chef/chef/workers/profiles.py`의 `catalog`이고, 고르는 순서는 `plugins/chef/chef/workers/routing.py`의 `select`다. `type(priority) is int`이고 0 이상 1000000 이하다. 빠지면 100이다. `true`는 `int`의 하위 타입이라 이 검사에서 거절된다. 가능한 후보의 최솟값이 한 티어이고, 그 티어가 모두 불가능하면 남은 후보의 최솟값으로 간다. 같은 수 안에서는 지금의 품질, 부하, 회전이다.

## 지금 모델과 런타임이 정해지는 방식

모델과 effort의 권한은 `~/.chef/config.json`뿐이다. `inherit`는 그 호스트나 CLI 설정을 따른다. 프로젝트 역할 파일 헤더와 `rolePolicy.model`은 이 값을 덮어쓰지 않는다. 전역 표는 여섯 역할 × 세 런타임의 `model`과 `effort`가 있어야 완전하다. `tools/generate_role_defaults.py`는 템플릿으로 기본 헤더만 맞추고, 사용자 설정을 생성기에 넣지 않는다.

서비스를 고르는 쪽은 따로다.

| 설정 | 하는 일 | 비어 있을 때 |
| --- | --- | --- |
| `workers.mode` | `auto`, `native`, 또는 런타임 하나. 우선순위는 CLI `--mode`, 요청, `CHEF_WORKERS_MODE`, 어댑터, 전역, `auto` | 세 런타임 후보. `native`는 현재 호스트 |
| `workers.runtimes` | 비어 있지 않은 고유 런타임 목록. 위 층이 통째로 교체 | `(claude, codex, grok)` |
| `workers.roleRouting.<역할>.runtime` | 그 역할만 `auto` 또는 런타임 하나로 고정. 역할 객체는 위 층이 통째로 교체 | 핀 없음 |
| `profile`, `allowedProfiles` | 등록된 계정으로 교집합. 계정은 전역 `workers.profiles`에만 등록 | 그 런타임의 기본 로그인 |

후보가 정해진 뒤 `chef.workers.routing`이 고른다. 이어지는 작업은 아직 가능한 원래 계정을 계정 순위보다 먼저 유지한다. 독립 작업은 새 컨텍스트다. 품질은 역할·조건마다 표본이 5개 이상이고, 성공률이 20포인트 이상 벌어지거나 재작업이 표본당 0.5 이상 벌어질 때만 쓴다. 그 외에는 진행 중 작업이 적은 쪽, 같으면 커서 회전이다.

레이트 리밋은 작업이 시작되기 전에만 다른 후보로 옮긴다. 로컬 백오프는 60초에서 두 배씩 늘어 900초에서 멈춘다. 이 시각은 제공자 쿼터 리셋이 아니다. 인증 성공은 백오프를 지우지 않고, 모델 호출 성공만 지운다. 세션이 시작된 뒤나 파일이 바뀐 뒤에는 자동으로 다시 보내지 않는다. 후보가 없으면 실패로 끝나고, 디스패치는 그 시각까지 기다리지 않는다.

`chef config show`는 모델, effort, 키별 `sources`, 네이티브와 다른지를 보여 준다. `sources`의 값은 전역 파일 경로이고, 스테이지에서 이긴 키는 그 경로에 `:stages.<stage>`가 붙는다.

## 스키마

런타임 행에 키 두 개를 더한다.

| 키 | 값 | 행에 없을 때 |
| --- | --- | --- |
| `enabled` | JSON 불리언. `type is bool` | `true`. 그 런타임을 이 역할에 쓴다 |
| `priority` | `workers.profiles`와 같은 정수. `type is int`이고 0 이상 1000000 이하 | `100` |

둘 다 빠지면 그 행은 오늘과 같다. 세 런타임이 모두 100이라 티어가 하나이고, 그 안에서 지금의 품질·부하·회전이 고른다. 템플릿에는 이 키를 넣지 않는다. 기본값을 파일에 써 넣지 않는다.

`enabled: false`인 런타임은 그 역할의 후보가 아니다. 더 나쁜 티어로 내려가도 폴백으로 쓰지 않는다. `enabled: true`는 생략과 같다. 위 층이 `true`를 적으면 아래층의 `false`를 그 키만 되돌린다.

`priority`는 작을수록 먼저다. 계정 순위와 같은 최솟값 티어다. 같은 수끼리만 지금의 품질·부하·회전을 쓴다. 그 티어의 후보가 전부 불가능하거나 레이트 리밋이면 남은 후보의 최솟값으로 간다. 목록에 적힌 순서는 순위가 아니다. 프로필 이름 정렬은 런타임 동점에 쓰지 않는다. 그 정렬은 한 런타임 안에서 부하가 같은 계정을 가를 때만, 지금의 `select`가 쓴다.

값 검사는 프로필 `catalog`와 같은 조건이다. 거부하면 설정 오류이고, 인증 전에 끝난다.

- `enabled`가 불리언이 아님. 문자열 `"false"`, `0`, `1`을 포함한다.
- `priority`의 `type`이 `int`가 아니거나, 0보다 작거나, 1000000보다 큼. 불리언, 소수, 문자열, 음수를 포함한다. `1000000`은 허용한다.
- 런타임 이름이 `claude`, `codex`, `grok`가 아님.
- 역할 이름이 여섯 개 밖임. 이 검사는 이미 있다.
- 그 역할의 세 런타임이 모두 `enabled: false`. 코드 `routing_invalid`.
- 스테이지 객체의 허용 키는 지금처럼 그 단계의 필드뿐이다. `stages` 중첩은 스테이지 안에서 거부한다. 스테이지에도 `enabled`와 `priority`를 적을 수 있고, 있는 키만 그 단계에 덮어쓴다.

`model`과 `effort`는 전역 파일에만 둔다. 어댑터나 `local.json` 행에 그 두 키가 있으면 거부한다. 역할 파일 헤더로 모델을 바꾸지 않는 지금의 규칙을 유지한다.

### dev-small 예시

Grok을 먼저 쓰고, Codex는 Grok을 쓸 수 없을 때의 다음 티어, Claude는 쓰지 않는 전역 행이다. 10이 100보다 먼저다. Codex의 100은 생략한 기본값과 같다.

```json
"dev-small": {
  "claude": {"model": "claude-sonnet-5-5[1m]", "effort": "medium", "enabled": false},
  "codex": {"model": "gpt-6-luna", "effort": "high", "priority": 100},
  "grok": {"model": "inherit", "effort": "medium", "priority": 10}
}
```

Grok만 쓰는 경우는 나머지 둘을 끈다. Grok 행은 키를 생략해서 기본값 `enabled: true`, `priority: 100`이다.

```json
"dev-small": {
  "claude": {"model": "claude-sonnet-5-5[1m]", "effort": "medium", "enabled": false},
  "codex": {"model": "gpt-6-luna", "effort": "high", "enabled": false},
  "grok": {"model": "inherit", "effort": "medium"}
}
```

개인 머신에서만 Claude를 끄고 Grok 순위만 올리려면 `local.json`에 그 키만 적는다. 모델 행은 전역에 남는다.

```json
{
  "workers": {
    "roles": {
      "dev-small": {
        "claude": {"enabled": false},
        "grok": {"priority": 10}
      }
    }
  }
}
```

Codex는 전역 행 그대로다. 켜져 있고 `priority`는 생략된 100이다. 프로젝트 공유는 같은 조각을 `adapter.json`의 `workers.roles`에 둔다.

## 층과 고정

`resolve`의 기존 반복을 그대로 쓴다. 나중 층이 있는 키만 바꾼다. 어댑터와 `local.json`에 역할이나 런타임 객체가 없으면 그 층은 키가 없는 것이다. 전역 표만 여섯 역할과 세 런타임이 다 있어야 한다.

1. `~/.chef/config.json`의 `workers.roles`. 모델, effort, `enabled`, `priority`의 기준이다.
2. 호스트 오버레이까지 반영한 `adapter.json`의 `workers.roles`. `local.json`을 합치기 전이다. 여기에는 `enabled`, `priority`, 그리고 그 키만 있는 `stages`만 허용한다.
3. 같은 방식으로 읽은 `local.json`.

요청 층은 없다. 요청에 `roles`가 있으면 지금의 `layers`처럼 거부한다. 코디네이터가 요청 JSON으로 이 값을 만들지 않는다. CLI 플래그와 미션 상태 칸도 두지 않는다.

스테이지는 파일 하나를 따로 쌓지 않는다. 각 층에서 기본 행을 적용한 뒤 그 층의 스테이지 키를 적용하고, 다음 층의 기본 행이 그 키를 다시 덮을 수 있다. 이것이 오늘 `resolve`가 층이 하나일 때 스테이지를 적용하는 순서다.

키가 어느 층에도 없으면 `enabled`는 `true`, `priority`는 `100`이고 `sources`는 `default`다. 있는 키의 `sources`는 이긴 파일 경로다. 스테이지에서 이겼으면 경로 뒤에 `:stages.<stage>`를 붙인다. 모델 `sources`와 같은 모양이다.

어댑터 로더의 `runtimes.<호스트>.workers`는 그 호스트가 어댑터를 읽을 때만 2번 층에 들어간다. 프로젝트 공통 값은 base `workers.roles`나 `local.json`에 둔다.

입장하면 `resolvedRoleSettings`에 세 런타임의 `model`, `effort`, `enabled`, `priority`, `sources`를 넣는다. 끈 런타임도 상태 표시를 위해 남긴다. 이후 파일 수정은 그 작업을 바꾸지 않는다. health는 지금처럼 전역 preference 파일의 나중 수정을 감시 대상에서 뺀다. 어댑터와 `local.json`의 이 키도 같은 방식으로, 제출 이후 감시하지 않는다.

`model`과 `effort`의 완전성 검사는 그대로다. `enabled`와 `priority`가 없어도 전역 표는 완전하다. v1 표를 v2로 옮길 때 이 키가 행에 있으면 다른 필드와 함께 옮겨지고, 없으면 만들지 않는다.

`user_config.format_config`는 키가 `model`과 `effort`뿐인 행만 한 줄로 둔다. 두 키가 없는 기존 파일의 줄바꿈은 유지된다. 읽기는 파일을 다시 쓰지 않는다.

## 핀, 모드, 전역 런타임 목록

`workers.runtimes`, `mode`, `roleRouting.<역할>.runtime`의 교체 규칙은 바꾸지 않는다.

후보 런타임은 다음을 모두 만족하는 것이다.

1. `workers.runtimes` 안에 있다.
2. 그 역할·단계에서 `enabled`가 참이다.
3. `mode`가 `auto`가 아니면 그 모드의 런타임이다. `native`는 현재 호스트다.
4. 핀이 `auto`가 아니면 그 핀이다.

핀은 `priority`보다 앞선다. 핀이 켜져 있으면 결과 후보는 그 하나이고, 다른 런타임의 더 작은 `priority`는 보지 않는다. 핀이 꺼져 있으면 다른 켜진 런타임으로 내리지 않고 `routing_conflict`로 입장 전에 실패한다. `mode`가 가리키는 런타임이 꺼져 있어도 같다. Claude 코디네이터의 `mode: native`인데 그 역할의 Claude가 꺼져 있으면 디스패치하지 않는다.

켜진 런타임이 `workers.runtimes`와 만나 비면 `routing_conflict`다. 세 런타임이 모두 꺼진 것와는 코드가 다르다. 계정 교집합은 지금과 같고, 남은 계정의 런타임이 이 후보 안에 있어야 한다. 없으면 입장 전에 실패한다.

## 디스패치와 티어

후보 생성은 켜진 런타임만 한다. 끈 런타임은 인증을 시도하지 않고, 재선택 목록에도 넣지 않는다. `explicitRolePreferences`는 이 후보에 대해서만 `true`다.

선택 순서:

1. 이어지는 작업이고 이전 계정이 아직 후보로 가능하면, 지금의 `routing.select`처럼 그 계정을 `priority`보다 먼저 유지한다. 다른 런타임의 수가 더 작아도 넘어가지 않는다. 이전 런타임이 꺼져 있으면 후보가 아니므로 새로 고른다.
2. 가능한 후보의 역할 행 `priority` 최솟값만 한 티어로 남긴다. 계정 티어의 `min`과 같다.
3. 그 티어 안에서는 `_select_runtime`으로 런타임을 고른다. 품질 표본이 조건을 만족하면 품질이고, 아니면 진행 중 작업이 적은 런타임, 같으면 `RUNTIMES` 순서와 커서로 회전한다. 계정이 더 있다고 그 런타임의 가중치가 늘지 않는다.
4. 고른 런타임 안에서는 계정 `priority`도 같은 최솟값 티어다. 그 안에서는 부하가 적은 계정, 같으면 프로필 이름 정렬 뒤 커서다. 이 계정 선택은 런타임 동점에 프로필 이름을 쓰지 않는다.
5. 작업 시작 전 실패나 백오프로 그 역할 티어가 비면 남은 후보의 다음 최솟값으로 3을 반복한다. 같은 런타임의 다른 계정은 티어를 바꾸기 전에, 지금처럼 계정당 한 번 시도한다.

가장 작은 티어만 레이트 리밋이어도 실패하지 않는다. 더 큰 수의 티어가 켜져 있고 백오프 밖이면 그 티어로 간다. 끈 런타임은 그 티어도 아니다.

켜진 티어가 모두 백오프이거나, 시작 전 레이트 리밋 뒤 더 내려갈 티어가 없으면 그때 실패한다. 코드는 `rate_limited`이고, 가장 이른 로컬 `retryAfter`를 같이 둔다. 쓸 수 있는 후보만 백오프를 센다. 켜져 있지만 CLI가 없거나 인증에 실패한 후보는 `unavailable`로 따로 두고, 그 사실만으로 `rate_limited`를 지우지 않는다. 쓸 수 있는 후보가 없고 백오프도 아니면 기존 오류를 유지한다. `retryAfter`는 쓸 수 있는 백오프 후보의 가장 이른 만료이고, `chef dispatch` 실패 JSON과 상태 요약에 둔다. 디스패치는 그 시각까지 잠들지 않는다. 재시도는 기존의 `chef dispatch <unit> --role <역할> --retry`다. 세션이 시작된 뒤의 자동 재전송은 여전히 없다.

| 상황 | `errorCode` |
| --- | --- |
| 쓸 수 있는 켜진 후보가 모두 로컬 백오프이거나, 시작 전 레이트 리밋 뒤 더 큰 `priority`도 없음 | `rate_limited`. `retryAfter`는 그 후보의 가장 이른 만료. 못 쓰는 후보는 `unavailable` |
| 인증이나 CLI 실패가 남은 증거의 원인이고, 다른 켜진 티어도 없음 | 기존 증거의 코드. `rate_limited`로 바꾸지 않는다 |
| 핀, 모드, `workers.runtimes`가 켜진 런타임과 비게 만남 | `routing_conflict` |
| 값 종류가 잘못됨, 모르는 런타임 키, 세 런타임이 모두 꺼짐 | `routing_invalid` |
| 켜진 런타임은 있으나 도구·프로필 조건상 후보가 없음 | `no_candidate` |

품질 기록의 기준은 지금의 `model`, `effort`, 런타임, 역할, 조건이다. `enabled`와 `priority`는 품질 층을 나누지 않는다. `inherit` 같은 모델 문자열이 관측 가능한 preference인지는 지금의 `known_preference`가 그대로 판단한다.

네이티브 헤더 생성과 `config sync-native`는 `model`과 `effort`만 쓴다. 끈 런타임의 모델 행도 전역 표에 남고, 헤더 동기화는 그 모델을 계속 적는다. 라우팅과 스폰 거부가 실행을 막는다.

## 호스트가 꺼진 네이티브 스폰

구현 범위에 스폰 거부를 포함한다. `chef.guards.subagents.decide`는 Claude, Codex, Grok에서 `logical_role`로 역할을 정한다. `dev-small-long`은 `dev-small`이고, `dev-medium-long`과 `verifier-long`도 같은 표의 행을 본다.

그 단계의 호스트 런타임이 `enabled: false`이면 스폰을 거부한다. 판정 코드는 `runtime_disabled`이다. 훅이 보여 주는 문장은 그 코드에서 만들고, 테스트는 문장을 비교하지 않는다. 프리툴 훅에는 미션 단계가 없으므로 스폰 판정은 `initial` 행을 본다. 호스트가 켜져 있으면 `priority` 수가 더 커도 네이티브 호출을 허용한다. 키가 없으면 거부하지 않는다. Hermes 스폰에는 이 규칙을 적용하지 않는다. 설정이 `routing_invalid`이면 그 코드로 거부한다.

`mode: native`인데 호스트가 꺼져 있으면 디스패치도 스폰도 거절한다. 코디네이터 런타임 자체는 바뀌지 않는다.

## 검사와 상태

doctor는 역할마다 이 `resolve`를 돈다. 잘못된 값, 모르는 런타임 키, `priority`가 정수가 아니거나 0..1000000 밖인 경우, 그 단계에서 세 런타임이 모두 꺼진 경우는 `worker-roles` FAIL이다. 키를 빼서 100이 되는 것은 FAIL이 아니다. 모델 행은 지우지 않는다. 꺼진 런타임의 정의 파일이 없어도 그 이유만으로 FAIL하지 않는다. 켜져서 후보인 런타임의 정의가 없으면 지금의 FAIL이다.

`chef config show --project <경로> --role dev-small`의 각 런타임 행은 지금 모델 행에 필드를 더한다.

```json
{
  "model": "inherit",
  "effort": "medium",
  "enabled": true,
  "priority": 10,
  "sources": {
    "model": "/home/user/.chef/config.json",
    "effort": "/home/user/.chef/config.json",
    "enabled": "default",
    "priority": "/work/project/local.json"
  }
}
```

꺼진 Claude 행은 `enabled: false`와 그 키의 `sources`를 보여 주고, 모델과 effort는 전역 출처 그대로다. `--runtime`을 주면 그 런타임 행만 둔다.

디스패치 상태는 입장 때 고정된 세 행을 `roleRuntimes`로 보여 준다. 각 행의 `priority`가 역할 표의 값이다. `route.priority`는 지금과 같이 선택된 계정의 `workers.profiles` 값이고, 의미를 바꾸지 않는다. 고른 런타임의 역할 행 값은 `route.rolePriority`에 복사한다. `runtimePriority`라는 이름은 쓰지 않는다. 두 수는 같은 규칙이라, 어느 표의 값인지만 이름으로 구분한다. 실패 결과에는 `errorCode`와, 백오프가 있으면 `retryAfter`가 있다. 대시보드 문장과 미션 보고서 문구는 늘리지 않는다.

onboard는 이 `resolve` 결과를 그대로 보여 주면 된다.

## 구현 때 건드릴 파일

동작은 `plugins/chef/chef/`의 공유 코드에 둔다.

- `plugins/chef/chef/workers/role_settings.py`: 허용 키, 값 종류, 기본값, 어댑터와 `local.json` 층, 키별 `sources`. 모델과 effort는 전역 층에서만 읽는다.
- `plugins/chef/chef/workers/routing.py`: 가능한 후보의 역할 행 `priority` 최솟값만 티어로 남긴 뒤, 그 안에서 지금의 `select`를 쓴다. 후보의 계정 `priority` 칸은 덮어쓰지 않는다.
- `plugins/chef/chef/workers/controller.py`: 후보를 켜진 런타임으로 제한하고, 세 행을 `resolvedRoleSettings`에 고정한다.
- `plugins/chef/chef/workers/store.py`: 재선택도 같은 티어 규칙을 쓴다. 백오프 계산은 유지한다.
- `plugins/chef/chef/workers/cli.py`: 상태에 `roleRuntimes`와 `route.rolePriority`. `route.priority`는 계정 값으로 남긴다.
- `plugins/chef/chef/workers/config_cli.py`: 행에 `enabled`, `priority`, 키별 `sources`.
- `plugins/chef/chef/guards/subagents.py`: 호스트 런타임이 꺼져 있으면 스폰 거부. 단계는 `initial`이다.
- `plugins/chef/chef/health/service.py`, `plugins/chef/chef/workers/preflight.py`: doctor와 정의 검사가 같은 켜진 런타임만 요구한다. 꺼진 런타임의 정의가 없어도 그것만으로 FAIL이 아니다.
- `plugins/chef/chef/cli/onboard.py`: 같은 행의 `enabled`, `priority`, `sources`를 보여 준다.
- `plugins/chef/skills/mission/references/cross-runtime-workers.md`: 역할 모델 절에 두 키, 층, 티어.
- `plugins/chef/skills/mission/references/adapter-schema.md`: `workers.roles`에 이 키만 프로젝트에서 덮어쓸 수 있음.
- `plugins/chef/shared/skills/adapter-init.md`: 확인할 때 역할별 켜짐과 순위를 같이 보여 주기.
- Claude, Codex, Grok의 `chef-mission` 스킬: 같은 런타임이고 역할 행이 켜져 있으며 모델·effort가 맞으면 네이티브. 끄기는 `enabled: false`뿐이고 `rolePolicy.noDelegation`은 그 선택과 무관. `chef dispatch`는 네이티브가 안 될 때만.
- `plugins/chef/grok/skills/chef-run/SKILL.md`: 라우팅을 유지하라는 문장에 이 행의 `enabled`를 포함.

Codex의 `cross-runtime-workers.md`는 캐노니컬 문서를 가리키는 포인터라 내용 복사가 필요 없다.

바꾸지 않는 파일: `plugins/chef/templates/user-config.json`, `tools/generate_role_defaults.py`, `tools/generate_claude_profiles.py`, `roles/projection.py`의 헤더 출력, Hermes 워커, 역할 프롬프트 본문. long 프로필의 캐시 설정은 그대로다. 그 프로필의 스폰만 논리 역할의 `enabled`를 본다.

구현 PR에서는 플러그인 버전을 같이 올린다. `configVersion`은 2로 둔다. 이 설계 커밋은 버전을 올리지 않는다.

## 마이그레이션

기존 전역 파일, `adapter.json`, `local.json`은 수정하지 않아도 된다. 두 키가 없으면 후보와 선택이 오늘과 같다. 핀도 그대로 한 서비스다.

이전 Chef의 `validate_role`은 전역 행의 모르는 키를 거부한다. 전역 파일에 `enabled`나 `priority`를 넣으면 새 버전이 깔린 Claude, Codex, Grok에서만 읽힌다. 어댑터와 `local.json`의 `workers.roles`는 오늘 읽히지 않는다. 그래서 이전 설치는 그 파일에만 적어 둔 끄기와 순위를 적용하지 않고, 세 런타임을 오늘처럼 후보로 본다. 새 버전의 doctor가 이 키를 검사한다. 자동으로 키를 지우거나 기본값을 파일에 채우지 않는다.

## 테스트

`tools/check_test_budget.py`가 기준이다. 테스트 파일은 400줄 이하다. 수집된 케이스가 300을 넘으면 검사가 실패한다. `plugins/chef/chef` 소스도 400줄 이하다. 이미 넘는 파일만 `tools/source_line_ceilings.json`에 현재 줄 수로 적고, 줄면 그 수를 같이 내린다. 코드의 절대 상한은 999이지만 맞추는 한도는 300이다. 문장, doctor 문장, 훅이 보여 주는 문구는 단정하지 않는다. 오류는 예외 종류와 `.code`, 결과 객체의 `errorCode`로 본다.

`tests/unit/test_role_settings.py`는 300줄이 넘어 여기에 더하지 않는다. `tests/integration/workers/test_worker_routing.py`에 구조 단정을 추가한다. 400줄을 넘기면 같은 내용으로 짧은 파일을 하나 더 두고, 기존 파일을 키우지 않는다.

- 두 키를 생략하면 세 런타임이 모두 켜지고 `priority`는 100이다. 선택 후보는 오늘과 같다.
- Grok만 남기면 후보는 `grok`뿐이다. `researcher`에 키가 없으면 그 역할은 세 런타임이다.
- `local.json`이 `claude.enabled`만 `false`로 두면 모델 `sources`는 전역 경로이고, `enabled`의 `sources`는 local 경로다. Codex의 모델과 `priority`는 전역 값이다.
- 위 층의 기본 행에 `priority`가 있으면 아래 스테이지의 같은 키를 덮는다.
- 요청에 `roles`가 있으면 거부된다.
- 어댑터 행에 `model`이나 `effort`가 있으면 `routing_invalid`이다.
- `priority`가 `true`, `1.5`, `-1`, `1000001`이면 `routing_invalid`이다. `0`과 `1000000`은 통과한다. `enabled`가 `"false"`이면 `routing_invalid`이다.
- 세 런타임이 모두 꺼지면 `routing_invalid`이다. 핀이나 `mode`가 꺼진 런타임을 가리키면 `routing_conflict`이다.
- 핀이 켜진 런타임이면 후보는 그 하나다. 다른 런타임의 더 작은 `priority`는 후보에 없다.
- `priority` 10이 가능하면 100은 고르지 않는다. 10이 전부 백오프면 100을 고르고, 꺼진 런타임은 고르지 않는다. 10과 100이 같으면 품질·부하·회전으로 가르고, 프로필 이름으로는 런타임을 가르지 않는다.
- 고른 경로의 `route.priority`는 계정 값이고 `route.rolePriority`는 그 런타임 행의 값이다.
- 쓸 수 있는 켜진 후보가 모두 백오프면 `errorCode`는 `rate_limited`이고 `retryAfter`는 가장 이른 만료다. 대기 호출은 없다. CLI가 없는 켜진 런타임은 `unavailable`이고 코드를 바꾸지 않는다.
- 서브에이전트 판정은 호스트가 꺼져 있으면 코드 `runtime_disabled`이고, 키가 없거나 호스트가 켜져 있으면 그 코드가 없다. `dev-small-long`은 `dev-small`과 같다.
- `config show`는 `enabled`, `priority`, `sources`의 경로만 본다. doctor는 올바른 Grok 전용 설정에서 `worker-roles` FAIL이 0인지만 본다.

실로그인, 실제 레이트 리밋, 호스트 재시작은 이 테스트에 넣지 않는다.

## 대안

`allowedRuntimes` 배열은 이전 초안이고 쓰지 않는다. 켜기와 순위가 모델 행 밖으로 나가면, 같은 런타임의 모델을 보는 표와 라우팅 표가 둘이 된다. 이번 결정은 그 행에 키를 더하는 쪽이다.

역할 규칙을 객체 통째로 교체해서 끄기를 표현하는 안은 쓰지 않는다. `roleRouting`은 오늘 역할 객체를 통째로 바꾼다. `enabled`와 `priority`는 `resolve`가 키만 덮어쓰므로, 위 층이 `enabled`만 적어도 아래층의 모델과 다른 키는 남는다. `roleRouting`의 교체 규칙은 핀을 위해 그대로 둔다.

역할 행의 `priority`를 큰 수가 먼저이고 기본값 0으로 두는 이전 초안은 쓰지 않는다. 값은 계정 `priority`와 같은 최솟값, 기본 100, 0..1000000이다.

가장 작은 티어가 레이트 리밋이면 바로 `rate_limited`로 실패하는 안은 쓰지 않는다. 더 큰 수의 켜진 티어로 간다. 그런 티어가 없을 때 실패한다. 백오프 시각까지 기다리는 안은 쓰지 않는다. 대기는 입장 잠금과 코디네이터를 붙잡는다.

미션 레코드에 이 표를 다시 저장하는 안은 두지 않는다. 고정은 입장 때의 `resolvedRoleSettings`가 맡는다.

새 최상위 키 `workers.providers`는 만들지 않는다. health provider, 조회 provider, Hermes provider와 이름이 섞인다.

## 같게 만들지 못한 것

역할 preference의 반복, 키별 출처, 스테이지가 있는 키만 덮어쓰는 순서, 요청에 `roles`를 거부하는 것, 입장 때 `resolvedRoleSettings`로 고정하는 것은 그대로다.

다음은 그 메커니즘과 같게 두지 못한다.

- 모델과 effort의 층은 전역 파일 하나다. `enabled`와 `priority`만 `adapter.json`과 `local.json`이 더 있다. 요청 층은 둘 다 없다.
- 같은 `priority` 규칙을 두 표에 순서대로 쓴다. 역할 행이 런타임 티어를 고르고, 그 다음 계정 `priority`가 계정을 고른다. 규칙이 둘인 것은 아니다.
- `route.priority`는 계정 값으로 남긴다. 역할 행의 값은 `roleRuntimes.<런타임>.priority`와 `route.rolePriority`다. `route.priority`를 `profilePriority`로 바꾸면 지금 상태의 필드 의미가 바뀐다.
- `explicitRolePreferences`는 후보 런타임의 `true` 표시로 남는다. 순위 수를 넣지 않는다.
- 네이티브 헤더는 모델과 effort만 계속 투영한다. 끄기는 헤더를 지우지 않는다.

## 닫힌 질문

1. 네이티브 스폰 거부는 첫 구현에 포함했다. 코드는 `runtime_disabled`다.
2. `config show`와 상태의 `roleRuntimes`는 키마다 이긴 출처만 보여 준다. 없으면 `default`다. 진 아래층은 보여 주지 않는다.
3. 호스트 런타임이 켜져 있으면 `priority`가 더 커도 네이티브 스폰을 허용한다.

## 구현 뒤 확인

공유 동작은 Claude, Codex, Grok에 같이 적용하고, 호스트 전용 안내는 각 스킬에만 둔다. Hermes 계약은 이 키를 읽지 않는다. 개발 점검은 `docs/development.md`의 검사 명령으로 한다. 릴리스 점검의 설치와 버전 비교는 구현 PR에서 한다.
