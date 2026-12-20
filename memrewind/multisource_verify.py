#!/usr/bin/env python3
"""Independent finite-model checks for MemRewind, Python >=3.10, no dependencies.

Run: python3 MemRewind_multisource.py
Output is JSON on stdout. No file, model, account or network access.

The ranked field is the unit under test. A row holds a unique rank (priority,
sequence) and an immutable positive support expression. Rank also identifies
its payload. Empty winner and out-of-contract HOLD are distinct. Queries may
remove at most k total distinct source IDs. No reset between successive queries.
The oracle evaluates original expression trees. Neither implementation uses
the oracle or the full set of revocation queries when compressing.
The memoization caches accelerate the test harness. Counts are not RAM sizes.
"""
from functools import lru_cache
from itertools import combinations, product
from math import comb
from random import Random
import json

EMPTY = frozenset()
HOLD = 'HOLD'


def sets_upto(n, k):
    for d in range(min(n, k) + 1):
        yield from map(frozenset, combinations(range(n), d))


def expr(op, children):
    a = tuple(children)
    assert a and op in ('and', 'or')
    return a[0] if len(a) == 1 else (op, *a)


def term(s):
    return expr('and', sorted(s))


def truth(f, rev):
    if isinstance(f, int):
        return f not in rev
    op, *ch = f
    return (all if op == 'and' else any)(truth(t, rev) for t in ch)


def reference(rows, rev):
    # Chronological replay for the chosen source stream, ties go to newer rows.
    best = None
    for rank, f in rows:
        if rank[0] > 0 and truth(f, rev) and (best is None or rank[0] >= best[0]):
            best = rank
    return best


def visible_stream(rows, admitted):
    # Filter once before any revocation. Dynamic re-authorization is out of scope.
    out = []
    for rank, f in rows:
        if rank[0] <= 0:
            continue
        if not admitted or not out or rank[0] >= out[-1][0][0]:
            out.append((rank, f))
    return tuple(out)


def order(s):
    return len(s), tuple(sorted(s))


def minimal(items):
    ans = []
    for item in sorted(set(items), key=order):
        if not any(a <= item for a in ans):
            ans.append(item)
    return tuple(ans)


@lru_cache(maxsize=50000)
def join(a, b, k):
    return minimal(c for x in a for y in b if len(c := x | y) <= k)


@lru_cache(maxsize=40000)
def cuts(f, k):
    if isinstance(f, int):
        return (frozenset([f]),) if k else ()
    op, *ch = f
    if op == 'and':
        return minimal(c for g in ch for c in cuts(g, k))
    out = (EMPTY,)
    for g in ch:
        out = join(out, cuts(g, k), k)
        if not out:
            break
    return out


def survives(failures, rev):
    return not any(c <= rev for c in failures)


def compress_cut(rows, k):
    # The proposal's generalization of the single-source dominance scan.
    uncovered, kept = (EMPTY,), []
    for rank, family in sorted(rows, reverse=True):
        if not uncovered:
            break
        if any(survives(family, r) for r in uncovered):
            kept.append((rank, family))
            uncovered = join(uncovered, family, k)
    return tuple(kept)


@lru_cache(maxsize=50000)
def certificate(f, rev):
    # Extract one surviving sufficient support, without listing DNF terms.
    if isinstance(f, int):
        return None if f in rev else frozenset([f])
    op, *ch = f
    answer = EMPTY
    for g in ch:
        a = certificate(g, rev)
        if op == 'or':
            if a is not None:
                return a
        elif a is None:
            return None
        else:
            answer = answer | a
    return answer if op == 'and' else None


def block(frontier, cert, k):
    # New minimal revocation sets hitting every selected certificate.
    expanded = []
    for r in frontier:
        if not r.isdisjoint(cert):
            expanded.append(r)
        elif len(r) < k:
            expanded.extend(r | {s} for s in cert)
    return minimal(expanded)


