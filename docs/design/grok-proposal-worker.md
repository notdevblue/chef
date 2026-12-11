# Grok 워커의 셸

상태: 이 문서대로 구현되어 있다. 플러그인 버전은 0.14.27다. `74ac34e`가 Bash를 뺀 것은 되돌렸다.

근거는 Grok Build CLI `2.0.15`의 `--help`와 그 바이너리의 샌드박스 문서다. `--sandbox-writable` 같은 플래그는 없고, 없는 프로필 이름은 `sandbox.toml` 형식을 오류로 보여 준다.

## 실행

Grok 워커는 `--permission-mode bypassPermissions`로 시작한다. `dontAsk`는 미리 허용되지 않은 셸을 헤드리스에서 거절하고, 승인 카드가 없어 턴이 `permission was denied`로 끝날 수 있다. `bypassPermissions`는 그 카드를 만들지 않는다. `deny` 규칙과 PreToolUse 훅은 그대로다.

POSIX에서는 `--sandbox workspace`를 쓴다. 읽기 전용 역할과 감독 검증은 `--sandbox read-only`이고 Bash가 없다. `dev-small`과 `dev-medium`은 Bash와 셸 쿼리 지시를 가진다. 명령마다 `--allow`를 달지 않는다. `Write`, `Edit`, `apply_patch`는 도구 목록에서 빠지고, 제안은 감독자가 검증한 뒤 적용한다.

## 워커 프로세스 밖의 경로

샌드박스 안에서 도는 것은 grok와 그 훅, 그리고 워커 셸이 실행하는 `chef_cli.py query`다. 감독자의 기록은 프로세스가 끝나기 전후에 샌드박스 밖에서 쓴다.

| 경로 | 누가 | 이유 | 처리 |
| --- | --- | --- | --- |
| `/tmp/chef-grok-hook-*/worker-session.json` | SessionStart의 `remember_session` | 관찰된 세션 | 필요. `/tmp`는 `workspace`가 이미 쓴다 |
| `/tmp/chef-grok-hook-*/blocked.json` | 가드 거절의 `acknowledge` | 같은 거절이 반복되면 중단 | 필요. 같은 `/tmp` |
| `/tmp/chef-grok-hook-*/context.json`, `prompt.txt`, `interpreters/` | 감독자가 실행 전에 씀. 훅은 context를 읽음 | 훅 권한과 파이썬 별칭 | 워커가 만들 필요 없음. 위치는 `/tmp` |
| `~/.chef/workers` 색인과 페이로드 | `inspect_records` | 예약 확인 | 읽기만. 락 파일을 만들지 않는다 |
| `~/.chef/workers/attempts/<key>/<token>/project-worker-context.json`, `cancel.json` | 감독자가 묶고, 훅이 읽음 | 컨텍스트가 그 예약의 것인지 | 읽기만 |
| 미션 `ACTIVE`와 상태 디렉터리 | 훅이 소유권을 읽음 | 부모 미션 확인 | 워커 쓰기는 거절. 예외로 열지 않는다 |
| `HAN_GUARD_LOG` | 훅이 있으면 한 줄 추가하고, 실패하면 무시 | 선택 기록 | 필수가 아님 |
| `chef_cli.py query` | 워커 셸 | 작업 공간과 등록된 참조를 읽음 | 쓰지 않음 |
| `~/.grok/sessions` 등 | grok 자신 | 세션 | `workspace`가 `~/.grok` 쓰기를 이미 준다. 설정 파일은 프로필이 쓰기 거부한다 |

파이썬이 플러그인 옆에 `__pycache__`를 쓰려다 실패해도 import는 계속된다. 그 디렉터리를 열지 않는다.

## 추가 쓰기 경로

CLI는 기본 `workspace`에 경로를 더하는 플래그가 없다. 추가 경로는 사용자 `~/.grok/sandbox.toml` 또는 프로젝트 `.grok/sandbox.toml`의 커스텀 프로필이다.

```toml
[profiles.example]
extends = "workspace"
read_only = ["/data"]
read_write = ["/tmp/scratch"]
```

```bash
grok --sandbox example
```

`read_only`와 `read_write`는 글자 그대로의 디렉터리다. `~`는 홈이다. 파일이나 없는 경로는 그 항목만 빠지고 프로필은 시작된다. `--add-dir`은 신뢰된 작업 폴더를 더하는 것이지 `~/.chef`용 쓰기 예외가 아니다. 신뢰되지 않은 폴더는 거절된다.

이 워커에 필수로 샌드박스 밖에 써야 하는 경로는 없다. 커스텀 프로필을 만들지 않고, 어댑터나 `local.json`에 예외 목록을 두지 않는다. 프로젝트 `.grok/sandbox.toml`은 샌드박스 세션이 쓸 수 있어 실행 정책으로 쓰지 않는다. 호스트가 다른 디렉터리가 필요하면 사용자 `sandbox.toml`에 프로필을 둔다.
