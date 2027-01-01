import sys
from pathlib import Path

# The modules under test are imported on their own: the package itself needs calibre.
sys.path.insert(0, str(Path(__file__).parents[1] / "lesebegleiter"))
