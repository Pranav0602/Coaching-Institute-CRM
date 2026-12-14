#!/bin/bash
# Elastic Beanstalk predeploy hook: collect static files and apply
# migrations with the NEW code before it serves traffic, so a deploy that
# adds model fields never runs against a stale schema.
# Runs on every instance before deployment; Django/Postgres migration
# locking makes concurrent runs on multiple instances safe.
set -e

cd /var/app/current

python manage.py collectstatic --noinput
python manage.py migrate --noinput
