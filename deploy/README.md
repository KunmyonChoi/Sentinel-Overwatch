# 배포 가이드

이 대시보드는 검증된 호스트 도구 위에서 동작하는 **뷰/트리아지 계층**입니다.

| 기능 | 진실 원천 | 대시보드의 역할 |
|---|---|---|
| IP 차단 | fail2ban (`sshd` jail) | 차단 목록 동기화, 수동 차단/해제 요청, 미연동 시 "차단 권고" 표시 |
| SSH/sudo/계정 이벤트 | rsyslog `/var/log/auth.log` | 구조화, 상관 분석(브루트포스, 실패 후 성공, 새 IP), 한국어 안내 |
| 포트 스캔 | ufw 차단 로그 `/var/log/ufw.log` | 막힌 포트 스캔은 이벤트·하루 요약으로만, 스캔 뒤 SSH 시도·실제 연결이나 내부망 스캔만 경고 (숫자는 최소치, 자동 차단 없음) |
| 패키지 변경/보안 업데이트 | dpkg.log, `apt list --upgradable` | 이벤트화, 미적용 보안 업데이트 알림 |
| 파일/영속화 무결성 | 자체 SHA-256 + DB 기준선 | diff 첨부 알림 (AIDE 가 있으면 병행 권장) |
| 프로세스/네트워크 | /proc (psutil) | 리버스 셸·임시 디렉터리 실행·새 리스너 탐지 |
| 취약점 | Ubuntu USN JSON ↔ 설치 패키지 | 이 호스트에 실제 영향 있는 공지만 알림 |
| 명령 실행·파일 쓰기 주체 | auditd (`rules.d/secdash.rules`) | 도구 실행 즉시 탐지, 무결성 알림에 "누가 썼나" 첨부 |
| 설정 강화 감사 | Lynis (cron 04:15) | 새 경고·지수 하락만 알림, 제안은 작업 목록 |

## 설치

권장: 빌드 머신에서 압축본을 만들어 배포한다. 대상 서버에 git/node 가 필요 없다.

```bash
deploy/build-release.sh [--wheels]                     # 빌드 머신
sha256sum -c secdash-<ver>.tar.gz.sha256 && tar xzf secdash-<ver>.tar.gz
sudo secdash-<ver>/deploy/install.sh                   # 대상 서버
```

압축본에는 backend, 빌드된 frontend/dist, deploy, VERSION/RELEASE(커밋·빌드 시각)가 들어 있고 venv·DB·토큰·.env·로그는 포함되지 않는다. `--wheels` 로 pip 휠을 넣으면 인터넷이 없는 서버에도 설치된다(같은 아키텍처·파이썬 버전에서 빌드).

서버별로 설치 후 채우는 것: `/etc/secdash/secdash.env`(**관리자 IP `SECDASH_F2B_IGNOREIP` — 원격 서버라면 반드시**, Slack 웹훅, 토큰 고정 등), `harden.sh` 플래그. Slack 알림 제목에는 호스트명이 붙어 여러 서버가 같은 웹훅을 써도 구분된다.

저장소를 직접 clone 한 경우(npm 필요):

```bash
sudo deploy/install.sh
```

스크립트가 하는 일:
1. fail2ban / rsyslog / auditd / lynis 설치·활성화, 호스트 도구 설정 반영(`apply-host-config.sh`)
2. 전용 계정 `secdash` 생성 (+ `adm` 그룹: auth.log·ufw.log 읽기)
3. `/opt/secdash` 에 복사, venv 생성(휠이 있으면 오프라인 설치), 빌드된 dist 가 없을 때만 npm 빌드
4. `/etc/secdash/secdash.env` 설정 파일
5. `/etc/sudoers.d/secdash` (fail2ban-client·방화벽/docker 읽기·권한 조치 진입점만, 인자까지 고정) 와 systemd 유닛 설치
6. 서비스 시작, API 토큰 출력

## 호스트 도구 설정

`deploy/apply-host-config.sh` 가 fail2ban 보강(`jail.d/secdash.conf`: ignoreip, bantime.increment, recidive), auditd 규칙, Lynis 크론을 설치한다. install.sh 와 update.sh 가 자동 호출한다. `ignoreip` 는 `/etc/secdash/secdash.env` 의 `SECDASH_F2B_IGNOREIP` 를 더해 만들므로, 관리자 대역은 그 파일에 적고 이 스크립트를 다시 실행한다(`/etc/fail2ban/jail.d/secdash.conf` 에 직접 적으면 다음 업데이트에서 지워진다).

## 원격 서버: 자기 자신을 차단하지 않게

