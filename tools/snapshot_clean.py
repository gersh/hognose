#!/usr/bin/env python3
"""Takes out of a saved page what its site wrote for the one visitor who fetched it.

A page as served may hold the fetching machine's public IP address, the place the site guessed
from it, tokens of the visit (sessions, visitors, CSRF, nonces, signed links) and keys that look
like API keys. None of it is seen on the page, and none of it belongs in a public repository.
`clean` puts neutral text in its place: an address becomes 192.0.2.1 (a documentation address,
RFC 5737), and in anything else every letter and digit becomes an `x`, so that the text is as
long as it was, its punctuation stays and an address it is part of still reads as one. The same
text always becomes the same, and cleaning twice changes nothing.

`left` is the check: it looks for the same things more widely than `clean` does (any name that
speaks of a token, wherever it stands; any address in quotes; any key by its shape), so that a
site's new spelling fails tools/top100_snapshots.py's `pack` instead of slipping through.
tests/run_snapshot_tests.py tests both.
"""
import base64, re

ADDRESS = '192.0.2.1'

# What may stand between a name and its value: in an attribute, a query or JSON, also when that
# is escaped for HTML (&quot;), for an address (%22, %3D) or for a string of a script (\").
QUOTE = r'''(?:\\*["']|&quot;|&\#0?3[49];|&\#x2[27];|%22|%27|\\u0022|\\x22|\\x3[dD])'''
IS = rf'''{QUOTE}*\s*(?:=|:|%3[aAdD]|&\#61;|\\u003[dD])\s*(?:\[\s*)?{QUOTE}*'''

# The names whose values are the visit's, as the sites write them (case ignored).
NAMES = '|'.join((
    # Sessions, visitors, requests and CSRF tokens.
    r'[\w.-]{0,60}(?:csrf|xsrf)[\w-]{0,40}(?:"\s+(?:content|value))?',
    r'[\w-]{0,60}(?:session|visitor|visit|request|correlation|trace|muid|device)[_-]?(?:id|token|key|data|payload)',
    r'[\w-]{0,40}nonce', r'authenticity_token', r'privacy_mutation_token', r'anonymToken', r'userID', r'cohortDebugId',
    r'data-hydro-click-hmac', r'visitor-hmac', r'request-id', r'fd_muid', r'data-uid', r'statId', r'data-stat-id', r'mab_test',
    r'data-external-device-id', r'data-login-state', r'clientMetadata', r'sentry-trace_id', r'sentry-trace', r'baggage',
    r'data-anti-csrftoken-a2z', r'pd_rd_r', r'data-pd_rd_r', r'data-cid', r'visitorData',
    r'aid(?=(?:&quot;|%22|[":\s])+[0-9a-f]{32}\b)', r'RefA', r'lsd', r'fb_dtsg', r'jazoest', r'initial_request_id', r'lgnrnd', r'datr',
    # Amazon's request, and its question whether the visitor is a robot.
    r'pf_rd_r', r'rid', r'amzn',
    # Google's sign-in and search.
    r'iflsig', r'dsh', r'usi', r'at', r'tok', r'program-data', r'data-initial-setup-data', r'visit_id', r'k?ei', r'sei', r'ved', r'data-ved',
    # Signed links, and signatures made for the visit.
    r'signature', r'sig', r'st\.sig', r'state', r'_cds', r'param_state', r'data-s', r'_nc_ohc', r'_nc_oc', r'_nc_gid', r'oh', r'h',
    r'data-encrypted-payload',
    r'[\w.-]{0,60}(?:token|secret|hmac|trace[_-]?id|muid|jwt|bearer)[\w-]{0,40}',
    # Keys.
    r'[\w-]{0,60}api[_-]?(?:key|token)[\w-]{0,30}', r'[\w-]{0,60}api-init-vector', r'[\w-]{0,60}(?:site[_-]?key|instrumentationkey)', r'[\w-]{0,60}public_key',
    r'data-appid', r'client_id', r'client-id', r'clientId',
))
VALUE = r'(?:[A-Za-z0-9_+/.:~*=-]|%(?:2[BbFf]|3[AaDd])|\\/|\\u002[fF]|\\u003[dD]){10,}'
NAMED = re.compile(rf'(?:(?<![\w-])|(?<=%[0-9A-Fa-f]{{2}}))(?:{NAMES}){IS}({VALUE})', re.I)
# <meta name="csrf-token" content="...">, <input name="nonce" value="...">, and the other way round.
SPEAKS = r'''[\w:.-]*(?:csrf|xsrf|nonce|hmac|visitor|session|request[-_]id|client[-_]id|trace|baggage|token|iflsig|\bamzn\b|user-id|muid|uxa|feature-gate|\busi\b|\blsd\b|payload|\bat\b)[\w:.-]*'''
TAG = re.compile(r'<(?:meta|input)\b[^>]*>', re.I)
TAG_NAME = re.compile(rf'''\s(?:name|id|property)=["']?({SPEAKS}|at|tok)["'\s/>]''', re.I)
TAG_VALUE = re.compile(r'''\s(?:content|value)=(["'])([^"']{8,})\1''', re.I)

