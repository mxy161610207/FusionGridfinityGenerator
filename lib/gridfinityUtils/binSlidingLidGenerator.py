import math
import adsk.core, adsk.fusion

from .. import i18n
from . import const, combineUtils, commonUtils, extrudeUtils, faceUtils, filletUtils, geometryUtils, sketchUtils
from .binBodyLipGenerator import createGridfinityBinBodyLip, lipInnerInset
from .binBodyLipGeneratorInput import (
    BinBodyLipGeneratorInput,
    LIP_TYPE_FULL,
    lightLipInnerInset,
    lipHeight,
    lipSharpTop,
)
from .binSlidingLidGeneratorInput import (
    BinSlidingLidGeneratorInput,
    PULL_STYLE_CENTER_ROUND,
    PULL_STYLE_FINGER,
    SIDE_LIP_STYLE_CHAMFER,
    SIDE_LIP_STYLE_ROUNDED,
    effectiveHeadroom,
    effectiveLidThickness,
    effectiveMinSupport,
    effectiveMinWall,
    slidingLidBelowSupportHeight,
    slidingLidTotalDrop,
)


def _hasLidFrontLip(input: BinSlidingLidGeneratorInput) -> bool:
    """Whether the front stacking lip is integrated onto the sliding lid (only active under Chamfer)."""
    return input.sideLipStyle == SIDE_LIP_STYLE_CHAMFER and input.lipOnLid and input.hasLip
from .dim import Dim, lengthInput, valueInput


def _bodyOuterSize(input: BinSlidingLidGeneratorInput) -> tuple[float, float]:
    width = input.baseWidth.value * input.binWidth - input.xyClearance * 2.0
    length = input.baseLength.value * input.binLength - input.xyClearance * 2.0
    return (width, length)


def _zPointValue(input: BinSlidingLidGeneratorInput) -> float:
    return input.bodyTopZ.value - slidingLidTotalDrop(input.wallThickness, input.headroom, input.lidThickness)


def _lipHeightValue(input: BinSlidingLidGeneratorInput) -> float:
    if not input.hasLip:
        return 0.0
    return lipHeight(input.isLipTopTrimmed, input.xyClearance)


def _miterRun(rise: float, angleRad: float) -> float:
    """Horizontal Y run for a miter/chamfer rising by `rise` at `angleRad` from horizontal."""
    if rise <= 0.0:
        return 0.0
    clamped = max(math.radians(30.0), min(math.radians(90.0), angleRad))
    if clamped >= math.radians(89.9):
        return 0.0
    return rise / math.tan(clamped)


def _addPolyline(lines: adsk.fusion.SketchLines, pts: list[adsk.core.Point3D]) -> None:
    """Adds a closed polyline while skipping consecutive coincident vertices (e.g. when angle == 90 deg)."""
    cleaned: list[adsk.core.Point3D] = []
    for p in pts:
        if not cleaned or cleaned[-1].distanceTo(p) > 1e-4:
            cleaned.append(p)
    if len(cleaned) > 1 and cleaned[-1].distanceTo(cleaned[0]) <= 1e-4:
        cleaned.pop()
    for i in range(len(cleaned)):
        lines.addByTwoPoints(cleaned[i], cleaned[(i + 1) % len(cleaned)])


def _addRoundedRectLoop(
    sketch: adsk.fusion.Sketch,
    x0: float,
    y0: float,
    width: float,
    length: float,
    cornerRadius: float,
    *,
    roundFront: bool = True,
) -> None:
    """Adds a closed rounded-rectangle loop in model XY coordinates (no constraints/dims for speed)."""
    maxR = min(width, length) * 0.5 - 0.005
    r = min(cornerRadius, maxR)
    x1 = x0 + width
    y1 = y0 + length
    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs

    def p(x: float, y: float) -> adsk.core.Point3D:
        return sketch.modelToSketchSpace(adsk.core.Point3D.create(x, y, 0.0))

    with sketchUtils.deferSketchCompute(sketch):
        if r <= 0.005:
            p00 = p(x0, y0)
            p10 = p(x1, y0)
            p11 = p(x1, y1)
            p01 = p(x0, y1)
            lines.addByTwoPoints(p00, p10)
            lines.addByTwoPoints(p10, p11)
            lines.addByTwoPoints(p11, p01)
            lines.addByTwoPoints(p01, p00)
        elif not roundFront:
            c45 = 1.0 - math.sqrt(0.5)
            p00 = p(x0, y0)
            p10 = p(x1, y0)
            pr1 = p(x1, y1 - r)
            pt0 = p(x1 - r, y1)
            pt1 = p(x0 + r, y1)
            pl0 = p(x0, y1 - r)
            lines.addByTwoPoints(p00, p10)
            lines.addByTwoPoints(p10, pr1)
            arcs.addByThreePoints(pr1, p(x1 - r * c45, y1 - r * c45), pt0)
            lines.addByTwoPoints(pt0, pt1)
            arcs.addByThreePoints(pt1, p(x0 + r * c45, y1 - r * c45), pl0)
            lines.addByTwoPoints(pl0, p00)
        else:
            c45 = 1.0 - math.sqrt(0.5)
            pb0 = p(x0 + r, y0)
            pb1 = p(x1 - r, y0)
            pr0 = p(x1, y0 + r)
            pr1 = p(x1, y1 - r)
            pt0 = p(x1 - r, y1)
            pt1 = p(x0 + r, y1)
            pl0 = p(x0, y1 - r)
            pl1 = p(x0, y0 + r)
            lines.addByTwoPoints(pb0, pb1)
            arcs.addByThreePoints(pb1, p(x1 - r * c45, y0 + r * c45), pr0)
            lines.addByTwoPoints(pr0, pr1)
            arcs.addByThreePoints(pr1, p(x1 - r * c45, y1 - r * c45), pt0)
            lines.addByTwoPoints(pt0, pt1)
            arcs.addByThreePoints(pt1, p(x0 + r * c45, y1 - r * c45), pl0)
            lines.addByTwoPoints(pl0, pl1)
            arcs.addByThreePoints(pl1, p(x0 + r * c45, y0 + r * c45), pb0)


def _extrudeFromOffset(
    profile: adsk.core.Base,
    operation: adsk.fusion.FeatureOperations,
    offsetVal: float,
    distance: float,
    targetComponent: adsk.fusion.Component,
    *,
    name: str,
    participantBodies: list[adsk.fusion.BRepBody] | None = None,
    taperDeg: float | None = None,
) -> adsk.fusion.ExtrudeFeature:
    """Extrudes profile(s) from an offset along the sketch plane normal without needing a construction plane."""
    extrudeFeatures = targetComponent.features.extrudeFeatures
    extrudeInput = extrudeFeatures.createInput(profile, operation)
    if abs(offsetVal) > 1e-6:
        extrudeInput.startExtent = adsk.fusion.OffsetStartDefinition.create(
            adsk.core.ValueInput.createByReal(offsetVal)
        )
    if participantBodies is not None:
        extrudeInput.participantBodies = participantBodies
    direction = (
        adsk.fusion.ExtentDirections.PositiveExtentDirection
        if distance >= 0.0
        else adsk.fusion.ExtentDirections.NegativeExtentDirection
    )
    taperInput = (
        adsk.core.ValueInput.createByString(f'{taperDeg} deg')
        if taperDeg is not None
        else adsk.core.ValueInput.createByReal(0)
    )
    extrudeInput.setOneSideExtent(
        adsk.fusion.DistanceExtentDefinition.create(adsk.core.ValueInput.createByReal(abs(distance))),
        direction,
        taperInput,
    )
    feat = extrudeFeatures.add(extrudeInput)
    feat.name = name
    return feat


