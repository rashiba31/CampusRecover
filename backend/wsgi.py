"""
Production WSGI entrypoint for Gunicorn.
Usage:
    gunicorn --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120 wsgi:app
"""

from app import create_app

app = create_app()
