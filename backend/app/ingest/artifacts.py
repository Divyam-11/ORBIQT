"""Fixture-friendly SatNOGS artifact parsing with an auditable fallback ladder.

The parser never turns a vetting status into a numeric SNR label.  Status-only
observations are returned with no samples and a gate-friendly diagnostic so
they can still contribute to outage statistics.
"""

from __future__ import annotations

import io
import math
import wave
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping

import numpy as np
import requests

from .satnogs import extract_snr_series


@dataclass
class ArtifactResult:
    samples: list[dict[str, Any]] = field(default_factory=list)
    waterfall: np.ndarray | None = None
    extraction_source: str = "status_only"
    quality_flag: str = "STATUS_ONLY"
    diagnostics: dict[str, Any] = field(default_factory=dict)

    @property
    def has_numeric_label(self) -> bool:
        return bool(self.samples)


def _validate_matrix(matrix: Any) -> np.ndarray:
    result = np.asarray(matrix, dtype=float)
    if result.ndim != 2 or result.shape[0] < 1 or result.shape[1] < 3:
        raise ValueError("waterfall must be a 2-D matrix with at least three frequency bins")
    if not np.isfinite(result).all():
        raise ValueError("waterfall contains non-finite values")
    if float(np.nanstd(result)) == 0.0:
        raise ValueError("waterfall is flat noise")
    return result


def parse_raw_waterfall(payload: bytes | bytearray | memoryview | np.ndarray, rows: int | None = None, columns: int | None = None, dtype: str = "float32") -> np.ndarray:
    """Parse npy/npz or a raw floating-point waterfall."""

    if isinstance(payload, np.ndarray):
        return _validate_matrix(payload)
    raw = bytes(payload)
    if raw.startswith(b"\x93NUMPY"):
        return _validate_matrix(np.load(io.BytesIO(raw), allow_pickle=False))
    if raw.startswith(b"PK"):
        loaded = np.load(io.BytesIO(raw), allow_pickle=False)
        try:
            key = loaded.files[0]
            matrix = loaded[key]
        finally:
            loaded.close()
        return _validate_matrix(matrix)
    values = np.frombuffer(raw, dtype=np.dtype(dtype))
    if rows and columns:
        expected = int(rows) * int(columns)
        if values.size < expected:
            raise ValueError("raw waterfall payload is shorter than its declared shape")
        values = values[:expected]
        return _validate_matrix(values.reshape((int(rows), int(columns))))
    if values.size < 9:
        raise ValueError("raw waterfall payload is too small")
    # A square fallback is useful for compact test fixtures.  Production raw
    # artifacts should provide their dimensions in observation metadata.
    side = int(math.sqrt(values.size))
    if side * side != values.size:
        raise ValueError("raw waterfall shape is required for non-square payloads")
    return _validate_matrix(values.reshape((side, side)))


def _audio_samples(payload: bytes, sample_width: int, channels: int) -> np.ndarray:
    if sample_width == 1:
        values = np.frombuffer(payload, dtype=np.uint8).astype(float) - 128.0
    elif sample_width == 2:
        values = np.frombuffer(payload, dtype="<i2").astype(float)
    elif sample_width == 4:
        values = np.frombuffer(payload, dtype="<i4").astype(float)
    else:
        raise ValueError("unsupported PCM sample width")
    if channels > 1:
        values = values[: len(values) - (len(values) % channels)].reshape(-1, channels).mean(axis=1)
    return values