def _createRoundedBox(
    x0: float,
    y0: float,
    width: float,
    length: float,
    z0: float,
    height: float,
    cornerRadius: float,
    targetComponent: adsk.fusion.Component,
    *,
    name: str,
) -> adsk.fusion.BRepBody:
    """Fast rounded-corner box at (x0, y0, z0) extruded along +Z by height (>0) from a single 2D sketch."""
    sk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
    sk.name = i18n.sketchName(f'{name} sketch')
    sk.isLightBulbOn = False
    _addRoundedRectLoop(sk, x0, y0, width, length, cornerRadius)
    ext = _extrudeFromOffset(
        sk.profiles.item(0),
        adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
        z0,
        height,
        targetComponent,
        name=name,
    )
    body = ext.bodies.item(0)
    body.name = name
    return body


def _taperedExtrudeDirection(
    profile: adsk.core.Base,
    distance: float,
    direction: adsk.fusion.ExtentDirections,
    inward: bool,
    targetComponent: adsk.fusion.Component,
    *,
    name: str,
    operation: adsk.fusion.FeatureOperations = adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
    participantBodies: list[adsk.fusion.BRepBody] | None = None,
) -> adsk.fusion.ExtrudeFeature:
    """Extrudes with a 45-degree taper guaranteed to go inward or outward."""
    extrudeFeatures = targetComponent.features.extrudeFeatures
    extrudeInput = extrudeFeatures.createInput(profile, operation)
    if participantBodies is not None:
        extrudeInput.participantBodies = participantBodies
    extrudeInput.setOneSideExtent(
        adsk.fusion.DistanceExtentDefinition.create(adsk.core.ValueInput.createByReal(distance)),
        direction,
        adsk.core.ValueInput.createByString('-45 deg' if inward else '45 deg'),
    )
    feat = extrudeFeatures.add(extrudeInput)
    feat.name = name
    # Only verify/flip for NewBody (Join shares target body bounding box).
    if operation == adsk.fusion.FeatureOperations.NewBodyFeatureOperation:
        pBox = profile.boundingBox
        bBox = feat.bodies.item(0).boundingBox
        pSpan = pBox.maxPoint.x - pBox.minPoint.x
        bSpan = bBox.maxPoint.x - bBox.minPoint.x
        if inward and bSpan > pSpan + 1e-4:
            feat.taperAngleOne.expression = '45 deg'
        elif (not inward) and bSpan < pSpan - 1e-4:
            feat.taperAngleOne.expression = '-45 deg'
    return feat


def _createDovetailBody(
    x0: float,
    y0: float,
    width: float,
    length: float,
    z0: float,
    lidThickness: float,
    cornerRadius: float,
    targetComponent: adsk.fusion.Component,
    *,
    name: str,
    extendFrontToY: float | None = None,
    upperStraightToZ: float | None = None,
    upperTaperToZ: float | None = None,
) -> adsk.fusion.BRepBody:
    """
    Two-tier dovetail plate: vertical bottom half (lidThickness/2) + 45-degree inward-tapered top half.
    When upperTaperToZ is set (for the bin groove cutter), continues the 45-degree inward taper upward to upperTaperToZ
    (matching OpenSCAD limitHeight=false) so it merges seamlessly into a Full stacking lip with zero notch or step.
    When extendFrontToY is set (for the bin groove cutter), extends the same cross-section straight forward to that Y
    so the front end opens cleanly without rounded corners pinching the mouth.
    """
    halfH = lidThickness * 0.5
    useUpperTaper = upperTaperToZ is not None and upperTaperToZ > z0 + halfH + 0.002
    if useUpperTaper:
        maxSafeTaper = max(halfH, min(width, length) * 0.5 - 0.1)
        bevelH = min(upperTaperToZ - (z0 + halfH), maxSafeTaper)
    else:
        bevelH = halfH
    bevelTopZ = z0 + halfH + bevelH
    if useUpperTaper:
        capTargetZ = upperTaperToZ
    elif upperStraightToZ is not None:
        capTargetZ = upperStraightToZ
    else:
        capTargetZ = bevelTopZ

    # Fast 3-feature path for plain sliding lid plate: 1 XY sketch + 1 full-height extrude + 1 top chamfer.
    if (
        extendFrontToY is None
        and upperTaperToZ is None
        and upperStraightToZ is None
        and cornerRadius > halfH + 0.005
        and min(width, length) > lidThickness + 0.02
    ):
        sk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
        sk.name = i18n.sketchName(f'{name} sketch')
        sk.isLightBulbOn = False
        _addRoundedRectLoop(sk, x0, y0, width, length, cornerRadius)
        ext = _extrudeFromOffset(
            sk.profiles.item(0),
            adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
            z0,
            lidThickness,
            targetComponent,
            name=name,
        )
        body = ext.bodies.item(0)
        zTop = z0 + lidThickness
        topEdges = [
            e for e in body.edges
            if abs(e.boundingBox.minPoint.z - zTop) < 1e-3 and abs(e.boundingBox.maxPoint.z - zTop) < 1e-3
        ]
        if topEdges:
            chamferFeatures = targetComponent.features.chamferFeatures
            chamferInput = chamferFeatures.createInput2()
            chamferInput.chamferEdgeSets.addEqualDistanceChamferEdgeSet(
                commonUtils.objectCollectionFromList(topEdges),
                lengthInput(halfH),
                False,
            )
            chamferFeatures.add(chamferInput).name = f'{name} bevel'
        body.name = name
        return body

    # Fast path for groove cutter with straight open front mouth (single XY sketch, no flip/combine).
    useStraightFront = extendFrontToY is not None and extendFrontToY < y0 + cornerRadius
    if useStraightFront:
        frontExtY = min(extendFrontToY, -(bevelH + 0.3))
        totalLen = (y0 + length) - frontExtY
        sk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
        sk.name = i18n.sketchName(f'{name} sketch')
        sk.isLightBulbOn = False
        _addRoundedRectLoop(sk, x0, frontExtY, width, totalLen, cornerRadius, roundFront=False)
        # Prefer 1 full-height extrude + 1 equal-distance top chamfer over a tapered Join extrude.
        if (
            capTargetZ <= bevelTopZ + 0.002
            and cornerRadius > bevelH + 0.005
            and min(width, totalLen) > 2.0 * bevelH + 0.02
        ):
            fullExt = _extrudeFromOffset(
                sk.profiles.item(0),
                adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                z0,
                halfH + bevelH,
                targetComponent,
                name=name,
            )
            body = fullExt.bodies.item(0)
            topEdges = [
                e for e in body.edges
                if abs(e.boundingBox.minPoint.z - bevelTopZ) < 1e-3
                and abs(e.boundingBox.maxPoint.z - bevelTopZ) < 1e-3
            ]
            if topEdges:
                chamferFeatures = targetComponent.features.chamferFeatures
                chamferInput = chamferFeatures.createInput2()
                chamferInput.chamferEdgeSets.addEqualDistanceChamferEdgeSet(
                    commonUtils.objectCollectionFromList(topEdges),
                    lengthInput(bevelH),
                    False,
                )
                chamferFeatures.add(chamferInput).name = f'{name} bevel'
            body.name = name
            return body

        baseExt = _extrudeFromOffset(
            sk.profiles.item(0),
            adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
            z0,
            halfH,
            targetComponent,
            name=f'{name} lower',
        )
        body = baseExt.bodies.item(0)
    else:
        body = _createRoundedBox(
            x0, y0, width, length, z0, halfH, cornerRadius, targetComponent, name=f'{name} lower'
        )

    topFace = faceUtils.getTopFace(body)
    upperFeat = _taperedExtrudeDirection(
        topFace,
        bevelH,
        adsk.fusion.ExtentDirections.PositiveExtentDirection,
        inward=True,
        targetComponent=targetComponent,
        name=f'{name} bevel',
        operation=adsk.fusion.FeatureOperations.JoinFeatureOperation,
        participantBodies=[body],
    )

    if capTargetZ > bevelTopZ + 0.002:
        upperTopFace = upperFeat.endFaces.item(0) if upperFeat.endFaces.count > 0 else faceUtils.getTopFace(body)
        extrudeUtils.simpleDistanceExtrude(
            upperTopFace,
            adsk.fusion.FeatureOperations.JoinFeatureOperation,
            capTargetZ - bevelTopZ,
            adsk.fusion.ExtentDirections.PositiveExtentDirection,
            [body],
            targetComponent,
            name=f'{name} upper relief',
        )

    body.name = name
    return body


