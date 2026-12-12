# Spike 0: environment

Run on 11 December 2026 on the build laptop (RTX 4050 Laptop GPU, 6 GB, driver 610.88, Windows 10).

## Result: pass

- Python 3.12 in `.venv`, created with `uv venv --python 3.12 .venv`.
- `torch 2.11.0+cu128` and `torchvision 0.26.0+cu128` from `https://download.pytorch.org/whl/cu128`.
- `torch.cuda.is_available()` returns True and names the RTX 4050, also after the remaining libraries were installed.
- Installed alongside: ultralytics 8.4.233, supervision 0.33.2, opencv 5.1.0, librosa 1.0.1.

## Decision

Pin Python 3.12. The system Python is 3.14.6; PyTorch on 3.14 was not tested, because 3.12 was already installed and works.

## Not tested here

Running a detector on a 1080p frame. That is covered in spike 1.
