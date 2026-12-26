import os
import traceback
import adsk.core, adsk.fusion

from ... import config
from ...lib import configJson, configUtils, defaultSettings, fusion360utils as futil, i18n, tagUtils
from ...lib.gridfinityUtils import const
from ...lib.ui import browserPages, configButtons
from ...lib.ui.buttonRow import addButtonRow
from ...lib.ui.commandUiState import CommandUiState
from ...lib.ui.defaultsButtons import DEFAULTS_FACTORY_RESET, DEFAULTS_SAVE, addDefaultsButtonRow, defaultsButtonsHandlers
from ...lib.ui.infoPage import addInfoPage, infoPageHandlers
from .accessoryBuilder import (
    ACCESSORY_TYPE_COVER,
    ACCESSORY_TYPE_LEVELER,
    ACCESSORY_TYPES,
    LEVELER_OUTPUT_SEPARATE,
    LEVELER_OUTPUT_SHEET_ONLY,
    LEVELER_OUTPUT_UNIFIED,
    LEVELER_OUTPUTS,
    PLACEMENT_OPTIONS,
    PULL_STYLES,
    buildAccessory,
)
from .inputState import InputState

DEFAULT_STATE = configJson.stateFromJson(configJson.GENERATOR_ACCESSORY, InputState, defaultSettings.ACCESSORY)

app = adsk.core.Application.get()
ui = app.userInterface

CMD_ID = f'{config.COMPANY_NAME}_{config.ADDIN_NAME}_cmdAccessory'
CMD_NAME = 'Gridfinity accessories'
CMD_DESCRIPTION = (
    'Creates XY-only Gridfinity accessories: shelled bin floor levelers and divided bin drop-in covers.\n\n'
    'Configure N×M grid dimensions, choose unified or separate floor leveler outputs, '
    'or design flexible drop-in cover sheets with custom semicircular pull tabs.'
)

WORKSPACE_ID = 'FusionSolidEnvironment'
PANEL_ID = 'SolidCreatePanel'
COMMAND_BESIDE_ID = 'ScriptsManagerCommand'
ICON_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'resources', '')
CONFIG_FOLDER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'commandConfig')
UI_INPUT_DEFAULTS_CONFIG_PATH = os.path.join(CONFIG_FOLDER_PATH, 'ui_input_defaults.json')
PULL_TABS_HTML_URL = browserPages.pageUrl(__file__, 'pullTabs.html')

local_handlers = []
uiState = CommandUiState(CMD_NAME)
pullTabsState: list[dict] = [dict(t) for t in defaultSettings.ACCESSORY['coverPullTabs']]

# Groups
INFO_GROUP = 'info_group'
BASIC_SIZES_GROUP = 'basic_sizes'
DIMENSIONS_GROUP = 'dimensions_group'
LEVELER_GROUP = 'leveler_group'
COVER_GROUP = 'cover_group'
INPUT_CHANGES_GROUP = 'input_changes_group'
PREVIEW_GROUP = 'preview_group'

# Input IDs
BASE_WIDTH_ID = 'base_width_unit'
BASE_LENGTH_ID = 'base_length_unit'
XY_CLEARANCE_ID = 'bin_xy_clearance'
WIDTH_UNITS_ID = 'width_units'
LENGTH_UNITS_ID = 'length_units'
PLACEMENT_ID = 'placement'
ACCESSORY_TYPE_ID = 'accessory_type'

# Leveler inputs
LEVELER_BIN_WALL_ID = 'leveler_bin_wall'
LEVELER_OUTPUT_ID = 'leveler_output'
LEVELER_CLEARANCE_ID = 'leveler_clearance'
LEVELER_SHELL_ID = 'leveler_shell_thickness'
LEVELER_SHEET_ID = 'leveler_sheet_thickness'
LEVELER_NOTCH_ID = 'leveler_edge_notch'

