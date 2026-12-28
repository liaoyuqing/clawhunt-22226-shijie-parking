"""Process-wide serialization for SQLite write transactions.

SQLite allows a single writer. All mutating requests take this re-entrant lock
before starting their unit of work, so decisions, recomputations and webhook
events are applied one at a time and version checks cannot interleave.
"""

from __future__ import annotations

import threading

WRITE_LOCK = threading.RLock()
