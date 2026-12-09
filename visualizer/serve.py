"""Start the Norn visualizer from the repository root: python visualizer/serve.py [--port 8766]."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from norn_visualizer.server import main  # noqa: E402

raise SystemExit(main())