# Cover inputs
COVER_BIN_WALL_ID = 'cover_bin_wall'
COVER_WALL_CLR_ID = 'cover_wall_clearance'
COVER_THICKNESS_ID = 'cover_thickness'
COVER_PULL_RADIUS_ID = 'cover_pull_radius'
COVER_PULL_SLOT_ID = 'cover_pull_slot_width'
COVER_PULL_PAIR_DIST_ID = 'cover_pull_pair_distance'
PULL_TABS_BROWSER_ID = 'pull_tabs_browser'

# Misc UI
INFO_BROWSER = 'info_browser'
DEFAULTS_BROWSER = 'defaults_browser'
CONFIG_BROWSER = 'config_browser'
SHOW_PREVIEW_ID = 'show_preview'
UPDATE_PREVIEW_ID = 'update_preview'

previewOnce = False
dialogInfo = ''


def _infoText() -> str:
    version = tagUtils.getGeneratorVersion()
    base = '<b>Gridfinity accessories</b> — XY-only shelled bin floor levelers and divided bin drop-in covers.'
    if version:
        return f'{base}<br><span style="color:#808080; font-size:small">{i18n.t("common.version", version=version)}</span>'
    return base


def _initUiState():
    global pullTabsState
    uiState.initValue(INFO_GROUP, False, adsk.core.GroupCommandInput.classType())
    uiState.initValue(BASIC_SIZES_GROUP, False, adsk.core.GroupCommandInput.classType())
    uiState.initValue(DIMENSIONS_GROUP, True, adsk.core.GroupCommandInput.classType())
    uiState.initValue(LEVELER_GROUP, True, adsk.core.GroupCommandInput.classType())
    uiState.initValue(COVER_GROUP, True, adsk.core.GroupCommandInput.classType())
    uiState.initValue(INPUT_CHANGES_GROUP, False, adsk.core.GroupCommandInput.classType())
    uiState.initValue(PREVIEW_GROUP, False, adsk.core.GroupCommandInput.classType())

    uiState.initValue(BASE_WIDTH_ID, DEFAULT_STATE.baseWidth, adsk.core.ValueCommandInput.classType())
    uiState.initValue(BASE_LENGTH_ID, DEFAULT_STATE.baseLength, adsk.core.ValueCommandInput.classType())
    uiState.initValue(XY_CLEARANCE_ID, DEFAULT_STATE.xyClearance, adsk.core.ValueCommandInput.classType())
    uiState.initValue(WIDTH_UNITS_ID, DEFAULT_STATE.widthUnits, adsk.core.IntegerSpinnerCommandInput.classType())
    uiState.initValue(LENGTH_UNITS_ID, DEFAULT_STATE.lengthUnits, adsk.core.IntegerSpinnerCommandInput.classType())
    uiState.initValue(PLACEMENT_ID, DEFAULT_STATE.placement, adsk.core.DropDownCommandInput.classType())
    uiState.initValue(ACCESSORY_TYPE_ID, DEFAULT_STATE.accessoryType, adsk.core.DropDownCommandInput.classType())

    uiState.initValue(LEVELER_BIN_WALL_ID, DEFAULT_STATE.levelerBinWallThickness, adsk.core.ValueCommandInput.classType())
    uiState.initValue(LEVELER_OUTPUT_ID, DEFAULT_STATE.levelerOutput, adsk.core.DropDownCommandInput.classType())
    uiState.initValue(LEVELER_CLEARANCE_ID, DEFAULT_STATE.levelerClearance, adsk.core.ValueCommandInput.classType())
    uiState.initValue(LEVELER_SHELL_ID, DEFAULT_STATE.levelerShellThickness, adsk.core.ValueCommandInput.classType())
    uiState.initValue(LEVELER_SHEET_ID, DEFAULT_STATE.levelerSheetThickness, adsk.core.ValueCommandInput.classType())
    uiState.initValue(LEVELER_NOTCH_ID, DEFAULT_STATE.levelerEdgeNotch, adsk.core.BoolValueCommandInput.classType())

    uiState.initValue(COVER_BIN_WALL_ID, DEFAULT_STATE.coverBinWallThickness, adsk.core.ValueCommandInput.classType())
    uiState.initValue(COVER_WALL_CLR_ID, DEFAULT_STATE.coverWallClearance, adsk.core.ValueCommandInput.classType())
    uiState.initValue(COVER_THICKNESS_ID, DEFAULT_STATE.coverThickness, adsk.core.ValueCommandInput.classType())
    uiState.initValue(COVER_PULL_RADIUS_ID, DEFAULT_STATE.coverPullRadius, adsk.core.ValueCommandInput.classType())
    uiState.initValue(COVER_PULL_SLOT_ID, DEFAULT_STATE.coverPullSlotWidth, adsk.core.ValueCommandInput.classType())
    uiState.initValue(COVER_PULL_PAIR_DIST_ID, DEFAULT_STATE.coverPullPairDistance, adsk.core.ValueCommandInput.classType())
    uiState.initValue(SHOW_PREVIEW_ID, False, adsk.core.BoolValueCommandInput.classType())
    pullTabsState = [dict(t) for t in defaultSettings.ACCESSORY['coverPullTabs']]

    recorded = configUtils.readJsonConfig(UI_INPUT_DEFAULTS_CONFIG_PATH)
    if recorded is not None and isinstance(recorded.get('static_ui'), dict):
        try:
            uiState.initValues(recorded['static_ui'])
        except Exception as err:
            futil.log(f'{CMD_NAME} Failed to restore default values: {err}')
        try:
            if isinstance(recorded.get('pull_tabs'), list):
                pullTabsState = [dict(t) for t in recorded['pull_tabs'] if isinstance(t, dict)]
        except Exception as err:
            futil.log(f'{CMD_NAME} Failed to restore pull tabs defaults: {err}')


