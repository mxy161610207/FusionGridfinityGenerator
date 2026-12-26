import math
import adsk.core, adsk.fusion

from ...lib import configJson, i18n, placementUtils, tagUtils
from ...lib.gridfinityUtils import combineUtils, commonUtils, const, extrudeUtils, faceUtils, patternUtils, sketchUtils
from .inputState import InputState

LOG_PREFIX = 'Gridfinity accessories'

ACCESSORY_TYPE_LEVELER = 'Shelled bin floor leveler'
ACCESSORY_TYPE_COVER = 'Divided bin drop-in cover'
ACCESSORY_TYPES = [ACCESSORY_TYPE_LEVELER, ACCESSORY_TYPE_COVER]

LEVELER_OUTPUT_UNIFIED = 'Unified (cells + sheet)'
LEVELER_OUTPUT_SEPARATE = 'Separate (1 cell + sheet)'
LEVELER_OUTPUT_SHEET_ONLY = 'Top sheet only'
LEVELER_OUTPUTS = [
    LEVELER_OUTPUT_UNIFIED,
    LEVELER_OUTPUT_SEPARATE,
    LEVELER_OUTPUT_SHEET_ONLY,
]

PULL_STYLE_UP = 'Up'
PULL_STYLE_DOWN = 'Down'
PULL_STYLE_UP_DOWN_PAIR = 'Up/Down pair'
PULL_STYLE_LEFT = 'Left'
PULL_STYLE_RIGHT = 'Right'
PULL_STYLE_LEFT_RIGHT_PAIR = 'Left/Right pair'
PULL_STYLES = [
    PULL_STYLE_UP,
    PULL_STYLE_DOWN,
    PULL_STYLE_UP_DOWN_PAIR,
    PULL_STYLE_LEFT,
    PULL_STYLE_RIGHT,
    PULL_STYLE_LEFT_RIGHT_PAIR,
]

PLACEMENT_AUTO = 'Snap to free spot'
PLACEMENT_ORIGIN = 'Center on origin'
PLACEMENT_OPTIONS = [PLACEMENT_AUTO, PLACEMENT_ORIGIN]

ACCESSORY_PLACEMENT_FEATURE = 'Accessory placement'
LEGACY_NAME_PREFIX = 'Gridfinity floor-leveler'

# Trapezoidal edge lift notch matching shelled-bin-fills.f3d 12cover (cm)
NOTCH_DEPTH = 0.20      # 2.0 mm
NOTCH_FLAT_WIDTH = 1.00 # 10.0 mm flat inner base, 45° sides -> 14.0 mm mouth

# Gap between standalone cell plug and top sheet in Separate output mode (cm)
SEPARATE_GAP = 0.80     # 8.0 mm


def _addRoundedRectProfile(
    sketch: adsk.fusion.Sketch,
    cx: float,
    cy: float,
    width: float,
    length: float,
    radius: float,
) -> adsk.fusion.Profile:
    """Draws a centered rounded rectangle in sketch XY coordinates and returns its profile."""
    hw = width * 0.5
    hl = length * 0.5
    r = max(0.0, min(radius, hw - 0.001, hl - 0.001))
    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs

    with sketchUtils.deferSketchCompute(sketch):
        if r < 0.002:
            p0 = adsk.core.Point3D.create(cx - hw, cy - hl, 0)
            p1 = adsk.core.Point3D.create(cx + hw, cy - hl, 0)
            p2 = adsk.core.Point3D.create(cx + hw, cy + hl, 0)
            p3 = adsk.core.Point3D.create(cx - hw, cy + hl, 0)
            lines.addByTwoPoints(p0, p1)
            lines.addByTwoPoints(p1, p2)
            lines.addByTwoPoints(p2, p3)
            lines.addByTwoPoints(p3, p0)
        else:
            c45 = 1.0 - math.sqrt(0.5)
            # Bottom, right, top, left straight segments + 4 corner arcs
            pb0 = adsk.core.Point3D.create(cx - hw + r, cy - hl, 0)
            pb1 = adsk.core.Point3D.create(cx + hw - r, cy - hl, 0)
            pr0 = adsk.core.Point3D.create(cx + hw, cy - hl + r, 0)
            pr1 = adsk.core.Point3D.create(cx + hw, cy + hl - r, 0)
            pt0 = adsk.core.Point3D.create(cx + hw - r, cy + hl, 0)
            pt1 = adsk.core.Point3D.create(cx - hw + r, cy + hl, 0)
            pl0 = adsk.core.Point3D.create(cx - hw, cy + hl - r, 0)
            pl1 = adsk.core.Point3D.create(cx - hw, cy - hl + r, 0)

            lines.addByTwoPoints(pb0, pb1)
            arcs.addByThreePoints(pb1, adsk.core.Point3D.create(cx + hw - r * c45, cy - hl + r * c45, 0), pr0)
            lines.addByTwoPoints(pr0, pr1)
            arcs.addByThreePoints(pr1, adsk.core.Point3D.create(cx + hw - r * c45, cy + hl - r * c45, 0), pt0)
            lines.addByTwoPoints(pt0, pt1)
            arcs.addByThreePoints(pt1, adsk.core.Point3D.create(cx - hw + r * c45, cy + hl - r * c45, 0), pl0)
            lines.addByTwoPoints(pl0, pl1)
            arcs.addByThreePoints(pl1, adsk.core.Point3D.create(cx - hw + r * c45, cy - hl + r * c45, 0), pb0)

    return sketch.profiles.item(0)