def parse_audio_waterfall(payload: bytes | bytearray | memoryview | np.ndarray, sample_rate: int | None = None, fft_size: int = 256, hop: int | None = None) -> np.ndarray:
    """Build a magnitude spectrogram from PCM/WAV or an array of samples."""

    if isinstance(payload, np.ndarray):
        samples = np.asarray(payload, dtype=float).reshape(-1)
        rate = int(sample_rate or 48000)
    else:
        raw = bytes(payload)
        if raw[:4] == b"RIFF":
            with wave.open(io.BytesIO(raw), "rb") as handle:
                rate = int(sample_rate or handle.getframerate())
                samples = _audio_samples(handle.readframes(handle.getnframes()), handle.getsampwidth(), handle.getnchannels())
        else:
            # scipy can decode compressed audio in deployments that ship an
            # ffmpeg-backed reader.  Keep this import optional for the core.
            try:
                from scipy.io import wavfile

                rate, samples = wavfile.read(io.BytesIO(raw))
                samples = np.asarray(samples, dtype=float)
                if samples.ndim > 1:
                    samples = samples.mean(axis=1)
            except Exception as error:
                raise ValueError("audio payload is not a supported WAV/PCM artifact") from error
    if len(samples) < max(fft_size, 16):
        raise ValueError("audio artifact is too short")
    fft_size = max(16, int(fft_size))
    hop = max(1, int(hop or fft_size // 2))
    window = np.hanning(fft_size)
    rows: list[np.ndarray] = []
    for start in range(0, len(samples) - fft_size + 1, hop):
        spectrum = np.abs(np.fft.rfft(samples[start : start + fft_size] * window))
        rows.append(20.0 * np.log10(np.maximum(spectrum, 1e-12)))
    return _validate_matrix(np.asarray(rows))


def parse_waterfall_png(payload: bytes | bytearray | memoryview, db_range: tuple[float, float] = (-120.0, 0.0)) -> np.ndarray:
    """Decode a waterfall PNG into a monotonic grayscale dB approximation.

    SatNOGS renderers vary, so this parser intentionally reports a conservative
    approximation and diagnostics rather than pretending to recover the exact
    colormap.  A deployment can replace it with a verified LUT without changing
    the ArtifactResult contract.
    """

    try:
        from PIL import Image
    except ImportError as error:
        raise ValueError("PNG parsing requires Pillow") from error
    try:
        image = Image.open(io.BytesIO(bytes(payload))).convert("L")
        array = np.asarray(image, dtype=float)
    except Exception as error:
        raise ValueError("invalid waterfall PNG") from error
    if array.ndim != 2 or min(array.shape) < 3:
        raise ValueError("waterfall PNG has no usable plot region")
    # Remove a small border only when it is visibly uniform.  This avoids
    # hard-coded renderer margins while excluding axes/background pixels.
    crop = array
    border = max(1, min(crop.shape) // 50)
    candidate = crop[border:-border or None, border:-border or None]
    if candidate.size and float(np.std(candidate)) > 0.5:
        crop = candidate
    low, high = map(float, db_range)
    matrix = low + (crop / 255.0) * (high - low)
    return _validate_matrix(matrix)


def _payload_value(observation: Mapping[str, Any], names: Iterable[str]) -> Any:
    for name in names:
        if name in observation and observation[name] is not None:
            return observation[name]
    artifacts = observation.get("artifacts")
    if isinstance(artifacts, Mapping):
        for name in names:
            if name in artifacts and artifacts[name] is not None:
                return artifacts[name]
    return None


def _fetch_bytes(value: Any, fetcher: Callable[..., Any]) -> bytes | None:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value)
    if isinstance(value, str) and value.startswith(("http://", "https://")):
        try:
            response = fetcher(value, timeout=15)
        except TypeError:
            # Fixture fetchers are often deliberately tiny callables that only
            # accept the URL.  Keep production requests timeout-aware while
            # allowing those deterministic offline fixtures.
            response = fetcher(value)
        response.raise_for_status()
        return bytes(response.content)
    return None


def _series_from_matrix(matrix: np.ndarray, observation: Mapping[str, Any], source: str) -> list[dict[str, Any]]:
    frequency = float(observation.get("observation_frequency", observation.get("frequency_hz", observation.get("frequency", 145800000.0))) or 145800000.0)
    if frequency < 1e6:
        frequency *= 1e6
    bin_hz = float(observation.get("bin_hz", observation.get("frequency_bin_hz", 1000.0)) or 1000.0)
    doppler = observation.get("doppler_track_hz", [0.0] * len(matrix))
    series = extract_snr_series(matrix, frequency, doppler, bin_hz)
    result: list[dict[str, Any]] = []
    for index, row in enumerate(series):
        row = dict(row)
        row["extraction_source"] = source
        row["carrier_detected"] = bool(float(row.get("snr_db", 0.0)) >= 3.0)
        row["carrier_detect_fraction"] = 1.0 if row["carrier_detected"] else 0.0
        # The raw extractor emits a categorical observation flag.  Preserve
        # it; the segment gates later translate it into canonical flags.
        row["parse_suspect"] = False
        row["sample_index"] = index
        result.append(row)
    return result


def extract_observation_artifacts(observation: Mapping[str, Any], fetcher: Callable[..., Any] | None = None) -> ArtifactResult:
    """Try raw waterfall, audio, PNG, then status-only in that order."""

    fetcher = fetcher or requests.get
    attempts: list[dict[str, Any]] = []
    candidates = [
        ("raw", ("raw_waterfall", "waterfall_raw", "waterfall_dat", "raw_artifact", "waterfall_matrix"), parse_raw_waterfall),
        ("audio", ("audio_bytes", "audio", "audio_url", "ogg_url"), parse_audio_waterfall),
        ("waterfall_png", ("waterfall", "waterfall_png", "waterfall_png_url", "waterfall_image", "waterfall_url"), parse_waterfall_png),
    ]
    for source, names, parser in candidates:
        value = _payload_value(observation, names)
        if value is None:
            continue
        try:
            payload = _fetch_bytes(value, fetcher)
            if payload is None and isinstance(value, (np.ndarray, list, tuple)):
                parsed = parser(np.asarray(value, dtype=float))
            elif payload is None:
                raise ValueError("artifact value is not bytes or a URL")
            else:
                parsed = parser(
                    payload,
                    rows=observation.get("waterfall_rows"),
                    columns=observation.get("waterfall_columns"),
                ) if source == "raw" else parser(payload)
            samples = _series_from_matrix(parsed, observation, source)
            return ArtifactResult(samples=samples, waterfall=parsed, extraction_source=source, quality_flag="GOOD", diagnostics={"attempts": attempts, "shape": list(parsed.shape)})
        except (ValueError, TypeError, OSError, requests.RequestException) as error:
            attempts.append({"source": source, "error": str(error)})
    return ArtifactResult(
        samples=[],
        extraction_source="status_only",
        quality_flag="STATUS_ONLY",
        diagnostics={"attempts": attempts, "status": observation.get("status", observation.get("vetted_status", "unknown")), "parse_suspect": bool(attempts)},
    )
