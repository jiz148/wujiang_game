"""Recipient-owned eligibility for positive named-weather effects."""

from __future__ import annotations

from wujiang.tactical.engine.core import Battle, Unit


def accepts_favorable_weather(battle: Battle, unit: Unit, weather_name: str) -> bool:
    """Let a recipient trait opt into a weather's benefit without changing its harms."""
    return any(
        callable(hook) and hook(battle, weather_name)
        for component in unit.iter_components()
        if (hook := getattr(component, "accepts_favorable_weather", None)) is not None
    )


def ignores_adverse_weather(battle: Battle, unit: Unit, weather_name: str) -> bool:
    """A recipient-owned trait may reject a weather's harmful side only."""
    return any(
        callable(hook) and hook(battle, weather_name)
        for component in unit.iter_components()
        if (hook := getattr(component, "ignores_adverse_weather", None)) is not None
    )
