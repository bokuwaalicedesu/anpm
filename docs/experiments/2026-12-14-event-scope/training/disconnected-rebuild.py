"""Rebuild stage disconnected-rebuild from source receipts."""

from rebuild import rebuild

rebuild("nomination", "disconnected-rebuild", offline=True)
