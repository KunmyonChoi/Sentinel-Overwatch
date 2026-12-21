import datetime

from integrations.accounts import list_accounts


def test_account_states(tmp_path):
    passwd = tmp_path / "passwd"
    passwd.write_text("root:x:0:0:root:/root:/bin/bash\nubuntu:x:1000:1000:Ubuntu:/home/ubuntu:/bin/bash\nalice:x:1001:1001:K:/home/alice:/bin/bash\nbotuser:x:1003:1003::/home/botuser:/bin/bash\nsftponly:x:1004:1004::/home/sftponly:/usr/sbin/nologin\nsecdash:x:997:984::/opt/secdash:/usr/sbin/nologin\n")
    today = (datetime.datetime.now(datetime.timezone.utc) - datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)).days
    shadow = tmp_path / "shadow"
    shadow.write_text(f"root:*:19000:0:99999:7:::\nubuntu:!$6$abc:19000:0:365:14::1:\nalice:$6$abc:19000:0:365:14:::\nbotuser:$6$abc:19000:0:99999:7::{today + 30}:\nsftponly:!:19000:0:99999:7:::\n")
    ll = {"ubuntu": {"when": "2025-01-02T03:04:05+09:00", "host": "203.0.113.10"}, "alice": {"when": "2026-01-02T03:04:05+09:00", "host": "192.0.2.3"}, "botuser": {"when": None, "host": None}}
    res = list_accounts(str(passwd), str(shadow), ll)
    assert res["shadow_readable"]
    by = {a["name"]: a for a in res["accounts"]}
    assert "secdash" not in by                       # 시스템 계정 제외
    assert by["ubuntu"]["state"] == "locked" and by["ubuntu"]["expired"] and by["ubuntu"]["state_ko"] == "잠김 (만료)"
    assert by["ubuntu"]["last_login_host"] == "203.0.113.10"
    assert by["alice"]["state"] == "active" and by["alice"]["password_max_days"] == 365
    assert by["botuser"]["state"] == "active" and by["botuser"]["last_login"] is None   # 미래 만료는 아직 활성
    assert by["sftponly"]["state"] == "disabled"
    assert by["root"]["state"] == "locked" and by["ubuntu"]["commands"]["unlock"] == "sudo usermod -U -e '' ubuntu"
    assert [a["name"] for a in res["accounts"]][0] == "root"


def test_unreadable_shadow_is_reported(tmp_path):
    passwd = tmp_path / "passwd"; passwd.write_text("alice:x:1001:1001::/home/k:/bin/bash\n")
    res = list_accounts(str(passwd), str(tmp_path / "missing"), {})
    assert res["shadow_readable"] is False and res["accounts"][0]["state"] == "unknown"
