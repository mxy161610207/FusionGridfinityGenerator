from dataclasses import dataclass, field


@dataclass
class InputState:
    baseWidth: float
    baseLength: float
    xyClearance: float
    widthUnits: int
    lengthUnits: int
    placement: str
    accessoryType: str
    # Shelled bin floor leveler
    levelerBinWallThickness: float
    levelerOutput: str
    levelerClearance: float
    levelerShellThickness: float
    levelerSheetThickness: float
    levelerEdgeNotch: bool
    # Divided bin drop-in cover
    coverBinWallThickness: float
    coverWallClearance: float
    coverThickness: float
    coverPullRadius: float
    coverPullSlotWidth: float
    coverPullPairDistance: float
    coverPullTabs: list[dict] = field(default_factory=list)
