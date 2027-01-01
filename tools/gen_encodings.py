"""Writes web/src/encoding_labels.rt and web/src/single_byte.rt from the Encoding Standard's
data, as the npm packages `text-encoding` (every encoding, its labels, and the indexes) and
`whatwg-encoding` (labels the standard added later) carry it:

    npm pack text-encoding@0.7.0 whatwg-encoding@3.1.1   # then untar each into DIR/te and DIR/we
    python3 tools/gen_encodings.py DIR
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'web', 'src')


def load(d):
    s = open(os.path.join(d, 'te/package/lib/encoding.js')).read()
    i = s.find('var encodings = [')
    j = s.find('];', i)
    groups = json.loads(s[i + len('var encodings = '):j + 1])
    names, labels = [], {}
    for g in groups:
        for e in g['encodings']:
            names.append(e['name'])
            for lab in e['labels']:
                labels[lab] = e['name']
    for lab, name in json.load(open(os.path.join(d, 'we/package/lib/labels-to-names.json'))).items():
        assert labels.get(lab, name) == name, lab
        labels[lab] = name
    idx = open(os.path.join(d, 'te/package/lib/encoding-indexes.js')).read()
    i = idx.find('=\n{') + 2
    j = idx.find('\n};', i)
    indexes = json.loads(idx[i:j + 2])
    return names, labels, indexes


def main():
    names, labels, indexes = load(sys.argv[1])
    single = [n for n in names if n.lower() in indexes and len(indexes[n.lower()]) == 128]
    with open(os.path.join(OUT, 'encoding_labels.rt'), 'w') as f:
        f.write('//! The Encoding Standard\'s encodings and their labels (§4.2), written by\n')
        f.write('//! `tools/gen_encodings.py` from the standard\'s data.\n\n')
        f.write('/// How many encodings there are; each has a number below it, in the standard\'s order.\n')
        f.write(f'pub const COUNT: usize = {len(names)};\n\n')
        f.write('/// The number of the encoding a label names: the label lowercased, without the white\n')
        f.write('/// space around it.\n')
        f.write('pub fn of_label(l: &[u8]) -> Option<usize> {\n    match l {\n')
        for k, n in enumerate(names):
            labs = sorted(x for x, m in labels.items() if m == n)
            f.write('        ' + ' | '.join(f'b"{x}"' for x in labs) + f' => Some({k}),\n')
        f.write('        _ => None,\n    }\n}\n\n')
        f.write('/// The name of encoding `k`.\n')
        f.write('pub fn name(k: usize) -> Vec<u8> {\n    let n: &[u8] = match k {\n')
        for k, n in enumerate(names):
            f.write(f'        {k} => b"{n}",\n')
        f.write('        _ => b"UTF-8",\n    };\n    n.to_vec()\n}\n\n')
        f.write('/// Where encoding `k`\'s table is in `single_byte`, if it is one of the single-byte ones.\n')
        f.write('pub fn single_byte(k: usize) -> Option<usize> {\n    match k {\n')
        for t, n in enumerate(single):
            f.write(f'        {names.index(n)} => Some({t}),\n')
        # ISO-8859-8-I is ISO-8859-8's index, read in logical order.
        f.write(f"        {names.index('ISO-8859-8-I')} => Some({single.index('ISO-8859-8')}),\n")
        f.write('        _ => None,\n    }\n}\n\n')
        for n in ['UTF-8', 'windows-1252', 'UTF-16BE', 'UTF-16LE', 'replacement', 'x-user-defined']:
            const = re.sub(r'[^A-Z0-9]', '_', n.upper())
            f.write(f'pub const {const}: usize = {names.index(n)};\n')
    with open(os.path.join(OUT, 'single_byte.rt'), 'w') as f:
        f.write('//! The indexes of the Encoding Standard\'s single-byte encodings (§9): for each, the\n')
        f.write('//! code points of bytes 0x80 to 0xFF, 0 where a byte has none. Written by\n')
        f.write('//! `tools/gen_encodings.py` from the standard\'s data.\n\n')
        f.write(f'/// How many single-byte encodings there are.\npub const COUNT: usize = {len(single)};\n\n')
        flat = []
        for n in single:
            flat += [0 if v is None else v for v in indexes[n.lower()]]
        f.write(f'pub const TABLE: [u16; {len(flat)}] = [\n')
        for i in range(0, len(flat), 16):
            f.write('    ' + ', '.join(str(v) for v in flat[i:i + 16]) + ',\n')
        f.write('];\n\n')
        f.write('/// The code point of byte `b` (0x80 or above) in single-byte table `t`, 0 for none.\n')
        f.write('pub fn code_point(t: usize, b: u8) -> u32 {\n')
        f.write('    if b < 0x80 || t >= COUNT {\n        return 0;\n    }\n')
        f.write('    let k = t * 128 + (b - 0x80) as usize;\n')
        f.write('    if k < TABLE.len() { TABLE[k] as u32 } else { 0 }\n}\n')
    print(len(names), 'encodings,', len(labels), 'labels,', len(single), 'single-byte')


main()
