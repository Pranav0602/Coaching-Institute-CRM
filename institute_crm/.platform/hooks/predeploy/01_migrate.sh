#!/bin/bash
# Elastic Beanstalk predeploy hook: collect static files and apply
# migrations with the NEW code before it serves traffic, so a deploy that
# adds model fields never runs against a stale schema.
# Runs on every instance before deployment; Django/Postgres migration
# locking makes concurrent runs on multiple instances safe.
#
# On the Python 3.13 / Amazon Linux 2023 platform there is no bare
# `python` on the PATH inside hooks (exit 127); the staged deployment's
# packages live in a virtualenv under /var/app/venv/staging-*. Use that
# venv's interpreter directly. A previous failed deployment may have left
# older staging venvs behind, so pick the most recently created one.
set -e

cd /var/app/current

VENV=$(ls -td /var/app/venv/staging-* 2>/dev/null | head -n 1)
if [ -z "$VENV" ] || [ ! -x "$VENV/bin/python" ]; then
    echo "No staged virtualenv found under /var/app/venv (looked for staging-*/bin/python); cannot run Django commands." >&2
    exit 1
fi

"$VENV/bin/python" manage.py collectstatic --noinput
"$VENV/bin/python" manage.py migrate --noinput
