# Stage 4A preprocessing development comparison

No production change or model promotion. Correlated capture variants; real-derived renders and synthetic sources remain separate.

| Model | Source kind | Method | Wall IoU | Door IoU | Window IoU | Room IoU | Valid reconstruction |
|---|---|---|---:|---:|---:|---:|---:|
| R20261003-124349-commercial_compatible-quick | real_geometry_rendered | production | 0.5508 | 0.3469 | 0.3456 | 0.5584 | 0.955 |
| R20261003-124349-commercial_compatible-quick | real_geometry_rendered | identity | 0.8484 | 0.7002 | 0.7672 | 0.9511 | 1.000 |
| R20261003-124349-commercial_compatible-quick | real_geometry_rendered | clahe | 0.848 | 0.6908 | 0.7506 | 0.9579 | 1.000 |
| R20261003-124349-commercial_compatible-quick | real_geometry_rendered | rectify_deskew_flatten | 0.8479 | 0.6948 | 0.7658 | 0.949 | 1.000 |
| R20261003-124349-commercial_compatible-quick | synthetic | production | 0.6703 | 0.5068 | 0.6247 | 0.8453 | 1.000 |
| R20261003-124349-commercial_compatible-quick | synthetic | identity | 0.706 | 0.4571 | 0.6045 | 0.7579 | 0.864 |
| R20261003-124349-commercial_compatible-quick | synthetic | clahe | 0.69 | 0.4509 | 0.5881 | 0.7673 | 0.909 |
| R20261003-124349-commercial_compatible-quick | synthetic | rectify_deskew_flatten | 0.7169 | 0.4719 | 0.6339 | 0.7644 | 0.955 |
| R20261009-103214-commercial_compatible-quick | real_geometry_rendered | production | 0.543 | 0.3891 | 0.3468 | 0.5606 | 1.000 |
| R20261009-103214-commercial_compatible-quick | real_geometry_rendered | identity | 0.7941 | 0.7126 | 0.7468 | 0.9625 | 1.000 |
| R20261009-103214-commercial_compatible-quick | real_geometry_rendered | clahe | 0.7768 | 0.7379 | 0.7275 | 0.9569 | 1.000 |
| R20261009-103214-commercial_compatible-quick | real_geometry_rendered | rectify_deskew_flatten | 0.8097 | 0.779 | 0.7467 | 0.9637 | 1.000 |
| R20261009-103214-commercial_compatible-quick | synthetic | production | 0.6539 | 0.5581 | 0.6243 | 0.8449 | 1.000 |
| R20261009-103214-commercial_compatible-quick | synthetic | identity | 0.6924 | 0.471 | 0.6021 | 0.6722 | 0.864 |
| R20261009-103214-commercial_compatible-quick | synthetic | clahe | 0.6728 | 0.4596 | 0.6094 | 0.677 | 0.864 |
| R20261009-103214-commercial_compatible-quick | synthetic | rectify_deskew_flatten | 0.7011 | 0.4841 | 0.6166 | 0.6833 | 0.955 |

Footprint accuracy, real-photo accuracy and measured user effort are unavailable.

Cases scored: 352; failures: 0; seconds: 22603.1.