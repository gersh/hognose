# Finds Pocklington certificates; writes tools/prime_certs.json. Run once (slow: ECM).
import sympy, json, sys, time
from math import gcd
from sympy.ntheory import ecm
LEAF = 1024
TOP = {
 "p256-p": 115792089210356248762697446949407573530086143415290314195533631308867097853951,
 "p256-n": 115792089210356248762697446949407573529996955224135760342422259061068512044369,
 "p384-p": 39402006196394479212279040100143613805079739270465446667948293404245721771496870329047266088258938001861606973112319,
 "p384-n": 39402006196394479212279040100143613805079739270465446667946905279627659399113263569398956308152294913554433653942643,
 "x25519-p": 2**255 - 19,
}
# factors found earlier by ECM, to save time
HINTS = [1124679999981664229965379347]

def factor(m):
    f = {}
    for h in HINTS:
        while m % h == 0:
            f[h] = f.get(h, 0) + 1; m //= h
    for q, e in sympy.factorint(m, limit=10**6).items():
        if sympy.isprime(q):
            f[q] = f.get(q, 0) + e
        else:
            stack = [q]
            while stack:
                c = stack.pop()
                if sympy.isprime(c):
                    f[c] = f.get(c, 0) + 1; continue
                try:
                    parts = ecm(c, B1=250000, B2=25000000, max_curve=400)
                except Exception as ex:
                    f[c] = f.get(c, 0) + 1  # composite left over
                    print("left composite", c, file=sys.stderr); continue
                for p in parts:
                    while c % p == 0:
                        stack.append(p); c //= p
                if c > 1: stack.append(c)
    return f

certs = {}   # N -> {"R":..., "L": [[q,e,a],...]} or "trial"
def certify(N):
    if N in certs: return
    if N < LEAF:
        assert sympy.isprime(N); certs[N] = "trial"; return
    fac = factor(N - 1)
    primes = sorted(q for q in fac if sympy.isprime(q))
    F = 1; L = []
    for q in primes:
        F *= q ** fac[q]; L.append(q)
        if F * F > N: break
    assert F * F > N, (N, fac)
    ent = []
    for q in L:
        a = 2
        while not (pow(a, N - 1, N) == 1 and gcd((pow(a, (N - 1) // q, N) - 1) % N if False else pow(a, (N - 1) // q, N) - 1, N) == 1):
            a += 1
        ent.append([q, fac[q], a])
    for q in L: certify(q)
    certs[N] = {"R": (N - 1) // F, "L": ent}
    print("ok", N.bit_length(), len(certs), flush=True, file=sys.stderr)

for name, N in TOP.items():
    t = time.time(); certify(N); print(name, time.time() - t, file=sys.stderr, flush=True)
json.dump({"top": TOP, "certs": {str(k): v for k, v in certs.items()}}, open("tools/prime_certs.json", "w"), indent=1)
print("certificates:", len(certs))
