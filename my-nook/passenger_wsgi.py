"""Passenger WSGI entry point for cPanel (see ARCHITECTURE.md §6).

Passenger imports `application` from this module. Keep it thin; the app is built
by the factory in app/__init__.py.
"""
from app import create_app

application = create_app()