def _cutNubCylinders(
    targetBody: adsk.fusion.BRepBody,
    xLeft: float,
    xRight: float,
    yCenter: float,
    zBottom: float,
    height: float,
    radius: float,
    targetComponent: adsk.fusion.Component,
    *,
    name: str,
) -> None:
    """Directly cuts two vertical detent-nub cylinders out of targetBody from a single XY sketch."""
    sk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
    sk.name = i18n.sketchName(f'{name} sketch')
    sk.isLightBulbOn = False
    with sketchUtils.deferSketchCompute(sk):
        for cx in (xLeft, xRight):
            pt = sk.modelToSketchSpace(adsk.core.Point3D.create(cx, yCenter, 0.0))
            sk.sketchCurves.sketchCircles.addByCenterRadius(adsk.core.Point3D.create(pt.x, pt.y, 0.0), radius)

    profiles = adsk.core.ObjectCollection.create()
    for i in range(sk.profiles.count):
        profiles.add(sk.profiles.item(i))
    _extrudeFromOffset(
        profiles,
        adsk.fusion.FeatureOperations.CutFeatureOperation,
        zBottom,
        height,
        targetComponent,
        name=name,
        participantBodies=[targetBody],
    )


def createSlidingLidSupport(
    input: BinSlidingLidGeneratorInput,
    targetComponent: adsk.fusion.Component,
) -> adsk.fusion.BRepBody | None:
    """
    Internal support rail joined to the bin walls around the sliding lid groove:
    - Upper retaining wall from zpoint to bodyTopZ (provides material for the 45-degree dovetail ceiling)
    - Lower support ledge of height lidThickness/4 below zpoint
    - Lower 45-degree printable ramp transitioning smoothly back to wallThickness
    """
    (W, L) = _bodyOuterSize(input)
    R_out = input.binCornerFilletRadius
    tWall = input.wallThickness
    effMinWall = effectiveMinWall(tWall, input.minWallThickness)
    effMinSup = effectiveMinSupport(tWall, input.lidThickness, input.minSupport)

    ledgeInnerInset = effMinWall + effMinSup
    # Only need extra support material if the ledge reaches further inward than the bin wall itself
    if ledgeInnerInset <= tWall + 0.002:
        return None

    zpoint = _zPointValue(input)
    topZ = input.bodyTopZ.value
    (belowLedgeH, belowRampH) = slidingLidBelowSupportHeight(tWall, input.lidThickness, input.minWallThickness, input.minSupport)
    zBottom = zpoint - belowLedgeH - belowRampH
    totalH = topZ - zBottom
    if totalH <= 0.01:
        return None

    # Embed outer surface halfway inside the bin outer wall so boolean join is strictly watertight
    outerInset = tWall * 0.5
    outerW = W - outerInset * 2.0
    outerL = L - outerInset * 2.0
    outerR = max(0.05, R_out - outerInset)

    innerW = W - ledgeInnerInset * 2.0
    innerL = L - ledgeInnerInset * 2.0
    if innerW <= 0.2 or innerL <= 0.2:
        supportBody = _createRoundedBox(
            outerInset, outerInset, outerW, outerL, zBottom, totalH, outerR,
            targetComponent, name='Sliding lid support'
        )
        return supportBody
    innerR = max(0.05, R_out - ledgeInnerInset)

    # Optional upper lip-flush relief inset
    hasLipFlush = False
    upperInset = ledgeInnerInset
    uW = 0.0
    uL = 0.0
    uR = 0.05
    if input.hasLip:
        lipInset = lipInnerInset(input.lipType, input.xyClearance).value
        if lipInset < ledgeInnerInset - 0.002:
            candInset = max(effMinWall + 0.03, lipInset)
            candW = W - candInset * 2.0
            candL = L - candInset * 2.0
            if (
                candInset > outerInset + 0.002
                and candInset < ledgeInnerInset - 0.002
                and candW > 0.2
                and candL > 0.2
            ):
                hasLipFlush = True
                upperInset = candInset
                uW = candW
                uL = candL
                uR = max(0.05, R_out - upperInset)

    # Single XY sketch with concentric nested loops replaces 3 rounded boxes + booleans.
    sk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
    sk.name = i18n.sketchName('Sliding lid support sketch')
    sk.isLightBulbOn = False
    _addRoundedRectLoop(sk, outerInset, outerInset, outerW, outerL, outerR)
    if hasLipFlush:
        _addRoundedRectLoop(sk, upperInset, upperInset, uW, uL, uR)
    _addRoundedRectLoop(sk, ledgeInnerInset, ledgeInnerInset, innerW, innerL, innerR)

    profs = sorted(
        list(sk.profiles),
        key=lambda p: p.boundingBox.maxPoint.x - p.boundingBox.minPoint.x,
        reverse=True,
    )
    outerRing = profs[0]
    if hasLipFlush and len(profs) >= 3:
        midRing = profs[1]
        lowerProfs = commonUtils.objectCollectionFromList([outerRing, midRing])
        lowerExt = _extrudeFromOffset(
            lowerProfs,
            adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
            zBottom,
            zpoint - zBottom,
            targetComponent,
            name='Sliding lid support',
        )
        supportBody = lowerExt.bodies.item(0)
        if topZ > zpoint + 0.002:
            _extrudeFromOffset(
                outerRing,
                adsk.fusion.FeatureOperations.JoinFeatureOperation,
                zpoint,
                topZ - zpoint,
                targetComponent,
                name='Sliding lid support upper',
                participantBodies=[supportBody],
            )
    else:
        ext = _extrudeFromOffset(
            outerRing,
            adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
            zBottom,
            totalH,
            targetComponent,
            name='Sliding lid support',
        )
        supportBody = ext.bodies.item(0)

    if belowRampH > 0.002:
        if belowRampH < (ledgeInnerInset - outerInset) - 0.002:
            # Restrict to the innermost ledgeInnerInset loop so an imprinted upperInset seam is never chamfered.
            innerTol = min(0.005, (ledgeInnerInset - upperInset) * 0.4) if hasLipFlush else 0.005
            bottomInnerEdges = [
                e for e in supportBody.edges
                if abs(e.boundingBox.minPoint.z - zBottom) < 1e-3
                and abs(e.boundingBox.maxPoint.z - zBottom) < 1e-3
                and e.boundingBox.minPoint.x >= ledgeInnerInset - innerTol
                and e.boundingBox.maxPoint.x <= W - ledgeInnerInset + innerTol
                and e.boundingBox.minPoint.y >= ledgeInnerInset - innerTol
                and e.boundingBox.maxPoint.y <= L - ledgeInnerInset + innerTol
            ]
            if bottomInnerEdges:
                chamferFeatures = targetComponent.features.chamferFeatures
                chamferInput = chamferFeatures.createInput2()
                chamferInput.chamferEdgeSets.addEqualDistanceChamferEdgeSet(
                    commonUtils.objectCollectionFromList(bottomInnerEdges),
                    lengthInput(belowRampH),
                    False,
                )
                chamferFeatures.add(chamferInput).name = 'Sliding lid support ramp'
        else:
            # Degenerate thin-wall fallback: cut ramp from an inner box bottom face.
            upperCutZ = zpoint - belowLedgeH
            rampCut = _createRoundedBox(
                ledgeInnerInset, ledgeInnerInset, innerW, innerL, upperCutZ, 0.05, innerR,
                targetComponent, name='Sliding lid support ramp seed',
            )
            bottomFace = faceUtils.getBottomFace(rampCut)
            rampCutFeat = _taperedExtrudeDirection(
                bottomFace,
                belowRampH + 0.02,
                adsk.fusion.ExtentDirections.PositiveExtentDirection,
                inward=False,
                targetComponent=targetComponent,
                name='Sliding lid support ramp cut',
            )
            rampCutBody = rampCutFeat.bodies.item(0)
            if rampCutBody.boundingBox.minPoint.z >= upperCutZ - 1e-4:
                rampCutFeat.extentOne.distance.value = -(belowRampH + 0.02)
                rampCutBody = rampCutFeat.bodies.item(0)
            combineUtils.cutBody(
                supportBody,
                commonUtils.objectCollectionFromList([rampCut, rampCutBody]),
                targetComponent,
                name='Sliding lid support ramp hollow',
            )

    supportBody.name = 'Sliding lid support'
    return supportBody


