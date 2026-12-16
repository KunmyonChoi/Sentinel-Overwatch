#!/bin/bash
# 운영 인스턴스(/opt/secdash) 에 코드 변경만 반영하고 재시작한다. root 로 실행.
#   sudo deploy/update.sh            # 백엔드 + (빌드돼 있으면) 프론트엔드 dist
# DB, API 토큰, 로그, venv 는 건드리지 않는다. 의존성이 바뀌었으면 --deps 를 붙인다.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"
DEST=/opt/secdash

rsync -a --exclude venv --exclude '*.db*' --exclude .api_token --exclude logs --exclude __pycache__ --exclude .env --exclude tests "$SRC/backend/" "$DEST/backend/"
# 개발용 start.sh 는 frontend/.env.local 에 개발 토큰(VITE_API_TOKEN)을 적는다. 그 상태로 빌드한 dist 에는
# 토큰이 박힌다. 그런 dist 는 운영에 올리지 않는다 — 기존 운영 화면을 그대로 두고 알린다.
copy_dist=1
if [ -d "$SRC/frontend/dist" ] && [ -f "$SRC/frontend/.env.local" ]; then
    dev_token=$(sed -n 's/^VITE_API_TOKEN=//p' "$SRC/frontend/.env.local" | tail -1)
    if [ -n "$dev_token" ] && grep -rqF -- "$dev_token" "$SRC/frontend/dist"; then
        copy_dist=0
        echo "!! frontend/dist 에 개발 토큰이 들어 있어 웹 화면은 올리지 않습니다 (운영 화면은 그대로)."
        echo "   다시 빌드하세요: (cd frontend && VITE_API_TOKEN= npx vite build) 후 이 스크립트를 다시 실행"
    fi
fi
[ $copy_dist -eq 1 ] && [ -d "$SRC/frontend/dist" ] && rsync -a --delete "$SRC/frontend/dist/" "$DEST/frontend/dist/"
rsync -a "$SRC/deploy/" "$DEST/deploy/"
[ -d "$SRC/docs" ] && rsync -a --delete "$SRC/docs/" "$DEST/docs/"
for f in VERSION README.md; do [ -f "$SRC/$f" ] && cp "$SRC/$f" "$DEST/"; done
if [ "${1:-}" = "--deps" ]; then
    "$DEST/backend/venv/bin/pip" install -q -r "$DEST/backend/requirements.txt"
fi
if ! cmp -s "$SRC/deploy/secdash.service" /etc/systemd/system/secdash.service; then
    install -m 0644 "$SRC/deploy/secdash.service" /etc/systemd/system/secdash.service
    systemctl daemon-reload
fi
# root 로 실행되는 조치 코드는 서비스 트리 밖에 root 소유로 둔다.
# /opt/secdash 아래는 secdash 계정이 쓸 수 있으므로, 그 안의 파일을 sudo 로 실행하면
# 서비스가 침해되는 순간 NOPASSWD 규칙을 타고 그대로 root 가 된다.
install -d -m 0755 -o root -g root /usr/local/lib/secdash
install -m 0644 -o root -g root "$SRC/backend/fix_permissions.py"              /usr/local/lib/secdash/fix_permissions.py
install -m 0644 -o root -g root "$SRC/backend/integrations/permissions_scan.py" /usr/local/lib/secdash/permissions_scan.py
install -m 0755 -o root -g root "$SRC/deploy/fix-permissions.sh"               /usr/local/sbin/secdash-fix-permissions
# 배포본에 남는 사본은 실행 경로가 아니다. 혼동을 막기 위해 실행 비트를 뗀다.
chmod a-x "$DEST/deploy/fix-permissions.sh" 2>/dev/null || true

if ! cmp -s "$SRC/deploy/sudoers-secdash" /etc/sudoers.d/secdash; then
    # 설치 전에 검사한다. 문법이 틀린 파일이 /etc/sudoers.d 에 들어가면 sudo 전체가 멈춘다.
    visudo -cf "$SRC/deploy/sudoers-secdash" || { echo "sudoers-secdash 문법 오류 — 설치하지 않음" >&2; exit 1; }
    install -m 0440 -o root -g root "$SRC/deploy/sudoers-secdash" /etc/sudoers.d/secdash
fi
"$SRC/deploy/apply-host-config.sh" "$SRC"
chown -R secdash:secdash "$DEST/backend" "$DEST/frontend" "$DEST/docs" 2>/dev/null || true
systemctl restart secdash
sleep 6
systemctl --no-pager --lines=3 status secdash | head -5
TOKEN=$(cat "$DEST/backend/.api_token")
curl -s -H "X-API-Token: $TOKEN" http://127.0.0.1:8000/api/monitors | python3 -c "import sys,json; [print(f\"{m['name']:20} {m['health']:9} {m['health_reason']}\") for m in json.load(sys.stdin)]"
