"""Test defaults: dev JWT secret, and an in-memory Mongo for API tests."""

from __future__ import annotations

import os

os.environ.setdefault("ENV", "test")
