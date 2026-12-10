import struct

import numpy as np

from bwr_server.riff import read_wav, write_wav


def _set_data_size(blob: bytearray, size: int) -> None:
    index = blob.find(b"data")
    assert index > 0
    struct.pack_into("<I", blob, index + 4, size)


def test_round_trip_extensible_four_channel(tmp_path):
    samples = np.array([[1, -2, 3, -4], [5, 6, 7, 8], [0, 0, 0, 32767]], dtype=np.int16)
    path = tmp_path / "four.wav"
    write_wav(path, samples, 16000)
    blob = path.read_bytes()
    assert blob[20:22] == b"\xfe\xff"  # WAVE_FORMAT_EXTENSIBLE
    wav = read_wav(path)
    assert wav.channels == 4
    assert wav.sample_rate == 16000
    assert wav.recovered_from_length is False
    assert np.array_equal(wav.samples, samples)


def test_zero_and_oversized_data_chunk_use_the_file_length(tmp_path):
    samples = np.arange(16, dtype=np.int16).reshape(4, 4)
    path = tmp_path / "cut.wav"
    write_wav(path, samples, 16000)
    original = bytearray(path.read_bytes())

    zeroed = bytearray(original)
    _set_data_size(zeroed, 0)
    path.write_bytes(zeroed)
    wav = read_wav(path)
    assert wav.recovered_from_length is True
    assert np.array_equal(wav.samples, samples)

    huge = bytearray(original)
    _set_data_size(huge, 10_000_000)
    path.write_bytes(huge)
    wav = read_wav(path)
    assert wav.recovered_from_length is True
    assert np.array_equal(wav.samples, samples)


def test_mono_is_plain_pcm(tmp_path):
    path = tmp_path / "mono.wav"
    write_wav(path, np.array([1, -1, 2], dtype=np.int16), 16000)
    blob = path.read_bytes()
    assert blob[20:22] == b"\x01\x00"
    wav = read_wav(path)
    assert wav.channels == 1
    assert wav.samples.shape == (3, 1)
