"""Training data: prepared images + masks → tensors, with augmentation for the train split.

Augmentations (train only, seeded per epoch): 90° rotations and mirrors (plans have no fixed
orientation), zoom/crop 0.8–1.0, contrast/brightness, line weight (thin/thicken ink), blur, noise
and JPEG-like blockiness. The mask moves with every geometric change; photometric changes leave it alone.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
from torch.utils.data import Dataset


def load_pair(img_path: Path, mask_path: Path, size: int):
    import cv2
    from PIL import Image

    with Image.open(img_path) as im:
        g = np.asarray(im.convert("L"))
    with Image.open(mask_path) as im:
        m = np.asarray(im)
    if g.shape[0] != size:
        g = cv2.resize(g, (size, size), interpolation=cv2.INTER_AREA if g.shape[0] > size else cv2.INTER_LINEAR)
        m = cv2.resize(m, (size, size), interpolation=cv2.INTER_NEAREST)
    return g, m


def augment(g: np.ndarray, m: np.ndarray, rng: np.random.Generator):
    import cv2

    k = int(rng.integers(0, 4))
    g, m = np.rot90(g, k), np.rot90(m, k)
    if rng.random() < 0.5:
        g, m = g[:, ::-1], m[:, ::-1]
    S = g.shape[0]
    z = rng.uniform(0.8, 1.0)
    if z < 0.999:
        c = int(round(S * z))
        y, x = int(rng.integers(0, S - c + 1)), int(rng.integers(0, S - c + 1))
        g = cv2.resize(np.ascontiguousarray(g[y : y + c, x : x + c]), (S, S), interpolation=cv2.INTER_LINEAR)
        m = cv2.resize(np.ascontiguousarray(m[y : y + c, x : x + c]), (S, S), interpolation=cv2.INTER_NEAREST)
    g = np.ascontiguousarray(g).astype(np.float32)
    r = rng.random()
    if r < 0.15:
        g = 255 - cv2.erode(255 - g.astype(np.uint8), np.ones((2, 2), np.uint8)).astype(np.float32)  # thinner ink
    elif r < 0.3:
        g = cv2.erode(g.astype(np.uint8), np.ones((2, 2), np.uint8)).astype(np.float32)  # heavier ink
    a, b = rng.uniform(0.7, 1.15), rng.uniform(-25, 25)
    g = (g - 128) * a + 128 + b
    if rng.random() < 0.3:
        g = cv2.GaussianBlur(g, (3, 3), rng.uniform(0.4, 1.0))
    if rng.random() < 0.3:
        g = g + rng.normal(0, rng.uniform(2, 10), g.shape)
    if rng.random() < 0.15:
        q = int(rng.integers(2, 4))
        small = cv2.resize(g, (S // q, S // q), interpolation=cv2.INTER_AREA)
        g = cv2.resize(small, (S, S), interpolation=cv2.INTER_LINEAR)
    return np.clip(g, 0, 255), np.ascontiguousarray(m)


class SegDataset(Dataset):
    def __init__(self, items: list[tuple[Path, Path]], size: int, train: bool, seed: int = 0):
        self.items = items
        self.size = size
        self.train = train
        self.seed = seed
        self.epoch = 0

    def __len__(self):
        return len(self.items)

    def set_epoch(self, e: int):
        self.epoch = e

    def __getitem__(self, i):
        g, m = load_pair(*self.items[i], self.size)
        if self.train:
            rng = np.random.default_rng((self.seed, self.epoch, i))
            g, m = augment(g, m, rng)
        x = torch.from_numpy(np.asarray(g, dtype=np.float32) / 255.0)[None]
        y = torch.from_numpy(np.asarray(m, dtype=np.int64))
        return x, y
