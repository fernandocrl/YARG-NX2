#!/usr/bin/env python3
"""Shows what each thread did last.   read-last.py <.last> <.map> <.log> [runtime .elf] [thread]
Threads that were inside no native call when the program ended come first: the crash is in one of them."""
import bisect, importlib.util, pathlib, re, struct, subprocess, sys
spec = importlib.util.spec_from_file_location('steps', pathlib.Path(__file__).with_name('read-steps.py'))
rs = importlib.util.module_from_spec(spec); spec.loader.exec_module(rs)
REGS = 'rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15'.split()
MAGICS, INSIDE, BLOCKS, CALLS, CODES = (0x3345434152545159, 0x3445434152545159), 0xffffffff, 128, 88, 1024
PASS = 4096 + 8 * 4608
STATE = {0: '?', 1: 'live', 2: 'RELEASED', 3: 'UNKNOWN', 4: 'NONE'}
def last(path):
    d = open(path, 'rb').read()
    magic, size, threads, codes, presents, done, helper, place = struct.unpack_from('<QIIIIIIQ', d)
    assert magic in MAGICS and size == len(d), 'not a trace'
    code = {}
    for n in range(max(0, codes - CODES), codes):
        o = 4096 + n % CODES * 256; host, rip, hs, gs = struct.unpack_from('<QQII', d, o)
        code[host] = (hs, rip, gs, d[o + 24:o + 24 + min(gs, 232)])
    out = []
    for n in range(min(threads, 160)):
        o = 4096 + CODES * 256 + n * 4096
        blocks, tid, where = struct.unpack_from('<IIQ', d, o); regs = struct.unpack_from('<16Q', d, o + 16)
        calls, _, teb = struct.unpack_from('<IIQ', d, o + 144); ring = struct.unpack_from('<128Q', d, o + 256)
        out.append(dict(tid=tid, blocks=blocks, place=where, regs=regs, calls=calls, teb=teb,
                        block=[ring[i % BLOCKS] for i in range(max(0, blocks - BLOCKS), blocks)],
                        call=[struct.unpack_from('<QIIQQ', d, o + 1280 + i % CALLS * 32) for i in range(max(0, calls - CALLS), calls)]))
    passes = []
    if magic == MAGICS[1]:
        made = struct.unpack_from('<I', d, 40)[0]
        for n in range(max(0, made - 16), made):
            o = 4096 + CODES * 256 + 160 * 4096 + n % 16 * PASS
            inside, ready, tid, count, ps, fs = struct.unpack_from('<6I', d, o)
            passes.append(dict(number=n, inside=inside, ready=ready, tid=tid, pass_state=ps, framebuffer_state=fs,
                commands=struct.unpack_from('<Q', d, o + 24)[0], begin=struct.unpack_from('<8Q', d, o + 32), framebuffer=d[o + 256:o + 512],
                render_pass=d[o + 512:o + 1536], command=d[o + 1536:o + 4096],
                targets=[struct.unpack_from('<QQIII', d, o + 4096 + i * 4608) + (d[o + 4128 + i * 4608:o + 4608 + i * 4608], d[o + 4608 + i * 4608:o + 8704 + i * 4608]) for i in range(count)]))
    return dict(passes=passes, threads=out, code=code, codes=codes, done=done, place=place)
def main():
    t = last(sys.argv[1]); m = rs.code_map(sys.argv[2]); m.update(t['code']); hosts = sorted(m)
    images = sorted((int(b, 16), a) for a, b in re.findall(r'code of (\S+) at (0x\w+)', open(sys.argv[3], errors='replace').read()))
    elf = sys.argv[4] if len(sys.argv) > 4 else None; only = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    def name(a):
        i = bisect.bisect(hosts, a) - 1
        if i >= 0 and a < hosts[i] + m[hosts[i]][0]: return '%s (translated +%#x)' % (name(m[hosts[i]][1]), a - hosts[i])
        i = bisect.bisect([b for b, _ in images], a) - 1
        return '%s+%#x' % (images[i][1], a - images[i][0]) if a >> 32 and i >= 0 and a - images[i][0] < 0x4000000 else hex(a)
    known = {}
    if elf:
        want = sorted({c[3] for x in t['threads'] for c in x['call']})
        nm = subprocess.run(['nm', '-n', elf], capture_output=True, text=True).stdout.split('\n')
        syms = [(int(l[:16], 16), l[19:]) for l in nm if l[:1].strip() and l[17:18] in 'tT']; at = [a for a, _ in syms]
        for w in want:
            i = bisect.bisect(at, w - 0x8000000) - 1
            if i >= 0: known[w] = syms[i][1]
    end = max((c[0] + (0 if c[2] == INSIDE else c[2]) for x in t['threads'] for c in x['call']), default=0)
    print(len(t['threads']), 'threads,', t['codes'], 'pieces of code, in good order:', t['done'])
    for p in t['passes']:
        print('render pass %d thread %d%s: pass %#x %s, framebuffer %#x %s' % (p['number'], p['tid'], ' STILL INSIDE' if p['inside'] else '', p['begin'][2],
              STATE[p['pass_state']], p['begin'][3], STATE[p['framebuffer_state']]))
        for v, i, vs, ims, newer, vb, ib in p['targets']:
            print('    view %#x %s%s, image %#x %s' % (v, STATE[vs], ' REPLACED' if newer else '', i, STATE[ims]))
            if p['inside']: print('       view :', vb[:304].hex(' ', -8)); print('       image:', ib[:1024].hex(' ', -8))
    def busy(x): return not (x['call'] and any(c[2] == INSIDE for c in x['call']))
    for x in sorted(t['threads'], key=lambda x: (not busy(x), -(x['call'][-1][0] if x['call'] else 0))):
        if only and x['tid'] != only: continue
        print('\n== thread %d %s, %d blocks, %d calls, at %s' % (x['tid'], 'in the program\'s code' if busy(x) else 'in a native call', x['blocks'], x['calls'], name(x['place'])))
        for i in range(0, 16, 4): print('   ' + '  '.join('%s=%x' % (REGS[j], x['regs'][j]) for j in range(i, i + 4)))
        for b in x['block'][-(128 if only else 6):]: print('   block', name(b))
        for tick, kind, took, target, arg in x['call'][-(88 if only else 6):]:
            print('   %10.3f ms %s %#x %s %#x %s' % ((tick - end) / 19200, 'system call' if kind >> 28 == 1 else 'native', kind & 0xfffffff,
                  known.get(target, hex(target)), arg, 'STILL INSIDE' if took == INSIDE else '%.3f ms' % (took / 19200)))
if __name__ == '__main__': main()
