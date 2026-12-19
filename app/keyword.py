"""Baseline: standard BM25 over the same documents. No semantics, no outcome awareness, no beliefs."""
import math
import re
from collections import Counter

STOP = set("""a an and the of in on at is are was with to for by from this that it its be so not no my me i we our your you how
why what after again if up then per or as even can since case opened verified outcome later days analyst decision reason known yet""".split())


def tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]


def bm25(query: str, docs: list[str], k1=1.5, b=0.75) -> list[float]:
    bags = [Counter(tokens(d)) for d in docs]
    if not bags:
        return []
    avg = sum(sum(x.values()) for x in bags) / len(bags)
    df = Counter(w for x in bags for w in x)
    scores = []
    for x in bags:
        n = sum(x.values())
        scores.append(sum(math.log(1 + (len(bags) - df[w] + 0.5) / (df[w] + 0.5)) * x[w] * (k1 + 1) / (x[w] + k1 * (1 - b + b * n / avg))
                          for w in set(tokens(query)) if w in x))
    return scores


def search(query: str, items: list[dict], limit=8) -> list[dict]:
    from .documents import as_memory
    scores = bm25(query, [i["content"] for i in items])
    top = sorted(zip(scores, items), key=lambda p: -p[0])[:limit]
    best = top[0][0] if top and top[0][0] else 1
    return [as_memory(i, round(s / best, 2)) for s, i in top if s > 0]