# By shape: Google's, Amazon's, Stripe's, GitHub's and Slack's keys, and signed JSON (JWT),
# which carries what the site wrote of the visitor.
KEYS = re.compile(r'(?<![\w-])(?:AIza(?!x{35})[\w-]{35}|A[KS]IA[0-9A-Z]{16}|[sprk]{2}_(?:live|test)_\w{16,}|gh[pousr]_\w{30,}'
                  r'|xox[abprs]-[\w-]{10,}|ya29\.[\w.-]{20,}|eyJ[\w-]{8,}\.[\w-]{8,}(?:\.[\w-]{8,})?)')
JSON64 = re.compile(r'''(?<=["'=:])(eyJ[\w+/-]{20,}=*)(?=["'&\s])''')

# The place a site guessed: its city, region, postcode and position.
PLACE = re.compile(rf'(?<![\w-])(geo[_-]?(?:city|zip|lat|long|lon|latitude|longitude|subdivision|region|postal|metro|dma)(?:_?name|_?code)?'
                   rf'|client_?(?:city|region)|user_?(?:city|zip|region)'
                   rf'|data-(?:city|zip|postal|county|area|dma|msa|metro|region|time)[_-]?(?:code|zone|name)?(?<!data-region)(?<!data-area)(?<!data-time)){IS}'
                   rf'''([^"'&<>,;{{}}()\[\]\\]{{2,40}})(?={QUOTE})''', re.I)

POSITION = re.compile(r'((?<![\w-])(?:center|ll|latlng|markers)=)(-?\d{1,3}\.\d{3,}(?:,|%2C)-?\d{1,3}\.\d{3,})', re.I)
# Google's name for a visit's own element, which holds the visit's number.
VISIT_ID = re.compile(r'(?<![\w-])(tsuid_)([\w-]{12,})')

# Amazon's number for the visit's session, in an address it logs with the request's after it.
AMAZON = re.compile(r'(?<![\w-])(\d{3}-\d{7}-\d{7}(?::[0-9A-Z]{20})?)(?![\w-])')
AMAZON_ID = re.compile(r'(?<=id%3D)([0-9A-Z]{20})(?![\w-])')
# The number a site's records have for the request, written out for who reports an error.
REQUEST = re.compile(r'\b((?:trace|request|correlation|activity|session|ray|incident)[ _-]?(?:id|number)\s*:\s*)((?=[\w-]*\d)(?!x+\b)[0-9a-f-]{16,40})(?![\w-])', re.I)