원격 서버에서 관리자 IP 가 차단되면 SSH 로 다시 들어올 수 없다(`recidive` 에 걸리면 1주일, 모든 포트).
fail2ban 의 `ignoreip` 는 로그 분석으로 생긴 차단만 막고 `fail2ban-client set <jail> banip` 으로 넣는 차단은
막지 않는다. 대시보드의 자동·수동 차단은 그 명령을 쓰므로, 대시보드는 차단 전에 다음 주소를 거른다
(`backend/admin_guard.py`). 걸러진 경우 차단하지 않고 '차단 보류' 이벤트에 이유를 남긴다.

1. 루프백
2. `SECDASH_F2B_IGNOREIP` 에 적은 관리자 IP·대역
3. fail2ban 이 지금 쓰는 `ignoreip`
4. 로그인을 마치고 열려 있는 SSH 세션의 상대 주소 — 인증 전 연결(비밀번호를 찍어보는 중인 공격자)은 해당하지 않는다

또 공개키 거부(`Failed publickey`)는 브루트포스로 세지 않는다. 에이전트에 키가 여럿이면 올바른 키를 내기 전에
거부된 키마다 한 줄씩 남기 때문이다(fail2ban 기본 필터와 같은 기준).

그래도 **관리자 IP 는 `SECDASH_F2B_IGNOREIP` 에 적어 두는 것이 가장 확실하다.** 4번은 이미 로그인해 있을 때만
보호하고, fail2ban 자신의 차단은 1·2번(`ignoreip`)으로만 막힌다. `apply-host-config.sh` 는 목록이 비어 있으면
지금 접속한 주소를 보여주며 경고한다.

이미 차단됐다면 콘솔(클라우드 콘솔·IPMI)이나 다른 주소에서 들어가 두 jail 모두에서 푼다:

```bash
sudo fail2ban-client set sshd unbanip <내 IP>
sudo fail2ban-client set recidive unbanip <내 IP>
```

## Lynis 프로파일 (수용·해결 항목 제외)

`deploy/lynis-custom.prf` 는 이 서버에서 '수용' 또는 '이미 다른 방식으로 해결' 로 결정한 테스트를 `skip-test=` 로 건너뛴다. 강화 작업 목록에는 아직 결정하지 않은 항목만 남는다. 결정을 바꾸면 줄을 지우거나 추가하고 `sudo deploy/apply-host-config.sh` 를 실행한다.

주의: Lynis 는 프로파일에 ASCII 외 문자가 있으면 실행을 중단한다(보안 조치). 파일은 영문 주석만 쓴다. 결정 근거:

| 테스트 | 결정 | 근거 |
|---|---|---|
| FINT-4350, ACCT-9622, ACCT-9626 | 이미 해결 | 무결성 감시·auditd execve·리소스 감시가 담당 |
| HRDN-7222 | 수용 | GPU 개발 서버라 컴파일러 제한 불가 |
| HRDN-7230 | 수용 | 외부 파일 유입 경로 없음. 생기면 ClamAV 정기 스캔 검토 |
| FILE-6310 | 수용 | 별도 파티션은 재설치 필요. 디스크 사용률 알림으로 대체 |
| FIRE-4513, KRNL-6000 잔여 | 수용 | docker 관리 규칙, GPU 도구용 sysctl 은 의도적 결정 |
| PRNT-2307 | 해당 없음 | CUPS 마스크됨 (인쇄 불필요) |
| SSH-7408 잔여 (AllowTcpForwarding, AllowAgentForwarding, MaxSessions, Port) | 수용 | ssh -L 터널과 개발 편의. LogLevel/MaxAuthTries/ClientAlive/TCPKeepAlive/X11 은 적용 |
| TIME-3185 | 이미 해결 | Lynis 3.0.9 가 보는 파일은 최신 systemd 에서 갱신되지 않음. 대시보드가 timedatectl 로 동기화 여부를 직접 감시 |
| BOOT-5264 | 수용 | 강화 여부와 무관하게 항상 나오는 제안. 서비스별로 `systemd-analyze security` 로 검토 |
| LOGG-2190 | 수용 | 데스크톱 memfd 등 정상 항목이 대부분. 옛 라이브러리는 `harden.sh` 의 needrestart 단계가 점검 |
| AUTH-9284 | 수용 | 2026-12-21 검토: 서비스 전용 계정과 의도적으로 비활성화한 계정뿐 |
| LOGG-2154 | 수용 | 로그를 받을 상시 가동 장비 없음. 생기면 원격 전송 재검토 |
| TOOL-5002, NAME-4028, DEB-0810 | 해당 없음 | 단독 호스트, 대화형 잡음 |

## 강화 스크립트 (Lynis 후속)

