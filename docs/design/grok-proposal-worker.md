# Grok 제안 워커

상태: 아래대로 구현되어 있다. 플러그인 버전은 0.14.24다.

## 남는 것

Cursor-managed 로그인은 `--json-schema`를 받지 않는다. 그 로그인만 스키마를 프롬프트에 넣고, 감독자가 제안을 검증한 뒤 적용한다. API 키와 xAI 로그인은 플래그를 유지한다.

프로세스가 SessionStart 전에 0이 아닌 코드로 끝나면 `errorCode`와 stderr를 남긴다. 종료 코드 0의 도구 경고는 시작 실패가 아니며, 끝난 제안을 버리지 않는다.

`rate_limited`는 쓸 수 있는 후보가 모두 백오프일 때만 쓰고, `retryAfter`는 그 중 가장 이른 만료다. 그 밖의 불가는 `unavailable`에 둔다.

SessionStart의 예약 확인은 `~/.chef`에 잠금을 만들지 않고 레지스트리를 읽는다. 워크스페이스 샌드박스는 `registry.lock.gate`를 만들 수 없고, 훅은 그 예외를 삼켜서 세션 파일을 쓰지 못했다. `/tmp`는 쓸 수 있으므로 세션 파일은 컨텍스트 옆에 둔다.

## 뺀 것

세션 파일을 워크스페이스 `.chef/worker-sessions/`로 옮긴 것. 파일이 없던 이유는 잠금이 먼저 실패해서였지, `/tmp`에 쓰지 못해서가 아니었다.

Grok만 `--session-id`와 다른 세션을 받아들이고, SessionStart를 도구 cwd 검사보다 먼저 기록하고, PascalCase 훅 이름을 따로 보존한 것. 실제 훅은 `verify_reservation`까지 갔으므로 이벤트 이름은 이미 `SessionStart`였다. 세션 id 불일치는 확인되지 않았다.

`session_unacknowledged`와 needs-inspection 결과에 stderr를 붙인 것. 실패를 이름 붙였을 뿐 워커가 제안을 내게 하지 않는다.

`--allow Bash(*chef_cli.py* query *)`, 경로의 따옴표 제거, Read 도구로 유도하는 문장. 허용된 쿼리 한 형태는 실행됐다. 그 다음 모델은 `sha256sum`과 `python -c`로 이미 받은 해시를 다시 계산했고, `dontAsk`가 그 셸을 거절한 뒤 턴을 취소했다. 제안을 적용한 실행은 셸을 쓰지 않고 Read와 Glob만 쓴 경우뿐이었다.

## 원인

Grok `dev-small`과 `dev-medium`은 파일을 직접 고치지 않는다. 모델은 제안을 반환하고, 감독자가 사전 해시를 확인한 뒤 적용한다. Claude는 자기 도구와 권한 설정으로 편집한다. Codex의 구조화 편집은 신뢰된 writer 훅을 탄다.

Grok은 그 계약과 다르게 일반 에이전트로 뜬다. Bash를 주고, `--permission-mode dontAsk`와 `--sandbox workspace`로 실행한다. `dontAsk`는 미리 허용하지 않은 셸을 거절하고 턴을 취소한다. 다시 시도하지 말라고 하므로, 필수 아닌 셸 한 번이 제안 전체를 없앤다.

공유 워커 계약은 모든 백엔드에 셸로 경계 쿼리를 실행하라고 말한다. 제안 프롬프트는 사전 해시를 보여 줘서, 모델이 그 해시를 셸로 다시 계산하게 한다. 샌드박스 훅은 `~/.chef`에 쓸 수 없다. 성공한 실행은 이미 허용된 Read와 Glob만 필요했다. 제안을 반환하는 데는 셸이 필요 없다.

## 구현

제안을 반환하는 Grok `dev-small`과 `dev-medium`에는 Bash를 주지 않는다. 도구는 Read, Grep, Glob뿐이다. 그 워커의 지시에서 셸 쿼리 문단을 뺐다. 해시 재계산을 시키지 않는다. 사전 해시는 감독자가 확인하고, 적용도 감독자가 한다. 예약 확인은 읽기다. 훅은 샌드박스 안에서 돌고 `~/.chef`에 파일을 만들 수 없다.

등록된 프로젝트 쿼리가 필요한 다른 Grok 역할은 그대로다. 그 역할에도 맞지 않는 셸 한 번에 턴이 취소되는 권한 모델을 쓰지 않는다.