def _createOffsetPlane(comp: adsk.fusion.Component, z: float, name: str) -> adsk.fusion.ConstructionPlane:
    planeInput = comp.constructionPlanes.createInput()
    planeInput.setByOffset(comp.xYConstructionPlane, adsk.core.ValueInput.createByReal(z))
    plane = comp.constructionPlanes.add(planeInput)
    plane.name = i18n.planeName(name)
    plane.isLightBulbOn = False
    return plane


def _createSketchOnZ(comp: adsk.fusion.Component, z: float, name: str) -> adsk.fusion.Sketch:
    if abs(z) < 1e-6:
        sk = comp.sketches.add(comp.xYConstructionPlane)
    else:
        plane = _createOffsetPlane(comp, z, f'{name} plane')
        sk = comp.sketches.add(plane)
    sk.name = i18n.sketchName(name)
    return sk


def _loftBetween(
    profA: adsk.fusion.Profile,
    profB: adsk.fusion.Profile,
    operation: int,
    targetComp: adsk.fusion.Component,
    name: str,
    participantBodies: list[adsk.fusion.BRepBody] | None = None,
) -> adsk.fusion.LoftFeature:
    loftFeats = targetComp.features.loftFeatures
    loftInput = loftFeats.createInput(operation)
    loftInput.loftSections.add(profA)
    loftInput.loftSections.add(profB)
    loftInput.isSolid = True
    if participantBodies:
        loftInput.participantBodies = participantBodies
    feat = loftFeats.add(loftInput)
    feat.name = name
    return feat


def _levelerTopOffsetZ(state: InputState) -> float:
    """Height of a single cell plug in cm (from bottom Z=0 up to the bin floor bridge top)."""
    d = state.levelerBinWallThickness + state.levelerClearance
    return max(0.05, (const.BIN_BASE_HEIGHT - d) + state.levelerBinWallThickness)


