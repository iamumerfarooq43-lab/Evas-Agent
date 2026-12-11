"""
speech/mic.py

Microphone selection shared by the listener and the barge-in monitor.
"""

import sounddevice as sd

from config import settings
from utils.logger import logger


def selected_device() -> int | str | None:
    device: int | str | None = settings.MICROPHONE_DEVICE or None
    if isinstance(device, str) and device.isdigit():
        device = int(device)
    return device


def resolve_input(sample_rate: int) -> tuple[int | str | None, int]:
    """Return (device, rate): `sample_rate` if supported, else the device default."""
    device = selected_device()
    device_info = sd.query_devices(device=device, kind="input")
    try:
        sd.check_input_settings(
            device=device, samplerate=sample_rate, channels=1, dtype="float32"
        )
        return device, sample_rate
    except sd.PortAudioError:
        rate = int(device_info["default_samplerate"])
        sd.check_input_settings(device=device, samplerate=rate, channels=1, dtype="float32")
        logger.info(
            f"[mic] Using microphone rate {rate} Hz; will resample to {sample_rate} Hz."
        )
        return device, rate
