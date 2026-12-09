# Grok 워커의 셸

상태: 조사만 했다. `74ac34e`가 Bash를 뺀 것은 회피이고, 이 문서의 제안은 아직 구현하지 않는다. 플러그인 버전은 0.14.24다.

근거는 이 환경에 설치한 Grok Build CLI `2.0.15 (f5c6f2a85b5a, public 1.0.106)`의 `--help`와 그 바이너리에 들어 있는 권한·샌드박스 문서다.

## 권한 모드

`grok --permission-mode`가 받는 값은 `default`, `acceptEdits`, `auto`, `dontAsk`, `bypassPermissions`, `plan`이다.

| 모드 | 승인 없이 실행 | 헤드리스에서 승인이 필요할 때 |
| --- | --- | --- |
| `default` (`ask`) | 읽기 전용 도구와 고정된 읽기 전용 셸 | 물어볼 수 없어 거절 |
| `acceptEdits` | 파일 편집. 그 외는 ask와 같다 | 편집이 아닌 호출은 거절 |
| `auto` | 안전 검사가 통과한 호출 | 검사가 승인으로 넘긴 호출은 거절 |
| `dontAsk` | 미리 허용된 도구와 읽기 전용 셸, `mkdir`, `touch` | 그 외는 묻지 않고 거절 |
| `bypassPermissions` (`--always-approve`, `--yolo`) | 일반 도구 호출 | 승인 카드를 만들지 않는다 |
| `plan` | 계획 파일 외의 편집을 막는다. 셸은 승인 뒤 실행 | 편집 거절은 승인 카드 이전이다 |

`--always-approve`와 `[ui] permission_mode = "always-approve"` 또는 `"bypassPermissions"`는 같은 모드다. 문서는 스크립트, SDK, CI, 에이전트 서버에 이 모드를 쓰라고 한다. `deny` 규칙, 훅, 셸에 맞는 `ask` 규칙은 그대로다.

항상 승인을 끄지 않은 헤드리스 실행에서 승인이 필요한 호출은 실행되지 않는다. stderr는 `permission required: <호출> was not run, as a headless run cannot ask for approval`이고 종료 코드는 0이다. 모델에게는 승인 카드가 거절되었으니 다시 시도하지 말라고 한다. 턴 종료 사유에는 `Turn cancelled because a permission was denied`가 있다. `dontAsk`는 이 경로다.

## 허용과 거절

플래그 `--allow` (`--allowedTools`)와 `--deny` (`--disallowedTools`)는 한 실행의 규칙이다. `--tools`와 `--disallowed-tools`는 도구 목록이지 권한 규칙이 아니다.

`~/.grok/config.toml`과 프로젝트 `.grok/config.toml`의 `[permission]`:

- `allow`, `deny`, `ask`: `Bash(git *)` 같은 문자열
- `rules`: `{ action, tool, pattern }`

평가는 `deny` > `ask` > `allow`다. 프로젝트 파일은 `[permission]`, `[mcp_servers]`, `[plugins]`만 기여한다. `[ui]`와 `[sandbox]`는 사용자 설정이다.

Bash 규칙은 파싱된 단어를 따옴표 없이 한 칸으로 이어 비교한다. 접두사는 글자 그대로이고 단어 경계를 보지 않는다. `*`는 공백을 포함한 전체를 맞춘다. 체인(`&&`, `||`, `;`, `|`)은 `allow`에서 구간마다 맞아야 한다. 나누지 못하는 형태(치환, 백틱, 백그라운드)는 한 덩어리로 묻고, 헤드리스에서는 답이 없어 거절한 뒤 다시 쓰라고 한다.

샌드박스와 권한은 별개다. `--sandbox`와 `GROK_SANDBOX`의 기본 프로필은 `off`, `workspace`, `read-only`, `strict`, `minimal`이다. `workspace`는 어디서나 읽고, 쓰기는 작업 디렉터리, `~/.grok/`, `/tmp`, `/var/tmp`다. `[sandbox] auto_allow_bash`와 `GROK_SANDBOX_AUTO_ALLOW_BASH`는 프로필이 켜져 있을 때 Bash 승인 질문을 건너뛴다. 기본값은 꺼짐이다. 이 스위치가 `dontAsk`의 거절보다 앞서는지는 문서가 말하지 않는다.

## Claude와 Codex

Claude 워커는 `--permission-mode dontAsk`와 `--permission-prompts none`이다. 설정은 같은 모드이고, 허용 목록은 Bash를 뺀 역할 도구에 사용자가 가진 allow, ask, deny를 더한다. Bash는 `--tools`에 남고, 셸은 그 사용자 규칙으로 결정된다. 묻지 못한 호출을 턴 취소로 바꾸는 Grok의 승인 카드 문구는 쓰지 않는다.

Codex `dev-small`과 `dev-medium`은 `--sandbox`를 넘기지 않아 선택된 Codex 정책을 따른다. 읽기 전용과 감독 검증은 `read-only`, 그 외 역할은 `workspace-write`다. 훅을 켜고 `CHEF_WORKER_CONTEXT`를 셸 환경에 넣는다. 승인 모드 플래그는 없다.

## 제안

Grok 워커는 Bash를 가진다. `dev-small`은 지정된 비-Unity 검사를 셸로 실행한다. 안전은 `--sandbox workspace`(읽기 전용 역할은 `read-only`)와 Chef의 PreToolUse 훅이다. 실행 모드는 `bypassPermissions`(`--always-approve`)다. `dontAsk`와 명령마다 다는 `--allow`는 쓰지 않는다.

훅이 한 호출을 거절하면 그 호출만 막히고 사유가 모델에게 간다. 승인 카드가 없어 턴이 `permission was denied`로 취소되지 않는다. 훅이 턴 자체를 멈추는 `hook_stopped`는 별개의 종료다.

`74ac34e`는 되돌려야 한다. Bash와 셸 쿼리 지시를 되돌리고, 권한 모드만 `dontAsk`에서 `bypassPermissions`로 바꾼다. `auto_allow_bash`를 사용자 설정에 쓰는 것은 이 실행의 플래그가 아니다.
