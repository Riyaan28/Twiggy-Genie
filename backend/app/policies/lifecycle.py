"""Order schedule computed once at placement."""

from datetime import datetime, timedelta

from app.core.errors import AppError, ErrorCode

STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
CANCELLABLE = frozenset({"PLACED", "ACCEPTED"})


def schedule(prep: int, eta: int, scale: int, *, cancel_window: int = 30) -> list[int]:
    if scale == 1:
        ready = max(3, prep * 60)
        preparing = min(max(2, cancel_window), ready - 1)
        return [min(2, preparing - 1), preparing, ready, max(eta * 60, ready + 1)]
    offsets = [2, 5, 5 + prep, max(eta, 7 + prep)]
    result: list[int] = []
    for value in offsets:
        seconds = round(value * 60 / scale)
        result.append(max(seconds, result[-1] + 1 if result else 1))
    return result


def status_at(placed: datetime, offsets: list[int], now: datetime) -> str:
    return STAGES[sum(now >= placed + timedelta(seconds=offset) for offset in offsets)]


def require_transition(previous: str, following: str) -> None:
    if following == "CANCELLED" and previous in CANCELLABLE:
        return
    if (previous, following) not in zip(STAGES, STAGES[1:], strict=False):
        raise AppError(ErrorCode.INVALID_TRANSITION)
