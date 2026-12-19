# Kept only for backwards compatibility with old start commands.
# Use "gunicorn backend.wsgi:application".
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')

application = get_wsgi_application()
