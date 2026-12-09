# 역할별 런타임 허용 목록

상태: 설계만 다룬다. 이 문서는 동작을 바꾸지 않는다.

Chef는 역할마다 Claude, Codex, Grok 모델을 모두 적어 둔다. 라우팅은 그 셋을 후보로 보고 고른다. 역할을 서비스 하나로 고정하는 `roleRouting.<역할>.runtime` 핀은 이미 있다. `dev-small`만 Grok으로 보내는 것은 오늘 `{"runtime": "grok"}` 핀으로 된다. 그 핀은 허용 목록이 아니다. 후보를 둘 이상 남기고 나머지를 빼는 칸이 없고, 모델 표와 `config show`만 보면 세 런타임이 아직 다 쓰이는 것처럼 보인다.

여기서 말하는 런타임은 `claude`, `codex`, `grok`이다. 요청에서 말한 provider는 이 이름이다. 아래와는 다른 설정이다.

- `health.providers`, `workers.readOnlyQueries`의 provider는 프로젝트 점검·조회 확장이다.
- Hermes의 `workers.hermesRoles`에 있는 `provider`는 Hermes 모델 공급자이다. Hermes 백엔드는 공통 디스패처의 라우팅을 물려받지 않는다.
- 어댑터 최상위의 `runtimes.claude` 같은 키는 호스트별 오버레이이다. `workers.runtimes`와 이름이 비슷하지만 다른 칸이다.

## 지금 모델과 런타임이 정해지는 방식

모델과 effort의 권한은 `~/.chef/config.json`의 `workers.roles.<역할>.<런타임>`뿐이다. 역할은 `researcher`, `dev-small`, `dev-medium`, `verifier`, `code-reviewer`, `reviewer-small`이다. 런타임 항목은 `model`, `effort`, 그리고 선택적인 `stages.initial|followup|escalated`이다. `inherit`는 그 호스트나 CLI 설정을 따른다. 프로젝트 역할 파일의 헤더와 `rolePolicy.model`은 이 값을 덮어쓰지 않는다. 요청은 입장할 때 값을 고정하고, 이후 설정 변경은 새 작업부터 적용된다.

`chef.workers.role_settings`가 이 파일을 읽고, `tools/generate_role_defaults.py`는 템플릿(`plugins/chef/templates/user-config.json`)으로 기본 네이티브 헤더만 맞춘다. 사용자 설정을 생성기에 넣지 않는다. 전역 역할 표는 여섯 역할 × 세 런타임의 `model`과 `effort`가 다 있어야 완전하다. doctor와 초기화가 그 완전성을 본다.

어느 서비스로 보낼지는 모델 표와 따로 계산한다. `chef.workers.policy.resolve`의 층은 전역 `workers`, 어댑터 `workers`, 요청 순이다. 어댑터는 읽힐 때 `local.json`이 먼저 합쳐져 있다.

| 설정 | 하는 일 | 비어 있을 때 |
| --- | --- | --- |
| `workers.mode` | `auto`, `native`, 또는 런타임 하나. 우선순위는 CLI `--mode`, 요청, `CHEF_WORKERS_MODE`, 어댑터, 전역, `auto` | 세 런타임 후보를 유지한다. `native`는 현재 호스트만 |
| `workers.runtimes` | 비어 있지 않은 고유 런타임 목록. 위 층이 통째로 교체 | `(claude, codex, grok)` |
| `workers.roleRouting.<역할>.runtime` | 그 역할만 `auto` 또는 런타임 하나로 고정. 역할 객체는 위 층이 통째로 교체. `auto`가 핀을 푼다 | 핀 없음 |
| `profile`, `allowedProfiles` | 전역에 등록된 계정으로 교집합. 계정은 전역 `workers.profiles`에만 등록 | 그 런타임의 기본 로그인 |

교집합이 모드, 목록, 핀과 맞지 않으면 인증 전에 실패한다. 핀된 서비스 밖으로는 폴백하지 않는다. 요청에 라우팅을 만들어 넣지 않는 것이 현재 계약이다.

