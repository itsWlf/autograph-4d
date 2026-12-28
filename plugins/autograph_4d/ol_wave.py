"""Waveforms for the bars of the Outliner's audio tracks, read by the plugin itself.

Autograph draws a waveform in its own Timeline, but gives a script neither that picture nor the
samples. So the file is read here, which works for what can be read without a decoder: **WAV**
(RIFF, uncompressed: 8 / 16 / 24 / 32 bit integers, 32 / 64 bit floats; the standard library's
``wave`` refuses the float ones, so the header is parsed here). Anything else (MP3, AAC, the
sound of a film) has no waveform: its bar stays plain.

``peaks(path)`` hands out what is known: None while the file is still being read (or cannot
be), else ``{"rate": peaks per second, "peaks": [0..1, ...]}``, one loudest value of all
channels per 1 / RATE second. A file is read in slices by ``work()``, which the Outliner calls
from its poll, so that a long file does not hold Autograph up; no thread, no Autograph object.
"""
import os
import struct
import time

RATE = 50                   # peaks per second of sound
SLICE_MS = 12.0             # how long one call of work() may read
MAX_SECONDS = 3 * 3600      # longer files are not read

_done = {}                  # (path, mtime, size) -> result dict, or None for a file that cannot be read
_jobs = {}                  # (path, mtime, size) -> generator that reads it


def _key(path):
    try:
        st = os.stat(path)
        return os.path.normcase(os.path.abspath(path)), int(st.st_mtime), int(st.st_size)
    except OSError:
        return None


def _header(f):
    """(format tag, channels, sample rate, bytes per sample, data offset, data size) of a RIFF
    WAVE file, or None."""
    head = f.read(12)
    if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        return None
    fmt = None
    while True:
        chunk = f.read(8)
        if len(chunk) < 8:
            return None
        name, size = chunk[:4], struct.unpack("<I", chunk[4:])[0]
        if name == b"fmt ":
            body = f.read(size)
            if len(body) < 16:
                return None
            tag, channels, rate, _bps, _align, bits = struct.unpack("<HHIIHH", body[:16])
            if tag == 0xFFFE and len(body) >= 26:       # extensible: the real format follows
                tag = struct.unpack("<H", body[24:26])[0]
            fmt = (tag, channels, rate, bits // 8)
        elif name == b"data":
            if fmt is None or fmt[1] < 1 or fmt[2] < 1 or fmt[3] < 1:
                return None
            return fmt + (f.tell(), size)
        else:
            f.seek(size, 1)
        if size % 2:
            f.seek(1, 1)        # chunks are padded to an even length


def _loudest(data, tag, width):
    """The loudest sample of a block of samples, 0..1."""
    if not data:
        return 0.0
    if tag == 3:                                    # floats
        view = memoryview(data).cast("f" if width == 4 else "d")
        return min(1.0, max(max(view), -min(view)))
    if width == 1:                                  # unsigned bytes around 128
        return max(max(data) - 128, 128 - min(data)) / 128.0
    if width == 2:
        view = memoryview(data).cast("h")
        return max(max(view), -min(view)) / 32768.0
    if width == 4:
        view = memoryview(data).cast("i")
        return max(max(view), -min(view)) / 2147483648.0
    view = memoryview(data[width - 1::width]).cast("b")     # 24 bit: the top byte of each sample is enough
    return max(max(view), -min(view)) / 128.0


def _read(path):
    """A generator that reads the file bit by bit; its last value is the result (or None)."""
    try:
        with open(path, "rb") as f:
            head = _header(f)
            if head is None:
                yield None
                return
            tag, channels, rate, width, offset, size = head
            if tag not in (1, 3) or width not in (1, 2, 3, 4, 8) or (tag == 3 and width not in (4, 8)) or (tag == 1 and width == 8):
                yield None
                return
            frame = channels * width
            frames = size // frame
            if frames <= 0 or frames / rate > MAX_SECONDS:
                yield None
                return
            per = max(1, rate // RATE) * frame      # bytes behind one peak
            f.seek(offset)
            left = frames * frame
            out = []
            while left > 0:
                data = f.read(min(per, left))
                if not data:
                    break
                left -= len(data)
                data = data[:len(data) - len(data) % width]
                out.append(round(_loudest(data, tag, width), 4))
                if len(out) % 64 == 0:
                    yield False     # not done: the caller decides whether to go on now
            yield {"rate": rate / max(1, rate // RATE), "peaks": out}
    except (OSError, ValueError, struct.error, MemoryError):
        yield None


def peaks(path):
    """The waveform of a sound file, or None when it is not (yet) known. Asking starts the
    reading; work() does it."""
    if not path or os.path.splitext(path)[1].lower() != ".wav":
        return None
    key = _key(path)
    if key is None:
        return None
    if key in _done:
        return _done[key]
    if key not in _jobs:
        _jobs[key] = _read(path)
    return None


def work():
    """Read on for a few milliseconds. True when a file was finished (its rows want a look)."""
    if not _jobs:
        return False
    end = time.perf_counter() + SLICE_MS / 1000.0
    finished = False
    for key in list(_jobs):
        job = _jobs[key]
        while True:
            try:
                got = next(job)
            except StopIteration:
                got = None
            if got is not False:            # the result, or None: cannot be read
                _done[key] = got
                del _jobs[key]
                finished = True
                break
            if time.perf_counter() > end:
                return finished
    return finished


def busy():
    """Whether a file is still being read."""
    return bool(_jobs)
