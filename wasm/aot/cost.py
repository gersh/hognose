"""What fuel translated code takes, so that it buys about as much as on the interpreter, which takes a unit for each of
its instructions. Counting them one by one would slow native code down. So a function takes fuel once when it is called
and once for each turn of a loop: as much as the interpreter would on an average way through, by a guess of how often
each branch is taken."""
from reader import leb, skip

EVEN, LEAVING = 0.5, 0.1        # how often a branch is taken: any, and one that leaves a loop
I32_BINARY = {*range(0x46, 0x50), *range(0x6a, 0x79)}


class Block:
    def __init__(self, op, at, weight, account):
        self.op, self.at, self.weight, self.account = op, at, weight, account
        self.out, self.other = 0.0, 0.0     # what comes to its end by a branch, and what an `if` has to come
        self.leaves = {}                    # of a loop: what leaves it, by the block it goes to


def targets(b, p):
    n, p = leb(b, p)
    found = []
    for _ in range(n + 1):
        t, p = leb(b, p)
        found.append(t)
    return found


def fused(last, op):
    """What the interpreter takes for `op` after `last`, given that it does some pairs in one, and the next `last`."""
    if op == 0x41:
        return (0, 'get const') if last == 'get' else (1, 'const')
    if op == 0x20:
        return (0, 'get get') if last == 'get' else (0, None) if last == 'set' else (1, 'get')
    if op in I32_BINARY and last in ('const', 'get const', 'get get') or op == 0x28 and last == 'get':
        return 0, None
    return 1, 'set' if op == 0x21 else None


def costs(b, start, end):
    """The fuel for the function whose body is `start..end`, at `start`, and for a turn of each loop, at its place."""
    total, blocks, weight, last, p = {start: 0.0}, [Block(None, start, 1.0, start)], 1.0, None, start

    def go(depth, share):
        """Sends `share` to the block `depth` out."""
        inner = blocks[-1 - depth:]
        for x in reversed(inner):           # it has to leave the loops on its way first
            if x.op == 3:
                if x is not inner[0]:
                    x.leaves[id(inner[0])] = x.leaves.get(id(inner[0]), 0.0) + share
                return
        inner[0].out += share

    def taken(depth):
        return LEAVING if any(x.op == 3 for x in blocks[len(blocks) - depth:]) else EVEN

    while p < end:
        op, block = b[p], blocks[-1]
        if op in (2, 3, 4):
            if op == 4:
                total[block.account] += weight
            x = Block(op, p, weight, p if op == 3 else block.account)
            if op == 3:
                total[p], weight = 0.0, 1.0 if weight else 0.0
            elif op == 4:
                x.other = weight / 2
                weight /= 2
            blocks.append(x)
            last = None
        elif op == 5:
            block.out += weight
            weight, block.other = block.other, 0.0
            last = None
        elif op == 0x0b:
            blocks.pop()
            last = None
            if block.op == 3:               # what comes in goes out, in the shares that were found
                out = weight + sum(block.leaves.values())
                scale = block.weight / out if out else 0.0
                weight *= scale
                for x in blocks:
                    if id(x) in block.leaves:
                        go(len(blocks) - 1 - blocks.index(x), block.leaves[id(x)] * scale)
            else:
                weight += block.out + block.other
        else:
            n, last = fused(last, op)
            total[block.account] += weight * n
            if op == 0x0c:
                go(leb(b, p + 1)[0], weight)
                weight = 0.0
            elif op == 0x0d:
                depth = leb(b, p + 1)[0]
                share = weight * taken(depth)
                go(depth, share)
                weight -= share
            elif op == 0x0e:
                found = sorted(set(targets(b, p + 1)))
                for depth in found:
                    go(depth, weight / len(found))
                weight = 0.0
            elif op in (0, 0x0f):
                weight = 0.0
        p = skip(b, p)
    return {at: max(1, round(x)) for at, x in total.items()}