후보가 정해진 뒤 `chef.workers.routing`이 고른다. 이어서 하는 작업은 아직 가능한 원래 계정을 유지한다. 독립 작업은 새 컨텍스트다. 품질 표본이 역할·조건마다 5개 이상이고 성공률이 20포인트 이상 벌어지거나 재작업이 표본당 0.5 이상 벌어질 때만 품질로 고른다. 그 외에는 진행 중 작업이 적은 쪽, 같으면 커서 회전이다. 계정 수는 서비스 가중치가 아니다.

레이트 리밋은 작업이 시작되기 전에만 다른 후보로 옮긴다. `store.note_rate_limit`은 로컬 백오프를 기록한다. 지연은 60초에서 시작해 두 배씩 늘고 900초에서 멈춘다. 이 시각은 제공자 쿼터 리셋이 아니다. 인증 성공은 백오프를 지우지 않고, 모델 호출 성공만 지운다. 세션이 시작된 뒤나 파일이 바뀐 뒤에는 자동으로 다시 보내지 않는다. 후보가 없으면 작업은 실패로 끝나고, 디스패치는 그 시각까지 기다리지 않는다.

`chef dispatch` 상태에는 이미 `allowedRuntimes`, `route.runtime`, `route.reason`이 있다. `chef config show`는 모델, effort, 출처, 네이티브와 다른지만 보여주고 허용 런타임은 보여 주지 않는다.

## 빈 곳

`workers.runtimes`는 모든 역할에 같이 적용된다. `roleRouting.<역할>.runtime`은 그 역할만 서비스 하나로 고정한다. `dev-small`만 Grok으로 두고 리뷰는 그대로 두는 것은 그 역할의 핀으로 된다. 핀은 확정이지 허용 목록이 아니다. Grok과 Codex는 후보로 남기고 Claude만 빼는 집합은 어느 쪽에도 없다.

모델 행을 지워서 제한하는 방법도 맞지 않다. 전역 표는 세 런타임이 다 있어야 하고, 네이티브 헤더와 doctor가 그 표를 본다. 제한을 풀 때 모델을 다시 적어야 한다.

네이티브 역할 도구는 이 라우팅을 거치지 않는다. Claude 코디네이터가 `chef:dev-small`을 직접 호출하면 Claude 모델로 실행된다. 허용 목록을 디스패치에만 넣으면 그 경로는 그대로다.

## 제안

`workers.roleRouting.<역할>`에 `allowedRuntimes`를 추가한다. 값은 `claude`, `codex`, `grok`의 비어 있지 않은 고유 목록이다. 이 역할이 쓸 수 있는 런타임의 상한이다. 라우터는 그 안에서는 지금의 품질, 부하, 회전을 그대로 쓴다. 목록 순서는 우선순위가 아니다.

`runtime` 핀은 유지한다. 핀은 "이 하나"이고, `allowedRuntimes`는 "이 집합"이다. 핀이 집합 안에 있으면 결과는 그 하나다. 모델 표, `configVersion`, 역할 파일 헤더, Hermes 모델 provider는 그대로 둔다.

`runtime`은 이제 생략할 수 있다. 생략은 `auto`와 같다. 이미 `runtime`이 있는 기존 객체는 의미가 같다.

### dev-small만 Grok

개인 머신에서만 제한하려면 어댑터 옆의 `local.json`에 둔다. 이 파일은 커밋하지 않는다.

```json
{
  "workers": {
    "roleRouting": {
      "dev-small": { "allowedRuntimes": ["grok"] }
    }
  }
}
```

프로젝트 정책으로 공유하려면 같은 객체를 `adapter.json`의 `workers`에 둔다. 모든 프로젝트에 적용하려면 `~/.chef/config.json`의 `workers.roleRouting`에 둔다.

Grok과 Codex는 허용하고 Claude만 빼는 경우는 다음과 같다.

```json
{ "workers": { "roleRouting": { "dev-small": { "allowedRuntimes": ["grok", "codex"] } } } }
```

리뷰는 Claude로 고정하고 구현만 Grok으로 두는 경우는 역할이 서로 영향을 주지 않는다.

