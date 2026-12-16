"""deploy/sudoers-secdash 의 fail2ban-client 허용 규칙 회귀 테스트.

sudoers 의 `*` 는 공백까지 삼킨다. 예전 규칙 `set * banip *` 는
`set sshd action <act> actionban '<임의 명령>' banip 1.2.3.4` 와도 맞았고, fail2ban 은 뒤의 `banip ...`
를 무시한 채 actionban 을 바꿔 다음 차단 때 그 명령을 root 로 실행한다. 그래서 인자를 정규식으로 고정했다.

sudo 는 인자를 공백 하나로 이어 붙인 문자열에 POSIX 확장 정규식(^...$)을 적용한다.
여기 쓰인 패턴(문자 집합, 그룹, ?, +, |)은 Python re 와 의미가 같으므로 re 로 검증한다.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SUDOERS = Path(__file__).resolve().parents[2] / "deploy" / "sudoers-secdash"
CLIENT = "/usr/bin/fail2ban-client"


def _alias(name: str) -> list[str]:
    text = SUDOERS.read_text(encoding="utf-8")
    m = re.search(rf"^Cmnd_Alias {name} = (.*?)(?<!\\)\n", text, re.M | re.S)
    assert m, f"{name} 별칭이 없다"
    body = m.group(1).replace("\\\n", " ")
    return [e.strip() for e in body.split(",") if e.strip()]


def _f2b_allows(args: list[str]) -> bool:
    joined = " ".join(args)
    for entry in _alias("SECDASH_F2B"):
        assert entry.startswith(CLIENT), entry
        spec = entry[len(CLIENT):].strip()
        if spec.startswith("^") and spec.endswith("$"):
            if re.search(spec, joined):
                return True
        elif spec == joined:
            return True
    return False


def test_f2b_rules_have_no_shell_wildcards():
    for entry in _alias("SECDASH_F2B"):
        spec = entry[len(CLIENT):].strip()
        if not (spec.startswith("^") and spec.endswith("$")):
            assert "*" not in spec and "?" not in spec, f"와일드카드는 공백까지 삼킨다: {entry}"


# 대시보드(backend/integrations/fail2ban.py)가 실제로 보내는 호출
@pytest.mark.parametrize("args", [
    ["status"],
    ["banned"],
    ["status", "sshd"],
    ["status", "nginx-http-auth"],
    ["get", "sshd", "banip"],
    ["get", "recidive", "ignoreip"],
    ["set", "sshd", "banip", "203.0.113.2"],
    ["set", "sshd", "unbanip", "203.0.113.2"],
    ["set", "sshd", "banip", "2001:db8::1"],
    ["set", "recidive", "banip", "198.51.100.0/24"],
])
def test_dashboard_calls_are_allowed(args):
    assert _f2b_allows(args), args


@pytest.mark.parametrize("args", [
    # actionban 을 바꿔 root 로 명령 실행 (예전 `set * banip *` 가 허용하던 형태)
    ["set", "sshd", "action", "iptables-multiport", "actionban", "touch /tmp/pwn", "banip", "1.2.3.4"],
    ["set", "sshd action iptables-multiport actionban id", "banip", "1.2.3.4"],
    ["set", "sshd", "banip", "1.2.3.4", "action"],
    ["set", "sshd", "banip", "1.2.3.4 ; id"],
    ["set", "sshd", "addaction", "x"],
    ["set", "sshd", "unbanip", "--all"],
    ["set", "loglevel", "DEBUG"],
    ["set", "logtarget", "/etc/cron.d/x"],
    ["set", "dbfile", "/etc/passwd"],
    ["get", "sshd", "action", "iptables-multiport", "actionban"],
    ["get", "sshd", "banip", "extra"],
    ["status", "sshd", "extra"],
    ["status", "sshd --all"],
    ["start"], ["stop"], ["reload"], ["unban", "--all"], ["add", "x"],
    ["-c", "/tmp/evil", "status"],
    ["status", ""],
])
def test_dangerous_calls_are_denied(args):
    assert not _f2b_allows(args), args


@pytest.mark.skipif(not shutil.which("visudo"), reason="visudo 없음")
def test_sudoers_file_parses():
    r = subprocess.run(["visudo", "-cf", str(SUDOERS)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
