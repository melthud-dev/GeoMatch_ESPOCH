import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ambientia.match.similarity import gower_distance


def test_missing_not_zero():
    a = np.array([0.5, np.nan]); b = np.array([0.5, 0.9])
    d, cov = gower_distance(a, b, np.array([1.0, 1.0]), np.array([1.0, 1.0]))
    assert d == 0.0 and cov == 0.5