```json
{
  "workers": {
    "roleRouting": {
      "dev-small": { "allowedRuntimes": ["grok"] },
      "code-reviewer": { "runtime": "claude" },
      "reviewer-small": { "runtime": "claude" }
    }
  }
}
```

허용 목록과 핀을 같이 적을 수 있다. 핀은 목록 안에 있어야 한다.

```json
{ "dev-small": { "runtime": "grok", "allowedRuntimes": ["grok", "codex"] } }
```

결과는 `["grok"]`이다. 계정 프로필이 있으면 기존의 `allowedProfiles` 교집합 뒤에, 남은 계정의 런타임이 이 목록 안에 있는지만 본다. 맞는 계정이 없으면 지금의 "no profiles satisfy the worker routing policy"와 같이 입장 전에 실패한다.

## 우선순위

모델 해석 층은 바꾸지 않는다. 허용 목록은 라우팅 층의 역할 규칙에만 붙는다.

1. 어댑터 로더는 지금과 같다. 파일 안에서는 base, `platforms.<os>`, `runtimes.<호스트>`, `runtimes.<호스트>.platforms.<os>` 순으로 합치고, 그 다음 `local.json`을 깊은 병합으로 덮는다. 객체는 합치고 배열과 스칼라는 교체된다.
2. `policy.resolve`는 전역, 합쳐진 어댑터, 요청 순으로 `workers.runtimes`를 통째로 교체한다.
3. 같은 순서로 `roleRouting`을 역할 단위로 통째로 교체한다. 위 층에 그 역할 키가 있으면 아래층의 핀, 프로필, 허용 목록이 함께 사라진다. 키를 빼면 아래층이 남는다. `runtime: "auto"`만 핀을 푼다.
4. 이긴 역할 객체에 `allowedRuntimes`가 있으면 그것이 그 역할의 상한이다. 키가 없으면 상한을 더하지 않는다.

`local.json`은 정책 층이 아니다. 어댑터와 먼저 키 단위로 합쳐진다. 어댑터에 `runtime`이 있고 local에 `allowedRuntimes`만 있으면 합쳐진 객체에 둘 다 남는다. local이 역할 객체 전체를 지우지는 않는다. 그 합쳐진 객체가 전역 역할 객체를 통째로 교체한다.

유효 목록은 이 순서대로 줄인다.

1. `workers.runtimes`가 있으면 그 목록, 없으면 세 런타임.
2. 역할에 `allowedRuntimes`가 있으면 그 교집합. 1번의 순서를 유지한다.
3. `mode`가 `auto`가 아니면 그 런타임 하나. `native`는 현재 호스트다.
4. `runtime` 핀이 `auto`가 아니면 그 하나.

2, 3, 4의 결과가 비거나 핀이 목록 밖에 있으면 인증 전에 실패한다. 모드가 허용 목록 밖인 것도 같은 실패다. Claude 코디네이터가 `mode: native`인데 `dev-small`이 Grok뿐이면 디스패치하지 않는다.

키가 없을 때의 결과는 오늘과 같다. 마이그레이션으로 세 이름을 채워 넣지 않는다. 세 이름을 적으면 나중에 런타임이 늘어도 그 역할은 늘어나지 않는다.

호스트 오버레이의 `workers.roleRouting`은 그 호스트가 어댑터를 읽을 때만 보인다. 프로젝트 공통 제한은 base `workers`나 `local.json`에 둔다. `runtimes.claude.workers`에 두면 Claude로 doctor를 돌릴 때와 Grok으로 돌릴 때 결과가 다르다. 이 설계는 그 병합을 따로 고치지 않는다.

미션 상태에 허용 목록 칸을 추가하지 않는다. 미션 동안 모든 역할을 한 서비스로 두려면 기존의 `mode`를 이어서 쓴다. 한 번의 디스패치만 다르게 하는 CLI 플래그도 두지 않는다. 요청 층은 이미 있고, 테스트와 명시적인 자동화만 쓴다. 코디네이터가 요청 JSON을 만들어 허용 목록을 우회하지 않는다.

이미 입장한 작업은 그때의 `allowedRuntimes`를 유지한다. 설정 변경은 새 디스패치부터다.

