import numpy as np
import pytest

from mudra_mlp.features import FeatureError
from mudra_mlp.two_hand import two_hand_features


def _hand(seed, x_offset=0.0):
    points = np.random.default_rng(seed).uniform(0, 100, size=(21, 3))
    points[:, 0] += x_offset
    return points


def test_one_and_two_hands_share_a_feature_length():
    one = two_hand_features([_hand(1)])
    two = two_hand_features([_hand(1), _hand(2, 300)])
    assert one.shape == two.shape == (160,)
    assert one[-1] == 0.0 and two[-1] == 1.0


def test_detection_order_does_not_matter():
    left, right = _hand(1), _hand(2, 300)
    assert np.allclose(two_hand_features([left, right]), two_hand_features([right, left]))


def test_no_hands_is_rejected():
    with pytest.raises(FeatureError):
        two_hand_features([])