def createSlidingLidFrontSupport(
    input: BinSlidingLidGeneratorInput,
    targetComponent: adsk.fusion.Component,
) -> adsk.fusion.BRepBody | None:
    """
    Optional front interior anti-sag support shelf beneath the sliding lid track:
    - Flat top aligned with zpoint
    - Front inner vertical edge band (0.6 mm)
    - Underside sloping down at 60 degrees from horizontal (printable with zero support)
    - Trimmed to the bin's rounded front corners so nothing pokes outside the wall
    """
    shelfW = input.frontSupportWidth
    if shelfW <= 0.002:
        return None

    (W, L) = _bodyOuterSize(input)
    R_out = input.binCornerFilletRadius
    tWall = input.wallThickness
    zpoint = _zPointValue(input)
    yBack = tWall * 0.5
    yInner = tWall + shelfW
    bandH = min(0.06, shelfW * 0.35)
    zSlopeStart = zpoint - bandH
    slopeTan = math.tan(math.radians(60.0))
    rawBottomZ = zSlopeStart - (yInner - yBack) * slopeTan
    minBottomZ = const.BIN_COMPARTMENT_BOTTOM_THICKNESS + 0.05
    if zSlopeStart <= minBottomZ + 0.01:
        return None
    zBottom = max(minBottomZ, rawBottomZ)
    yBottom = yBack if rawBottomZ >= minBottomZ else max(yBack, yInner - (zSlopeStart - zBottom) / slopeTan)

    sk = targetComponent.sketches.add(targetComponent.yZConstructionPlane)
    sk.name = i18n.sketchName('Sliding lid front support sketch')
    sk.isLightBulbOn = False

    def toSk(y: float, z: float) -> adsk.core.Point3D:
        return sk.modelToSketchSpace(adsk.core.Point3D.create(0.0, y, z))

    pts = [
        toSk(yBack, zBottom),
        toSk(yInner, zSlopeStart),
        toSk(yInner, zpoint),
        toSk(yBack, zpoint),
    ]
    if yBottom > yBack + 1e-4:
        pts.insert(1, toSk(yBottom, zBottom))

    with sketchUtils.deferSketchCompute(sk):
        _addPolyline(sk.sketchCurves.sketchLines, pts)

    profile = max(
        list(sk.profiles),
        key=lambda p: abs((p.boundingBox.maxPoint.y - p.boundingBox.minPoint.y) * (p.boundingBox.maxPoint.z - p.boundingBox.minPoint.z)),
    )
    ext = _extrudeFromOffset(
        profile,
        adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
        -0.1,
        W + 0.2,
        targetComponent,
        name='Sliding lid front support',
    )
    shelfBody = ext.bodies.item(0)

    # Trim outside the inner half of the bin outer wall & corner fillets directly via 1 XY frame-cut.
    trimSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
    trimSk.name = i18n.sketchName('Sliding lid front support trim sketch')
    trimSk.isLightBulbOn = False
    _addRoundedRectLoop(trimSk, -0.5, -0.5, W + 1.0, L + 1.0, 0.0)
    _addRoundedRectLoop(trimSk, yBack, yBack, W - tWall, L - tWall, max(0.05, R_out - yBack))
    outerTrimProf = max(
        list(trimSk.profiles),
        key=lambda p: p.boundingBox.maxPoint.x - p.boundingBox.minPoint.x,
    )
    _extrudeFromOffset(
        outerTrimProf,
        adsk.fusion.FeatureOperations.CutFeatureOperation,
        zBottom - 0.05,
        (zpoint - zBottom) + 0.1,
        targetComponent,
        name='Sliding lid front support corner trim',
        participantBodies=[shelfBody],
    )
    shelfBody.name = 'Sliding lid front support'
    return shelfBody


def _frontLipSetbackY(input: BinSlidingLidGeneratorInput) -> float:
    lipH = _lipHeightValue(input)
    return input.binCornerFilletRadius + lipH + effectiveHeadroom(input.headroom) + 0.05 + input.clearance


