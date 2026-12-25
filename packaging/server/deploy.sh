#!/bin/bash
# 把网页版的程序放到服务器并重启。数据在 /var/lib/phonescan，不会动。用法：bash packaging/server/deploy.sh [服务器]
# 自己的服务器和网址写在 packaging/server/local.env（不进 git）：HOST=ssh 名字，DOMAIN=网址
set -euo pipefail
cd "$(dirname "$0")/../.."
[ ! -f packaging/server/local.env ] || . packaging/server/local.env
HOST=${1:-${HOST:-}} DOMAIN=${DOMAIN:-}
[ -n "$HOST" ] && [[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "先在 packaging/server/local.env 里写好 HOST 和 DOMAIN"; exit 1; }
COPYFILE_DISABLE=1 tar cz --no-xattrs --exclude .DS_Store --exclude __pycache__ iphone_scan.py models.json sync.py web/server.py web/test_server.py web/site packaging/server/phonescan.service |
  ssh "$HOST" "DOMAIN=$DOMAIN;"'set -e
    id phonescan >/dev/null 2>&1 || useradd --system --home-dir /var/lib/phonescan --shell /usr/sbin/nologin phonescan
    mkdir -p /opt/phonescan && cd /opt/phonescan
    [ -x venv/bin/python ] || python3 -m venv --system-site-packages venv
    venv/bin/python -c "import openpyxl, certifi" 2>/dev/null || venv/bin/pip install -q --no-cache-dir openpyxl==3.1.5 certifi
    rm -rf new && mkdir new && tar xz -C new --no-same-owner && chmod -R u=rwX,go=rX new
    sed -i "s/phonescan\.example\.com/$DOMAIN/" new/packaging/server/phonescan.service
    (cd new && runuser -u phonescan -- env PYTHONDONTWRITEBYTECODE=1 nice -n 15 /opt/phonescan/venv/bin/python web/server.py --test)
    rm -rf old && mkdir old && for f in iphone_scan.py models.json sync.py web; do [ ! -e $f ] || mv $f old/; mv new/$f .; done
    cmp -s new/packaging/server/phonescan.service /etc/systemd/system/phonescan.service || { cp new/packaging/server/phonescan.service /etc/systemd/system/; systemctl daemon-reload; }
    rm -rf new; systemctl enable -q phonescan; systemctl restart phonescan; sleep 2; systemctl is-active phonescan'
