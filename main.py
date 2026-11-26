#!/usr/bin/env python3
"""Deliver the finished front-page picture for the news-image contest.

The picture ships next to this script as entry.png. Before it is handed
over, the script proves the shipped file is a complete, contest-sized
image (PNG or JPEG, at most 1 MiB and at most 1024 px on each side),
copies it byte for byte into the output directory, and then reads the
delivered copy back to confirm it matches the shipped file exactly.
Standard library only; no network access.
"""

import hashlib
import os
import struct
import sys
import zlib

MAX_BYTES = 1024 * 1024
MAX_SIDE = 1024
SOURCE_NAME = "entry.png"
DELIVERED_NAME = "entry.png"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_START = b"\xff\xd8"
JPEG_END = b"\xff\xd9"


class PictureError(Exception):
    """Raised when the shipped picture fails a validation check."""


def die(message):
    print("error: " + message, file=sys.stderr)
    raise SystemExit(1)


def check_size(blob):
    if len(blob) > MAX_BYTES:
        raise PictureError(
            "picture is %d bytes, over the %d byte limit" % (len(blob), MAX_BYTES)
        )


def check_dimensions(width, height, fmt):
    if width <= 0 or height <= 0:
        raise PictureError("%s reports non-positive dimensions %dx%d" % (fmt, width, height))
    if width > MAX_SIDE or height > MAX_SIDE:
        raise PictureError(
            "%s is %dx%d, over the %d px per-side limit" % (fmt, width, height, MAX_SIDE)
        )


def inspect_png(blob):
    """Validate a PNG chunk by chunk; return (width, height)."""
    if not blob.startswith(PNG_MAGIC):
        raise PictureError("not a PNG: bad signature")
    pos = len(PNG_MAGIC)
    first = True
    saw_end = False
    width = height = None
    while pos < len(blob):
        if pos + 8 > len(blob):
            raise PictureError("PNG ends in the middle of a chunk header")
        length = struct.unpack(">I", blob[pos:pos + 4])[0]
        kind = blob[pos + 4:pos + 8]
        data_start = pos + 8
        data_end = data_start + length
        if data_end + 4 > len(blob):
            raise PictureError("PNG chunk %r runs past the end of the file" % kind)
        data = blob[data_start:data_end]
        stored_crc = struct.unpack(">I", blob[data_end:data_end + 4])[0]
        actual_crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        if stored_crc != actual_crc:
            raise PictureError("PNG chunk %r has a bad checksum" % kind)
        if first:
            if kind != b"IHDR":
                raise PictureError("PNG first chunk is %r, expected IHDR" % kind)
            if length != 13:
                raise PictureError("PNG IHDR chunk is %d bytes, expected 13" % length)
            width, height = struct.unpack(">II", data[:8])
            first = False
        if kind == b"IEND":
            if length != 0:
                raise PictureError("PNG IEND chunk carries %d unexpected bytes" % length)
            if data_end + 4 != len(blob):
                raise PictureError("PNG has %d trailing bytes after IEND" % (len(blob) - data_end - 4))
            saw_end = True
            break
        pos = data_end + 4
    if not saw_end:
        raise PictureError("PNG is missing its IEND end chunk")
    return width, height


def inspect_jpeg(blob):
    """Validate a JPEG marker by marker; return (width, height)."""
    if not blob.startswith(JPEG_START):
        raise PictureError("not a JPEG: missing start-of-image marker")
    if not blob.endswith(JPEG_END):
        raise PictureError("not a JPEG: missing end-of-image marker at the end")
    # Markers with no payload of their own.
    standalone = {0x01} | set(range(0xD0, 0xD8))
    # Start-of-frame markers that carry width and height.
    frame_markers = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                     0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    pos = 2
    while pos < len(blob):
        if blob[pos] != 0xFF:
            raise PictureError("JPEG marker expected at offset %d" % pos)
        marker = blob[pos + 1]
        pos += 2
        if marker == 0xFF:
            continue  # padding byte, keep looking for a real marker
        if marker == 0xD8 or marker == 0xD9:
            raise PictureError("JPEG has a second image marker before any frame")
        if marker in standalone:
            continue
        if marker == 0xDA:
            raise PictureError("JPEG scan data reached before any frame segment")
        if pos + 2 > len(blob):
            raise PictureError("JPEG segment for marker 0x%02X is truncated" % marker)
        seg_len = struct.unpack(">H", blob[pos:pos + 2])[0]
        if seg_len < 2 or pos + seg_len > len(blob):
            raise PictureError("JPEG segment for marker 0x%02X runs past the end" % marker)
        payload = blob[pos + 2:pos + seg_len]
        if marker in frame_markers:
            if len(payload) < 5:
                raise PictureError("JPEG frame segment is too short to hold dimensions")
            height, width = struct.unpack(">HH", payload[1:5])
            return width, height
        pos += seg_len
    raise PictureError("JPEG has no start-of-frame segment")


def inspect_picture(blob):
    """Work out the format and dimensions, failing loudly on bad files."""
    if not blob:
        raise PictureError("picture file is empty")
    check_size(blob)
    if blob.startswith(PNG_MAGIC):
        width, height = inspect_png(blob)
        return "PNG", width, height
    if blob.startswith(JPEG_START):
        width, height = inspect_jpeg(blob)
        return "JPEG", width, height
    if blob[:4] == PNG_MAGIC[:4] or blob[:2] == JPEG_START:
        raise PictureError("picture starts like an image but is malformed")
    raise PictureError("picture is neither a PNG nor a JPEG")


def output_directory():
    chosen = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    return chosen


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    source_path = os.path.join(here, SOURCE_NAME)
    if not os.path.isfile(source_path):
        die("shipped picture %s is missing" % source_path)
    try:
        with open(source_path, "rb") as handle:
            blob = handle.read()
    except OSError as exc:
        die("cannot read shipped picture %s: %s" % (source_path, exc))
    try:
        fmt, width, height = inspect_picture(blob)
        check_dimensions(width, height, fmt)
    except PictureError as exc:
        die(str(exc))

    out_dir = output_directory()
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as exc:
        die("cannot create output directory %s: %s" % (out_dir, exc))
    delivered_path = os.path.join(out_dir, DELIVERED_NAME)
    try:
        written = 0
        with open(delivered_path, "wb") as handle:
            view = memoryview(blob)
            while written < len(blob):
                step = handle.write(view[written:])
                if step is None:
                    step = 0
                written += step
        if written < len(blob):
            die("only %d of %d bytes landed in %s" % (written, len(blob), delivered_path))
    except OSError as exc:
        die("cannot write delivered picture %s: %s" % (delivered_path, exc))

    try:
        with open(delivered_path, "rb") as handle:
            delivered = handle.read()
    except OSError as exc:
        die("cannot read back delivered picture %s: %s" % (delivered_path, exc))
    if delivered != blob:
        die("delivered picture %s differs from the shipped picture" % delivered_path)
    digest = hashlib.sha256(blob).hexdigest()
    if hashlib.sha256(delivered).hexdigest() != digest:
        die("delivered picture %s has a different sha256 digest" % delivered_path)

    print("delivered %s format=%s dimensions=%dx%d bytes=%d sha256=%s"
          % (delivered_path, fmt, width, height, len(blob), digest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