def _saveUiDefaults():
    os.makedirs(CONFIG_FOLDER_PATH, exist_ok=True)
    ok = configUtils.dumpJsonConfig(UI_INPUT_DEFAULTS_CONFIG_PATH, {
        'static_ui': uiState.toDict(ignoreKeys=[SHOW_PREVIEW_ID, UPDATE_PREVIEW_ID]),
        'pull_tabs': pullTabsState,
    })
    futil.log(f'{CMD_NAME} Defaults save {"ok" if ok else "failed"}')


def _currentState() -> InputState:
    return InputState(
        baseWidth=uiState.getState(BASE_WIDTH_ID),
        baseLength=uiState.getState(BASE_LENGTH_ID),
        xyClearance=uiState.getState(XY_CLEARANCE_ID),
        widthUnits=int(uiState.getState(WIDTH_UNITS_ID)),
        lengthUnits=int(uiState.getState(LENGTH_UNITS_ID)),
        placement=uiState.getState(PLACEMENT_ID),
        accessoryType=uiState.getState(ACCESSORY_TYPE_ID),
        levelerBinWallThickness=uiState.getState(LEVELER_BIN_WALL_ID),
        levelerOutput=uiState.getState(LEVELER_OUTPUT_ID),
        levelerClearance=uiState.getState(LEVELER_CLEARANCE_ID),
        levelerShellThickness=uiState.getState(LEVELER_SHELL_ID),
        levelerSheetThickness=uiState.getState(LEVELER_SHEET_ID),
        levelerEdgeNotch=bool(uiState.getState(LEVELER_NOTCH_ID)),
        coverBinWallThickness=uiState.getState(COVER_BIN_WALL_ID),
        coverWallClearance=uiState.getState(COVER_WALL_CLR_ID),
        coverThickness=uiState.getState(COVER_THICKNESS_ID),
        coverPullRadius=uiState.getState(COVER_PULL_RADIUS_ID),
        coverPullSlotWidth=uiState.getState(COVER_PULL_SLOT_ID),
        coverPullPairDistance=uiState.getState(COVER_PULL_PAIR_DIST_ID),
        coverPullTabs=[dict(t) for t in pullTabsState],
    )