## 디스패치와 폴백

허용 목록은 `prepare`가 만드는 `request.allowedRuntimes`에 반영된다. 후보는 그 목록만 만든다. `resolvedRoleSettings`와 `explicitRolePreferences`도 그 목록만 채운다. 목록 밖 런타임의 모델 행은 전역 파일에 남고, 이 입장에서는 투영하지 않는다. health의 역할 투영도 선택된 런타임만 파일을 만든다.

Grok만 허용인데 Grok이 레이트 리밋이면 다른 런타임으로 넘기지 않는다. 같은 런타임의 다른 계정으로는 지금처럼, 작업 시작 전에, 계정당 한 번, 백오프 밖에서만 옮긴다. 옮길 곳이 없으면 작업을 실패로 끝낸다. 디스패치는 `retryAfter`까지 잠들지 않는다. 대기열에 넣지도 않는다. 코디네이터는 상태의 `retryAfter` 이후에 기존의 `chef dispatch <unit> --role dev-small --retry`로 다시 시도한다.

실패 결과에는 문장 대신 코드를 둔다.

| 상황 | `errorCode` |
| --- | --- |
| 허용된 후보가 전부 로컬 백오프 중이거나, 시작 전 레이트 리밋 뒤 재선택에 실패 | `rate_limited` |
| 허용된 런타임의 인증이나 CLI가 전부 실패 | 기존 증거의 코드. 증상에 맞게 `rate_limited`로 바꾸지 않는다 |
| 모드, 핀, `workers.runtimes`, 허용 목록이 서로 비는 교집합 | 입장 전 오류. 코드 `routing_conflict` |
| 알 수 없는 이름, 빈 배열, 중복 | 입장 전 오류. 코드 `routing_invalid` |
| 도구·역할·프로필 조건상 후보가 없음 | `no_candidate` |

`rate_limited`와 `no_candidate`에는 `allowedRuntimes`와, 백오프가 있으면 가장 이른 `retryAfter`(Unix 시각)를 같이 둔다. 이 시각은 `serviceHealth`에 이미 있는 로컬 백오프다.

품질 비교는 허용된 런타임만 한다. 후보가 하나면 이유는 지금의 "only candidate" 경로다. 이전 작업의 런타임이 새 목록 밖이면 이어 가지 않고 새로 고른다. 목록 안이고 같은 계정이면 지금처럼 이어 간다.

## 다른 호스트에서 Grok만 허용된 역할

Claude 코디네이터, `mode: auto`, `dev-small`의 허용 목록이 `["grok"]`이면 관리 디스패치는 Grok CLI로 간다. Claude 네이티브 서브에이전트가 아니다. 네이티브 관찰과 `nativeSyncRequired`는 그 역할의 Claude 경로에 붙지 않는다.

같은 조건에서 코디네이터가 `chef:dev-small` 또는 `dev-small-long`을 직접 호출하면 오늘은 Claude로 실행된다. `logical_role`이 long 변형을 `dev-small`로 묶으므로, 허용 목록도 그 논리 역할을 본다. `verifier-long`, `dev-medium-long`도 같다.

구현 범위에 네이티브 스폰 거부를 포함한다. `chef.guards.subagents.decide`는 Claude, Codex, Grok 호스트에서 논리 역할의 유효 허용 목록을 계산한다. 현재 호스트가 목록 밖이면 스폰을 거부하고, 관리 디스패치를 쓰라는 안내를 반환한다. 호스트가 목록 안이면 지금처럼 네이티브 호출을 허용한다. 허용 목록이 없으면 거부하지 않는다. Hermes 스폰에는 이 규칙을 적용하지 않는다.

거부 판정은 표시 문장과 분리된 코드 `runtime_allowlist`를 가진다. 훅이 사용자에게 보여줄 문장은 그 코드에서 만든다.

`mode: native`이면서 호스트가 허용 목록 밖이면 디스패치도 스폰도 거절한다. 코디네이터 런타임 자체는 바뀌지 않는다.

## 검사와 상태