def _cutCellPlugCavity(
    body: adsk.fusion.BRepBody,
    state: InputState,
    comp: adsk.fusion.Component,
    cx: float,
    cy: float,
    shellT: float,
    openTop: bool = False,
) -> None:
    """Analytical open-bottom (and optionally open-top) cavity cut fallback when Fusion Shell fails on tight corner radii."""
    baseW = state.baseWidth
    baseL = state.baseLength
    xyClr = state.xyClearance
    tBin = state.levelerBinWallThickness
    d = tBin + state.levelerClearance
    dIn = d + shellT
    k = math.sqrt(2.0) - 1.0

    R_base = const.BIN_CORNER_FILLET_RADIUS
    b_top = const.BIN_BASE_TOP_SECTION_HEIGH
    b_mid = const.BIN_BASE_MID_SECTION_HEIGH
    b_bot = const.BIN_BASE_BOTTOM_SECTION_HEIGH
    H_base = const.BIN_BASE_HEIGHT

    zShift = H_base - d
    zMax = (body.boundingBox.maxPoint.z + 0.05) if openTop else (body.boundingBox.maxPoint.z - shellT)
    if zMax <= 0.05:
        return

    rMin = 0.02
    z0_in = -H_base + dIn
    z1_in = -(b_top + b_mid) + dIn * k
    w1_in = baseW - 2.0 * (b_top + dIn)
    l1_in = baseL - 2.0 * (b_top + dIn)
    r1_in = max(rMin, R_base - b_top - dIn)
    w3_in = baseW - 2.0 * (xyClr + dIn)
    l3_in = baseL - 2.0 * (xyClr + dIn)
    r3_in = max(rMin, R_base - xyClr - dIn)
    if w1_in < 0.2 or l1_in < 0.2:
        return

    if z0_in < z1_in - 0.002:
        rawLevels = [
            (z0_in, baseW - 2.0 * (b_top + b_bot + dIn * k), baseL - 2.0 * (b_top + b_bot + dIn * k), max(rMin, R_base - b_top - b_bot - dIn)),
            (z1_in, w1_in, l1_in, r1_in),
        ]
    else:
        rawLevels = [
            (z0_in, w1_in, l1_in, r1_in),
        ]
    rawLevels.extend([
        (-b_top + dIn * k, w1_in, l1_in, r1_in),
        (-xyClr + dIn * k, w3_in, l3_in, r3_in),
        (tBin + (max(shellT, 0.15) if openTop else shellT), w3_in, l3_in, r3_in),
    ])

    # Shift Z to match plug coordinates (bottom at Z = 0) and clip to z <= zMax
    clipped: list[tuple[float, float, float, float]] = []
    for zRaw, w, l, r in rawLevels:
        if w < 0.1 or l < 0.1:
            continue
        zVal = zRaw + zShift
        if not clipped:
            if zVal >= zMax - 0.002:
                return
            clipped.append((zVal, w, l, r))
            continue
        prevZ, prevW, prevL, prevR = clipped[-1]
        if zVal <= prevZ + 0.002:
            continue
        if zVal >= zMax:
            t = (zMax - prevZ) / (zVal - prevZ)
            clipped.append((
                zMax,
                prevW + (w - prevW) * t,
                prevL + (l - prevL) * t,
                max(rMin, prevR + (r - prevR) * t),
            ))
            break
        clipped.append((zVal, w, l, r))

    if len(clipped) < 1:
        return
    # Extend straight below Z = 0 so the cavity cleanly opens the bottom face
    firstW, firstL, firstR = clipped[0][1], clipped[0][2], clipped[0][3]
    sections = [(-0.05, firstW, firstL, firstR)]
    for lvl in clipped:
        if lvl[0] > sections[-1][0] + 0.002:
            sections.append(lvl)
    if len(sections) < 2:
        return

    cavity: adsk.fusion.BRepBody | None = None
    for idx in range(len(sections) - 1):
        zA, wA, lA, rA = sections[idx]
        zB, wB, lB, rB = sections[idx + 1]
        isVertical = abs(wA - wB) < 1e-4 and abs(lA - lB) < 1e-4 and abs(rA - rB) < 1e-4
        op = adsk.fusion.FeatureOperations.NewBodyFeatureOperation if cavity is None else adsk.fusion.FeatureOperations.JoinFeatureOperation

        if isVertical:
            sk = _createSketchOnZ(comp, zA, f'Cell cavity section {idx}')
            prof = _addRoundedRectProfile(sk, cx, cy, wA, lA, rA)
            ext = extrudeUtils.simpleDistanceExtrude(
                prof, op, zB - zA, adsk.fusion.ExtentDirections.PositiveExtentDirection,
                [cavity] if cavity is not None else [], comp, name=f'Cell cavity extrude {idx}',
            )
            cavity = ext.bodies.item(0)
        else:
            skA = _createSketchOnZ(comp, zA, f'Cell cavity loft A {idx}')
            profA = _addRoundedRectProfile(skA, cx, cy, wA, lA, rA)
            skB = _createSketchOnZ(comp, zB, f'Cell cavity loft B {idx}')
            profB = _addRoundedRectProfile(skB, cx, cy, wB, lB, rB)
            feat = _loftBetween(
                profA, profB, op, comp, name=f'Cell cavity bevel {idx}',
                participantBodies=[cavity] if cavity is not None else None,
            )
            if cavity is None:
                cavity = feat.bodies.item(0)

    if cavity is not None:
        combineUtils.cutBody(body, commonUtils.objectCollectionFromList([cavity]), comp, name='Cell plug cavity cut')


