"""The finish estimate against real charges (current, charge held, top cell voltage, minutes really left)."""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "custom_components/ego_charger"))
from estimate import learn_curve, seconds_left  # noqa: E402

sys.path.pop(0)

CHARGES = {
    "4 Ah": (4.0, 3.4, [(3.0, 2.6, 4.05, 18.7), (2.4, 2.9, 4.17, 12.9), (1.0, 3.0, 4.17, 7.9), (0.3, 3.1, 4.17, 2.8)]),
    "5 Ah": (5.0, 4.0, [(2.9, 3.6, 4.18, 10.0), (1.0, 3.7, 4.18, 5.0)]),
    "5 Ah again": (5.0, 4.0, [(3.8, 3.5, 4.14, 11.7), (4.4, 3.6, 4.17, 10.9), (3.0, 3.6, 4.18, 9.2), (0.6, 3.8, 4.18, 4.0)]),
    "10 Ah": (10.0, 7.4, [(9.9, 3.9, 3.93, 35.0), (9.9, 4.7, 4.03, 29.9), (9.9, 5.4, 4.14, 24.9), (5.7, 6.1, 4.18, 19.8),
                          (2.9, 6.5, 4.18, 14.8), (1.7, 6.7, 4.18, 9.7), (1.1, 6.8, 4.18, 4.7)]),
}


def left(rated, full, reading, *learned):
    amps, held, cell, _ = reading
    return seconds_left({"amps": amps, "charge_ah": held, "rated_ah": rated, "full_ah": full, "percent_raw": 50,
                         "cell_max_volts": cell}, *learned) / 60


@pytest.mark.parametrize("name", CHARGES)
def test_typical_battery(name):
    rated, full, readings = CHARGES[name]
    for r in readings:
        assert left(rated, full, r) == pytest.approx(r[3], abs=2.5)


def test_learned_from_the_charge_before():
    curve = learn_curve([(a, m * 60) for a, _, cell, m in CHARGES["5 Ah"][2]])
    for r in CHARGES["5 Ah again"][2]:
        assert left(5.0, 4.0, r, curve, 3.8) == pytest.approx(r[3], abs=1.5)


def test_odd_input():
    s = {"amps": 0.0, "charge_ah": 1.0, "rated_ah": 5.0, "percent_raw": 0, "cell_max_volts": 3.6}
    assert seconds_left(s) is None
    assert seconds_left(s | {"amps": 4.0}) > 0  # capacity not known yet
    assert seconds_left(s | {"amps": 0.1, "cell_max_volts": 4.18}) == 0
    assert learn_curve([]) is None
    assert learn_curve([(1.0, 300)]) is None
    assert learn_curve([(1.0, 300), (1.0, 200), (2.0, 100)]) is None  # not falling