# An IPv4 address as a value: alone between quotes, or named as one. Bare digits and dots won't
# do: an SVG path is full of them.
QUAD = r'(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)'
IP = re.compile(rf'(?:(?<=["\'])|(?<=&quot;)|(?<=%22)|(?<=&\#34;)|(?<=[^\w]ip=)|(?<=[^\w]ip:))({QUAD})(?=["\'&\\]|%22|$)', re.I)
IP_NAMED = re.compile(rf'(?<![\w-])([\w-]{{0,40}}(?:ip|ipaddress|ip_address|remotehost|remote_?addr|client)[\w-]{{0,40}}){IS}({QUAD})(?![\w.])', re.I)
# Addresses that say nothing of who fetched the page: private, documentation and well-known ones.
PLAIN = re.compile(r'(?:0|10|127)\.|192\.168\.|192\.0\.2\.|198\.51\.100\.|203\.0\.113\.|169\.254\.|172\.(?:1[6-9]|2\d|3[01])\.|255\.|1\.1\.1\.1$|1\.0\.0\.1$|8\.8\.[84]\.[84]$')
VERSION = re.compile(rf'version[\w-]*{IS}$', re.I)

ESCAPE = re.compile(r'%[0-9A-Fa-f]{2}|\\u[0-9A-Fa-f]{4}|\\x[0-9A-Fa-f]{2}|&\#?\w+;|[A-Za-z0-9]')


def neutral(s):
    """`s` with every letter and digit an `x`, its escapes left whole."""
    return ESCAPE.sub(lambda m: 'x' if len(m.group(0)) == 1 else m.group(0), s)


def opaque(v):
    """Whether a value could be a token: letters or digits enough, and not a word or a number of
    a few digits, nor an address or a path in the clear."""
    v = re.sub(r'%[0-9A-Fa-f]{2}', '', v)
    if re.match(r'https?:|/|\.', v) or len(v) < 10:
        return False
    return bool(re.search(r'\d', v)) or (re.search(r'[a-z][A-Z]', v) and re.search(r'[A-Z]{2}', v) and len(v) >= 16) or \
        (len(v) >= 20 and not re.search(r'[-_./:=]', v))


def put(m, k, to):
    s, a, b = m.group(0), m.start(k) - m.start(), m.end(k) - m.start()
    return s[:a] + to + s[b:]


def in_tag(m):
    tag = m.group(0)
    if not TAG_NAME.search(tag):
        return tag
    return TAG_VALUE.sub(lambda v: put(v, 2, neutral(v.group(2))) if opaque(v.group(2)) else v.group(0), tag)


def address(m, k):
    v = m.group(k)
    if PLAIN.match(v) or VERSION.search(m.string, max(0, m.start() - 40), m.start()):
        return m.group(0)
    return put(m, k, ADDRESS)


def json64(m):
    """Base64 of JSON is the visit's (a payload, an A/B test's), unless it holds markup: an icon."""
    v = re.sub(r'[^A-Za-z0-9+/]', '', m.group(1).replace('-', '+').replace('_', '/'))
    try:
        if b'<' in base64.b64decode(v + '=' * (-len(v) % 4)):
            return m.group(0)
    except ValueError:
        pass
    return neutral(m.group(1))


# Style sheets and embedded files: what is in them is the site's, and random letters of a file's
# base64 may look like anything.
KEPT = re.compile(r'''<style\b.*?</style\s*>|data:[\w.+-]+/[\w.+-]+[;,](?:[^"'\s<>()&\\]|\\/|&amp;)*''', re.S | re.I)


# A tag, whose attributes may hold what a name in NAMES names, or a script. (In the page's text
# such a name is something written about: "Signature: ...", a price's "state".)
CODE = re.compile(r'''<script\b.*?</script\s*>|<[a-z!](?:"[^"]*"|'[^']*'|[^"'>])*>''', re.S | re.I)


def pieces(html):
    """The parts of `html` between those KEPT, each with where it starts."""
    at = 0
    for m in KEPT.finditer(html):
        yield html[at:m.start()], at
        at = m.end()
    yield html[at:], at


def outside(html, change):
    """`html` with `change` made of its pieces."""
    out, end = [], 0
    for s, at in pieces(html):
        out += [html[end:at], change(s)]
        end = at + len(s)
    return ''.join(out)