def _createSingleCellPlug(
    state: InputState,
    comp: adsk.fusion.Component,
    originX: float = 0.0,
    originY: float = 0.0,
    name: str = 'Gridfinity floor-leveler-cell 1x1',
    openTop: bool = False,
) -> adsk.fusion.BRepBody:
    """
    Analytical inward-offset hollow plug matching shelled-bin-fills.f3d `1cell-fill`
    for any wall thickness + fit clearance `d = levelerBinWallThickness + levelerClearance`.
    Bottom face rests on Z = 0; top face sits at Z = (BIN_BASE_HEIGHT - d) + wallThickness.
    """
    baseW = state.baseWidth
    baseL = state.baseLength
    xyClr = state.xyClearance
    tBin = state.levelerBinWallThickness
    d = tBin + state.levelerClearance
    k = math.sqrt(2.0) - 1.0

    R_base = const.BIN_CORNER_FILLET_RADIUS
    b_top = const.BIN_BASE_TOP_SECTION_HEIGH
    b_mid = const.BIN_BASE_MID_SECTION_HEIGH
    b_bot = const.BIN_BASE_BOTTOM_SECTION_HEIGH
    H_base = const.BIN_BASE_HEIGHT

    # Grid-cell center in local bin coords (cell 0,0 starts at -xyClr relative to bin outer wall)
    cx = originX + baseW * 0.5 - xyClr
    cy = originY + baseL * 0.5 - xyClr

    # Five exact Z-levels matching baseGenerator.py offset inward by d (perpendicular to 45° bevels).
    # For thick walls where d swallows the bottom 45° bevel, drop L0 and start L1 at z0.
    z0 = -H_base + d
    z1 = -(b_top + b_mid) + d * k
    w1 = baseW - 2.0 * (b_top + d)
    l1 = baseL - 2.0 * (b_top + d)
    r1 = max(0.01, R_base - b_top - d)
    if z0 < z1 - 0.002:
        levels = [
            (z0, baseW - 2.0 * (b_top + b_bot + d * k), baseL - 2.0 * (b_top + b_bot + d * k), max(0.005, R_base - b_top - b_bot - d)),
            (z1, w1, l1, r1),
        ]
    else:
        levels = [
            (z0, w1, l1, r1),
        ]
    levels.extend([
        (-b_top + d * k, baseW - 2.0 * (b_top + d), baseL - 2.0 * (b_top + d), max(0.01, R_base - b_top - d)),
        (-xyClr + d * k, baseW - 2.0 * (xyClr + d), baseL - 2.0 * (xyClr + d), max(0.02, R_base - xyClr - d)),
        (tBin,           baseW - 2.0 * (xyClr + d), baseL - 2.0 * (xyClr + d), max(0.02, R_base - xyClr - d)),
    ])

    zShift = H_base - d
    # Shift so bottom sits at Z = 0, filtering out any degenerate/inverted intervals for thick walls
    shifted = []
    for zRaw, w, l, r in levels:
        zVal = zRaw + zShift
        if w < 0.05 or l < 0.05:
            continue
        if not shifted:
            shifted.append((zVal, w, l, r))
        elif zVal > shifted[-1][0] + 0.002:
            shifted.append((zVal, w, l, r))
        else:
            # Keep the higher-width upper section cleanly
            shifted[-1] = (shifted[-1][0], max(shifted[-1][1], w), max(shifted[-1][2], l), max(shifted[-1][3], r))

    if len(shifted) < 2:
        raise ValueError('Cell plug dimensions collapsed; reduce bin wall thickness or fit clearance.')

    body: adsk.fusion.BRepBody | None = None
    for idx in range(len(shifted) - 1):
        zA, wA, lA, rA = shifted[idx]
        zB, wB, lB, rB = shifted[idx + 1]
        isVertical = abs(wA - wB) < 1e-4 and abs(lA - lB) < 1e-4 and abs(rA - rB) < 1e-4
        op = adsk.fusion.FeatureOperations.NewBodyFeatureOperation if body is None else adsk.fusion.FeatureOperations.JoinFeatureOperation

        if isVertical:
            sk = _createSketchOnZ(comp, zA, f'Cell plug section {idx}')
            prof = _addRoundedRectProfile(sk, cx, cy, wA, lA, rA)
            ext = extrudeUtils.simpleDistanceExtrude(
                prof, op, zB - zA, adsk.fusion.ExtentDirections.PositiveExtentDirection,
                [body] if body is not None else [], comp, name=f'Cell plug extrude {idx}',
            )
            body = ext.bodies.item(0)
        else:
            skA = _createSketchOnZ(comp, zA, f'Cell plug loft A {idx}')
            profA = _addRoundedRectProfile(skA, cx, cy, wA, lA, rA)
            skB = _createSketchOnZ(comp, zB, f'Cell plug loft B {idx}')
            profB = _addRoundedRectProfile(skB, cx, cy, wB, lB, rB)
            feat = _loftBetween(profA, profB, op, comp, name=f'Cell plug bevel {idx}')
            if body is None:
                body = feat.bodies.item(0)

    body.name = name

    # Shell bottom face (and top face for Unified mode so only the top sheet forms the roof).
    # Falls back to analytical cavity cut when thick bin walls shrink corner radii below shell thickness.
    if state.levelerShellThickness > 0.005:
        facesToRemove = [faceUtils.getBottomFace(body), faceUtils.getTopFace(body)] if openTop else [faceUtils.getBottomFace(body)]
        topZ = body.boundingBox.maxPoint.z
        maxShell = min(shifted[0][1] * 0.45, shifted[0][2] * 0.45, topZ * 0.9)
        shellT = min(state.levelerShellThickness, maxShell)
        if shellT > 0.005:
            shellFeats = comp.features.shellFeatures
            faces = commonUtils.objectCollectionFromList(facesToRemove)
            shellInput = shellFeats.createInput(faces, False)
            shellInput.insideThickness = adsk.core.ValueInput.createByReal(shellT)
            shellInput.shellType = adsk.fusion.ShellTypes.SharpOffsetShellType
            try:
                shellFeats.add(shellInput).name = 'Cell plug shell'
            except RuntimeError:
                _cutCellPlugCavity(body, state, comp, cx, cy, shellT, openTop=openTop)

    return body


