"""U-Net for floor-plan segmentation (PyTorch).

Input: 1×H×W grayscale in [0, 1] (H, W multiples of 16). Output: 5 logits per pixel
(background, wall, door, window, room). Four down-sampling stages, conv-BN-ReLU blocks,
transposed-conv up-sampling with skip connections. ``base`` sets the width (16 ≈ 1.9 M
parameters, 24 ≈ 4.3 M, 32 ≈ 7.8 M).

A small, well-understood architecture on purpose: it trains on a CPU, its failure modes are
easy to see in the overlays, and it can be swapped for a larger backbone later without changing
the data, extraction or evaluation code around it.
"""

from __future__ import annotations

import torch
from torch import nn

ARCH = "unet-v1"


def _block(cin: int, cout: int) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(cin, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
        nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
    )


class UNet(nn.Module):
    def __init__(self, n_classes: int = 5, base: int = 16, in_ch: int = 1):
        super().__init__()
        c = [base, base * 2, base * 4, base * 8, base * 16]
        self.enc = nn.ModuleList([_block(in_ch, c[0]), _block(c[0], c[1]), _block(c[1], c[2]), _block(c[2], c[3])])
        self.pool = nn.MaxPool2d(2)
        self.mid = _block(c[3], c[4])
        self.up = nn.ModuleList([nn.ConvTranspose2d(c[i + 1], c[i], 2, stride=2) for i in (3, 2, 1, 0)])
        self.dec = nn.ModuleList([_block(c[i] * 2, c[i]) for i in (3, 2, 1, 0)])
        self.head = nn.Conv2d(c[0], n_classes, 1)

    def forward(self, x):
        skips = []
        for e in self.enc:
            x = e(x)
            skips.append(x)
            x = self.pool(x)
        x = self.mid(x)
        for up, dec, s in zip(self.up, self.dec, reversed(skips)):
            x = up(x)
            x = dec(torch.cat([x, s], dim=1))
        return self.head(x)


def build(config: dict) -> nn.Module:
    if config.get("arch", ARCH) != ARCH:
        raise ValueError(f"unknown architecture {config.get('arch')}")
    return UNet(n_classes=len(config["classes"]), base=int(config["base"]))


def n_params(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters())


def save_checkpoint(path, model: nn.Module, config: dict, extra: dict | None = None) -> None:
    torch.save({"format": "ghai-unet-checkpoint/1", "config": config, "state_dict": model.state_dict(), **(extra or {})}, path)


def load_checkpoint(path, device="cpu"):
    try:
        ck = torch.load(path, map_location=device, weights_only=True)
    except TypeError:  # torch < 1.13 has no weights_only
        ck = torch.load(path, map_location=device)
    if ck.get("format") != "ghai-unet-checkpoint/1":
        raise ValueError(f"{path} is not a ghai U-Net checkpoint")
    model = build(ck["config"])
    model.load_state_dict(ck["state_dict"])
    model.to(device).eval()
    return model, ck