def named(m):
    """A value that a name in NAMES names, made neutral if it could be a token. In a script, only
    one in quotes or in an address: the rest is the script's own names."""
    if not opaque(m.group(1)):
        return m.group(0)
    before = m.string[max(0, m.start() - 1):m.start(1)]
    if SCRIPT.match(m.string) and before[-1] not in '"\'\\;' and before[0] not in '?&':
        return m.group(0)
    return put(m, 1, neutral(m.group(1)))


SCRIPT = re.compile(r'<script\b', re.I)


def in_code(s):
    s = POSITION.sub(lambda m: put(m, 2, neutral(m.group(2))), s)
    s = VISIT_ID.sub(lambda m: put(m, 2, neutral(m.group(2))), s)
    s = PLACE.sub(lambda m: put(m, 2, neutral(m.group(2))), s)
    s = TAG.sub(in_tag, s)
    return NAMED.sub(named, s)


def in_any(s):
    s = IP_NAMED.sub(lambda m: address(m, 2), s)
    s = IP.sub(lambda m: address(m, 1), s)
    s = KEYS.sub(lambda m: neutral(m.group(0)), s)
    s = REQUEST.sub(lambda m: put(m, 2, neutral(m.group(2))), s)
    s = AMAZON_ID.sub(lambda m: neutral(m.group(0)), AMAZON.sub(lambda m: neutral(m.group(0)), s))
    return JSON64.sub(json64, s)


def clean(html):
    """`html` without what is the visit's."""
    html = outside(html, in_any)
    return CODE.sub(lambda m: outside(m.group(0), in_code), html)


# ---- The check: the same things, looked for more widely ----

ANY_NAME = re.compile(rf'''(?<![\w.-])([\w.-]{{0,60}}(?:csrf|xsrf|token|nonce|session|visitor|visit_?id|hmac|signature|secret|api[_-]?key|site[_-]?key|trace[_-]?id|muid|jwt|bearer|authenticity)[\w.-]{{0,40}}|sig|sid){IS}([\w+/.:~=-]{{16,}})''', re.I)
ANY_IP = re.compile(rf'(?:["\']|&quot;|%22|&\#34;|=)({QUAD})(?=["\'&\\]|%22)', re.I)


def left(html):
    """What `clean` should have changed and is still there, as (kind, name, where), the text itself
    left out, so that a report of it gives nothing away."""
    found = []

    def anywhere(s, at):
        for m in ANY_IP.finditer(s):
            if not PLAIN.match(m.group(1)) and not VERSION.search(s, max(0, m.start() - 40), m.start() + 1):
                found.append(('address', '', at + m.start()))
        for m in KEYS.finditer(s):
            found.append(('key', m.group(0)[:4], at + m.start()))
        for kind in REQUEST, AMAZON, AMAZON_ID:
            found.extend(('token', 'a visit\'s number', at + m.start()) for m in kind.finditer(s))

    def in_a_tag(s, at):
        for m in PLACE.finditer(s):
            if neutral(m.group(2)) != m.group(2):
                found.append(('place', m.group(1), at + m.start()))
        for m in list(POSITION.finditer(s)) + list(VISIT_ID.finditer(s)):
            if neutral(m.group(2)) != m.group(2):
                found.append(('place' if m.group(1)[-1] == '=' else 'token', m.group(1), at + m.start()))
        for m in ANY_NAME.finditer(s):
            v = m.group(2)
            if SCRIPT.match(s) and s[m.start(2) - 1] not in '"\'\\;':
                continue
            if len(re.findall(r'\d', v)) >= 3 and re.search(r'[A-Za-z]', v) and opaque(v):
                found.append(('token', m.group(1), at + m.start()))
        for m in NAMED.finditer(s):
            if named(m) != m.group(0):
                found.append(('token', re.split(r'\W', m.group(0))[0], at + m.start()))
        for t in TAG.finditer(s):
            if in_tag(t) != t.group(0):
                found.append(('token', TAG_NAME.search(t.group(0)).group(1), at + t.start()))

    for s, at in pieces(html):
        anywhere(s, at)
    for m in CODE.finditer(html):
        for s, at in pieces(m.group(0)):
            in_a_tag(s, m.start() + at)
    return found
