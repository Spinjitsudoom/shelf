"""When the Windows tray starts the server again after it stops by itself, and what it writes
in server.log about it. Kept apart from tray.py (which needs Windows) so it can be tested."""

from __future__ import annotations

import time

# A server that ran this long before stopping was working: the count of crashes starts again.
HEALTHY_AFTER = 600
# Quick crashes in a row before the tray stops trying (something is wrong at start).
MAX_QUICK = 5


class Restarts:
    def __init__(self) -> None:
        self.quick = 0

    def reset(self) -> None:
        self.quick = 0

    def stopped(self, exit_code: int | None, ran_for: float) -> tuple[bool, str]:
        """The server stopped by itself after `ran_for` seconds: start it again? And the log line."""
        if ran_for >= HEALTHY_AFTER:
            self.quick = 0
        self.quick += 1
        mins = int(ran_for // 60)
        how = f"after {mins} min" if mins else f"after {int(ran_for)} s"
        said = f"Shelf Server: the server stopped by itself (exit code {exit_code}) {how}"
        if self.quick > MAX_QUICK:
            return False, (f"{said}; it has stopped {self.quick} times in a row, so it isn't started again. "
                           "Choose Restart the server in the tray menu once it's sorted.")
        return True, f"{said}; starting it again"


def stamp() -> str:
    """The time as the server's own log lines give it."""
    t = time.time()
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)) + f",{int(t % 1 * 1000):03d}"
