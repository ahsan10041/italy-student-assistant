import numpy as np
import pytest

from assistant.models import mean_pool


def test_padding_does_not_change_the_vector():
    hidden = np.array([[[3.0, 4.0], [3.0, 4.0]], [[3.0, 4.0], [100.0, -7.0]]])
    vectors = mean_pool(hidden, np.array([[1, 1], [1, 0]]))
    assert vectors.tolist() == [pytest.approx([0.6, 0.8]), pytest.approx([0.6, 0.8])]