def _createLevelerSheet(
    state: InputState,
    comp: adsk.fusion.Component,
    zBottom: float,
    includeNotch: bool,
    originX: float = 0.0,
    originY: float = 0.0,
    name: str = 'Gridfinity floor-leveler-sheet',
) -> adsk.fusion.BRepBody:
    """Rounded flat top sheet with optional centered 10×2 mm 45° lift notch on one short edge."""
    wBin = state.widthUnits * state.baseWidth - 2.0 * state.xyClearance
    lBin = state.lengthUnits * state.baseLength - 2.0 * state.xyClearance
    rOut = const.BIN_CORNER_FILLET_RADIUS - state.xyClearance
    d = state.levelerBinWallThickness + state.levelerClearance

    wSheet = wBin - 2.0 * d
    lSheet = lBin - 2.0 * d
    rSheet = max(0.02, rOut - d)
    if wSheet < 0.2 or lSheet < 0.2:
        raise ValueError('Top sheet dimensions too small for the specified wall thickness and clearance.')

    cx = originX + d + wSheet * 0.5
    cy = originY + d + lSheet * 0.5
    sk = _createSketchOnZ(comp, zBottom, f'{name} sketch')
    prof = _addRoundedRectProfile(sk, cx, cy, wSheet, lSheet, rSheet)
    ext = extrudeUtils.simpleDistanceExtrude(
        prof,
        adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
        state.levelerSheetThickness,
        adsk.fusion.ExtentDirections.PositiveExtentDirection,
        [],
        comp,
        name=f'{name} extrude',
    )
    sheet = ext.bodies.item(0)
    sheet.name = name

    if includeNotch:
        shortSpan = min(wSheet, lSheet)
        usableFlat = max(0.1, shortSpan - 2.0 * rSheet - 0.3)
        flatW = min(NOTCH_FLAT_WIDTH, usableFlat * 0.6)
        depth = min(NOTCH_DEPTH, usableFlat * 0.2)
        halfMouth = flatW * 0.5 + depth
        if halfMouth * 2.0 < shortSpan - 2.0 * rSheet:
            skN = _createSketchOnZ(comp, zBottom, f'{name} notch sketch')
            lines = skN.sketchCurves.sketchLines
            # Place on the min-Y edge when X is shorter, else min-X edge (always a short edge)
            if wSheet <= lSheet:
                yEdge = originY + d
                pts = [
                    adsk.core.Point3D.create(cx - halfMouth, yEdge - 0.05, 0),
                    adsk.core.Point3D.create(cx + halfMouth, yEdge - 0.05, 0),
                    adsk.core.Point3D.create(cx + halfMouth, yEdge, 0),
                    adsk.core.Point3D.create(cx + flatW * 0.5, yEdge + depth, 0),
                    adsk.core.Point3D.create(cx - flatW * 0.5, yEdge + depth, 0),
                    adsk.core.Point3D.create(cx - halfMouth, yEdge, 0),
                ]
            else:
                xEdge = originX + d
                pts = [
                    adsk.core.Point3D.create(xEdge - 0.05, cy - halfMouth, 0),
                    adsk.core.Point3D.create(xEdge, cy - halfMouth, 0),
                    adsk.core.Point3D.create(xEdge + depth, cy - flatW * 0.5, 0),
                    adsk.core.Point3D.create(xEdge + depth, cy + flatW * 0.5, 0),
                    adsk.core.Point3D.create(xEdge, cy + halfMouth, 0),
                    adsk.core.Point3D.create(xEdge - 0.05, cy + halfMouth, 0),
                ]
            with sketchUtils.deferSketchCompute(skN):
                for i in range(len(pts)):
                    lines.addByTwoPoints(pts[i], pts[(i + 1) % len(pts)])
            extrudeUtils.simpleDistanceExtrude(
                skN.profiles.item(0),
                adsk.fusion.FeatureOperations.CutFeatureOperation,
                state.levelerSheetThickness + 0.02,
                adsk.fusion.ExtentDirections.PositiveExtentDirection,
                [sheet],
                comp,
                name=f'{name} notch cut',
            )

    return sheet