def _pullTabsPayload() -> dict:
    st = _currentState()
    wBin = st.widthUnits * st.baseWidth - 2.0 * st.xyClearance
    lBin = st.lengthUnits * st.baseLength - 2.0 * st.xyClearance
    rOut = const.BIN_CORNER_FILLET_RADIUS - st.xyClearance
    inset = st.coverBinWallThickness + st.coverWallClearance
    return {
        'n': st.widthUnits,
        'm': st.lengthUnits,
        'wCard': round(max(0.5, wBin - 2.0 * inset) * 10.0, 2),
        'lCard': round(max(0.5, lBin - 2.0 * inset) * 10.0, 2),
        'rCard': round(max(0.03, rOut - inset) * 10.0, 2),
        'pullR': round(max(0.15, st.coverPullRadius) * 10.0, 2),
        'slotW': round(max(0.02, st.coverPullSlotWidth) * 10.0, 2),
        'pairDist': round(max(0.2, st.coverPullPairDistance) * 10.0, 2),
        'tabs': [dict(t) for t in pullTabsState],
    }


def _updateVisibility(inputs: adsk.core.CommandInputs):
    isLeveler = uiState.getState(ACCESSORY_TYPE_ID) == ACCESSORY_TYPE_LEVELER
    lvGroup = inputs.itemById(LEVELER_GROUP)
    cvGroup = inputs.itemById(COVER_GROUP)
    if lvGroup:
        lvGroup.isVisible = isLeveler
    if cvGroup:
        cvGroup.isVisible = not isLeveler

    if isLeveler:
        outMode = uiState.getState(LEVELER_OUTPUT_ID)
        isSingle = int(uiState.getState(WIDTH_UNITS_ID)) * int(uiState.getState(LENGTH_UNITS_ID)) == 1
        notchIn = inputs.itemById(LEVELER_NOTCH_ID)
        if notchIn:
            notchIn.isEnabled = (outMode != LEVELER_OUTPUT_UNIFIED) and (not isSingle or outMode == LEVELER_OUTPUT_SHEET_ONLY)
        sheetIn = inputs.itemById(LEVELER_SHEET_ID)
        if sheetIn:
            sheetIn.isEnabled = (not isSingle) or (outMode == LEVELER_OUTPUT_SHEET_ONLY)
        shellIn = inputs.itemById(LEVELER_SHELL_ID)
        if shellIn:
            shellIn.isEnabled = (outMode != LEVELER_OUTPUT_SHEET_ONLY)


def _addDropDown(group, inputId: str, label: str, items: list[str], tooltip: str = ''):
    dd = group.children.addDropDownCommandInput(inputId, label, adsk.core.DropDownStyles.TextListDropDownStyle)
    current = uiState.getState(inputId)
    for item in items:
        dd.listItems.add(item, item == current)
    if tooltip:
        dd.tooltip = tooltip
    uiState.registerCommandInput(dd)
    return dd


def _addValue(group, inputId: str, label: str, units: str, minVal: float = 0.0, maxVal: float | None = None, tooltip: str = ''):
    val = group.children.addValueInput(inputId, label, units, adsk.core.ValueInput.createByReal(uiState.getState(inputId)))
    val.minimumValue = minVal
    val.isMinimumInclusive = True
    if maxVal is not None:
        val.maximumValue = maxVal
        val.isMaximumInclusive = True
    if tooltip:
        val.tooltip = tooltip
    uiState.registerCommandInput(val)
    return val


def start():
    futil.log(f'{CMD_NAME} Command Start Event')
    try:
        cmdDef = ui.commandDefinitions.itemById(CMD_ID)
        if not cmdDef:
            cmdDef = ui.commandDefinitions.addButtonDefinition(CMD_ID, CMD_NAME, CMD_DESCRIPTION, ICON_FOLDER)
            futil.add_handler(cmdDef.commandCreated, command_created)
            workspace = ui.workspaces.itemById(WORKSPACE_ID)
            panel = workspace.toolbarPanels.itemById(PANEL_ID)
            control = panel.controls.itemById(CMD_ID) or panel.controls.addCommand(cmdDef, COMMAND_BESIDE_ID, False)
            control.isPromoted = True
        _initUiState()
    except Exception:
        futil.log(f'{CMD_NAME} failed to start:\n{traceback.format_exc()}', adsk.core.LogLevels.ErrorLogLevel, force_console=True)