def createSlidingLidCavity(
    input: BinSlidingLidGeneratorInput,
    targetComponent: adsk.fusion.Component,
) -> list[adsk.fusion.BRepBody]:
    """
    Cutter bodies subtracted from the bin to create:
    1. The dovetail sliding groove (with optional detent nubs preserved on the bin walls)
    2. The front lip/wall opening according to input.sideLipStyle:
       - Rounded: smooth quarter-circle arc on left/right side lip front ends
       - Chamfer: straight chamfer/miter at input.lipAngle (45°–90°, 90° is square vertical), optionally moving the front stacking lip onto the lid when input.lipOnLid is True
    """
    (W, L) = _bodyOuterSize(input)
    R_out = input.binCornerFilletRadius
    tWall = input.wallThickness
    effT = effectiveLidThickness(tWall, input.lidThickness)
    effMinWall = effectiveMinWall(tWall, input.minWallThickness)
    zpoint = _zPointValue(input)
    topZ = input.bodyTopZ.value
    lipH = _lipHeightValue(input)
    lidTopZ = zpoint + effT

    # 1. Dovetail groove cutter (zero clearance relative to groove wall; lid shrinks by input.clearance)
    slotW = W - effMinWall * 2.0
    slotL = L - effMinWall * 2.0
    slotR = max(0.05, R_out - effMinWall)
    grooveCutter = _createDovetailBody(
        effMinWall,
        effMinWall,
        slotW,
        slotL,
        zpoint,
        effT,
        slotR,
        targetComponent,
        name='Sliding lid groove',
        extendFrontToY=-0.2,
        upperTaperToZ=topZ,
    )

    # Subtract detent nub cylinders directly from grooveCutter so cutting the bin leaves matching nub bumps in the groove
    if input.nubSize > 0.002:
        nubY = L - effMinWall - slotR * 2.0
        if nubY > R_out + input.nubSize * 2.0:
            _cutNubCylinders(
                grooveCutter,
                effMinWall - input.nubSize,
                W - effMinWall + input.nubSize,
                nubY,
                zpoint - 0.02,
                effT + 0.04,
                input.nubSize * 2.0,
                targetComponent,
                name='Sliding lid groove nubs cut',
            )

    # 2. Front opening & side lip end transition cutter (YZ-plane sketch extruded across X)
    topCutZ = topZ + lipH + 0.15
    frontY = R_out
    xStart = -0.2
    xSpan = W + 0.4

    sk = targetComponent.sketches.add(targetComponent.yZConstructionPlane)
    sk.name = i18n.sketchName('Sliding lid front opening sketch')
    sk.isLightBulbOn = False

    def toSk(y: float, z: float) -> adsk.core.Point3D:
        return sk.modelToSketchSpace(adsk.core.Point3D.create(0.0, y, z))

    style = input.sideLipStyle
    maxYRun = max(0.2, (L - frontY * 2.0) * 0.35)

    with sketchUtils.deferSketchCompute(sk):
        lines = sk.sketchCurves.sketchLines
        arcs = sk.sketchCurves.sketchArcs

        if style == SIDE_LIP_STYLE_ROUNDED and lipH > 0.01:
            # Quarter-circle arc rounding the front top nose of left & right side stacking lips
            rArc = min(lipH, maxYRun)
            zArcStart = topZ + lipH - rArc
            p0 = toSk(-0.2, zpoint)
            p1 = toSk(frontY, zpoint)
            p2 = toSk(frontY, zArcStart)
            # Midpoint on convex quarter-circle arc centered at (frontY + rArc, zArcStart)
            c45 = 1.0 - math.sqrt(0.5)
            pArcMid = toSk(frontY + rArc * c45, topZ + lipH - rArc * c45)
            p3 = toSk(frontY + rArc, topZ + lipH)
            p4 = toSk(frontY + rArc, topCutZ)
            p5 = toSk(-0.2, topCutZ)

            lines.addByTwoPoints(p0, p1)
            if zArcStart > zpoint + 0.002:
                lines.addByTwoPoints(p1, p2)
                arcStart = p2
            else:
                arcStart = p1
            arcs.addByThreePoints(arcStart, pArcMid, p3)
            lines.addByTwoPoints(p3, p4)
            lines.addByTwoPoints(p4, p5)
            lines.addByTwoPoints(p5, p0)

        elif style == SIDE_LIP_STYLE_CHAMFER and (topZ + lipH) > zpoint + 0.01:
            yMiterStart = frontY + (input.lipClearance if _hasLidFrontLip(input) else 0.0)
            if input.fullHeightChamfer or lidTopZ >= topZ + lipH - 0.002:
                riseFull = (topZ + lipH) - zpoint
                run = min(_miterRun(riseFull, input.lipAngle), maxYRun)
                yMiterTop = yMiterStart + run
                pts = [
                    toSk(-0.2, zpoint),
                    toSk(yMiterStart, zpoint),
                    toSk(yMiterTop, topZ + lipH),
                    toSk(yMiterTop, topCutZ),
                    toSk(-0.2, topCutZ),
                ]
            else:
                # Keep a vertical front base along the lid thickness, then chamfer above lidTopZ
                riseAboveLid = (topZ + lipH) - lidTopZ
                run = min(_miterRun(riseAboveLid, input.lipAngle), maxYRun)
                yMiterTop = yMiterStart + run
                pts = [
                    toSk(-0.2, zpoint),
                    toSk(yMiterStart, zpoint),
                    toSk(yMiterStart, lidTopZ),
                    toSk(yMiterTop, topZ + lipH),
                    toSk(yMiterTop, topCutZ),
                    toSk(-0.2, topCutZ),
                ]
            _addPolyline(lines, pts)

        else:
            # No lip: clean crisp vertical front opening
            pts = [
                toSk(-0.2, zpoint),
                toSk(frontY, zpoint),
                toSk(frontY, topCutZ),
                toSk(-0.2, topCutZ),
            ]
            for i in range(len(pts)):
                lines.addByTwoPoints(pts[i], pts[(i + 1) % len(pts)])

    # Pick the largest closed profile in sketch
    profile = max(list(sk.profiles), key=lambda p: abs((p.boundingBox.maxPoint.y - p.boundingBox.minPoint.y) * (p.boundingBox.maxPoint.z - p.boundingBox.minPoint.z)))
    extFront = _extrudeFromOffset(
        profile,
        adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
        xStart,
        xSpan,
        targetComponent,
        name='Sliding lid front opening',
    )
    frontCutter = extFront.bodies.item(0)
    frontCutter.name = 'Sliding lid front opening'

    return [grooveCutter, frontCutter]


