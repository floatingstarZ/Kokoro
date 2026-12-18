"""Start from the checkout without inheriting project imports or stale bytecode."""

import os
import sys

sys.dont_write_bytecode = True
sys.pycache_prefix = os.devnull

from kokoro.web.launcher import main  # noqa: E402

if __name__ == "__main__":
    main()
