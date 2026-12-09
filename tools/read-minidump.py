"""Read a Windows minidump without a debugger: the exception, the module it happened in, and
the modules whose code addresses lie on the crashed thread's stack (a rough call stack: every
stack slot that points into a module, top first).

  autograph-python.exe tools/read-minidump.py <file.dmp> [how many stack entries, default 40]
"""
import struct
import sys


def main(path, depth=40):
    data = open(path, "rb").read()
    sig, _ver, nstreams, dir_rva = struct.unpack_from("<4sIII", data, 0)
    if sig != b"MDMP":
        print("not a minidump")
        return
    streams = {}
    for i in range(nstreams):
        stype, size, rva = struct.unpack_from("<III", data, dir_rva + 12 * i)
        streams[stype] = (size, rva)

    def utf16(rva):
        n = struct.unpack_from("<I", data, rva)[0]
        return data[rva + 4:rva + 4 + n].decode("utf-16-le", "replace")

    modules = []
    if 4 in streams:
        _size, rva = streams[4]
        count = struct.unpack_from("<I", data, rva)[0]
        for i in range(count):
            off = rva + 4 + 108 * i
            base, size, _chk, _time, name_rva = struct.unpack_from("<QIIII", data, off)
            modules.append((base, size, utf16(name_rva).replace("\\", "/").rsplit("/", 1)[-1]))

    def where(addr):
        for base, size, name in modules:
            if base <= addr < base + size:
                return "%s+0x%x" % (name, addr - base)
        return None

    if 6 not in streams:
        print("no exception stream")
        return
    _size, rva = streams[6]
    thread_id = struct.unpack_from("<I", data, rva)[0]
    code, _flags, _rec, addr, nparams = struct.unpack_from("<IIQQI", data, rva + 8)
    params = struct.unpack_from("<%dQ" % min(nparams, 15), data, rva + 8 + 32)
    print("exception 0x%08x at 0x%x  (%s)" % (code, addr, where(addr) or "outside every module"))
    if code == 0xC0000005 and len(params) >= 2:
        print("   access violation: %s address 0x%x" % ({0: "read of", 1: "write to", 8: "execute at"}.get(params[0], "?"), params[1]))
    ctx_size, ctx_rva = struct.unpack_from("<II", data, rva + 8 + 152)
    rsp = struct.unpack_from("<Q", data, ctx_rva + 0x98)[0] if ctx_size >= 0xA0 else 0

    # the crashed thread's stack memory
    if 3 in streams:
        _size, trva = streams[3]
        count = struct.unpack_from("<I", data, trva)[0]
        for i in range(count):
            off = trva + 4 + 48 * i
            tid = struct.unpack_from("<I", data, off)[0]
            if tid != thread_id:
                continue
            start, msize, mrva = struct.unpack_from("<QII", data, off + 24)
            shown = 0
            pos = max(0, rsp - start) if start <= rsp < start + msize else 0
            print("stack of thread %d (slots that point into a module):" % tid)
            while pos + 8 <= msize and shown < depth:
                value = struct.unpack_from("<Q", data, mrva + pos)[0]
                hit = where(value)
                if hit:
                    print("   %s" % hit)
                    shown += 1
                pos += 8


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 40)
