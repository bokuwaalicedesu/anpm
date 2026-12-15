"""Rebuild stage nomination from source receipts."""

from rebuild import rebuild

rebuild("candidate", "nomination", offline=False)
