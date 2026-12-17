"""A deterministic bag-of-words embedder for offline tests. It is NOT a quality stand-in for MiniLM."""
import hashlib
import re

import numpy as np

DIM = 512


class FakeEmbedder:
    def encode(self, texts, **kwargs):
        out = np.zeros((len(texts), DIM), dtype="float32")
        for r, t in enumerate(texts):
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                out[r, int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
            n = np.linalg.norm(out[r])
            if n:
                out[r] /= n
        return out
