#!/usr/bin/env python3
"""Shows where the threads stood before the end.   read-steps.py <.steps> <.map> <.log> [samples] [thread]"""
import bisect, re, struct, sys
def steps(path):
    d = open(path, 'rb').read(); out = []
    old = d[:4] == b'STEP'  # test 28: no kind or holds, 256 bytes of stack
    head, stack = (24, 256) if old else (32, 1024)
    size = head + 34*8 + 128 + 64 + stack + 512
    for o in range(0, len(d) - size + 1, size):
        if old: mark, tid, number, tick = struct.unpack_from('<IIQQ', d, o); kind, holds = 119, 0
        else: mark, tid, kind, holds, number, tick = struct.unpack_from('<IIIIQQ', d, o)
        if mark != (0x50455453 if old else 0x32504553): continue
        w = struct.unpack_from('<34Q16Q', d, o + head); c = o + head + 400
        out.append(dict(tid=tid, kind=chr(kind), holds=holds, n=number, tick=tick, x=w[:31], sp=w[31], pc=w[32], callers=w[34:50],
                        code=d[c:c+64], stack=d[c+64:c+64+stack], guest=d[c+64+stack:c+576+stack]))
    return sorted(out, key=lambda s: s['n'])
def code_map(path):
    d = open(path, 'rb').read(); o = 0; out = {}
    while o + 24 <= len(d):
        host, rip, size, guest, saved = struct.unpack_from('<QQIHH', d, o)
        if not host or size > 0x100000 or saved > 256 or host >> 40 or rip >> 40: break  # the rest is what the card held before
        out[host] = (size, rip, guest, d[o+24:o+24+saved]); o += 24 + saved
    return out
def main():
    s = steps(sys.argv[1]); m = code_map(sys.argv[2]); hosts = sorted(m)
    images = sorted((int(b, 16), a) for a, b in re.findall(r'code of (\S+) at (0x\w+)', open(sys.argv[3], errors='replace').read()))
    def name(a):
        i = bisect.bisect(hosts, a) - 1
        if i >= 0 and a < hosts[i] + m[hosts[i]][0]: return 'T[%s +%#x]' % (name(m[hosts[i]][1]), a - hosts[i])
        i = bisect.bisect([b for b, _ in images], a) - 1
        if a >> 32 and i >= 0 and a - images[i][0] < 0x4000000: return '%s+%#x' % (images[i][1], a - images[i][0])
        return hex(a)
    count = int(sys.argv[4]) if len(sys.argv) > 4 else 40; only = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    print(len(s), 'samples')
    end = s[-1]['tick'] if s else 0
    for x in [x for x in s if not only or x['tid'] == only][-count:]:
        print('%8.1f ms  %d%s hold %d at %s  sp %#x rsp %#x  < %s' % ((x['tick'] - end) / 19200, x['tid'], x['kind'], x['holds'], name(x['pc']), x['sp'], x['x'][23],
              ' < '.join(name(c) for c in x['callers'] if c)))
if __name__ == '__main__': main()
