"""Verify the source inventory without touching generated evidence."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def verified_manifest():
    path = ROOT / 'SHA256SUMS.txt'
    payload = path.read_bytes()
    for line in payload.decode().splitlines():
        digest, name = line.split('  ', 1)
        file = ROOT / name
        if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError(f'Source checksum mismatch: {name}')
    return hashlib.sha256(payload).hexdigest()


if __name__ == '__main__':
    print(verified_manifest())
