"""Exercise the compiled C++ process and the numerical Python environment together."""

import subprocess
import sys

import numpy as np


def main() -> None:
    payload = subprocess.check_output([sys.argv[1]], timeout=10)
    tokens = np.frombuffer(payload, dtype="<u4")
    np.testing.assert_array_equal(tokens, [0, 10, 255, 65536, 4294967295])
    print(f"Decoded {len(tokens)} uint32 IDs from {len(payload)} native output bytes.")


if __name__ == "__main__":
    main()
