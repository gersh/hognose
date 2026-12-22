#!/usr/bin/env python3
"""Differential fuzz test of web::http's response parser (through `httpdump`) against a model in
Python of the rules web/src/http.rt documents. Responses are generated well-formed, then mutated:
bytes flipped, inserted or cut, lines ending in LF alone, headers folded, interim responses, chunk
sizes and lengths altered. Each output must match the model's, and the binary must exit 0.

`message_end` (where a response ends, so a kept connection can carry the next) is checked too:
against its own model, and for what reuse needs, that the response cut where it says it ends
parses as the whole input does, not truncated, and that a shorter cut does not end.

Usage: run_http_fuzz.py [COUNT] [SEED] [BINARY]
"""
import random, subprocess, sys

def lines(raw, i):
    """The line at i (without CR LF), and where the next starts; None at the end."""
    j = raw.find(b"\n", i)
    end = len(raw) if j < 0 else j
    l = raw[i:end]
    if l.endswith(b"\r"):
        l = l[:-1]
    return l, end, j >= 0

def trim(s):
    return s.strip(b" \t")

def model(raw):
    i = 0
    for _ in range(32):
        l, end, _ = lines(raw, i)
        if not (len(l) >= 12 and l[:7] == b"HTTP/1." and 48 <= l[7] <= 57 and l[8:9] == b" "
                and l[9:12].isdigit() and (len(l) == 12 or l[12:13] == b" ")):
            return "error NotHttp"
        status = int(l[9:12])
        if status < 100:
            return "error NotHttp"
        headers = []
        p = min(end + 1, len(raw))
        ended = False
        while p < len(raw):
            l, e, _ = lines(raw, p)
            p = e + 1
            if l == b"":
                ended = True
                break
            if l[:1] in (b" ", b"\t"):
                if headers:
                    headers[-1][1] += b" " + trim(l)
                continue
            if b":" not in l:
                continue
            name, value = l.split(b":", 1)
            headers.append([trim(name.lower()), trim(value)])
        if not ended:
            return "error Incomplete"
        start = min(p, len(raw))
        if 100 <= status < 200:
            i = start
            continue
        rest = raw[start:]
        out = b"status %03d\n" % status + b"".join(n + b": " + v + b"\n" for n, v in headers)
        if status in (204, 304):
            return out + b"\n"
        te = next((v for n, v in headers if n == b"transfer-encoding"), None)
        if te is not None and trim(te.split(b",")[-1]).lower() == b"chunked":
            r = dechunk(rest)
            if r is None:
                return "error BadChunk"
            body, truncated = r
            return out + (b"truncated\n" if truncated else b"") + b"\n" + body
        length = None
        for n, v in headers:
            if n == b"content-length":
                for part in v.split(b","):
                    part = trim(part)
                    if not part or not all(48 <= c <= 57 for c in part) or decimal_too_big(part):
                        return "error BadLength"
                    if length is not None and int(part) != length:
                        return "error BadLength"
                    length = int(part)
        if length is None:
            return out + b"\n" + rest
        if length <= len(rest):
            return out + b"\n" + rest[:length]
        return out + b"truncated\n\n" + rest
    return "error NotHttp"