def _createLidFrontLip(
    input: BinSlidingLidGeneratorInput,
    z0: float,
    effT: float,
    targetComponent: adsk.fusion.Component,
) -> adsk.fusion.BRepBody:
    """
    Creates the integrated front stacking lip + riser attached to the lid when sideLipStyle == 'Lip on lid',
    matching the bin's exact lip profile and trimmed at a complementary miter seam so it slides out smoothly.
    """
    (W, L) = _bodyOuterSize(input)
    R_out = input.binCornerFilletRadius
    lipH = _lipHeightValue(input)
    effHeadroom = effectiveHeadroom(input.headroom)
    lidTopZ = z0 + effT
    lipBaseZ = lidTopZ + effHeadroom

    frontY = R_out
    maxYRun = max(0.2, (L - frontY * 2.0) * 0.35)
    if input.fullHeightChamfer:
        riseFull = (lipBaseZ + lipH) - z0
        miterRun = min(_miterRun(riseFull, input.lipAngle), maxYRun)
    else:
        riseAboveLid = effHeadroom + lipH
        miterRun = min(_miterRun(riseAboveLid, input.lipAngle), maxYRun)
    yMiterTop = frontY + miterRun

    xyClr = input.xyClearance
    topTrim = input.lipTopTrimHeight if input.lipTopTrimHeight > const.DEFAULT_FILTER_TOLERANCE else 0.0
    outerTopZ = lipBaseZ + const.BIN_LIP_EXTRA_HEIGHT - topTrim
    socketTopZ = lipBaseZ + lipSharpTop(xyClr) + 2.0 * xyClr
    topSecH = const.BIN_BASE_TOP_SECTION_HEIGH
    midSecH = const.BIN_BASE_MID_SECTION_HEIGH
    botSecH = const.BIN_BASE_BOTTOM_SECTION_HEIGH
    zSocketMidTop = socketTopZ - topSecH
    zSocketBotTop = zSocketMidTop - midSecH
    zSocketBottom = zSocketBotTop - botSecH
    rimInset = lipInnerInset(input.lipType, xyClr).value
    midInset = lightLipInnerInset(xyClr)
    maxInset = max(rimInset, midInset)
    lipLenFast = min(L, max(yMiterTop + R_out + 0.5, R_out * 2.0 + 0.3))
    junctionsX = math.ceil(input.binWidth - 1e-6) - 1
    hasFrontNotches = input.hasLipNotches and junctionsX > 0
    cornerCenterOffset = R_out + xyClr
    coneSketchRadius = cornerCenterOffset + xyClr - topSecH

    canUseFastLip = (
        lipLenFast - 2.0 * maxInset > 0.2
        and W - 2.0 * maxInset > 0.2
        and (lipLenFast - maxInset) > yMiterTop + 0.05
        and outerTopZ > lipBaseZ + 0.01
        and zSocketBottom <= lipBaseZ + 1e-4
        and zSocketMidTop > lipBaseZ + 1e-4
        and (
            not hasFrontNotches
            or (
                coneSketchRadius > 0.005
                and input.baseWidth.value - xyClr - cornerCenterOffset > R_out
                and midInset > 0.01
            )
        )
    )

    if canUseFastLip:
        # 1. Outer block spanning [z0, outerTopZ] (replaces full Gridfinity lip + riserOuter)
        outerSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
        outerSk.name = i18n.sketchName('Sliding lid lip outer sketch')
        outerSk.isLightBulbOn = False
        _addRoundedRectLoop(outerSk, 0.0, 0.0, W, lipLenFast, R_out)
        outerExt = _extrudeFromOffset(
            outerSk.profiles.item(0),
            adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
            z0,
            outerTopZ - z0,
            targetComponent,
            name='Sliding lid lip',
        )
        lipBody = outerExt.bodies.item(0)
        lipBody.name = 'Sliding lid lip'

        isFullLip = input.lipType == LIP_TYPE_FULL
        isStraightMid = (not isFullLip) or input.hasLipNotches

        # 2 & 3. Riser hollow [lidTopZ, lipBaseZ] and mid/bottom socket cut [lipBaseZ, zSocketMidTop]
        if (not isFullLip) and (not input.hasLipNotches):
            # rimInset == midInset: combine riser hollow and lower socket into a single Cut extrude.
            midSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
            midSk.name = i18n.sketchName('Sliding lid lip hollow sketch')
            midSk.isLightBulbOn = False
            _addRoundedRectLoop(
                midSk,
                midInset,
                midInset,
                W - midInset * 2.0,
                lipLenFast - midInset * 2.0,
                max(0.05, R_out - midInset),
            )
            _extrudeFromOffset(
                midSk.profiles.item(0),
                adsk.fusion.FeatureOperations.CutFeatureOperation,
                lidTopZ,
                zSocketMidTop - lidTopZ,
                targetComponent,
                name='Sliding lid lip hollow cut',
                participantBodies=[lipBody],
            )
        else:
            if effHeadroom > 0.002:
                rimSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
                rimSk.name = i18n.sketchName('Sliding lid lip riser hollow sketch')
                rimSk.isLightBulbOn = False
                _addRoundedRectLoop(
                    rimSk,
                    rimInset,
                    rimInset,
                    W - rimInset * 2.0,
                    lipLenFast - rimInset * 2.0,
                    max(0.05, R_out - rimInset),
                )
                _extrudeFromOffset(
                    rimSk.profiles.item(0),
                    adsk.fusion.FeatureOperations.CutFeatureOperation,
                    lidTopZ,
                    effHeadroom,
                    targetComponent,
                    name='Sliding lid lip riser hollow cut',
                    participantBodies=[lipBody],
                )

            midSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
            midSk.name = i18n.sketchName('Sliding lid lip mid socket sketch')
            midSk.isLightBulbOn = False
            _addRoundedRectLoop(
                midSk,
                midInset,
                midInset,
                W - midInset * 2.0,
                lipLenFast - midInset * 2.0,
                max(0.05, R_out - midInset),
            )
            midProf = midSk.profiles.item(0)
            if isStraightMid:
                _extrudeFromOffset(
                    midProf,
                    adsk.fusion.FeatureOperations.CutFeatureOperation,
                    lipBaseZ,
                    zSocketMidTop - lipBaseZ,
                    targetComponent,
                    name='Sliding lid lip mid socket cut',
                    participantBodies=[lipBody],
                )
            else:
                if zSocketMidTop > zSocketBotTop + 1e-4:
                    _extrudeFromOffset(
                        midProf,
                        adsk.fusion.FeatureOperations.CutFeatureOperation,
                        zSocketBotTop,
                        zSocketMidTop - zSocketBotTop,
                        targetComponent,
                        name='Sliding lid lip mid socket cut',
                        participantBodies=[lipBody],
                    )
                effBotH = zSocketBotTop - max(lipBaseZ, zSocketBottom)
                if effBotH > 1e-4:
                    _extrudeFromOffset(
                        midProf,
                        adsk.fusion.FeatureOperations.CutFeatureOperation,
                        zSocketBotTop,
                        -effBotH,
                        targetComponent,
                        name='Sliding lid lip bottom taper cut',
                        participantBodies=[lipBody],
                        taperDeg=-45,
                    )

        # 4. Top 45-degree inward socket cut [zSocketMidTop, socketTopZ]
        sockSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
        sockSk.name = i18n.sketchName('Sliding lid lip top socket sketch')
        sockSk.isLightBulbOn = False
        _addRoundedRectLoop(
            sockSk,
            -2.0 * xyClr,
            -2.0 * xyClr,
            W + 4.0 * xyClr,
            lipLenFast + 4.0 * xyClr,
            R_out + 2.0 * xyClr,
        )
        _extrudeFromOffset(
            sockSk.profiles.item(0),
            adsk.fusion.FeatureOperations.CutFeatureOperation,
            socketTopZ,
            -topSecH,
            targetComponent,
            name='Sliding lid lip top socket cut',
            participantBodies=[lipBody],
            taperDeg=-45,
        )

        # 5. Front-edge lip notches (only junctions along Y = 0 survive the miter trim)
        if hasFrontNotches:
            jy = -xyClr
            notchBoxSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
            notchBoxSk.name = i18n.sketchName('Sliding lid front lip notch box sketch')
            notchBoxSk.isLightBulbOn = False
            for k in range(1, junctionsX + 1):
                jx = k * input.baseWidth.value - xyClr
                _addRoundedRectLoop(
                    notchBoxSk,
                    jx - cornerCenterOffset,
                    0.0,
                    2.0 * cornerCenterOffset,
                    midInset,
                    0.0,
                )
            notchProfs = adsk.core.ObjectCollection.create()
            for i in range(notchBoxSk.profiles.count):
                notchProfs.add(notchBoxSk.profiles.item(i))
            notchExt = _extrudeFromOffset(
                notchProfs,
                adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                lipBaseZ,
                outerTopZ - lipBaseZ,
                targetComponent,
                name='Sliding lid front lip notches',
            )
            notchBodies = list(notchExt.bodies)

            coneSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
            coneSk.name = i18n.sketchName('Sliding lid front lip notch cone sketch')
            coneSk.isLightBulbOn = False
            with sketchUtils.deferSketchCompute(coneSk):
                for k in range(1, junctionsX + 1):
                    jx = k * input.baseWidth.value - xyClr
                    for cx in (jx - cornerCenterOffset, jx + cornerCenterOffset):
                        pt = coneSk.modelToSketchSpace(
                            adsk.core.Point3D.create(cx, jy + cornerCenterOffset, 0.0)
                        )
                        coneSk.sketchCurves.sketchCircles.addByCenterRadius(
                            adsk.core.Point3D.create(pt.x, pt.y, 0.0),
                            coneSketchRadius,
                        )
            coneProfs = adsk.core.ObjectCollection.create()
            for i in range(coneSk.profiles.count):
                coneProfs.add(coneSk.profiles.item(i))
            _extrudeFromOffset(
                coneProfs,
                adsk.fusion.FeatureOperations.CutFeatureOperation,
                zSocketMidTop,
                2.0 * topSecH,
                targetComponent,
                name='Sliding lid front lip notch cones cut',
                participantBodies=notchBodies,
                taperDeg=45,
            )
            if jy + cornerCenterOffset - coneSketchRadius < midInset - 1e-4:
                _extrudeFromOffset(
                    coneProfs,
                    adsk.fusion.FeatureOperations.CutFeatureOperation,
                    zSocketMidTop,
                    -(zSocketMidTop - lipBaseZ + 0.05),
                    targetComponent,
                    name='Sliding lid front lip notch cylinders cut',
                    participantBodies=notchBodies,
                )
            combineUtils.joinBodies(
                lipBody,
                commonUtils.objectCollectionFromList(notchBodies),
                targetComponent,
                name='Sliding lid front lip notches join',
            )

        lipLen = lipLenFast
    else:
        # Degenerate fallback: reuse native Gridfinity lip generator.
        lipBinLength = input.binLength
        oneCellLen = input.baseLength.value - 2.0 * xyClr
        if input.binLength > 1 and oneCellLen > yMiterTop + R_out + 0.5:
            lipBinLength = 1
        lipLen = input.baseLength.value * lipBinLength - xyClr * 2.0

        lipInput = BinBodyLipGeneratorInput()
        lipInput.baseWidth = input.baseWidth
        lipInput.baseLength = input.baseLength
        lipInput.binWidth = input.binWidth
        lipInput.binLength = lipBinLength
        lipInput.hasLipNotches = input.hasLipNotches
        lipInput.lipType = input.lipType
        lipInput.topTrimHeight = input.lipTopTrimHeight
        lipInput.xyClearance = xyClr
        lipInput.binCornerFilletRadius = R_out
        lipInput.origin = adsk.core.Point3D.create(0, 0, lipBaseZ)
        lipInput.originZ = Dim.length(lipBaseZ)
        lipBody = createGridfinityBinBodyLip(lipInput, targetComponent)
        lipBody.name = 'Sliding lid lip'

        riserLen = min(lipLen, max(yMiterTop + rimInset + 0.25, R_out * 2.0 + 0.2))
        innerW = W - rimInset * 2.0
        useHollowRiser = (
            innerW > 0.2
            and (riserLen - 2.0 * rimInset) > 0.2
            and (riserLen - rimInset) > yMiterTop + 0.05
        )

        riserSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
        riserSk.name = i18n.sketchName('Sliding lid lip riser sketch')
        riserSk.isLightBulbOn = False
        _addRoundedRectLoop(riserSk, 0.0, 0.0, W, riserLen, R_out)
        if useHollowRiser:
            _addRoundedRectLoop(
                riserSk,
                rimInset,
                rimInset,
                innerW,
                riserLen - rimInset * 2.0,
                max(0.05, R_out - rimInset),
            )
            riserProfs = sorted(
                list(riserSk.profiles),
                key=lambda p: p.boundingBox.maxPoint.x - p.boundingBox.minPoint.x,
                reverse=True,
            )
            outerRing = riserProfs[0]
            innerSolid = riserProfs[1]
            _extrudeFromOffset(
                outerRing,
                adsk.fusion.FeatureOperations.JoinFeatureOperation,
                z0,
                lipBaseZ - z0,
                targetComponent,
                name='Sliding lid lip riser wall',
                participantBodies=[lipBody],
            )
            _extrudeFromOffset(
                innerSolid,
                adsk.fusion.FeatureOperations.JoinFeatureOperation,
                z0,
                effT,
                targetComponent,
                name='Sliding lid lip riser base',
                participantBodies=[lipBody],
            )
        else:
            _extrudeFromOffset(
                riserSk.profiles.item(0),
                adsk.fusion.FeatureOperations.JoinFeatureOperation,
                z0,
                lipBaseZ - z0,
                targetComponent,
                name='Sliding lid lip riser',
                participantBodies=[lipBody],
            )

    # Trim everything behind the complementary miter plane directly via YZ sketch Cut.
    topCutZ = lipBaseZ + lipH + 0.2
    backY = max(L, lipLen) + 0.5
    sk = targetComponent.sketches.add(targetComponent.yZConstructionPlane)
    sk.name = i18n.sketchName('Sliding lid lip miter sketch')
    sk.isLightBulbOn = False

    def toSk(y: float, z: float) -> adsk.core.Point3D:
        return sk.modelToSketchSpace(adsk.core.Point3D.create(0.0, y, z))

    with sketchUtils.deferSketchCompute(sk):
        if input.fullHeightChamfer:
            pts = [
                toSk(frontY, z0 - 0.1),
                toSk(backY, z0 - 0.1),
                toSk(backY, topCutZ),
                toSk(yMiterTop, topCutZ),
                toSk(yMiterTop, lipBaseZ + lipH),
                toSk(frontY, z0),
            ]
        else:
            pts = [
                toSk(frontY, z0 - 0.1),
                toSk(backY, z0 - 0.1),
                toSk(backY, topCutZ),
                toSk(yMiterTop, topCutZ),
                toSk(yMiterTop, lipBaseZ + lipH),
                toSk(frontY, lidTopZ),
            ]
        _addPolyline(sk.sketchCurves.sketchLines, pts)

    _extrudeFromOffset(
        sk.profiles.item(0),
        adsk.fusion.FeatureOperations.CutFeatureOperation,
        -0.2,
        W + 0.4,
        targetComponent,
        name='Sliding lid lip miter cut',
        participantBodies=[lipBody],
    )
    return lipBody