def _buildFloorLeveler(state: InputState, comp: adsk.fusion.Component) -> tuple[list[adsk.fusion.BRepBody], str]:
    n = state.widthUnits
    m = state.lengthUnits
    isSingle = (n * m == 1)

    if state.levelerOutput == LEVELER_OUTPUT_SHEET_ONLY:
        displayName = f'Gridfinity floor-leveler-sheet {n}x{m}'
        sheet = _createLevelerSheet(state, comp, 0.0, includeNotch=state.levelerEdgeNotch, name=displayName)
        return ([sheet], displayName)

    if isSingle:
        # 1x1 never needs a top sheet per user spec
        displayName = 'Gridfinity floor-leveler 1x1'
        plug = _createSingleCellPlug(state, comp, name=displayName)
        return ([plug], displayName)

    if state.levelerOutput == LEVELER_OUTPUT_SEPARATE:
        displayName = f'Gridfinity floor-leveler {n}x{m}'
        plug = _createSingleCellPlug(state, comp, originX=0.0, originY=0.0, name='Gridfinity floor-leveler-cell 1x1')
        sheetX = plug.boundingBox.maxPoint.x + SEPARATE_GAP - (state.levelerBinWallThickness + state.levelerClearance)
        sheet = _createLevelerSheet(
            state, comp, 0.0, includeNotch=state.levelerEdgeNotch,
            originX=sheetX, originY=0.0,
            name=f'Gridfinity floor-leveler-sheet {n}x{m}',
        )
        return ([plug, sheet], displayName)

    # Unified (cells + sheet): open-top cell shells so only the 0.40 mm sheet forms the roof; NEVER add edge lift notch
    displayName = f'Gridfinity floor-leveler {n}x{m}'
    plug = _createSingleCellPlug(state, comp, name='Cell plug seed', openTop=True)
    plugs = [plug]
    if n > 1 or m > 1:
        pat = patternUtils.recPatternGrid(
            commonUtils.objectCollectionFromList([plug]),
            (n, m),
            (state.baseWidth, state.baseLength),
            comp,
            name='Floor leveler cell pattern',
        )
        plugs.extend(list(pat.bodies))

    zSheet = plug.boundingBox.maxPoint.z
    sheet = _createLevelerSheet(state, comp, zSheet, includeNotch=False, name='Floor leveler top sheet')
    combineUtils.joinBodies(sheet, commonUtils.objectCollectionFromList(plugs), comp, name='Floor leveler join')
    sheet.name = displayName
    return ([sheet], displayName)


