"""When will a charge finish? No Home Assistant code here.

A charge has a steady part (constant current) and a fading part, when the cells have reached their top
voltage and the current drops along a curve. The curve is a list of [amps, seconds left], highest first,
ending at 0 seconds. It is learned from each battery's last full charge; before that, a typical one is
used, fitted to one battery each of 4, 5 and 10 Ah.
"""
from math import exp, log

TOP_CELL_VOLTS = 4.17  # the current fades from here on
FULL_AT = 0.945  # a charge ends at this part of the battery's full capacity


def typical_curve(rated_ah):
    tau, end = max(300, 55 * rated_ah), rated_ah / 15
    return [[end * exp(k / 2), tau * k / 2] for k in range(12, -1, -1)]


def learn_curve(points):
    """points: [amps, seconds left] seen during one charge. None if they are not enough."""
    curve = []
    for amps, left in sorted(points, key=lambda p: -p[1]):
        if amps > 0 and left > 0 and (not curve or (amps < curve[-1][0] * 0.97 and left < curve[-1][1])):
            curve.append([amps, left])
    if len(curve) < 2:
        return None
    (a, s), (b, t) = curve[-2:]
    end = b * max(exp(-t * log(a / b) / (s - t)), 0.3)  # carry the last stretch on to 0 seconds
    return curve + [[end, 0]]


def fading(amps, curve):
    """(seconds, Ah) from this current to the end."""
    if amps <= curve[-1][0]:
        return 0, 0
    i = next((i for i in range(1, len(curve)) if amps > curve[i][0]), len(curve) - 1)
    (a, s), (b, t) = curve[i - 1:i + 1]
    left = t + (s - t) * log(amps / b) / log(a / b)  # also carries on above the first point
    rest = [[amps, left]] + curve[i:]
    return left, sum((x[0] + y[0]) / 2 * (x[1] - y[1]) for x, y in zip(rest, rest[1:])) / 3600


def seconds_left(status, curve=None, end_ah=None):
    """status: a decoded status message while charging. None if it says too little."""
    amps, held, rated = status["amps"], status["charge_ah"], status["rated_ah"]
    if amps <= 0 or not rated:
        return None  # the charger is still starting up
    seconds, ah = fading(amps, curve or typical_curve(rated))
    if status["cell_max_volts"] >= TOP_CELL_VOLTS:
        return seconds
    if not end_ah:
        full = status.get("full_ah") or (held / status["percent_raw"] * 100 if status["percent_raw"] >= 10 else rated)
        end_ah = full * FULL_AT
    return max(0, end_ah - held - ah) / amps * 3600 + seconds
