"""Elastic Beanstalk WSGI shim.

The real Django WSGI entry point is ``institute_crm.wsgi`` (nested package).
Elastic Beanstalk's Python platform looks for ``wsgi.py`` at the application
root, so this shim re-exports it. The Procfile points gunicorn directly at
``institute_crm.wsgi:application``; this file exists for the platform's
default WSGIPath discovery.
"""

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "institute_crm.settings")

from institute_crm.wsgi import application  # noqa: E402,F401