def _addCrescentSlot(
    sketch: adsk.fusion.Sketch,
    cx: float,
    cy: float,
    rIn: float,
    slotW: float,
    dirAngleRad: float,
) -> None:
    """
    Draws one semicircular crescent pull slot matching Gridfinity-bins-cover.f3d.
    (cx, cy) is the center of the semicircle (midpoint of the straight chord base).
    dirAngleRad points from the straight base toward the peak of the arc:
      Up = +pi/2, Down = -pi/2, Right = 0, Left = pi.
    """
    rOut = rIn + slotW
    ux, uy = math.cos(dirAngleRad), math.sin(dirAngleRad)
    # Perpendicular vector along the straight chord base
    px, py = -uy, ux

    def pt(along: float, perp: float) -> adsk.core.Point3D:
        return adsk.core.Point3D.create(cx + ux * along + px * perp, cy + uy * along + py * perp, 0)

    # Inner arc runs from -perp to +perp through +along
    pi0 = pt(0.0, -rIn)
    piMid = pt(rIn, 0.0)
    pi1 = pt(0.0, rIn)

    # Outer arc extends straight past chord by slotW on both ends (exact rounded-bar offset match)
    # Outer arc sits concentric at (cx, cy) with radius rOut, ends shifted -slotW along normal
    angOff = math.asin(min(0.95, slotW / rOut))
    perpOut = rOut * math.cos(angOff)
    po0 = pt(-slotW, -perpOut)
    poMid = pt(rOut, 0.0)
    po1 = pt(-slotW, perpOut)

    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs
    arcs.addByThreePoints(pi0, piMid, pi1)
    lines.addByTwoPoints(pi1, pt(-slotW, rIn))
    lines.addByTwoPoints(pt(-slotW, rIn), po1)
    arcs.addByThreePoints(po1, poMid, po0)
    lines.addByTwoPoints(po0, pt(-slotW, -rIn))
    lines.addByTwoPoints(pt(-slotW, -rIn), pi0)


def _expandPullTab(tab: dict, pairDist: float) -> list[tuple[float, float, float]]:
    """
    Returns list of (dx, dy, dirAngleRad) arc placements relative to tab center (u, v).
    Single arcs sit with their chord midpoint at (u, v).
    Pairs sit symmetrically back-to-back separated by pairDist.
    """
    style = str(tab.get('style', PULL_STYLE_UP))
    half = pairDist * 0.5
    if style == PULL_STYLE_UP:
        return [(0.0, 0.0, math.pi * 0.5)]
    if style == PULL_STYLE_DOWN:
        return [(0.0, 0.0, -math.pi * 0.5)]
    if style == PULL_STYLE_UP_DOWN_PAIR:
        return [(0.0, half, math.pi * 0.5), (0.0, -half, -math.pi * 0.5)]
    if style == PULL_STYLE_RIGHT:
        return [(0.0, 0.0, 0.0)]
    if style == PULL_STYLE_LEFT:
        return [(0.0, 0.0, math.pi)]
    if style == PULL_STYLE_LEFT_RIGHT_PAIR:
        return [(half, 0.0, 0.0), (-half, 0.0, math.pi)]
    return [(0.0, 0.0, math.pi * 0.5)]


