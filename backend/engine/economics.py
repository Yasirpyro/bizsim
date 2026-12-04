from backend.schemas.models import Blueprint

BPS = 10_000


def assumption(
    blueprint: Blueprint, key: str, default: int, low: int = 0, high: int = 10**9
) -> int:
    """Read a bounded operating assumption from the saved blueprint."""
    item = next((item for item in blueprint.assumption_items if item.key == key), None)
    return min(high, max(low, round(item.value) if item else default))


def owner_draw(blueprint: Blueprint, day: int) -> int:
    monthly = assumption(blueprint, "owner_draw_pkr", blueprint.owner_draw_pkr)
    return monthly * day // 30 - monthly * (day - 1) // 30


def inflated(amount: int, inflation_bps: int) -> int:
    return amount * (BPS + inflation_bps) // BPS