def stop():
    futil.log(f'{CMD_NAME} Command Stop Event')
    workspace = ui.workspaces.itemById(WORKSPACE_ID)
    panel = workspace.toolbarPanels.itemById(PANEL_ID)
    control = panel.controls.itemById(CMD_ID) if panel else None
    if control:
        control.deleteMe()
    cmdDef = ui.commandDefinitions.itemById(CMD_ID)
    if cmdDef:
        cmdDef.deleteMe()


def command_created(args: adsk.core.CommandCreatedEventArgs):
    global dialogInfo, previewOnce
    previewOnce = False
    dialogInfo = _infoText()
    cmd = args.command
    cmd.setDialogInitialSize(420, 560)
    inputs = cmd.commandInputs
    units = app.activeProduct.unitsManager.defaultLengthUnits

    infoGroup = inputs.addGroupCommandInput(INFO_GROUP, i18n.t('common.info'))
    infoGroup.isExpanded = uiState.getState(INFO_GROUP)
    uiState.registerCommandInput(infoGroup)
    addInfoPage(infoGroup.children, INFO_BROWSER)

    basicGroup = inputs.addGroupCommandInput(BASIC_SIZES_GROUP, i18n.t('bin.basic_sizes'))
    basicGroup.isExpanded = uiState.getState(BASIC_SIZES_GROUP)
    uiState.registerCommandInput(basicGroup)
    _addValue(basicGroup, BASE_WIDTH_ID, i18n.t('bin.base_width_unit_mm'), units, minVal=1.0)
    _addValue(basicGroup, BASE_LENGTH_ID, i18n.t('bin.base_length_unit_mm'), units, minVal=1.0)
    _addValue(basicGroup, XY_CLEARANCE_ID, i18n.t('common.bin_xy_clearance_mm'), units, minVal=0.0, maxVal=0.2)

    dimGroup = inputs.addGroupCommandInput(DIMENSIONS_GROUP, i18n.t('accessory.dimensions'))
    dimGroup.isExpanded = uiState.getState(DIMENSIONS_GROUP)
    uiState.registerCommandInput(dimGroup)
    wSpin = dimGroup.children.addIntegerSpinnerCommandInput(WIDTH_UNITS_ID, i18n.t('accessory.width_units'), 1, 20, 1, int(uiState.getState(WIDTH_UNITS_ID)))
    uiState.registerCommandInput(wSpin)
    lSpin = dimGroup.children.addIntegerSpinnerCommandInput(LENGTH_UNITS_ID, i18n.t('accessory.length_units'), 1, 20, 1, int(uiState.getState(LENGTH_UNITS_ID)))
    uiState.registerCommandInput(lSpin)
    _addDropDown(dimGroup, PLACEMENT_ID, i18n.t('bin.placement'), PLACEMENT_OPTIONS, i18n.t('bin.snaps_the_bin_to_the'))
    _addDropDown(dimGroup, ACCESSORY_TYPE_ID, i18n.t('accessory.type'), ACCESSORY_TYPES, i18n.t('accessory.type_tooltip'))

    # Mode 1: Shelled bin floor leveler
    lvGroup = inputs.addGroupCommandInput(LEVELER_GROUP, i18n.t('accessory.leveler_group'))
    lvGroup.isExpanded = uiState.getState(LEVELER_GROUP)
    uiState.registerCommandInput(lvGroup)
    _addDropDown(lvGroup, LEVELER_OUTPUT_ID, i18n.t('accessory.leveler_output'), LEVELER_OUTPUTS, i18n.t('accessory.leveler_output_tooltip'))
    _addValue(lvGroup, LEVELER_BIN_WALL_ID, i18n.t('accessory.leveler_bin_wall'), units, minVal=0.02, maxVal=0.5, tooltip=i18n.t('accessory.leveler_bin_wall_tooltip'))
    _addValue(lvGroup, LEVELER_CLEARANCE_ID, i18n.t('accessory.leveler_clearance'), units, minVal=0.0, maxVal=0.2, tooltip=i18n.t('accessory.leveler_clearance_tooltip'))
    _addValue(lvGroup, LEVELER_SHELL_ID, i18n.t('accessory.leveler_shell_thickness'), units, minVal=0.0, maxVal=0.5, tooltip=i18n.t('accessory.leveler_shell_thickness_tooltip'))
    _addValue(lvGroup, LEVELER_SHEET_ID, i18n.t('accessory.leveler_sheet_thickness'), units, minVal=0.02, maxVal=0.5, tooltip=i18n.t('accessory.leveler_sheet_thickness_tooltip'))
    notch = lvGroup.children.addBoolValueInput(LEVELER_NOTCH_ID, i18n.t('accessory.leveler_edge_notch'), True, '', bool(uiState.getState(LEVELER_NOTCH_ID)))
    notch.tooltip = i18n.t('accessory.leveler_edge_notch_tooltip')
    uiState.registerCommandInput(notch)

    # Mode 2: Divided bin drop-in cover
    cvGroup = inputs.addGroupCommandInput(COVER_GROUP, i18n.t('accessory.cover_group'))
    cvGroup.isExpanded = uiState.getState(COVER_GROUP)
    uiState.registerCommandInput(cvGroup)
    _addValue(cvGroup, COVER_BIN_WALL_ID, i18n.t('accessory.cover_bin_wall'), units, minVal=0.02, maxVal=0.5, tooltip=i18n.t('accessory.cover_bin_wall_tooltip'))
    _addValue(cvGroup, COVER_WALL_CLR_ID, i18n.t('accessory.cover_wall_clearance'), units, minVal=0.0, maxVal=0.3, tooltip=i18n.t('accessory.cover_wall_clearance_tooltip'))
    _addValue(cvGroup, COVER_THICKNESS_ID, i18n.t('accessory.cover_thickness'), units, minVal=0.02, maxVal=0.5, tooltip=i18n.t('accessory.cover_thickness_tooltip'))
    _addValue(cvGroup, COVER_PULL_RADIUS_ID, i18n.t('accessory.cover_pull_radius'), units, minVal=0.2, maxVal=2.0, tooltip=i18n.t('accessory.cover_pull_radius_tooltip'))
    _addValue(cvGroup, COVER_PULL_SLOT_ID, i18n.t('accessory.cover_pull_slot_width'), units, minVal=0.02, maxVal=0.3, tooltip=i18n.t('accessory.cover_pull_slot_width_tooltip'))
    _addValue(cvGroup, COVER_PULL_PAIR_DIST_ID, i18n.t('accessory.cover_pull_pair_distance'), units, minVal=0.2, maxVal=4.0, tooltip=i18n.t('accessory.cover_pull_pair_distance_tooltip'))
    tabsBrowser = cvGroup.children.addBrowserCommandInput(PULL_TABS_BROWSER_ID, i18n.t('accessory.cover_pull_tabs'), PULL_TABS_HTML_URL, 260, 260)
    tabsBrowser.isFullWidth = True

    # Changes group
    changesGroup = inputs.addGroupCommandInput(INPUT_CHANGES_GROUP, i18n.t('bin.changes'))
    changesGroup.isExpanded = uiState.getState(INPUT_CHANGES_GROUP)
    uiState.registerCommandInput(changesGroup)
    addDefaultsButtonRow(changesGroup.children, DEFAULTS_BROWSER)
    addButtonRow(changesGroup.children, CONFIG_BROWSER)

    # Preview group
    previewGroup = inputs.addGroupCommandInput(PREVIEW_GROUP, i18n.t('common.preview'))
    previewGroup.isExpanded = uiState.getState(PREVIEW_GROUP)
    uiState.registerCommandInput(previewGroup)
    sp = previewGroup.children.addBoolValueInput(SHOW_PREVIEW_ID, i18n.t('bin.show_auto_update_preview_slow'), True, '', bool(uiState.getState(SHOW_PREVIEW_ID)))
    uiState.registerCommandInput(sp)
    up = previewGroup.children.addBoolValueInput(UPDATE_PREVIEW_ID, i18n.t('bin.update_preview_once'), False, '', False)
    up.isFullWidth = True

    _updateVisibility(inputs)

    futil.add_handler(cmd.execute, command_execute, local_handlers=local_handlers)
    futil.add_handler(cmd.executePreview, command_preview, local_handlers=local_handlers)
    futil.add_handler(cmd.inputChanged, command_input_changed, local_handlers=local_handlers)
    futil.add_handler(cmd.incomingFromHTML, command_incoming_from_html, local_handlers=local_handlers)
    futil.add_handler(cmd.destroy, command_destroy, local_handlers=local_handlers)


