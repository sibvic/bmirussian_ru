import copy

import pytest

from bmidub.config import DEFAULTS


@pytest.fixture
def cfg():
    return copy.deepcopy(DEFAULTS)