검증은 `policy.resolve` 한곳에서 한다. doctor는 이미 역할마다 resolve를 호출하므로 잘못된 목록은 `worker-roles` FAIL이 된다. 추가로 모델을 지우지는 않는다.

거부하는 값:

- 이름이 `claude`, `codex`, `grok`가 아님. Hermes provider 이름, 모델 id, `auto`도 여기 해당한다.
- 배열이 아니거나, 비어 있거나, 중복이 있음.
- `workers.runtimes`, 모드, 핀과의 교집합이 빔.
- 역할 이름이 여섯 개 밖임. 이 검사는 이미 있다.

전역 모델 표는 여섯 역할 모두 세 런타임의 `model`과 `effort`를 유지한다. 허용 목록이 Claude를 빼도 Claude 모델 행은 완전해야 한다. 그래서 "정의된 모델이 하나도 안 남는" 상태는 교집합이 빈 상태와 같다. 불완전한 전역 표는 지금의 doctor 경로로 실패한다.

`chef config show --project <경로> --role dev-small`에 라우팅을 추가한다.

```json
{
  "routing": {
    "dev-small": {
      "allowedRuntimes": ["grok"],
      "source": "local",
      "excludedRuntimes": ["claude", "codex"]
    }
  }
}
```

`source`는 `global`, `adapter`, `local`, `unset` 중 하나다. 계산은 정책과 같게 한다. local은 어댑터와 키 단위로 합친 뒤, 그 역할 키가 전역을 교체하는지 본다. `allowedRuntimes` 키가 이긴 객체에 있으면 그 키를 적은 파일이 source다. 이긴 역할 객체에 키가 없으면 `unset`이다. 아래층에 목록이 있었어도 교체된 것이다.

런타임별 모델 행에는 `routing`을 `allowed` 또는 `excluded`로 붙인다. excluded 행의 모델과 effort는 그대로 보여 준다. `--runtime`을 주면 그 런타임 행만 두고, 역할의 `routing` 객체는 유지한다.

디스패치 상태의 `allowedRuntimes`는 입장 때 고정된 유효 목록이다. 실패 결과에는 `errorCode`와 필요하면 `retryAfter`가 있다. 대시보드 문장이나 미션 보고서 문구는 늘리지 않는다. 실행 통계는 이미 관측된 런타임, 모델, effort만 보여 준다.

doctor의 정의 점검은 유효 목록의 런타임만 필수다. Grok만 허용이면 Grok 정의만 보고, Claude와 Codex 정의가 없다는 이유로 FAIL하지 않는다. 선택된 런타임의 정의가 없으면 지금의 FAIL이다.

onboard는 resolve 결과를 그대로 쓰면 된다. 별도 허용 목록 저장소는 없다.

## 구현 때 건드릴 파일

동작은 `plugins/chef/chef/`의 공유 코드에 둔다.

- `plugins/chef/chef/workers/policy.py`: 키 허용, `runtime` 생략, 교집합, 오류 코드.
- `plugins/chef/chef/workers/controller.py`: 후보가 없을 때 `errorCode`와 `retryAfter`를 결과에 넣기. 대기나 목록 밖 재선택은 넣지 않기.
- `plugins/chef/chef/workers/store.py`: 백오프 시각을 실패 결과에 복사할 때만. 백오프 계산은 유지.
- `plugins/chef/chef/workers/config_cli.py`: `routing`, `source`, 행의 `routing`.
- `plugins/chef/chef/guards/subagents.py`: 호스트가 유효 목록 밖일 때 스폰 거부.
- `plugins/chef/skills/mission/references/cross-runtime-workers.md`: 스키마와 우선순위.
- `plugins/chef/skills/mission/references/adapter-schema.md`: 역할 라우팅 문장에 `allowedRuntimes`.
- `plugins/chef/shared/skills/adapter-init.md`: 확인할 때 역할 허용 목록을 같이 보여 주기.
- Claude, Codex, Grok의 `chef-mission` 스킬: 호스트가 그 역할의 유효 목록 밖이면 네이티브 도구 대신 `chef dispatch`. 세 스킬이 같은 문장을 갖고 있다.
- `plugins/chef/grok/skills/chef-run/SKILL.md`: 라우팅을 유지하라는 문장에 역할 허용 목록을 포함.