def command_input_changed(args: adsk.core.InputChangedEventArgs):
    global previewOnce
    changed = args.input
    if changed.id == UPDATE_PREVIEW_ID:
        previewOnce = True
        return
    uiState.onInputUpdate(changed)
    inputs = args.inputs
    _updateVisibility(inputs)
    if changed.id in (
        WIDTH_UNITS_ID, LENGTH_UNITS_ID, BASE_WIDTH_ID, BASE_LENGTH_ID, XY_CLEARANCE_ID,
        COVER_BIN_WALL_ID, COVER_WALL_CLR_ID, COVER_PULL_RADIUS_ID, COVER_PULL_SLOT_ID, COVER_PULL_PAIR_DIST_ID,
        ACCESSORY_TYPE_ID,
    ):
        tabsBrowser = adsk.core.BrowserCommandInput.cast(inputs.itemById(PULL_TABS_BROWSER_ID))
        if tabsBrowser:
            browserPages.sendUpdate(tabsBrowser, _pullTabsPayload())


def _applyStateToInputs(state: InputState, inputs: adsk.core.CommandInputs):
    global pullTabsState
    pullTabsState = [dict(t) for t in (state.coverPullTabs or [])]
    mapping = {
        BASE_WIDTH_ID: state.baseWidth,
        BASE_LENGTH_ID: state.baseLength,
        XY_CLEARANCE_ID: state.xyClearance,
        WIDTH_UNITS_ID: state.widthUnits,
        LENGTH_UNITS_ID: state.lengthUnits,
        PLACEMENT_ID: state.placement,
        ACCESSORY_TYPE_ID: state.accessoryType,
        LEVELER_BIN_WALL_ID: state.levelerBinWallThickness,
        LEVELER_OUTPUT_ID: state.levelerOutput,
        LEVELER_CLEARANCE_ID: state.levelerClearance,
        LEVELER_SHELL_ID: state.levelerShellThickness,
        LEVELER_SHEET_ID: state.levelerSheetThickness,
        LEVELER_NOTCH_ID: state.levelerEdgeNotch,
        COVER_BIN_WALL_ID: state.coverBinWallThickness,
        COVER_WALL_CLR_ID: state.coverWallClearance,
        COVER_THICKNESS_ID: state.coverThickness,
        COVER_PULL_RADIUS_ID: state.coverPullRadius,
        COVER_PULL_SLOT_ID: state.coverPullSlotWidth,
        COVER_PULL_PAIR_DIST_ID: state.coverPullPairDistance,
    }
    for inputId, val in mapping.items():
        inp = inputs.itemById(inputId)
        if inp is None:
            continue
        if isinstance(inp, adsk.core.ValueCommandInput):
            inp.value = float(val)
        elif isinstance(inp, adsk.core.IntegerSpinnerCommandInput):
            inp.value = int(val)
        elif isinstance(inp, adsk.core.BoolValueCommandInput):
            inp.value = bool(val)
        elif isinstance(inp, adsk.core.DropDownCommandInput):
            for i in range(inp.listItems.count):
                li = inp.listItems.item(i)
                li.isSelected = (li.name == val)
        uiState.onInputUpdate(inp)
    _updateVisibility(inputs)
    tb = adsk.core.BrowserCommandInput.cast(inputs.itemById(PULL_TABS_BROWSER_ID))
    if tb:
        browserPages.sendUpdate(tb, _pullTabsPayload())


