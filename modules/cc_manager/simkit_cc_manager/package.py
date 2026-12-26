"""Reads what a .package file holds: only its index and the CAS part headers, never the textures or meshes."""
import struct
import zlib

CASP = 0x034AEECB
SKINTONE = 0x0354796A
SCULPT = 0x9D1AB874
SIM_MODIFIER = 0xC5F6763E
CAS_PRESET = 0xEAA32ADD
THUMBNAIL = 0x3C1AF1F2
# Found only in Create-a-Sim content: meshes, blends, skin / eye / clothing textures
CAS_ONLY = {0x015A1849, 0x067CAA11, 0x0355E0A6, 0xDB43E069, 0x8B18FF6E, 0x3453CF95, 0xBA856C78, 0x2BC04EDF, 0x3C1AF1F2}
# A file with any of these is furniture or a gameplay mod, not CAS content
NOT_CAS = {0xC0DB5AE7, 0x319E4F1D, 0xE882D22F}

ZLIB = 0x5A42
DELETED = 0xFFE0


class BadPackage(Exception):
    pass


def read_index(f):
    """[(type, instance, offset, stored size, compression)] of a DBPF 2 file."""
    head = f.read(96)
    if len(head) < 96 or head[:4] != b'DBPF' or struct.unpack_from('<I', head, 4)[0] != 2:
        raise BadPackage('not a DBPF 2 file')
    count = struct.unpack_from('<I', head, 36)[0]
    size = struct.unpack_from('<I', head, 44)[0]
    pos = struct.unpack_from('<Q', head, 64)[0] or struct.unpack_from('<I', head, 40)[0]
    if not count:
        return []
    if pos + size > f.seek(0, 2):
        raise BadPackage('index is cut off')
    f.seek(pos)
    data = f.read(size)
    if len(data) < 20:
        raise BadPackage('no index')
    flags = struct.unpack_from('<I', data, 0)[0]
    at = 4
    shared = {}
    for bit in range(4):
        if flags & (1 << bit):
            shared[bit] = struct.unpack_from('<I', data, at)[0]
            at += 4
    own = [b for b in range(4) if b not in shared]
    out = []
    key = [shared.get(b, 0) for b in range(4)]
    key_fmt = struct.Struct('<{}I'.format(len(own)))
    rest_fmt = struct.Struct('<III')
    try:
        for _ in range(count):
            for b, v in zip(own, key_fmt.unpack_from(data, at)):
                key[b] = v
            at += key_fmt.size
            offset, stored, _mem = rest_fmt.unpack_from(data, at)
            at += 12
            comp = 0
            if stored & 0x80000000:
                comp = struct.unpack_from('<H', data, at)[0]
                at += 4
            if comp != DELETED:
                out.append((key[0], (key[2] << 32) | key[3], offset, stored & 0x7FFFFFFF, comp))
    except struct.error:
        raise BadPackage('index is cut off')
    return out


def split_picture(raw):
    """(picture, transparency mask or None) from a CAS thumbnail: a JPEG with the mask as a grey PNG tucked in behind
    its first header. None when it is neither that nor an ordinary JPEG or PNG."""
    if raw[:8] == b'\x89PNG\r\n\x1a\n':
        return raw, None
    if raw[:2] != b'\xff\xd8':
        return None
    if raw[24:28] == b'ALFA':
        end = 32 + struct.unpack_from('>I', raw, 28)[0]
        if end < len(raw):
            return raw[:20] + raw[end:], raw[32:end]
    return raw, None


def read_pictures(path, wanted=None):
    """{instance: (picture, mask)} of the CAS thumbnails in a file: the largest for each of the wanted instances, or
    with none given the one for its first part (any other if that has none). Also returns the ids of its parts."""
    with open(path, 'rb') as f:
        index = read_index(f)
        parts = [e[1] for e in index if e[0] == CASP]
        order = {i: n for n, i in reversed(list(enumerate(parts)))}
        found = [e for e in index if e[0] == THUMBNAIL and (wanted is None or e[1] in wanted)]
        found.sort(key=lambda e: (order.get(e[1], len(parts)), -e[3]))
        out = {}
        for _kind, inst, offset, size, comp in found:
            if inst in out or comp not in (0, ZLIB):
                continue
            f.seek(offset)
            raw = f.read(size)
            try:
                picture = split_picture(zlib.decompress(raw) if comp else raw)
            except (struct.error, zlib.error):
                picture = None
            if picture:
                out[inst] = picture
                if wanted is None:
                    break
        return out, parts


def read_casp(f, offset, size, comp):
    """(body type, item id shared by its colours, age/gender flags), or None when it cannot be read."""
    f.seek(offset)
    raw = f.read(size)
    try:
        if comp == ZLIB:
            raw = zlib.decompress(raw)
        elif comp:
            return None
        return parse_casp(raw)
    except (struct.error, zlib.error, IndexError):
        return None


def parse_casp(d):
    version, _offset, presets = struct.unpack_from('<III', d, 0)
    if presets:
        return None
    at = 12
    length = shift = 0
    while True:
        b = d[at]
        at += 1
        length |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            break
    at += length
    at += 4 + 2                                                # sort priority, swatch order
    item = struct.unpack_from('<I', d, at)[0]
    at += 4 + 4 + 1                                            # item id, material hash, flags
    if version >= 39:
        at += 1
    if version >= 50:
        at += 2
    if version >= 51:
        at += 4 + 8 * struct.unpack_from('<I', d, at)[0]
    else:
        at += 16 if version >= 41 else 8
    at += 8 if version > 36 else 4
    tags = struct.unpack_from('<I', d, at)[0]
    at += 4 + tags * (6 if version >= 37 else 4)
    at += 12 + (4 if version >= 43 else 0) + 1                 # price, title, descriptions, texture space
    body_type, _sub, age_gender = struct.unpack_from('<III', d, at)
    return body_type, item, age_gender
