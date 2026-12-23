"""Order schedule computed once at placement."""

from datetime import datetime, timedelta

STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")


def schedule(prep: int, eta: int, scale: int) -> list[int]:
    offsets = [2, 5, 5 + prep, max(eta, 7 + prep)]
    result: list[int] = []
    for value in offsets:
        seconds = round(value * 60 / scale)
        result.append(max(seconds, result[-1] + 1 if result else 1))
    return result


def status_at(placed: datetime, offsets: list[int], now: datetime) -> str:
    return STAGES[sum(now >= placed + timedelta(seconds=offset) for offset in offsets)]
