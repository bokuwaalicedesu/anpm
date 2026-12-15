"""Rebuild stage candidate from source receipts."""

from rebuild import rebuild

rebuild("short-scopes", "candidate", offline=False)