def compress_rep(rows, k):
    # Candidate may be repeated with several alternate sufficient supports.
    # The query frontier is temporary. The decoder only stores (rank, support).
    frontier, kept = (EMPTY,), []
    for rank, f in sorted(rows, key=lambda x: x[0], reverse=True):
        while frontier:
            for r in frontier:
                w = certificate(f, r)
                if w is not None:
                    break
            else:
                break
            assert w and w.isdisjoint(r) and all(not a.isdisjoint(r) for _, a in kept)
            kept.append((rank, w))
            frontier = block(frontier, w, k)
        if not frontier:
            break
    return tuple(kept)


def advance(old_cut, old_rep, row, k):
    rank, f = row
    a = compress_cut(old_cut + ((rank, cuts(f, k)),), k)
    b = compress_rep(tuple((q, term(w)) for q, w in old_rep) + (row,), k)
    return a, b


@lru_cache(maxsize=18000)
def stream(rows, k):
    if not rows:
        return (), ()
    a, b = stream(rows[:-1], k)
    return advance(a, b, rows[-1], k)


def lookup_cut(saved, r, k):
    if len(r) > k:
        return HOLD
    return next((q for q, family in saved if survives(family, r)), None)


def lookup_rep(saved, r, k):
    if len(r) > k:
        return HOLD
    return next((q for q, w in saved if w.isdisjoint(r)), None)


def verify(rows, k, queries):
    a, b = stream(rows, k)
    # The largest selected sufficient support is a posteriori width for this test.
    d = max((len(w) for _, w in b), default=0)
    assert len(b) <= comb(d + k, k)
    assert {q for q, _ in a} == {q for q, _ in b}
    for r in queries:
        want = reference(rows, r)
        assert lookup_cut(a, r, k) == want, (rows, r, a, want)
        assert lookup_rep(b, r, k) == want, (rows, r, b, want)
    return len(a), len(b)


def monotone_three():
    # All antichains of nonempty subsets except the empty family.
    nonempty = list(sets_upto(3, 3))[1:]
    for size in range(1, len(nonempty) + 1):
        for fam in combinations(nonempty, size):
            if len(minimal(fam)) == size:
                yield expr('or', (term(s) for s in fam))


def exhaustive():
    fs = tuple(monotone_three())
    assert len(fs) == 18
    options = tuple(product([1, 2], fs))
    stats = []
    for k in (1, 2, 3):
        q = tuple(sets_upto(3, k))
        stream.cache_clear()
        hist, maxrow, maxcert = 0, 0, 0
        for raw in product(options, repeat=3):
            h = tuple(((p, i), f) for i, (p, f) in enumerate(raw))
            for admitted in (False, True):
                s = visible_stream(h, admitted)
                m, n = verify(s, k, q)
                maxrow, maxcert = max(m, maxrow), max(n, maxcert)
            hist += 1
        stats.append(dict(k=k, histories=hist, semantics=2, revocation_sets=len(q),
                          comparisons=hist*2*len(q), max_candidates=maxrow,
                          max_support_records=maxcert))
    return stats


def singleton_control():
    # Rank one best row per source, then keep the best k+1 distinct sources.
    # Exhaust 4 writes, 2 priorities, 3 source IDs, allowing repeated sources.
    checked = 0
    for inp in product(tuple(product([1, 2], range(3))), repeat=4):
        h = tuple(((p, i), s) for i, (p, s) in enumerate(inp))
        per_source = {}
        for rank, s in h:
            per_source[s] = max(rank, per_source.get(s, rank))
        for k in (1, 2, 3):
            best = sorted(((rank, s) for s, rank in per_source.items()), reverse=True)[:k+1]
            a, b = stream(h, k)
            assert [r for r, _ in best] == [r for r, _ in a] == [r for r, _ in b]
            for rev in sets_upto(3, k):
                assert next((q for q, s in best if s not in rev), None) == reference(h, rev)
                checked += 1
    return checked


def tight_examples():
    stats = []
    for d, k in product((1, 2, 3, 4), (1, 2, 3)):
        h = tuple(((1, i), term(w)) for i, w in enumerate(combinations(range(d+k), d)))
        count = comb(d+k, k)
        assert verify(h, k, sets_upto(d+k, k)) == (count, count)
        stats.append([d, k, count])
    return stats


