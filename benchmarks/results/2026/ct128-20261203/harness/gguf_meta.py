#!/usr/bin/env python3
"""gguf_meta.py — читает только метаданные GGUF (первые килобайты файла): форма модели.
Ничего не грузит в память, кроме заголовка. Веса не читаются и не копируются.

    python3 -I gguf_meta.py <файл.gguf> [макс_байт=4000000]
"""
import json
import struct
import sys

TYPES = {0: 'u8', 1: 'i8', 2: 'u16', 3: 'i16', 4: 'u32', 5: 'i32', 6: 'f32', 7: 'bool', 8: 'str', 9: 'arr',
         10: 'u64', 11: 'i64', 12: 'f64'}
SCALAR = {0: '<B', 1: '<b', 2: '<H', 3: '<h', 4: '<I', 5: '<i', 6: '<f', 7: '<?', 10: '<Q', 11: '<q', 12: '<d'}


def main():
    path = sys.argv[1]
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 4_000_000
    with open(path, 'rb') as f:
        data = f.read(limit)
    pos = 4
    version, = struct.unpack_from('<I', data, pos)
    pos += 4
    tensors, kv = struct.unpack_from('<QQ', data, pos)
    pos += 16
    out = {'version': version, 'tensor_count': tensors, 'kv_count': kv, 'metadata': {}, 'first_tensors': []}

    def read_val(t):
        nonlocal pos
        if t == 8:
            n, = struct.unpack_from('<Q', data, pos)
            pos += 8
            s = data[pos:pos + n].decode('utf-8', 'replace')
            pos += n
            return s
        if t == 9:
            et, = struct.unpack_from('<I', data, pos)
            pos += 4
            n, = struct.unpack_from('<Q', data, pos)
            pos += 8
            if et == 8:
                vals = []
                for _ in range(n):
                    ln, = struct.unpack_from('<Q', data, pos)
                    pos += 8
                    vals.append(data[pos:pos + ln].decode('utf-8', 'replace')[:40])
                    pos += ln
                return {'array_of': 'str', 'n': n, 'head': vals[:6]}
            size = struct.calcsize(SCALAR[et])
            ch = {0: 'B', 1: 'b', 2: 'H', 3: 'h', 4: 'I', 5: 'i', 6: 'f', 7: '?', 10: 'Q', 11: 'q', 12: 'd'}[et]
            vals = struct.unpack_from('<' + ch * min(n, 8), data, pos)
            pos += size * n
            return {'array_of': TYPES.get(et), 'n': n, 'head': list(vals)}
        fmt = SCALAR[t]
        v, = struct.unpack_from(fmt, data, pos)
        pos += struct.calcsize(fmt)
        return bool(v) if t == 7 else v

    for _ in range(kv):
        n, = struct.unpack_from('<Q', data, pos)
        pos += 8
        key = data[pos:pos + n].decode('utf-8', 'replace')
        pos += n
        t, = struct.unpack_from('<I', data, pos)
        pos += 4
        val = read_val(t)
        if isinstance(val, (int, float, bool, str)) and (isinstance(val, str) and len(val) > 120 or isinstance(val, str)):
            out['metadata'][key] = val if len(val) <= 120 else val[:120] + '…'
        else:
            out['metadata'][key] = val
    for _ in range(min(tensors, 12)):
        n, = struct.unpack_from('<Q', data, pos)
        pos += 8
        name = data[pos:pos + n].decode('utf-8', 'replace')
        pos += n
        nd, = struct.unpack_from('<I', data, pos)
        pos += 4
        dims = struct.unpack_from('<' + 'Q' * nd, data, pos)
        pos += 8 * nd
        typ, = struct.unpack_from('<I', data, pos)
        pos += 4
        off, = struct.unpack_from('<Q', data, pos)
        pos += 8
        out['first_tensors'].append({'name': name, 'dims': list(dims), 'type': typ, 'offset': off})
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