def model_end(raw):
    """Where `message_end` says the response ends, and whether the connection stays open."""
    i = 0
    for _ in range(32):
        l, end, has_lf = lines(raw, i)
        if not has_lf:
            return "end none"
        if not (len(l) >= 12 and l[:7] == b"HTTP/1." and 48 <= l[7] <= 57 and l[8:9] == b" "
                and l[9:12].isdigit() and (len(l) == 12 or l[12:13] == b" ")):
            return "end none"
        status = int(l[9:12])
        if status < 100:
            return "end none"
        keep = l[7] == ord("1")
        length, chunked, seen_te = None, False, False
        p = end + 1
        ended = False
        while p < len(raw):
            h, e, has_lf = lines(raw, p)
            if not has_lf:
                return "end none"
            p = e + 1
            if h == b"":
                ended = True
                break
            if h[:1] in (b" ", b"\t"):
                return "end none"
            if b":" not in h:
                continue
            name, value = h.split(b":", 1)
            name, value = trim(name).lower(), trim(value)
            if name == b"content-length":
                if not value or not all(48 <= c <= 57 for c in value) or decimal_too_big(value):
                    return "end none"
                if length is not None and int(value) != length:
                    return "end none"
                length = int(value)
            elif name == b"transfer-encoding" and not seen_te:
                seen_te = True
                chunked = trim(value.split(b",")[-1]).lower() == b"chunked"
            elif name == b"connection":
                if any(trim(t).lower() == b"close" for t in value.split(b",")):
                    keep = False
        if not ended:
            return "end none"
        if 100 <= status < 200:
            i = p
            continue
        k = "keep" if keep else "close"
        if status in (204, 304):
            return f"end {p} {k}"
        if chunked:
            e = chunked_end(raw, p)
            return "end none" if e is None else f"end {e} {k}"
        if length is None or length > len(raw) - p:
            return "end none"
        return f"end {p + length} {k}"
    return "end none"

def chunked_end(s, p):
    while p < len(s):
        l, e, has_lf = lines(s, p)
        if not has_lf:
            return None
        k, size = 0, 0
        while k < len(l) and chr(l[k]) in "0123456789abcdefABCDEF":
            if size >= 2 ** 44:
                return None
            size = size * 16 + int(chr(l[k]), 16)
            k += 1
        if k == 0:
            return None
        p = e + 1
        if size == 0:
            while p < len(s):
                t, te, has_lf = lines(s, p)
                if not has_lf:
                    return None
                p = te + 1
                if t == b"":
                    return p
            return None
        if size >= len(s) - p:
            return None
        p += size
        if s[p:p + 1] == b"\r":
            p += 1
        if s[p:p + 1] == b"\n":
            p += 1
        elif p >= len(s):
            return None
    return None

def decimal_too_big(part):
    n = 0
    for c in part:
        if n > 100000000000:
            return True
        n = n * 10 + c - 48
    return False

def dechunk(s):
    out = b""
    p = 0
    while p < len(s):
        l, e, has_lf = lines(s, p)
        # Hex digits, refusing a size that reaches 2^48 (checked before each digit, as the code does).
        k, size = 0, 0
        while k < len(l) and chr(l[k]) in "0123456789abcdefABCDEF":
            if size >= 2 ** 44:
                return None
            size = size * 16 + int(chr(l[k]), 16)
            k += 1
        if k == 0:
            return None
        if not has_lf:
            return out, True
        p = e + 1
        if size == 0:
            return out, False
        if size > len(s) - p:
            return out + s[p:], True
        out += s[p:p + size]
        p += size
        if s[p:p + 1] == b"\r":
            p += 1
        if s[p:p + 1] == b"\n":
            p += 1
    return out, True