def random_streams():
    # Queries use cumulative revocations, including writes between withdrawals.
    rng = Random(20261212)
    n = 8
    tests = over = 0
    for k in (1, 2, 3):
        for _ in range(120):
            def sample(depth):
                if not depth or rng.random() < 0.34:
                    return rng.randrange(n)
                return (rng.choice(['and', 'or']), sample(depth-1), sample(depth-1))
            raw = tuple(((rng.randrange(4), i), sample(3)) for i in range(12))
            schedule = dict(zip(sorted(rng.sample(range(12), k+1)), rng.sample(range(n), k+1)))
            for admitted in (False, True):
                h = visible_stream(raw, admitted)
                rev = EMPTY
                a, b = (), ()
                for row in raw:
                    if row in h:
                        a, b = advance(a, b, row, k)
                    i = row[0][1]
                    if i in schedule:
                        rev = rev | {schedule[i]}
                    if len(rev) <= k:
                        want = reference([v for v in h if v[0][1] <= i], rev)
                        tests += 1
                    else:
                        want = HOLD
                        over += 1
                    assert lookup_cut(a, rev, k) == lookup_rep(b, rev, k) == want
    return dict(in_scope=tests, beyond_k_held=over)


def boundary_checks():
    # If a missing candidate is older but higher priority, seq alone is unsafe.
    middle, low, high = (2, 1), (1, 2), (3, 3)
    h = ((middle, 0), (low, 1), (high, 2))
    rev = frozenset([2])
    assert reference(h, rev) == middle
    assert low[1] > middle[1] and low < middle
    # A lost higher row may be alive: compare the entire rank or hold.
    def scan(retained, gap):
        for rank, state in sorted(retained, reverse=True):
            if gap is not None and rank <= gap:
                return HOLD
            if state == 'unknown':
                return HOLD
            if state == 'true':
                return rank
        return HOLD if gap is not None else None
    assert scan([(high, 'false'), (low, 'true')], middle) == HOLD
    assert scan([(high, 'false'), (middle, 'unknown'), (low, 'true')], None) == HOLD
    # A separate expiration at the same time as a withdrawal breaks k=1.
    h2 = (((1, 1), 0), ((1, 2), 1), ((1, 3), 2))
    _, b = stream(h2, 1)
    assert len(b) == 2
    assert reference(h2[:-1], frozenset([1])) == (1, 1)
    assert lookup_rep(b[1:], frozenset([1]), 1) is None
    # A positive support made of three disjoint AND groups can have many cuts.
    f = expr('or', (term(range(i*10, (i+1)*10)) for i in range(3)))
    assert len(cuts(f, 3)) == 1000
    groups = (((1, 1), f),)
    assert verify(groups, 3, sets_upto(30, 3)) == (1, 3)
    # Contrasting example. Avoid expanding the 256 possible DNF clauses.
    paired = expr('and', (('or', 2*i, 2*i+1) for i in range(8)))
    rows = (((1, 1), paired),)
    x = []
    for k in (1, 2, 3):
        verify(rows, k, sets_upto(16, k))
        a, b = stream(rows, k)
        x.append([k, len(a[0][1]), len(b)])
    return dict(gap_seq_alone_unsafe=True, expired_candidate_outside_model=True,
                cuts_three_groups_of_ten=1000, certificates_three_groups_of_ten=3,
                paired8_k_cuts_certificates=x)


def run():
    if not __debug__:
        raise RuntimeError('Run without -O to keep assertions enabled.')
    stats = exhaustive()
    result = dict(static_grid=stats,
                  total_static_queries=sum(x['comparisons'] for x in stats),
                  singleton_control_queries=singleton_control(),
                  tight_cases_d_k_size=tight_examples(),
                  interleaved_queries=random_streams(), boundaries=boundary_checks())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


if __name__ == '__main__':
    run()
