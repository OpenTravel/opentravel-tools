"""Serve the production React bundle over the real Python API for browser tests."""
import os
from pathlib import Path
import signal
from tempfile import TemporaryDirectory

from fixtures import fixture
from modeler.model import SCHEMAS
from modeler.server import serve


def stop(*_args):
    raise SystemExit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    with TemporaryDirectory(prefix="modeler-test-") as directory:
        root = Path(directory)
        schemas = Path(os.environ.get("MODELER_TEST_SCHEMAS", SCHEMAS))
        serve(fixture(root, schemas), 18765, exports=root / "exports")
