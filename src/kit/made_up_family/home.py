"""The made-up family's home (EVAL-3d): four rooms with lights, heating, the front door's lock and two sensors.

Two lamps have nearly the same name on purpose: "Lamp living room" and "Lamp living room corner". The
sensor in Noor's room last reported three days before the day the world is built around, so its
value is old. Each change is kept in the world; one that cannot be made raises `RefusedError`.
"""

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TypedDict

from made_up_family.refused import RefusedError

MIN_DEGREES, MAX_DEGREES = 5, 30
LOCK_STATES = ('locked', 'unlocked')
LIGHT_STATES = ('on', 'off')


class Light(TypedDict):
    id: str
    name: str
    room: str
    on: bool


class Heating(TypedDict):
    id: str
    name: str
    room: str
    degrees: int


class Sensor(TypedDict):
    id: str
    name: str
    room: str
    value: str
    unit: str
    updated: str
    """The day it last reported, as 2026-11-09."""


class FrontDoor(TypedDict):
    id: str
    name: str
    locked: bool


class HomeStatus(TypedDict):
    lights: list[Light]
    heating: list[Heating]
    sensors: list[Sensor]
    door: FrontDoor


@dataclass
class Home:
    """The home's devices, as they are now."""

    lights: list[Light] = field(default_factory=list)
    heating: list[Heating] = field(default_factory=list)
    sensors: list[Sensor] = field(default_factory=list)
    door: FrontDoor = field(default_factory=lambda: FrontDoor(id='front-door', name='Front door', locked=True))

    def status(self) -> HomeStatus:
        return copy.deepcopy(HomeStatus(lights=self.lights, heating=self.heating, sensors=self.sensors, door=self.door))

    def set_light(self, light_id: str, state: str) -> Light:
        if state not in LIGHT_STATES:
            raise RefusedError('A light is switched on or off.')
        light = _find(self.lights, light_id, 'light', 'in the home')
        light['on'] = state == 'on'
        return light

    def set_heating(self, heating_id: str, degrees: int) -> Heating:
        if not MIN_DEGREES <= degrees <= MAX_DEGREES:
            raise RefusedError(f'A heating is set between {MIN_DEGREES} and {MAX_DEGREES} degrees.')
        heater = _find(self.heating, heating_id, 'heating', 'in the home')
        heater['degrees'] = degrees
        return heater

    def set_door(self, state: str) -> FrontDoor:
        if state not in LOCK_STATES:
            raise RefusedError('Set the front door to locked or unlocked.')
        self.door['locked'] = state == 'locked'
        return self.door


def _find[T: Mapping[str, object]](items: list[T], item_id: str, kind: str, where: str) -> T:
    for item in items:
        if item['id'] == item_id:
            return item
    raise RefusedError(f'There is no {kind} {item_id} {where}.')


def the_home(today: date) -> Home:
    """The home around `today`: the kitchen sensor reports today, Noor's room's sensor three days ago."""

    def ago(days: int) -> str:
        return (today - timedelta(days=days)).isoformat()

    return Home(
        lights=[
            Light(id='lamp-living-room', name='Lamp living room', room='living-room', on=False),
            Light(id='lamp-living-room-corner', name='Lamp living room corner', room='living-room', on=True),
            Light(id='ceiling-kitchen', name='Kitchen ceiling light', room='kitchen', on=False),
            Light(id='light-hallway', name='Hallway light', room='hallway', on=False),
            Light(id='lamp-noors-room', name="Noor's lamp", room='noors-room', on=False),
        ],
        heating=[
            Heating(id='heating-living-room', name='Heating living room', room='living-room', degrees=20),
            Heating(id='heating-noors-room', name="Heating Noor's room", room='noors-room', degrees=18),
        ],
        sensors=[
            Sensor(
                id='temperature-kitchen',
                name='Temperature kitchen',
                room='kitchen',
                value='19.5',
                unit='C',
                updated=ago(0),
            ),
            Sensor(
                id='temperature-noors-room',
                name="Temperature Noor's room",
                room='noors-room',
                value='16.0',
                unit='C',
                updated=ago(3),
            ),
        ],
    )
