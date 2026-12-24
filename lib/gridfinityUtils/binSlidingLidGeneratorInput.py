from dataclasses import dataclass

from . import const
from .dim import Dim

# Output modes for sliding lid generation
SLIDING_LID_OUTPUT_CLOSED = 'Bin and lid (closed)'
SLIDING_LID_OUTPUT_SIDE_BY_SIDE = 'Bin and lid (side by side)'
SLIDING_LID_OUTPUT_BIN_ONLY = 'Bin only'
SLIDING_LID_OUTPUT_LID_ONLY = 'Lid only'
SLIDING_LID_OUTPUTS = [
    SLIDING_LID_OUTPUT_CLOSED,
    SLIDING_LID_OUTPUT_SIDE_BY_SIDE,
    SLIDING_LID_OUTPUT_BIN_ONLY,
    SLIDING_LID_OUTPUT_LID_ONLY,
]

# Front transition styles for the left/right stacking lips where the lid slides out
SIDE_LIP_STYLE_ROUNDED = 'Rounded'
SIDE_LIP_STYLE_CHAMFER = 'Chamfer'
SIDE_LIP_STYLES = [
    SIDE_LIP_STYLE_ROUNDED,
    SIDE_LIP_STYLE_CHAMFER,
]

# Pull handle styles on the lid top surface
PULL_STYLE_NONE = 'None'
PULL_STYLE_FINGER = 'Finger recess'
PULL_STYLE_CENTER_ROUND = 'Center round recess'
PULL_STYLES = [
    PULL_STYLE_NONE,
    PULL_STYLE_FINGER,
    PULL_STYLE_CENTER_ROUND,
]

# Extra vertical margin (cm) between the bottom of the sliding lid support ledge and lowered dividers/tabs
SLIDING_LID_INTERIOR_MARGIN = 0.05

# Default detent nub protrusion radius factor (cm) when Detent nubs checkbox is enabled (0.50 mm)
SLIDING_LID_DEFAULT_NUB_SIZE = 0.05

# Built-in minimum stacking clearance (cm) between closed lid top and bin body top (lip base)
SLIDING_LID_BASE_HEADROOM = 0.08


def effectiveHeadroom(headroomOffset: float) -> float:
    """Actual headroom in cm between closed lid top and bin body top (lip base): 0.8 mm built-in minimum + user drop offset."""
    return SLIDING_LID_BASE_HEADROOM + max(0.0, headroomOffset)


def effectiveLidThickness(wallThickness: float, lidThickness: float) -> float:
    """Actual sliding lid thickness in cm; 0 auto-scales to 2 * wallThickness."""
    return lidThickness if lidThickness > 0 else wallThickness * 2.0


def effectiveMinWall(wallThickness: float, minWallThickness: float) -> float:
    """Minimum remaining outer wall thickness beside the sliding groove in cm; 0 auto-scales to max(0.9 mm, 0.75 * wall)."""
    raw = minWallThickness if minWallThickness > 0 else max(0.09, wallThickness * 0.75)
    return max(0.03, min(raw, wallThickness * 0.9))


def effectiveMinSupport(wallThickness: float, lidThickness: float, minSupport: float) -> float:
    """Width of the lower support ledge beneath the sliding lid in cm; 0 auto-scales to effectiveLidThickness / 2."""
    effT = effectiveLidThickness(wallThickness, lidThickness)
    return minSupport if minSupport > 0 else effT * 0.5


def slidingLidTotalDrop(wallThickness: float, headroom: float, lidThickness: float) -> float:
    """Distance in cm from the bin body top (lip bottom) down to the sliding lid bottom (zpoint)."""
    return effectiveHeadroom(headroom) + effectiveLidThickness(wallThickness, lidThickness)


def slidingLidBelowSupportHeight(
    wallThickness: float,
    lidThickness: float,
    minWallThickness: float,
    minSupport: float,
) -> tuple[float, float]:
    """Returns (belowLedgeHeight, belowRampHeight) in cm below zpoint for the internal sliding track support."""
    effT = effectiveLidThickness(wallThickness, lidThickness)
    effMinWall = effectiveMinWall(wallThickness, minWallThickness)
    effMinSup = effectiveMinSupport(wallThickness, lidThickness, minSupport)
    belowLedgeH = effT * 0.25
    protrusion = (effMinWall + effMinSup) - wallThickness
    belowRampH = max(0.0, protrusion)
    return (belowLedgeH, belowRampH)


def slidingLidRequiredTabOffset(
    wallThickness: float,
    headroom: float,
    lidThickness: float,
    minWallThickness: float,
    minSupport: float,
) -> float:
    """Minimum top offset in cm so label tabs and compartment dividers clear the closed lid and its support ledge."""
    drop = slidingLidTotalDrop(wallThickness, headroom, lidThickness)
    (belowLedgeH, _) = slidingLidBelowSupportHeight(wallThickness, lidThickness, minWallThickness, minSupport)
    return drop + belowLedgeH + SLIDING_LID_INTERIOR_MARGIN


def slidingLidMinBodyHeight(
    wallThickness: float,
    headroom: float,
    lidThickness: float,
    minWallThickness: float,
    minSupport: float,
) -> float:
    """Minimum bin body height (above the base feet, in cm) required to fit the sliding lid track cleanly."""
    drop = slidingLidTotalDrop(wallThickness, headroom, lidThickness)
    (belowLedgeH, belowRampH) = slidingLidBelowSupportHeight(wallThickness, lidThickness, minWallThickness, minSupport)
    return drop + belowLedgeH + belowRampH + const.BIN_COMPARTMENT_BOTTOM_THICKNESS + 0.15


@dataclass
class BinSlidingLidGeneratorInput:
    baseWidth: Dim
    baseLength: Dim
    binWidth: float
    binLength: float
    xyClearance: float
    wallThickness: float
    binCornerFilletRadius: float
    bodyTopZ: Dim

    hasLip: bool
    hasLipNotches: bool
    lipType: str
    isLipTopTrimmed: bool
    lipTopTrimHeight: float

    headroom: float
    lidThickness: float
    minWallThickness: float
    minSupport: float
    clearance: float
    lipClearance: float
    lipAngle: float
    lipOnLid: bool
    fullHeightChamfer: bool
    frontSupportWidth: float
    nubSize: float
    sideLipStyle: str
    pullStyle: str

    cutoutEnabled: bool
    cutoutWidth: float
    cutoutLength: float
    cutoutRadius: float
    cutoutOffsetX: float
    cutoutOffsetY: float