def _configChoices() -> dict[str, configJson.Choice]:
    return {
        'placement': configJson.Choice(PLACEMENT_OPTIONS, PLACEMENT_OPTIONS[0]),
        'accessoryType': configJson.Choice(ACCESSORY_TYPES, ACCESSORY_TYPE_LEVELER),
        'levelerOutput': configJson.Choice(LEVELER_OUTPUTS, LEVELER_OUTPUT_UNIFIED),
    }


def _configFileName() -> str:
    st = _currentState()
    kind = 'leveler' if st.accessoryType == ACCESSORY_TYPE_LEVELER else 'cover'
    return f'gridfinity-{kind}-{st.widthUnits}x{st.lengthUnits}'


def _configJsonText() -> str:
    return configJson.configText(
        configJson.GENERATOR_ACCESSORY,
        configJson.stateToJson(configJson.GENERATOR_ACCESSORY, _currentState()),
        tagUtils.getGeneratorVersion(),
    )


def command_incoming_from_html(args: adsk.core.HTMLEventArgs):
    global pullTabsState
    browser = args.browserCommandInput
    inputs = browser.parentCommand.commandInputs

    def onDefaults(action: str):
        if action == DEFAULTS_SAVE:
            _saveUiDefaults()
            return
        if action == DEFAULTS_FACTORY_RESET:
            configUtils.deleteConfigFile(UI_INPUT_DEFAULTS_CONFIG_PATH)
        _initUiState()
        uiState.forceUIRefresh()
        _updateVisibility(inputs)
        tb = adsk.core.BrowserCommandInput.cast(inputs.itemById(PULL_TABS_BROWSER_ID))
        if tb:
            browserPages.sendUpdate(tb, _pullTabsPayload())

    def onLoadConfig(text: str, fileName: str):
        loaded = configButtons.readConfig(
            text,
            f'Loaded "{fileName}"',
            configJson.GENERATOR_ACCESSORY,
            InputState,
            _currentState(),
            _configChoices(),
        )
        if loaded is not None:
            _applyStateToInputs(loaded, inputs)

    def onTabsUpdate(data):
        global pullTabsState
        if isinstance(data, list):
            cleaned = []
            for item in data:
                if isinstance(item, dict):
                    style = str(item.get('style', 'Right'))
                    if style not in PULL_STYLES:
                        style = 'Right'
                    cleaned.append({
                        'u': max(0.0, min(1.0, float(item.get('u', 0.5)))),
                        'v': max(0.0, min(1.0, float(item.get('v', 0.5)))),
                        'style': style,
                    })
            pullTabsState = cleaned
        return None

    if browser.id == INFO_BROWSER:
        handlers = infoPageHandlers(dialogInfo, browser)
    elif browser.id == DEFAULTS_BROWSER:
        handlers = defaultsButtonsHandlers(onDefaults)
    elif browser.id == CONFIG_BROWSER:
        handlers = configButtons.configButtonsHandlers(
            'accessory',
            _configJsonText,
            _configFileName,
            onLoad=onLoadConfig,
        )
    elif browser.id == PULL_TABS_BROWSER_ID:
        handlers = {
            browserPages.READY: lambda _: _pullTabsPayload(),
            'update_tabs': onTabsUpdate,
        }
    else:
        return
    browserPages.handleMessage(args, handlers)


def _runBuild(isPreview: bool):
    design = adsk.fusion.Design.cast(app.activeProduct)
    if design is None:
        return
    state = _currentState()
    buildAccessory(design, state)


def command_preview(args: adsk.core.CommandEventArgs):
    global previewOnce
    if not (uiState.getState(SHOW_PREVIEW_ID) or previewOnce):
        return
    previewOnce = False
    try:
        _runBuild(True)
    except Exception:
        futil.log(f'{CMD_NAME} preview failed:\n{traceback.format_exc()}', adsk.core.LogLevels.ErrorLogLevel, force_console=True)


def command_execute(args: adsk.core.CommandEventArgs):
    try:
        _runBuild(False)
    except Exception:
        ui.messageBox(f'{CMD_NAME}\n\n{traceback.format_exc()}', CMD_NAME)


def command_destroy(args: adsk.core.CommandEventArgs):
    global local_handlers
    local_handlers = []
