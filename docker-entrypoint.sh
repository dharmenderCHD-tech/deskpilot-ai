#!/bin/sh
set -e

chown -R deskpilot:deskpilot /data
exec su -s /bin/sh deskpilot -c "exec gunicorn --bind 0.0.0.0:5020 --workers 2 --timeout 30 run:app"