def createSlidingLidBody(
    input: BinSlidingLidGeneratorInput,
    targetComponent: adsk.fusion.Component,
    *,
    flatAtZ: float | None = None,
) -> adsk.fusion.BRepBody:
    """
    Creates the standalone 'Sliding lid' B-Rep body, either at its assembled closed elevation (flatAtZ=None)
    or flat on the specified Z plane (e.g. flatAtZ=0.0 for Lid-only mode).
    """
    (W, L) = _bodyOuterSize(input)
    R_out = input.binCornerFilletRadius
    tWall = input.wallThickness
    effT = effectiveLidThickness(tWall, input.lidThickness)
    effMinWall = effectiveMinWall(tWall, input.minWallThickness)
    c = input.clearance

    z0 = _zPointValue(input) if flatAtZ is None else flatAtZ
    lidInset = effMinWall + c
    lidFrontY = c
    lidW = W - lidInset * 2.0
    lidL = L - lidInset - lidFrontY
    lidR = max(0.05, R_out - lidInset)

    lidBody = _createDovetailBody(
        lidInset,
        lidFrontY,
        lidW,
        lidL,
        z0,
        effT,
        lidR,
        targetComponent,
        name='Sliding lid',
    )

    # Optional integrated front stacking lip
    if _hasLidFrontLip(input):
        frontLip = _createLidFrontLip(input, z0, effT, targetComponent)
        combineUtils.joinBodies(lidBody, commonUtils.objectCollectionFromList([frontLip]), targetComponent, name='Sliding lid lip join')

    # Compute safe flat top interior region (inside 45-degree bevel)
    halfT = effT * 0.5
    topMinX = lidInset + halfT
    topMaxX = W - lidInset - halfT
    topMinY = lidFrontY + halfT
    topMaxY = L - lidInset - halfT
    topW = topMaxX - topMinX
    topL = topMaxY - topMinY

    # Determine disjoint through-cuts (detent nub notches & optional window cutout)
    slotR = max(0.05, R_out - effMinWall)
    nubY = L - effMinWall - slotR * 2.0
    doNubs = input.nubSize > 0.002 and nubY > R_out + input.nubSize * 2.0
    doWindow = input.cutoutEnabled and topW > 0.5 and topL > 0.5

    # Optional finger pull recess near the front of the lid (run before window through-cut so overlaps stay healthy)
    if input.pullStyle == PULL_STYLE_FINGER and topW > 0.8 and topL > 1.2:
        pullW = min(1.8, topW * 0.48)
        pullL = min(0.85, topL * 0.25)
        pullDepth = min(effT * 0.5, 0.12)
        pullY0 = topMinY + max(0.35, lidR * 0.5)
        if _hasLidFrontLip(input):
            pullY0 = max(pullY0, R_out + effectiveHeadroom(input.headroom) + _lipHeightValue(input) + 0.25)
        if pullY0 + pullL < topMaxY - 0.2:
            pullX0 = W * 0.5 - pullW * 0.5
            pullSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
            pullSk.name = i18n.sketchName('Sliding lid finger recess sketch')
            pullSk.isLightBulbOn = False
            _addRoundedRectLoop(pullSk, pullX0, pullY0, pullW, pullL, min(pullW, pullL) * 0.42)
            _extrudeFromOffset(
                pullSk.profiles.item(0),
                adsk.fusion.FeatureOperations.CutFeatureOperation,
                z0 + effT - pullDepth,
                pullDepth + 0.05,
                targetComponent,
                name='Sliding lid finger recess cut',
                participantBodies=[lidBody],
            )

    elif input.pullStyle == PULL_STYLE_CENTER_ROUND:
        lidVisualMinY = 0.0 if _hasLidFrontLip(input) else lidFrontY
        cx = W * 0.5
        cy = (lidVisualMinY + L - lidInset) * 0.5
        safeMinY = (lipInnerInset(input.lipType, input.xyClearance).value + 0.15) if _hasLidFrontLip(input) else (topMinY + 0.15)
        availX = topW - 0.30
        availY = 2.0 * min(cy - safeMinY, (topMaxY - 0.15) - cy)
        recessDiam = min(1.5, availX, availY)
        if recessDiam >= 0.4:
            recessDepth = min(effT * 0.5, 0.12)
            zBottom = z0 + effT - recessDepth
            sk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
            sk.name = i18n.sketchName('Sliding lid center round recess sketch')
            sk.isLightBulbOn = False
            with sketchUtils.deferSketchCompute(sk):
                pt = sk.modelToSketchSpace(adsk.core.Point3D.create(cx, cy, 0.0))
                sk.sketchCurves.sketchCircles.addByCenterRadius(adsk.core.Point3D.create(pt.x, pt.y, 0.0), recessDiam * 0.5)

            extRecess = _extrudeFromOffset(
                sk.profiles.item(0),
                adsk.fusion.FeatureOperations.CutFeatureOperation,
                zBottom,
                recessDepth + 0.05,
                targetComponent,
                name='Sliding lid center round recess cut',
                participantBodies=[lidBody],
            )
            zTop = z0 + effT
            seenTokens: set[str] = set()
            bottomEdges: list[adsk.fusion.BRepEdge] = []
            topRimEdges: list[adsk.fusion.BRepEdge] = []
            for f in extRecess.faces:
                for e in f.edges:
                    tok = e.entityToken
                    if tok in seenTokens:
                        continue
                    seenTokens.add(tok)
                    ebb = e.boundingBox
                    if abs(ebb.minPoint.z - zBottom) < 1e-3 and abs(ebb.maxPoint.z - zBottom) < 1e-3:
                        bottomEdges.append(e)
                    elif (
                        e.geometry.curveType == adsk.core.Curve3DTypes.Circle3DCurveType
                        and abs(ebb.minPoint.z - zTop) < 1e-3
                        and abs(ebb.maxPoint.z - zTop) < 1e-3
                        and abs(e.geometry.center.x - cx) < 1e-2
                        and abs(e.geometry.center.y - cy) < 1e-2
                        and abs(e.geometry.radius - recessDiam * 0.5) < 1e-2
                    ):
                        topRimEdges.append(e)
            rBottom = min(0.06, recessDepth * 0.45, recessDiam * 0.25)
            if bottomEdges and rBottom > 0.005:
                filletUtils.createFillet(
                    bottomEdges,
                    rBottom,
                    False,
                    targetComponent,
                    name='Sliding lid center round recess fillet',
                )
            chamferDist = min(0.02, max(0.0, (recessDepth - rBottom) * 0.65))
            if topRimEdges and chamferDist >= 0.01:
                filletUtils.createChamfer(
                    commonUtils.objectCollectionFromList(topRimEdges),
                    chamferDist,
                    targetComponent,
                    name='Sliding lid center round recess chamfer',
                )

    # Disjoint through-cuts: combine detent nub notches & optional window cutout into 1 sketch + 1 Cut
    if doNubs and doWindow:
        rawW = input.cutoutWidth if input.cutoutWidth > 0 else lidW * 0.5
        rawL = input.cutoutLength if input.cutoutLength > 0 else lidL / 6.0
        cw = max(0.2, min(rawW, topW - 0.3))
        cl = max(0.2, min(rawL, topL - 0.3))
        cr = input.cutoutRadius if input.cutoutRadius > 0 else min(cw, cl) * 0.25
        cr = max(0.02, min(cr, min(cw, cl) * 0.5 - 0.01))
        lidVisualMinY = 0.0 if _hasLidFrontLip(input) else lidFrontY
        cx = max(topMinX + 0.15 + cw * 0.5, min(topMaxX - 0.15 - cw * 0.5, W * 0.5 + input.cutoutOffsetX))
        cy = max(topMinY + 0.15 + cl * 0.5, min(topMaxY - 0.15 - cl * 0.5, (lidVisualMinY + L - lidInset) * 0.5 + input.cutoutOffsetY))

        throughSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
        throughSk.name = i18n.sketchName('Sliding lid through cuts sketch')
        throughSk.isLightBulbOn = False
        with sketchUtils.deferSketchCompute(throughSk):
            for nx in (lidInset - input.nubSize, W - lidInset + input.nubSize):
                pt = throughSk.modelToSketchSpace(adsk.core.Point3D.create(nx, nubY, 0.0))
                throughSk.sketchCurves.sketchCircles.addByCenterRadius(
                    adsk.core.Point3D.create(pt.x, pt.y, 0.0),
                    input.nubSize * 2.0,
                )
        _addRoundedRectLoop(throughSk, cx - cw * 0.5, cy - cl * 0.5, cw, cl, cr)
        throughProfs = adsk.core.ObjectCollection.create()
        for i in range(throughSk.profiles.count):
            throughProfs.add(throughSk.profiles.item(i))
        _extrudeFromOffset(
            throughProfs,
            adsk.fusion.FeatureOperations.CutFeatureOperation,
            z0 - 0.05,
            effT + 0.1,
            targetComponent,
            name='Sliding lid through cuts',
            participantBodies=[lidBody],
        )
        doWindow = False
    elif doNubs:
        _cutNubCylinders(
            lidBody,
            lidInset - input.nubSize,
            W - lidInset + input.nubSize,
            nubY,
            z0 - 0.02,
            effT + 0.04,
            input.nubSize * 2.0,
            targetComponent,
            name='Sliding lid nub notches cut',
        )

    # Optional through-cutout (thumb slot / viewing window) when not already combined with nubs
    if doWindow:
        rawW = input.cutoutWidth if input.cutoutWidth > 0 else lidW * 0.5
        rawL = input.cutoutLength if input.cutoutLength > 0 else lidL / 6.0
        cw = max(0.2, min(rawW, topW - 0.3))
        cl = max(0.2, min(rawL, topL - 0.3))
        cr = input.cutoutRadius if input.cutoutRadius > 0 else min(cw, cl) * 0.25
        cr = max(0.02, min(cr, min(cw, cl) * 0.5 - 0.01))

        lidVisualMinY = 0.0 if _hasLidFrontLip(input) else lidFrontY
        cx = W * 0.5 + input.cutoutOffsetX
        cy = (lidVisualMinY + L - lidInset) * 0.5 + input.cutoutOffsetY
        # Clamp cutout center so it stays strictly inside the flat top region
        cx = max(topMinX + 0.15 + cw * 0.5, min(topMaxX - 0.15 - cw * 0.5, cx))
        cy = max(topMinY + 0.15 + cl * 0.5, min(topMaxY - 0.15 - cl * 0.5, cy))

        cutSk = targetComponent.sketches.add(targetComponent.xYConstructionPlane)
        cutSk.name = i18n.sketchName('Sliding lid cutout sketch')
        cutSk.isLightBulbOn = False
        _addRoundedRectLoop(cutSk, cx - cw * 0.5, cy - cl * 0.5, cw, cl, cr)
        _extrudeFromOffset(
            cutSk.profiles.item(0),
            adsk.fusion.FeatureOperations.CutFeatureOperation,
            z0 - 0.05,
            effT + 0.1,
            targetComponent,
            name='Sliding lid cutout cut',
            participantBodies=[lidBody],
        )

    lidBody.name = 'Sliding lid'
    return lidBody