```bash
sudo deploy/harden.sh          # dry-run: 점검 결과와 변경 예정 목록 (아무것도 바꾸지 않음)
sudo deploy/harden.sh --apply  # 적용
```

적용 항목: grpck 불일치 시 gshadow 동기화, 진단 패키지(needrestart 등), 옛 커널 정리(실행 중·최신·직전 1개 유지), 홈 디렉터리 750, 비밀번호 만료 정책(365/14), sysctl(docker 와 무관한 것만), login.defs(umask 027 등), 코어 덤프 비활성화, 미사용 프로토콜 모듈 차단, 민감 파일 권한(crontab·sshd_config·grub.cfg 600, cron 디렉터리 700), 로그인 배너, SSH 강화(LogLevel VERBOSE, MaxAuthTries 3, ClientAlive, X11 off), 제거된 패키지 잔재 purge.

선택 플래그:

| 플래그 | 용도 |
|---|---|
| `--disable-usb-storage` | USB 저장장치 드라이버 차단 (물리 접근 가능한 서버). 대시보드 시스템 상태 패널에서 상태와 일시 해제 명령 확인 |
| `--grub-password-hash '<hash>'` | GRUB 메뉴 편집에 비밀번호 (`grub-mkpasswd-pbkdf2` 로 생성). 기본 항목은 unrestricted 라 무인 재부팅은 그대로 |
| `--remove-nginx` | 서버 블록이 없는 nginx 제거 (서비스 중이면 건너뜀) |
| `--disable-cups` | CUPS 중지·마스크 |
| `--keep-x11` | SSH X11Forwarding 유지 |

건드리지 않는 것: docker 와 충돌하는 rp_filter/ip_forward, 개발을 막는 컴파일러 제한, ssh -L 터널에 필요한 AllowTcpForwarding. 패키지를 설치·제거하는 단계는 `autoremove` 를 쓰지 않고 대상을 명시한다.

## 업데이트

```bash
sudo deploy/update.sh          # 코드만 반영하고 재시작 (DB·토큰·로그 유지)
sudo deploy/update.sh --deps   # requirements 가 바뀐 경우
```

`update.sh` 는 저장소의 `frontend/dist` 를 그대로 올린다. 개발용 `start.sh` 는 `frontend/.env.local` 에 개발 토큰을
적으므로, 그 상태로 빌드한 dist 에는 토큰이 박힌다. `update.sh` 는 그런 dist 를 발견하면 웹 화면을 올리지 않고
알린다 — 올리기 전에 `(cd frontend && VITE_API_TOKEN= npx vite build)` 로 다시 빌드한다.

## 권한 모델

| 필요 권한 | 제공 방법 | 용도 |
|---|---|---|
| auth.log·ufw.log 읽기 | `adm` 그룹 | SSH/sudo 이벤트, 방화벽이 막은 포트 스캔 |
| /etc/shadow, 다른 홈의 authorized_keys, cron spool | `CAP_DAC_READ_SEARCH` | 무결성 감시 |
| 다른 사용자 프로세스의 exe/fd | `CAP_SYS_PTRACE` | 리버스 셸/임시 실행 탐지 |
| 소켓 → 프로세스 귀속 | `CAP_NET_ADMIN` | 리스너 프로세스 확인 |
| fail2ban 제어 | `sudo -n fail2ban-client` (sudoers) | 차단/해제 |

권한이 없으면 대시보드는 **조용히 넘어가지 않고** 모니터 상태 패널에 `제한/중단` 과 해결 명령을 표시합니다.

## 접근

백엔드는 127.0.0.1:8000 에만 바인드합니다. 원격에서는 SSH 터널을 쓰세요.

```bash
ssh -L 8000:127.0.0.1:8000 user@server
# 브라우저: http://127.0.0.1:8000  → 토큰 입력 (서버의 /opt/secdash/backend/.api_token)
```

모든 `/api` 요청은 `X-API-Token` 헤더가 필요합니다. 커스텀 헤더라 브라우저 CSRF 로는 호출할 수 없습니다.

## 시뮬레이션 (탐지 파이프라인 점검)

운영 서버에서는 실제 로그를 건드리지 않도록 `SECDASH_AUTH_LOG`·`SECDASH_UFW_LOG` 를 테스트 파일로 바꿔 별도 인스턴스로 실행하세요.

```bash
cd backend && SECDASH_AUTH_LOG=./test_auth.log SECDASH_UFW_LOG=./test_ufw.log SECDASH_PORT=8001 venv/bin/python app.py &
python3 ../simulate_attack.py
```

시뮬레이션 이벤트/알림은 `TEST DATA` 로 표시되며 DEFCON 과 Slack 알림에는 영향을 주지 않습니다.
