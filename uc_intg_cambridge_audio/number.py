"""
Cambridge Audio number entities (Remote firmware 2.14.0+).

:copyright: (c) 2026 by Meir Miyara.
:license: MPL-2.0, see LICENSE for more details.
"""

import logging
from dataclasses import dataclass
from typing import Any, Callable

from ucapi import StatusCodes, number
from ucapi_framework import NumberEntity

from uc_intg_cambridge_audio.config import CambridgeConfig
from uc_intg_cambridge_audio.device import CambridgeDevice

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class NumberSpec:
    key: str
    name: str
    getter: Callable[[CambridgeDevice], int | None]
    method: str
    minimum: int
    maximum: int
    feature: str
    unit: str = ""


SPECS: list[NumberSpec] = [
    NumberSpec("balance", "Balance", lambda d: d.audio.balance if d.audio else None, "set_balance", -15, 15, "balance"),
    NumberSpec(
        "room_correction_intensity",
        "Room Correction Intensity",
        lambda d: d.audio.tilt_eq.intensity if d.audio and d.audio.tilt_eq else None,
        "set_room_correction_intensity",
        -15,
        15,
        "room_correction",
    ),
    NumberSpec(
        "volume_limit",
        "Volume Limit",
        lambda d: d.audio.volume_limit_percent if d.audio else None,
        "set_volume_limit",
        1,
        100,
        "volume_limit",
        "%",
    ),
]


class CambridgeNumber(NumberEntity):
    def __init__(self, spec: NumberSpec, device_config: CambridgeConfig, device: CambridgeDevice) -> None:
        self._device = device
        self._spec = spec
        options: dict[str, Any] = {
            number.Options.MIN: spec.minimum,
            number.Options.MAX: spec.maximum,
            number.Options.STEP: 1,
            number.Options.DECIMALS: 0,
            number.Options.DISPLAY_MODE: number.DisplayMode.SLIDER,
        }
        if spec.unit:
            options[number.Options.UNIT] = spec.unit
        super().__init__(
            f"number.{device_config.identifier}.{spec.key}",
            f"{device_config.name} {spec.name}",
            [],
            {number.Attributes.STATE: number.States.UNKNOWN, number.Attributes.VALUE: None},
            options=options,
            cmd_handler=self._handle_command,
        )
        self.subscribe_to_device(device)

    async def sync_state(self) -> None:
        if not self._device.available:
            self.update({number.Attributes.STATE: number.States.UNAVAILABLE})
            return
        self.update(
            {
                number.Attributes.STATE: number.States.ON,
                number.Attributes.VALUE: self._spec.getter(self._device),
            }
        )

    async def _handle_command(self, entity: Any, cmd_id: str, params: dict[str, Any] | None = None, *_a: Any) -> StatusCodes:
        params = params or {}
        current = self._spec.getter(self._device)
        base = current if current is not None else max(self._spec.minimum, min(self._spec.maximum, 0))
        step = params.get("step") or 1
        try:
            if cmd_id == number.Commands.SET_VALUE and "value" in params:
                target = float(params["value"])
            elif cmd_id == number.Commands.INCREMENT:
                target = base + float(step)
            elif cmd_id == number.Commands.DECREMENT:
                target = base - float(step)
            else:
                return StatusCodes.NOT_IMPLEMENTED
        except (TypeError, ValueError):
            return StatusCodes.BAD_REQUEST
        target_int = max(self._spec.minimum, min(self._spec.maximum, round(target)))
        try:
            await self._device.send(self._spec.method, target_int)
        except Exception as err:  # pylint: disable=broad-exception-caught
            _LOG.error("[%s] Number command failed: %s", self.id, err)
            return StatusCodes.SERVER_ERROR
        return StatusCodes.OK


def create_numbers(device_config: CambridgeConfig, device: CambridgeDevice) -> list[CambridgeNumber]:
    features = device_config.features
    return [
        CambridgeNumber(spec, device_config, device)
        for spec in SPECS
        if features is None or spec.feature in features
    ]