def generate(rng):
    eol = b"\r\n" if rng.random() < 0.8 else b"\n"
    body = bytes(rng.choice(b"abc<>\r\n 0123") for _ in range(rng.randrange(0, 40)))
    status = rng.choice([200, 200, 200, 204, 301, 304, 404, 100, 103, 500, 99, 0])
    out = b""
    if rng.random() < 0.15:
        out += b"HTTP/1.1 100 Continue" + eol + eol
    out += b"HTTP/1.%d %03d %s" % (rng.choice([0, 1]), status, rng.choice([b"OK", b"", b"Weird Reason"])) + eol
    headers = [b"Content-Type: text/html"]
    framing = rng.choice(["length", "chunked", "none", "both", "lengths"])
    if framing in ("length", "both"):
        headers.append(b"Content-Length: " + rng.choice([b"", b"", b"00000000000000"]) + b"%d" % (len(body) + rng.choice([0, 0, 0, -1, 1, 5])))
    if rng.random() < 0.03:
        headers.append(rng.choice([b"Content-Length: 99999999999999999999", b"Content-Length: 123456789012"]))
    if framing == "lengths":
        n = len(body)
        headers.append(b"Content-Length: %d, %d" % (n, rng.choice([n, n + 1])))
    if framing in ("chunked", "both"):
        headers.append(rng.choice([b"Transfer-Encoding: chunked", b"Transfer-Encoding: gzip, CHUNKED", b"transfer-encoding:  chunked , x"]))
        parts, k = [], 0
        while k < len(body):
            n = rng.randrange(1, 10)
            parts.append(body[k:k + n])
            k += n
        b = b""
        for part in parts:
            b += rng.choice([b"", b"", b"0000000000000000"]) + b"%x" % len(part) + rng.choice([b"", b";ext=1"]) + eol + part + eol
        b += b"0" + eol + rng.choice([b"", b"Trailer: x" + eol]) + eol
        body = b
    if rng.random() < 0.2:
        headers.append(b"X-Folded: one")
        headers.append(b"  two")
    if rng.random() < 0.1:
        headers.append(b"no colon here")
    rng.shuffle(headers)
    out += b"".join(h + eol for h in headers) + eol + body
    return out

def mutate(rng, b):
    b = bytearray(b)
    for _ in range(rng.choice([0, 0, 1, 2, 4])):
        if not b:
            break
        i = rng.randrange(len(b))
        op = rng.random()
        if op < 0.4:
            b[i] = rng.randrange(256)
        elif op < 0.7:
            b.insert(i, rng.choice(b"\r\n :0f;\t"))
        else:
            del b[i:i + rng.randrange(1, 8)]
    if rng.random() < 0.1:
        b = b[:rng.randrange(len(b) + 1)]
    return bytes(b)

def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    binary = sys.argv[3] if len(sys.argv) > 3 else "bazel-bin/httpdump/httpdump"
    rng = random.Random(seed)
    bad = 0
    kinds = {}
    ends = {"framed": 0}
    for n in range(count):
        raw = mutate(rng, generate(rng))
        if rng.random() < 0.2:
            # Another response after this one, as on a kept connection.
            raw += generate(rng)
        p = subprocess.run([binary], input=raw, capture_output=True, timeout=10)
        want = model(raw)
        want = want.encode() if isinstance(want, str) else want
        want = model_end(raw).encode() + b"\n" + want
        k = want.split(b"\n")[1][:12].decode(errors="replace")
        kinds[k] = kinds.get(k, 0) + 1
        problem = None
        if p.returncode != 0 or p.stdout != want:
            problem = f"got  {p.stdout!r} (exit {p.returncode})\n  want {want!r}"
        else:
            first = want.split(b"\n")[0].split(b" ")
            if first[1] != b"none":
                e = int(first[1])
                ends["framed"] += 1
                cut = subprocess.run([binary], input=raw[:e], capture_output=True, timeout=10).stdout
                rest = want.split(b"\n", 1)[1]
                if cut.split(b"\n", 1)[1] != rest or not cut.startswith(b"end %d " % e) or b"\ntruncated\n" in rest:
                    problem = f"cut at {e}, it parses as {cut!r}, not as {rest!r}"
                elif e > 0:
                    short = subprocess.run([binary], input=raw[:rng.randrange(e)], capture_output=True, timeout=10).stdout
                    if not short.startswith(b"end none\n"):
                        problem = f"a cut short of {e} ends: {short[:40]!r}"
        if problem:
            bad += 1
            if bad <= 5:
                print(f"MISMATCH {n}: input {raw!r}\n  {problem}")
    print(f"{count - bad}/{count} responses agree (seed {seed}), {ends['framed']} framed; outcomes: {dict(sorted(kinds.items()))}")
    sys.exit(1 if bad else 0)

main()