def _buildDropInCover(state: InputState, comp: adsk.fusion.Component) -> tuple[list[adsk.fusion.BRepBody], str]:
    n = state.widthUnits
    m = state.lengthUnits
    wBin = n * state.baseWidth - 2.0 * state.xyClearance
    lBin = m * state.baseLength - 2.0 * state.xyClearance
    rOut = const.BIN_CORNER_FILLET_RADIUS - state.xyClearance

    inset = state.coverBinWallThickness + state.coverWallClearance
    wCard = wBin - 2.0 * inset
    lCard = lBin - 2.0 * inset
    rCard = max(0.03, rOut - inset)
    if wCard < 0.5 or lCard < 0.5:
        raise ValueError('Cover card dimensions too small for the specified wall thickness and clearance.')

    displayName = f'Gridfinity bin-cover {n}x{m}'
    cx = inset + wCard * 0.5
    cy = inset + lCard * 0.5
    sk = _createSketchOnZ(comp, 0.0, f'{displayName} sketch')
    prof = _addRoundedRectProfile(sk, cx, cy, wCard, lCard, rCard)
    ext = extrudeUtils.simpleDistanceExtrude(
        prof,
        adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
        state.coverThickness,
        adsk.fusion.ExtentDirections.PositiveExtentDirection,
        [],
        comp,
        name=f'{displayName} extrude',
    )
    cover = ext.bodies.item(0)
    cover.name = displayName

    rIn = max(0.15, state.coverPullRadius)
    slotW = max(0.02, state.coverPullSlotWidth)
    pairDist = max(0.2, state.coverPullPairDistance)
    edgeMargin = 0.20  # 2.0 mm minimum margin from outer perimeter

    xMin = inset + edgeMargin
    xMax = inset + wCard - edgeMargin
    yMin = inset + edgeMargin
    yMax = inset + lCard - edgeMargin

    validTabs = [t for t in (state.coverPullTabs or []) if isinstance(t, dict)]
    if validTabs:
        skTabs = _createSketchOnZ(comp, 0.0, f'{displayName} pull tabs')
        drawn = 0
        with sketchUtils.deferSketchCompute(skTabs):
            for tab in validTabs:
                u = max(0.0, min(1.0, float(tab.get('u', 0.5))))
                v = max(0.0, min(1.0, float(tab.get('v', 0.5))))
                tx = inset + u * wCard
                ty = inset + v * lCard
                for dx, dy, angle in _expandPullTab(tab, pairDist):
                    ax = tx + dx
                    ay = ty + dy
                    ux, uy = math.cos(angle), math.sin(angle)
                    rOuter = rIn + slotW
                    # Clamp center so neither arc peak nor slot ends pierce the card border
                    loX = xMin + (rOuter if ux < -0.5 else slotW if ux > 0.5 else rOuter)
                    hiX = xMax - (rOuter if ux > 0.5 else slotW if ux < -0.5 else rOuter)
                    loY = yMin + (rOuter if uy < -0.5 else slotW if uy > 0.5 else rOuter)
                    hiY = yMax - (rOuter if uy > 0.5 else slotW if uy < -0.5 else rOuter)
                    if loX <= hiX and loY <= hiY:
                        ax = max(loX, min(hiX, ax))
                        ay = max(loY, min(hiY, ay))
                        _addCrescentSlot(skTabs, ax, ay, rIn, slotW, angle)
                        drawn += 1

        if drawn > 0 and skTabs.profiles.count > 0:
            # Cut only the thin crescent slot profiles (skip any unexpected outer loop)
            slotProfs = commonUtils.objectCollectionFromList(
                [skTabs.profiles.item(i) for i in range(skTabs.profiles.count)]
            )
            extrudeUtils.simpleDistanceExtrude(
                slotProfs,
                adsk.fusion.FeatureOperations.CutFeatureOperation,
                state.coverThickness + 0.02,
                adsk.fusion.ExtentDirections.PositiveExtentDirection,
                [cover],
                comp,
                name=f'{displayName} pull cuts',
            )

    return ([cover], displayName)


def _computePlacement(des: adsk.fusion.Design, state: InputState, bodies: list[adsk.fusion.BRepBody]) -> tuple[float, float]:
    bb = bodies[0].boundingBox.copy()
    for b in bodies[1:]:
        bb.combine(b.boundingBox)
    if state.placement == PLACEMENT_ORIGIN:
        return (-(bb.minPoint.x + bb.maxPoint.x) * 0.5, -(bb.minPoint.y + bb.maxPoint.y) * 0.5)
    extent = (bb.minPoint.x, bb.minPoint.y, bb.maxPoint.x, bb.maxPoint.y)
    return placementUtils.findPlacement(
        des, tagUtils.TAG_ACCESSORY, LEGACY_NAME_PREFIX, extent, state.baseWidth, state.baseLength
    )


def buildAccessory(
    des: adsk.fusion.Design,
    state: InputState,
    settings: list[dict] | None = None,
) -> list[adsk.fusion.BRepBody]:
    root = des.rootComponent
    occ = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    comp = occ.component
    timelineStart = des.timeline.markerPosition

    if state.accessoryType == ACCESSORY_TYPE_LEVELER:
        bodies, displayName = _buildFloorLeveler(state, comp)
    else:
        bodies, displayName = _buildDropInCover(state, comp)

    comp.name = displayName
    shiftX, shiftY = _computePlacement(des, state, bodies)
    if abs(shiftX) > 1e-5 or abs(shiftY) > 1e-5:
        placementUtils.moveBodies(bodies, shiftX, shiftY, comp, name=ACCESSORY_PLACEMENT_FEATURE)

    for i in range(comp.sketches.count):
        comp.sketches.item(i).isLightBulbOn = False
    comp.isSketchFolderLightBulbOn = False

    timelineEnd = des.timeline.markerPosition
    if timelineEnd > timelineStart:
        try:
            group = des.timeline.timelineGroups.add(timelineStart, timelineEnd - 1)
            group.name = displayName
        except Exception:
            pass

    cfg = configJson.stateToJson(configJson.GENERATOR_ACCESSORY, state)
    bodyId = f'acc_{timelineStart}'
    for body in bodies:
        tagUtils.tagBody(body, tagUtils.TAG_ACCESSORY, settings or [], [], cfg, bodyId=bodyId, name=displayName, bodyName=body.name)

    return bodies