Codex의 `cross-runtime-workers.md`는 캐노니컬 문서를 가리키는 포인터라 내용 복사가 필요 없다.

바꾸지 않는 파일: `templates/user-config.json`, `tools/generate_role_defaults.py`, `tools/generate_claude_profiles.py`, Hermes 워커, 역할 프롬프트 본문. 허용 목록은 헤더의 모델 값이 아니다. long 프로필의 캐시 설정도 그대로다. 네이티브 스폰이 거부되면 그 프로필은 호출되지 않는다.

구현 PR에서는 플러그인 버전을 같이 올린다. 설정 스키마 버전은 올리지 않는다. 이 설계 커밋은 버전을 올리지 않는다.

## 마이그레이션

기존 `config.json`, `adapter.json`, `local.json`은 수정하지 않아도 된다. `allowedRuntimes`가 없으면 후보, 핀, 모드가 오늘과 같다. `roleRouting.<역할>.runtime` 핀도 그대로 한 서비스다. 핀을 허용 목록으로 다시 쓰지 않는다.

이전 Chef는 역할 규칙의 모르는 키를 거부한다. 이 키를 넣은 설정은 새 버전이 깔린 Claude, Codex, Grok에서만 읽힌다. 오래된 설치는 그 역할 라우팅 전체를 실패로 본다. 자동으로 키를 지우지 않는다.

`configVersion`은 2로 둔다. 완전하지 않은 모델 표를 허용 목록으로 메우지 않는다.

## 테스트

`tools/check_test_budget.py`가 기준이다. 테스트 파일은 400줄 이하다. 수집된 케이스가 300을 넘으면 검사가 실패한다. 코드의 절대 상한은 999이지만, 맞추는 한도는 300이다. 새 케이스는 적게 추가하고, 문장 전체를 기대값으로 두지 않는다. 표시 문구, doctor 문장, 훅이 보여 주는 한국어 문장은 단정하지 않는다.

`tests/integration/workers/test_worker_routing.py`에 구조 단정을 추가한다. 이 파일은 짧아서 400줄 안에 둔다. `tests/unit/test_role_settings.py`는 300줄이 넘어 여기에 더하지 않는다.

- 키를 생략하면 `allowedRuntimes`가 `claude`, `codex`, `grok`이다. `dev-small`만 `["grok"]`이면 그 역할만 줄고 `researcher`는 세 개다.
- `workers.runtimes`가 `["claude", "codex"]`이고 역할이 `["grok"]`이면 `routing_conflict`다.
- `mode`가 `claude`이고 허용 목록이 `["grok"]`이면 `routing_conflict`다.
- 핀 `grok`과 허용 목록 `["grok", "codex"]`의 결과는 `["grok"]`이다. 핀이 목록 밖이면 `routing_conflict`다.
- 모르는 이름, 빈 배열, 중복은 `routing_invalid`이다.
- 위 층의 역할 객체가 `runtime`만 있으면 아래층의 `allowedRuntimes`는 결과에 남지 않는다. 역할 키 자체가 없으면 아래층이 남는다.
- 오류 단정은 예외 종류와 `.code`다. 메시지 문자열은 비교하지 않는다.

서브에이전트 쪽은 기존 가드 테스트에 두 케이스만 더한다. 호스트가 목록 밖이면 판정 코드가 `runtime_allowlist`이고, 호스트가 목록 안이거나 키가 없으면 거부 코드가 비어 있다. `dev-small-long`은 `dev-small`과 같은 판정이다. deny 문장은 비교하지 않는다.

`config show`는 JSON의 `allowedRuntimes`, `source`, 행의 `routing`만 본다. doctor는 유효한 Grok 전용 설정에서 `worker-roles` FAIL이 0인지만 본다. 행 문장은 비교하지 않는다.

디스패치 통합 테스트가 이미 있으면, 허용 목록 밖 런타임이 후보에 없고 백오프만 남았을 때 결과가 `errorCode: rate_limited`이며 목록 밖 런타임으로 `route`가 바뀌지 않는지만 추가한다. 대기 호출이 생기지 않는지도 본다. 새 테스트 파일을 만들지 않아도 되면 만들지 않는다.

