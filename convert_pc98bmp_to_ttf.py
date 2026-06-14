#!/usr/bin/env python3
"""Convert a PC-98 emulator 2048x2048 1bpp font BMP to a simple TrueType font.

The input layout follows Neko Project II's PC-98 BMP loader:

* ANK 8x16 glyphs live in the first 16 rows, one byte per glyph.
* 16x16 JIS glyphs live in cells where:
  x_cell = JIS high byte - 0x20, y_cell = JIS low byte.

Each filled bitmap run is emitted as a rectangular TrueType contour, so the
result remains deliberately pixelated instead of smoothed.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import os
import struct
from dataclasses import dataclass


UPEM = 1024
PIXEL = 64
ASCENT = 1024
DESCENT = -128
FONT_VERSION = 1.003


def u16(n: int) -> bytes:
    return struct.pack(">H", n & 0xFFFF)


def i16(n: int) -> bytes:
    return struct.pack(">h", n)


def u32(n: int) -> bytes:
    return struct.pack(">I", n & 0xFFFFFFFF)


def i32(n: int) -> bytes:
    return struct.pack(">i", n)


def fixed_16_16(value: float) -> bytes:
    return i32(round(value * 65536))


def pad4(data: bytes) -> bytes:
    return data + b"\0" * ((4 - len(data) % 4) % 4)


def table_checksum(data: bytes) -> int:
    data = pad4(data)
    total = 0
    for i in range(0, len(data), 4):
        total = (total + struct.unpack(">I", data[i : i + 4])[0]) & 0xFFFFFFFF
    return total


def decode_cp932(byte_values: bytes) -> int | None:
    try:
        text = byte_values.decode("cp932")
    except UnicodeDecodeError:
        return None
    if len(text) != 1:
        return None
    cp = ord(text)
    if cp < 0x20:
        return None
    return cp


def jis_to_sjis(jis: int) -> bytes:
    high = (jis >> 8) & 0xFF
    low = jis & 0xFF
    row = high - 0x21
    cell = low - 0x21
    sjis_high = (row >> 1) + (0x81 if row < 0x3E else 0xC1)
    if (row & 1) == 0:
        sjis_low = cell + 0x40
        if sjis_low >= 0x7F:
            sjis_low += 1
    else:
        sjis_low = cell + 0x9F
    return bytes((sjis_high, sjis_low))


@dataclass
class BitmapGlyph:
    codepoint: int
    name: str
    width: int
    height: int
    pixels: list[list[int]]
    advance: int


class Bmp1:
    def __init__(self, path: str) -> None:
        with open(path, "rb") as f:
            data = f.read()
        if data[:2] != b"BM":
            raise ValueError("BMP signature is missing")
        off_bits = struct.unpack_from("<I", data, 10)[0]
        dib_size = struct.unpack_from("<I", data, 14)[0]
        if dib_size < 40:
            raise ValueError("unsupported BMP DIB header")
        self.width = struct.unpack_from("<i", data, 18)[0]
        self.height = struct.unpack_from("<i", data, 22)[0]
        planes = struct.unpack_from("<H", data, 26)[0]
        bpp = struct.unpack_from("<H", data, 28)[0]
        compression = struct.unpack_from("<I", data, 30)[0]
        if planes != 1 or bpp != 1 or compression != 0:
            raise ValueError("expected an uncompressed 1bpp BMP")
        if self.width != 2048 or abs(self.height) != 2048:
            raise ValueError("expected a 2048x2048 BMP")
        self.top_down = self.height < 0
        self.height = abs(self.height)
        self.stride = ((self.width + 31) // 32) * 4
        size = self.stride * self.height
        self.bits = data[off_bits : off_bits + size]
        if len(self.bits) != size:
            raise ValueError("truncated BMP pixel data")

        colors = []
        palette_start = 14 + dib_size
        for i in range(2):
            b, g, r, _ = data[palette_start + i * 4 : palette_start + i * 4 + 4]
            colors.append(r + g + b)
        self.ink_index = 0 if colors[0] < colors[1] else 1

    def pixel(self, x: int, y: int) -> int:
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return 0
        row = y if self.top_down else self.height - 1 - y
        byte = self.bits[row * self.stride + (x >> 3)]
        bit = (byte >> (7 - (x & 7))) & 1
        return 1 if bit == self.ink_index else 0

    def glyph(self, x: int, y: int, w: int, h: int) -> list[list[int]]:
        return [[self.pixel(x + xx, y + yy) for xx in range(w)] for yy in range(h)]


def glyph_has_ink(pixels: list[list[int]]) -> bool:
    return any(any(row) for row in pixels)


def blank_pixels(width: int, height: int) -> list[list[int]]:
    return [[0 for _ in range(width)] for _ in range(height)]


def collect_glyphs(bmp: Bmp1, include_pua: bool) -> list[BitmapGlyph]:
    glyphs: dict[int, BitmapGlyph] = {}

    def add(
        codepoint: int | None,
        name: str,
        pixels: list[list[int]],
        advance: int,
        allow_blank: bool = False,
    ) -> None:
        if codepoint is None or codepoint in glyphs or (not allow_blank and not glyph_has_ink(pixels)):
            return
        glyphs[codepoint] = BitmapGlyph(codepoint, name, len(pixels[0]), len(pixels), pixels, advance)

    add(0x20, "space", blank_pixels(8, 16), 512, allow_blank=True)
    add(0x3000, "ideographicspace", blank_pixels(16, 16), 1024, allow_blank=True)
    for code in range(0x20, 0x7F):
        add(decode_cp932(bytes((code,))), f"ank{code:02X}", bmp.glyph(code * 8, 0, 8, 16), 512)
    for code in range(0xA1, 0xE0):
        add(decode_cp932(bytes((code,))), f"ank{code:02X}", bmp.glyph(code * 8, 0, 8, 16), 512)

    for high in range(0x21, 0x80):
        for low in range(0x21, 0x7F):
            pixels = bmp.glyph((high - 0x20) * 16, low * 16, 16, 16)
            if not glyph_has_ink(pixels):
                continue
            codepoint = decode_cp932(jis_to_sjis((high << 8) | low))
            if codepoint is None and include_pua:
                idx = (high - 0x21) * 94 + (low - 0x21)
                codepoint = 0xE000 + idx
            add(codepoint, f"jis{high:02X}{low:02X}", pixels, 1024)

    return [glyphs[k] for k in sorted(glyphs)]


def make_glyf(pixels: list[list[int]]) -> tuple[bytes, tuple[int, int, int, int]]:
    height = len(pixels)
    filled = {
        (x, height - y - 1)
        for y, row in enumerate(pixels)
        for x, value in enumerate(row)
        if value
    }

    if not filled:
        return b"", (0, 0, 0, 0)

    edges: list[tuple[tuple[int, int], tuple[int, int]]] = []
    for x, y in filled:
        if (x, y - 1) not in filled:
            edges.append(((x, y), (x + 1, y)))
        if (x + 1, y) not in filled:
            edges.append(((x + 1, y), (x + 1, y + 1)))
        if (x, y + 1) not in filled:
            edges.append(((x + 1, y + 1), (x, y + 1)))
        if (x - 1, y) not in filled:
            edges.append(((x, y + 1), (x, y)))

    adjacency: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for start, end in edges:
        adjacency.setdefault(start, []).append(end)

    unused = set(edges)
    contours: list[list[tuple[int, int]]] = []
    directions = [(1, 0), (0, -1), (-1, 0), (0, 1)]

    def direction(start: tuple[int, int], end: tuple[int, int]) -> tuple[int, int]:
        return (end[0] - start[0], end[1] - start[1])

    def turn_score(previous: tuple[int, int], candidate: tuple[int, int]) -> int:
        return (directions.index(candidate) - directions.index(previous)) % len(directions)

    def remove_collinear(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
        if points and points[0] == points[-1]:
            points = points[:-1]
        simplified = []
        for i, point in enumerate(points):
            prev_point = points[(i - 1) % len(points)]
            next_point = points[(i + 1) % len(points)]
            if (prev_point[0] == point[0] == next_point[0]) or (prev_point[1] == point[1] == next_point[1]):
                continue
            simplified.append((point[0] * PIXEL, point[1] * PIXEL))
        return simplified

    while unused:
        start, _ = next(iter(unused))
        contour = [start]
        current = start
        previous: tuple[int, int] | None = None
        while True:
            candidates = [end for end in adjacency[current] if (current, end) in unused]
            if previous is not None and len(candidates) > 1:
                prev_direction = direction(previous, current)
                candidates.sort(key=lambda end: turn_score(prev_direction, direction(current, end)))
            next_point = candidates[0]
            unused.remove((current, next_point))
            contour.append(next_point)
            previous, current = current, next_point
            if current == start:
                break
        contours.append(remove_collinear(contour))

    points = [pt for contour in contours for pt in contour]
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    out = bytearray()
    out += i16(len(contours)) + i16(min(xs)) + i16(min(ys)) + i16(max(xs)) + i16(max(ys))
    end = -1
    for contour in contours:
        end += len(contour)
        out += u16(end)
    out += u16(0)
    out += bytes([0x01] * len(points))

    prev_x = 0
    for x, _ in points:
        out += i16(x - prev_x)
        prev_x = x
    prev_y = 0
    for _, y in points:
        out += i16(y - prev_y)
        prev_y = y
    return bytes(out), (min(xs), min(ys), max(xs), max(ys))


def make_format4_cmap(mapping: dict[int, int], max_gap: int = 0) -> bytes:
    cps = sorted(cp for cp in mapping if cp <= 0xFFFF)
    segments: list[tuple[int, int, list[int]]] = []
    i = 0
    while i < len(cps):
        start = cps[i]
        end = start
        i += 1
        while i < len(cps) and cps[i] - end - 1 <= max_gap:
            end = cps[i]
            i += 1
        glyphs = [mapping.get(cp, 0) for cp in range(start, end + 1)]
        segments.append((start, end, glyphs))
    segments.append((0xFFFF, 0xFFFF, [0]))

    seg_count = len(segments)
    seg_count_x2 = seg_count * 2
    max_power = 1 << ((seg_count).bit_length() - 1)
    search_range = max_power * 2
    entry_selector = max_power.bit_length() - 1
    range_shift = seg_count_x2 - search_range
    glyph_id_array = bytearray()
    id_range_offsets = []

    header_len = 16
    arrays_len_before_offsets = seg_count * 2 * 3 + 2
    offsets_start = header_len + arrays_len_before_offsets
    for seg_index, (_, _, glyphs) in enumerate(segments):
        if glyphs == [0]:
            id_range_offsets.append(0)
            continue
        offset_word_pos = offsets_start + seg_index * 2
        glyph_array_pos = header_len + arrays_len_before_offsets + seg_count * 2 + len(glyph_id_array)
        id_range_offsets.append(glyph_array_pos - offset_word_pos)
        for gid in glyphs:
            glyph_id_array += u16(gid)

    sub = bytearray()
    sub += u16(4) + u16(0) + u16(0) + u16(seg_count_x2)
    sub += u16(search_range) + u16(entry_selector) + u16(range_shift)
    for _, end, _ in segments:
        sub += u16(end)
    sub += u16(0)
    for start, _, _ in segments:
        sub += u16(start)
    for _, _, glyphs in segments:
        sub += u16(1 if glyphs == [0] else 0)
    for off in id_range_offsets:
        sub += u16(off)
    sub += glyph_id_array
    sub[2:4] = u16(len(sub))

    return bytes(sub)


def make_sjis_cmap_mapping(unicode_mapping: dict[int, int]) -> dict[int, int]:
    sjis_mapping: dict[int, int] = {}
    for codepoint, glyph_id in unicode_mapping.items():
        try:
            encoded = chr(codepoint).encode("cp932")
        except UnicodeEncodeError:
            continue
        if len(encoded) == 1:
            sjis_code = encoded[0]
        elif len(encoded) == 2:
            sjis_code = (encoded[0] << 8) | encoded[1]
        else:
            continue
        sjis_mapping.setdefault(sjis_code, glyph_id)
    return sjis_mapping


def make_cmap(mapping: dict[int, int]) -> bytes:
    unicode_subtable = make_format4_cmap(mapping, max_gap=16)
    sjis_subtable = make_format4_cmap(make_sjis_cmap_mapping(mapping), max_gap=16)
    records_len = 8 * 2
    unicode_offset = 4 + records_len
    sjis_offset = unicode_offset + len(unicode_subtable)

    cmap = bytearray()
    cmap += u16(0) + u16(2)
    cmap += u16(3) + u16(1) + u32(unicode_offset)
    cmap += u16(3) + u16(2) + u32(sjis_offset)
    cmap += unicode_subtable
    cmap += sjis_subtable
    return bytes(cmap)


def make_gasp() -> bytes:
    # Tell Windows rasterizers to use grid fitting and grayscale smoothing.
    return u16(1) + u16(1) + u16(0xFFFF) + u16(0x000F)


def make_notdef_glyph() -> tuple[bytes, tuple[int, int, int, int]]:
    pixels = [[0 for _ in range(16)] for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if x in (1, 14) or y in (1, 14):
                pixels[y][x] = 1
    return make_glyf(pixels)


def make_name(family: str, style: str) -> bytes:
    now = _dt.datetime.now().strftime("%Y%m%d%H%M%S")
    names = {
        1: family,
        2: style,
        3: f"{family} {style} {now}",
        4: f"{family} {style}",
        5: f"Version {FONT_VERSION:.3f}; generated from PC-98 BMP",
        6: "".join(ch for ch in f"{family}-{style}" if ch.isalnum() or ch in "-_"),
    }
    records = bytearray()
    storage = bytearray()
    for lang_id in (0x0409, 0x0411):
        for name_id, value in names.items():
            raw = value.encode("utf-16-be")
            records += u16(3) + u16(1) + u16(lang_id) + u16(name_id) + u16(len(raw)) + u16(len(storage))
            storage += raw
    return u16(0) + u16(len(names) * 2) + u16(6 + len(records)) + records + storage


def make_os2(num_glyphs: int, first_cp: int, last_cp: int, x_avg_char_width: int, fixed_pitch: bool) -> bytes:
    panose_proportion = 9 if fixed_pitch else 0
    panose = bytes([2, 11, 6, panose_proportion, 4, 2, 2, 2, 2, 4])
    ranges = (
        0x80000283,  # Latin, Greek, Cyrillic, General Punctuation
        0x2B4F317A,  # symbols, Kana, CJK, compatibility blocks
        0x00010000,  # Halfwidth and Fullwidth Forms
        0x00000000,
    )
    code_pages = (0x00020001, 0)  # Latin 1 + JIS/Japan hint.
    return b"".join(
        [
            u16(1),
            i16(x_avg_char_width),
            u16(400),
            u16(5),
            u16(0),
            i16(0),
            i16(0),
            i16(0),
            i16(0),
            i16(0),
            i16(0),
            i16(0),
            i16(0),
            i16(0),
            i16(0),
            i16(0),  # sFamilyClass
            panose,
            *(u32(r) for r in ranges),
            b"PYTH",
            u16(0x0040),
            u16(first_cp),
            u16(last_cp),
            i16(ASCENT),
            i16(DESCENT),
            i16(0),
            u16(ASCENT),
            u16(-DESCENT),
            *(u32(cp) for cp in code_pages),
        ]
    )


def build_ttf(
    glyphs: list[BitmapGlyph],
    family: str,
    style: str,
    force_advance: int | None,
    post_fixed_pitch: bool,
) -> bytes:
    all_names = [".notdef"] + [g.name for g in glyphs]
    cmap_mapping = {g.codepoint: i + 1 for i, g in enumerate(glyphs)}
    glyf_data = bytearray()
    offsets = [0]
    bboxes = []
    max_points = 0
    max_contours = 0

    def append_glyph(data: bytes, bbox: tuple[int, int, int, int]) -> None:
        nonlocal glyf_data, max_contours, max_points
        if data:
            contour_count = struct.unpack_from(">h", data, 0)[0]
        else:
            contour_count = 0
        if contour_count > 0:
            point_count = struct.unpack_from(">H", data, 10 + (contour_count - 1) * 2)[0] + 1
            max_contours = max(max_contours, contour_count)
            max_points = max(max_points, point_count)
        glyf_data += pad4(data)
        bboxes.append(bbox)

    data, bbox = make_notdef_glyph()
    append_glyph(data, bbox)
    for g in glyphs:
        offsets.append(len(glyf_data))
        data, bbox = make_glyf(g.pixels)
        append_glyph(data, bbox)
    offsets.append(len(glyf_data))
    loca = b"".join(u32(o) for o in offsets)

    advances = [force_advance or 1024] + [force_advance or g.advance for g in glyphs]
    lsbs = [0] + [bbox[0] for bbox in bboxes[1:]]
    hmtx = b"".join(u16(a) + i16(lsb) for a, lsb in zip(advances, lsbs))
    xmin = min(b[0] for b in bboxes)
    ymin = min(b[1] for b in bboxes)
    xmax = max(b[2] for b in bboxes)
    ymax = max(b[3] for b in bboxes)
    min_lsb = min(lsbs)
    min_rsb = min(advance - bbox[2] for advance, bbox in zip(advances, bboxes))
    max_extent = max(lsb + (bbox[2] - bbox[0]) for lsb, bbox in zip(lsbs, bboxes))
    created = int((_dt.datetime.now(_dt.timezone.utc) - _dt.datetime(1904, 1, 1, tzinfo=_dt.timezone.utc)).total_seconds())

    head = bytearray()
    head += fixed_16_16(1.0) + fixed_16_16(FONT_VERSION) + u32(0) + u32(0x5F0F3CF5)
    head += u16(0x000B) + u16(UPEM) + struct.pack(">q", created) + struct.pack(">q", created)
    head += i16(xmin) + i16(ymin) + i16(xmax) + i16(ymax)
    head += u16(0) + u16(8) + i16(2) + i16(1) + i16(0)

    hhea = (
        fixed_16_16(1.0)
        + i16(ASCENT)
        + i16(DESCENT)
        + i16(0)
        + u16(max(advances))
        + i16(min_lsb)
        + i16(min_rsb)
        + i16(max_extent)
        + i16(1)
        + i16(0)
        + i16(0)
        + b"\0" * 8
        + i16(0)
        + u16(len(advances))
    )

    maxp = b"".join(
        [
            fixed_16_16(1.0),
            u16(len(all_names)),
            u16(max_points),
            u16(max_contours),
            u16(0),  # maxCompositePoints
            u16(0),  # maxCompositeContours
            u16(1),  # maxZones: 1 when no twilight zone is used
            u16(0),  # maxTwilightPoints
            u16(0),  # maxStorage
            u16(0),  # maxFunctionDefs
            u16(0),  # maxInstructionDefs
            u16(0),  # maxStackElements
            u16(0),  # maxSizeOfInstructions
            u16(0),  # maxComponentElements
            u16(0),  # maxComponentDepth
        ]
    )

    x_avg_char_width = force_advance or 512
    post = fixed_16_16(3.0) + fixed_16_16(0.0) + i16(0) + i16(0) + u32(1 if post_fixed_pitch else 0) + u32(0) * 4
    cps = sorted(cmap_mapping)
    tables = {
        "cmap": make_cmap(cmap_mapping),
        "gasp": make_gasp(),
        "glyf": bytes(glyf_data),
        "head": bytes(head),
        "hhea": hhea,
        "hmtx": hmtx,
        "loca": loca,
        "maxp": maxp,
        "name": make_name(family, style),
        "OS/2": make_os2(len(all_names), cps[0], cps[-1], x_avg_char_width, post_fixed_pitch),
        "post": post,
    }

    num_tables = len(tables)
    max_power = 1 << (num_tables.bit_length() - 1)
    search_range = max_power * 16
    entry_selector = max_power.bit_length() - 1
    range_shift = num_tables * 16 - search_range
    sfnt = bytearray()
    sfnt += u32(0x00010000) + u16(num_tables) + u16(search_range) + u16(entry_selector) + u16(range_shift)
    records_pos = len(sfnt)
    sfnt += b"\0" * (16 * num_tables)
    records = bytearray()
    offset = len(sfnt)
    for tag in sorted(tables):
        data = tables[tag]
        records += tag.encode("ascii") + u32(table_checksum(data)) + u32(offset) + u32(len(data))
        sfnt += pad4(data)
        offset += len(pad4(data))
    sfnt[records_pos : records_pos + len(records)] = records

    checksum_adjustment = (0xB1B0AFBA - table_checksum(bytes(sfnt))) & 0xFFFFFFFF
    head_record = records_pos + sorted(tables).index("head") * 16
    head_offset = struct.unpack(">I", sfnt[head_record + 8 : head_record + 12])[0]
    sfnt[head_offset + 8 : head_offset + 12] = u32(checksum_adjustment)
    return bytes(sfnt)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bmp", nargs="?", default="FONT.BMP")
    parser.add_argument("-o", "--output", default="PC98-BMP-Font-src.ttf")
    parser.add_argument("--family", default="PC98 BMP Font")
    parser.add_argument("--style", default="Regular")
    parser.add_argument("--include-pua", action="store_true", help="map undecodable JIS cells to BMP Private Use Area when possible")
    parser.add_argument("--force-advance", type=int, help="override every glyph advance width")
    parser.add_argument(
        "--post-fixed-pitch",
        type=int,
        choices=(0, 1),
        default=1,
        help="set post.isFixedPitch and matching PANOSE proportion",
    )
    args = parser.parse_args()

    bmp = Bmp1(args.bmp)
    glyphs = collect_glyphs(bmp, args.include_pua)
    if not glyphs:
        raise SystemExit("no glyphs found")
    font = build_ttf(glyphs, args.family, args.style, args.force_advance, bool(args.post_fixed_pitch))
    with open(args.output, "wb") as f:
        f.write(font)
    print(f"wrote {args.output}: {len(glyphs)} mapped glyphs, {os.path.getsize(args.output)} bytes")


if __name__ == "__main__":
    main()
