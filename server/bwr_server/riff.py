"""Small RIFF/WAV reader and writer.

Four-channel files are WAVE_FORMAT_EXTENSIBLE, which is what the firmware
writes. Mono files are ordinary PCM so a browser can play them.

If the data-chunk size is 0, or larger than the bytes actually in the file,
the length is taken from the file. A power cut leaves a header that lies;
a clean close writes the true size, which may be shorter than a preallocated file.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

PCM_GUID = bytes.fromhex("0100000000001000800000aa00389b71")


@dataclass
class Wav:
    sample_rate: int
    channels: int
    samples: np.ndarray  # int16, shape (frames, channels)
    data_bytes_header: int
    recovered_from_length: bool


def write_wav(path: Path, samples: np.ndarray, sample_rate: int) -> None:
    audio = np.asarray(samples, dtype=np.int16)
    if audio.ndim == 1:
        audio = audio.reshape(-1, 1)
    frames, channels = audio.shape
    data = audio.astype("<i2", copy=False).tobytes()
    header = _header(channels, sample_rate, len(data))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + data)


def read_wav(path: Path) -> Wav:
    blob = Path(path).read_bytes()
    if len(blob) < 12 or blob[0:4] != b"RIFF" or blob[8:12] != b"WAVE":
        raise ValueError(f"{path} is not a RIFF WAVE file")
    fmt = None
    data_pos = None
    data_size = None
    cursor = 12
    while cursor + 8 <= len(blob):
        chunk_id = blob[cursor : cursor + 4]
        chunk_size = struct.unpack_from("<I", blob, cursor + 4)[0]
        payload = cursor + 8
        if chunk_id == b"fmt ":
            fmt = blob[payload : payload + chunk_size]
        elif chunk_id == b"data":
            data_pos = payload
            data_size = chunk_size
        cursor = payload + chunk_size + (chunk_size & 1)
    if fmt is None or data_pos is None or data_size is None:
        raise ValueError(f"{path} is missing fmt or data")
    channels, sample_rate, bits, block_align = _parse_fmt(fmt)
    if bits != 16:
        raise ValueError(f"only 16-bit WAV is supported, got {bits}")
    available = max(0, len(blob) - data_pos)
    recovered = False
    use = data_size
    if data_size == 0 or data_size > available:
        use = available
        recovered = True
    use -= use % block_align
    raw = blob[data_pos : data_pos + use]
    frames = use // block_align
    samples = np.frombuffer(raw, dtype="<i2").reshape(frames, channels).copy()
    return Wav(sample_rate, channels, samples, data_size, recovered)


def _parse_fmt(fmt: bytes):
    if len(fmt) < 16:
        raise ValueError("fmt chunk is too short")
    tag, channels, sample_rate, _byte_rate, block_align, bits = struct.unpack_from("<HHIIHH", fmt)
    if tag == 0xFFFE:
        if len(fmt) < 40:
            raise ValueError("extensible fmt chunk is too short")
        guid = fmt[24:40]
        if guid != PCM_GUID:
            raise ValueError("extensible WAV is not PCM")
    elif tag != 1:
        raise ValueError(f"unsupported WAV format tag {tag}")
    if block_align != channels * (bits // 8):
        raise ValueError("block align does not match channels and bit depth")
    return channels, sample_rate, bits, block_align


def _header(channels: int, sample_rate: int, data_bytes: int) -> bytes:
    block_align = channels * 2
    byte_rate = sample_rate * block_align
    if channels <= 2:
        fmt_body = struct.pack("<HHIIHH", 1, channels, sample_rate, byte_rate, block_align, 16)
        fmt = b"fmt " + struct.pack("<I", 16) + fmt_body
    else:
        fmt_body = struct.pack(
            "<HHIIHHHHI",
            0xFFFE,
            channels,
            sample_rate,
            byte_rate,
            block_align,
            16,
            22,
            16,
            0,
        ) + PCM_GUID
        fmt = b"fmt " + struct.pack("<I", 40) + fmt_body
    data = b"data" + struct.pack("<I", data_bytes)
    body = b"WAVE" + fmt + data
    return b"RIFF" + struct.pack("<I", len(body) + data_bytes) + body