실로그인, 실제 레이트 리밋, 호스트 재시작은 이 테스트에 넣지 않는다. 구현 뒤 릴리스 점검에서 대상 호스트의 `config show`와 doctor를 확인한다.

## 대안

역할 모델 행 안에 `enabled: false`를 넣는 안은 쓰지 않는다. 모델 권한은 전역 파일이고, 프로젝트나 `local.json`에서 "이번에는 Grok만"을 적을 수 없다. 행을 지우면 전역 완전성 검사와 네이티브 헤더가 같이 흔들린다.

`roleRouting.runtime` 핀만으로 충분하다는 안은 집합을 표현하지 못한다. Grok만 쓰는 경우는 핀으로도 되지만, 그때는 폴백이 없는 확정이다. 허용 목록의 원소가 하나인 것과 결과는 같고, 둘 이상을 허용하는 경우가 핀으로는 안 된다. 핀은 남겨 둔다.

`workers.runtimes`를 역할 맵으로 바꾸는 안은 전역 목록의 교체 규칙과 기존 테스트를 깨뜨린다. 전역 목록은 모든 역할의 상한으로 유지한다.

역할 규칙을 키 단위로 깊은 병합하는 안은 이번 범위에서 하지 않는다. 오늘은 위 층 역할 객체가 아래 객체를 통째로 바꾼다. 병합으로 바꾸면 `runtime`을 생략한 위 층이 아래 핀을 남긴다. 지금 문서의 교체 의미와 다르다. local과 어댑터의 깊은 병합은 로더에 이미 있으므로 그대로 둔다.

목록 순서를 우선순위로 보는 안은 쓰지 않는다. 우선순위는 계정 `priority`와 지금의 라우터가 맡는다. 배열 순서를 선호로 읽으면 `["grok", "codex"]`가 Grok이 죽을 때까지 Codex를 안 쓰는 뜻인지, 둘 다 후보인지가 헷갈린다. 둘 다 후보다.

소진되면 백오프까지 기다리는 안은 쓰지 않는다. 대기는 입장 잠금과 코디네이터를 붙잡는다. 백오프는 제공자 리셋 시각도 아니다. 재시도는 이미 `--retry`가 있다.

미션 레코드에 역할별 허용 목록을 저장하는 안은 두지 않는다. 재개, 소유권, 요청 층과 세 번째 저장소가 생긴다. 프로젝트 범위는 어댑터와 `local.json`, 전 프로젝트는 전역 파일이 맡는다.

새 최상위 키 `workers.providers`는 만들지 않는다. health provider, 조회 provider, Hermes provider와 이름이 섞인다.

## 열린 질문

1. 네이티브 스폰 거부를 첫 구현에 포함할지. 이 문서는 포함한다. 디스패치만 막으면 Claude 코디네이터의 역할 도구가 허용 목록을 통과한다. 범위를 나누고 싶으면 스폰 거부가 첫 후속이다.
2. `config show`의 `source`가 `local`과 `adapter`를 구분하는 방식이 충분한지. 역할 객체 전체를 위 층이 교체한 경우는 `unset`으로 보인다. 전역에 목록이 있었는데 어댑터가 역할 키로 지운 것을 상태에 "가려짐"으로 남길지는 구현 전에 정하면 된다. 기본 제안은 유효 값과 이긴 출처만 보여 주는 것이다.
3. 허용 목록이 있는 역할의 네이티브 스폰을, 호스트가 목록 안이어도 항상 디스패치로 돌릴지. 기본 제안은 돌리지 않는 것이다. 호스트가 허용되어 있으면 지금의 네이티브 경로를 유지한다.

## 구현 뒤 확인

공유 동작은 Claude, Codex, Grok에 같이 적용하고, 호스트 전용 안내는 각 스킬에만 둔다. Hermes 계약은 이 키를 읽지 않는다. 개발 점검은 `docs/development.md`의 검사 명령으로 한다. 릴리스 점검의 설치와 버전 비교는 구현 PR에서 한다.
