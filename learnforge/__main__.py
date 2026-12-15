"""Lets `python -m learnforge` work like the `learnforge` command."""

import sys

from .cli import main

sys.exit(main())
