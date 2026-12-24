# Fusion Gridfinity Generator 优化记录

## 1. 项目与备份信息

| 项目 | 路径 / 详情 |
| --- | --- |
| 目标 Fusion 插件 | `D:\workspace\models\gridfinity\FusionGridfinityGenerator`（当前基准上游 commit：`933bacf`，已从旧版 `8a113b9` 同步 `156` 个新提交） |
| 个人 Fork 远端（`origin`） | `https://github.com/mxy161610207/FusionGridfinityGenerator.git` |
| 原开源上游远端（`upstream`） | `https://github.com/Le0Michine/FusionGridfinityGenerator.git` |
| 参考 OpenSCAD 插件 | `D:\workspace\models\gridfinity\gridfinity_extended_openscad` |
| 旧版全量备份路径 | ~~`D:\workspace\models\gridfinity\FusionGridfinityGenerator_backup_20261223`~~（已于 2026-12-23 删除，历史版本已通过 Git + `upstream` 完整托管） |

---

## 2. 已知现有 Bug 记录

以下问题最初发现于旧版 `8a113b9` 的 `commands/commandCreateBin/entry.py`：

| # | 原位置 | 问题描述 | 影响范围 | 状态 |
| --- | --- | --- | --- | --- |
| 1 | `L337` | `update_actual_compartment_unit_dimensions()` 中 `xyClearance` 误取 `BIN_WITH_LIP_INPUT_ID` 布尔值（`True`/`False` 当作 `1.0`/`0.0` cm） | 对话框内显示的 `Grid cell width / length` 严重不准确 | 上游已修复（随 `933bacf` 同步） |
| 2 | `L350–351`、`L357` | `update_actual_bin_dimensions()` 硬编码了 `const.BIN_XY_CLEARANCE` 且宽度 tooltip 误写为 `"Total bin height"` | 对话框内实际总尺寸不随自定义间隙变化，提示文本有误 | 上游已修复（随 `933bacf` 同步） |
| 3 | `previewGroup` 注册处 | `command_created()` 创建 `previewGroup` 后误重复注册了 `userChangesGroup`，漏注册 `previewGroup` | `previewGroup` 的展开/折叠状态无法正确保存与恢复 | 已在本 Fork 修复（2026-12-23） |
| 4 | `L75` / `L78`、`L187–188` | `BIN_WIDTH_INPUT_ID` 重复定义；`initValue(BIN_SCREW_DIAMETER_INPUT, ...)` 重复调用 | 代码冗余，无直接功能阻断 | 上游已修复（随 `933bacf` 同步） |

---

## 3. 优化需求规划（Backlog）

### P0 核心：移植 OpenSCAD `Sliding Lid`（滑盖）系统（✅ 已定稿 v1.1.14，2026-12-24）

- **新增模块**：
  - `lib/gridfinityUtils/binSlidingLidGeneratorInput.py`
  - `lib/gridfinityUtils/binSlidingLidGenerator.py`
- **集成范围**：已完整接入 `defaultSettings.py`、`inputState.py`、`configJson.py`（向后兼容旧配置/旧标签）、`lib/translations/en.py`、`binBuilder.py`、`commands/commandCreateBin/entry.py`（`Sliding lid` 折叠分组）及 `README.md` 英文参数参考表。
- **已支持能力（v1.1.14 最终参数）**：
  - **2 种前端侧唇收口样式（`Side lip end style`）**：`Rounded`（平滑圆弧收口，默认）、`Chamfer`（可配置 `45°–90°` `Chamfer angle`，默认 `90°`；独立支持 `Full-height chamfer` 一刀直斜；可选 `Lip on lid` 将前唇集成到滑盖并配置 `Lip seam gap`，默认 `0.20 mm`）。
  - **4 种输出模式（`Output`）**：`Bin and lid (closed)`、`Bin and lid (side by side)`（自动并排落平于打印底面）、`Bin only`、`Lid only`。
  - **3 种推拉样式（`Lid pull style`）**：`None`、`Finger recess`（前端手指推槽）、`Center round recess`（`Ø15 mm × 1.2 mm` 居中盲圆凹槽，内底 `R0.6 mm` 圆角、上口 `0.20 mm` `45°` 倒角防硌手）。
  - **全套尺寸与公差参数**：`Lid drop offset`（默认 `0.0 mm` = 内置最小堆叠净空 `0.80 mm` + 增量）、`Lid thickness`（`0` = `2 × wall`）/ `Min wall thickness`（`0` = `max(0.90 mm, 0.75 × wall)`）/ `Min support ledge`（`0` = `0.5 × lid thickness`）、`Track clearance`（默认 `0.20 mm`，PETG 实测顺滑）、`Front support shelf` 开关 + `Front support width`（默认 `3.50 mm`，`60°` 免支撑防下沉斜坡）、`Detent nubs` 开关（固定 `0.50 mm`）。
  - **盖面镂空窗（`Lid window`）**：默认 `20 × 20 mm`、`0` 自动比例、支持圆角与 X/Y 偏移（安全钳位在顶面平面区域内）。
  - **堆叠唇兼容性与对象命名**：同时支持 `Light` 与 `Full` 堆叠唇齐平无缝过渡；开启滑盖时盒体/组件命名为 `Gridfinity sliding-lid-bin <L>x<W>x<H>`，滑盖命名为 `Gridfinity sliding-lid <L>x<W>`。
  - **联动保护**：开启滑盖时自动压低隔板与标签台（确保不碰撞滑盖与支撑条）、自动避让壁面折痕；关闭滑盖时对原有普通盒子零影响。
- **待后续评估（v2 候选）**：盖面凹刻文字（`sliding_lid_text`）。

### 候选扩展（待确认）

- 隔板高度让位（`chamber_wall_headroom`，便于配合滑盖或堆叠）
- 底座仅四角磁铁/螺丝孔选项（省料省打印时间）
- 侧壁指抠缺口（`wallcutout`）
- 独立的 `Gridfinity lid` 命令（与集成在 `Gridfinity bin` 内二选一或共存）
- 半格底脚（`sub_pitch`）、纯平底（`flat_base`）、高效省料底（`efficient_floor`）
- 蜂窝/网格镂空壁（`wallpattern`）及多种卡扣标签样式（Pred / Cullenect / gflabel）

---

## 4. 优化变更日志

| 日期 | 变更内容 | 备注 |
| --- | --- | --- |
| 2026-12-23 | 完成 Fusion 与 OpenSCAD 两仓库目录及核心源码调研；创建旧版全量备份（148 文件）；新建本优化记录文档 | 基准 `8a113b9` |
| 2026-12-23 | 在旧版 `8a113b9` 上试修 4 处 UI/冗余 Bug，并完成修复前后 `Gridfinity bin 1x2x3` STEP B-Rep 对比校验（几何零差异） | 随后发现本地仓库落后上游 156 个提交 |
| 2026-12-23 | 配置 `upstream` 与个人 Fork `origin`；将本地 `master` 对齐至最新上游 `933bacf`（含 Stacking Lip Light/Full、Trim lip top、Fold long walls 等全部新特性）；在最新版上补修 Bug 3（`previewGroup` 注册）并推送到个人 Fork | 通过 Fusion 内置 Python 只读加载验证 |
| 2026-12-23 | 完整实现 Fusion 原生 **Sliding Lid（滑盖）** 系统（含 4 种前端侧唇收口样式 `Rounded / Square / Chamfer 45° / Lip on lid`、4 种输出模式、手指推槽、限位卡扣与盖面镂空槽）；通过 `app.scripts` 原生热重载并完成零回归验证及 `131slide-lid`（`1×3×6U`）全套 3D 干涉（`0.0 mm³`）与多视角渲染核验 | 已提交并推送至个人 Fork |
| 2026-12-23 | **Sliding Lid v1.1**：新增 **`Side lip angle`**（`slidingLidLipAngle`，`45°~90°`，默认 `60°`，降低 `Lip on lid` 打印悬垂并支持 `90°` 零悬垂垂直切面）；将 **`Lid lip clearance`** 默认值从 `0.1 mm` 调为 `0.2 mm`；新增 **`Front support shelf`**（`slidingLidFrontSupportWidth`，默认 `3.5 mm`、`60°` 免支撑防下沉斜坡，`0` 关闭） | 已提交并推送至个人 Fork |
| 2026-12-23 | **Sliding Lid v1.1.1（拼缝悬垂修复）**：消除 `Lip on lid` 在 `lidTopZ` 处的水平错台（盒体与滑盖前唇均拉齐至连续立面，`upperStraightToZ` 去除 `+0.05` 过切），彻底消除滑盖 `0.4 mm` 水平悬垂台阶 | 已提交并推送至个人 Fork |
| 2026-12-23 | **Sliding Lid v1.1.2（盖面镂空居中修正 + 滑轨外壁加厚）**：默认镂空尺寸调整为居中 **`20 × 20 mm`**，修正 `Lip on lid` Y 轴居中基准（`lidVisualMinY = 0.0`）；`effectiveMinWall` 默认值由 `0.5×wall (0.60 mm)` 提升为 **`max(0.90 mm, 0.75×wall)`**，消除 `0.4 mm` 喷嘴打印单圈滑轨外壁的外凸纹路 | 已提交并推送至个人 Fork |
| 2026-12-23 | **Sliding Lid v1.1.3（居中圆凹槽推拉样式）**：`Lid pull style` 下拉项新增 **`Center round recess`**（`PULL_STYLE_CENTER_ROUND`），在滑盖视觉中心切出不穿透盲圆凹槽（默认 `Ø15.0 mm × 1.2 mm` 深，小尺寸自动钳位；内底 `R0.6 mm` 圆角过渡，上口保持利落 `90°` 直边） | 已提交并推送至个人 Fork |
| 2026-12-23 | **Sliding Lid v1.1.4（对象命名规范）**：开启滑盖时盒体/组件/时间轴组统一命名为 `Gridfinity sliding-lid-bin <L>x<W>x<H>`；滑盖实体命名为 `Gridfinity sliding-lid <L>x<W>`（仅包含 XY 尺寸，不带高度 Z）；仅生成滑盖时组件与时间轴组同用滑盖名；非滑盖盒命名保持不变 | 已提交并推送至个人 Fork |
| 2026-12-24 | **Sliding Lid v1.1.5（Full 堆叠唇与连续 45° 燕尾顶槽修复）**：`grooveCutter` 上部改为连续 45° 内收斜顶（`upperTaperToZ=topZ`，对齐 OpenSCAD `limitHeight=false`），消除滑轨上方垂直台阶与凹口；UI 中勾选开启滑盖时自动将 `Lip type` 切换为 `Full` | 已提交并推送至个人 Fork |
| 2026-12-24 | **Sliding Lid v1.1.6（默认滑动间隙收紧）**：`slidingLidClearance` 默认值由 `0.40 mm` 调整为 **`0.15 mm`**（UI 仍保留 `Sliding clearance` 可自由调节），配合 `0.50 mm` 限位卡扣形成单边 `0.35 mm` 有效过盈，提升推拉阻尼与合盖限位手感 | 已提交并推送至个人 Fork |
| 2026-12-24 | **Sliding Lid v1.1.7（参数精简重组）**：`Add sliding lid track` 改名为 **`Sliding lid track`**；`Side lip end style` 去重精简为 **`Rounded` / `Chamfer`**（移除 `Square` / `Chamfer 45°` / `Lip on lid` 重复项）；新增独立 **`Chamfer angle`**（`45°–90°`）与 **`Lip on lid`** 复选框（均紧跟其下且仅在选择 `Chamfer` 时启用，且 `Lid lip clearance` 仅在 `Chamfer + Lip on lid` 时启用） | 已提交并推送至个人 Fork |
| 2026-12-24 | **Sliding Lid v1.1.8（一刀直斜选项与标签调整）**：新增 **`Full-height chamfer`** 复选框（仅 `Chamfer + Lip on lid` 下启用，勾选后从 `zpoint` 到唇顶一刀直线斜切，不勾选保留下竖上斜两段）；将 **`Chamfer angle`** 移至复选框之后；`Add lid cutout slot` 改名为 **`Lid window`** | 已提交并推送至个人 Fork |
| 2026-12-24 | **Sliding Lid v1.1.9（参数命名与开关语义统一）**：`Lid lip clearance` 改名为 **`Lip seam gap`**（仅 `Chamfer + Lip on lid` 启用）；`Sliding clearance` 改名为 **`Track clearance`**；`Front support shelf` 拆为复选框 + **`Front support width`**；`Detent nub size` 简化为 **`Detent nubs`** 复选框（默认 `0.50 mm`） | 已提交并推送至个人 Fork |
| 2026-12-24 | **Sliding Lid v1.1.10（Chamfer 子项顺序与默认角优化）**：顺序调整为 **`Lip on lid` → `Lip seam gap` → `Chamfer angle`（默认 `90°`）→ `Full-height chamfer`（默认关闭）**，按使用发现路径逐层展开 | 已提交并推送至个人 Fork |
| 2026-12-24 | **Sliding Lid v1.1.11（Light 唇内壁齐平修复）**：开启滑盖且支撑壁宽达 `Light` 唇内壁时关闭 `Light` 唇底倒角切口（消除 `topZ` 上方 V 型缺口），同时在 `createSlidingLidSupport` 中将 `zpoint` 以上内壁修平至与 `Light` 唇齐平（`1.90 mm`），彻底消除水平断层（下部托条及 `Full` 唇均不受影响） | 已提交并推送至个人 Fork |
| 2026-12-24 | **Sliding Lid v1.1.12（参数解耦）**：`Full-height chamfer` 不再绑定 `Lip on lid`（只要 `Side lip end style = Chamfer` 即启用并统一生效）；因 `Light` 唇断层已修复，取消勾选滑盖时强制切为 `Full` 唇 | 已提交并推送至个人 Fork |
| 2026-12-24 | **Sliding Lid v1.1.13（PETG 实测默认间隙定稿）**：经 `1×1×3U` PETG 实测验证，`Track clearance`（`slidingLidClearance`）默认值由 `0.15 mm` 调整为 **`0.20 mm`**，直轨顺滑且过 `0.50 mm` 限位卡扣手感刚好 | 已提交并推送至个人 Fork |
| 2026-12-24 | **Sliding Lid v1.1.14（盖子下沉距离增量设计）**：内置最小堆叠净空 `SLIDING_LID_BASE_HEADROOM = 0.80 mm`（原 `1.60 mm` 缝隙过大）；UI 原 `Headroom` 改为 **`Lid drop offset`**（默认 `0.0 mm` = 实际 `0.80 mm`，输入 `1.0 mm` = 实际 `1.80 mm`） | 已提交并推送至个人 Fork |
| 2026-12-24 | **Sliding Lid v1.1.15（居中圆凹槽上口倒斜角）**：`Center round recess` 上口圆边新增 `0.20 mm × 45°` 等距倒角（`Ø15.0 → Ø15.4 mm`，按 `(recessDepth - rBottom) × 0.65` 安全钳位），消除指尖刮手硌手感 | 已整理合并并推送至个人 Fork |

> **分支整理说明（2026-12-24）**：个人 Fork `master` 已基于上游 `933bacf` 整理为 2 个干净的 Patch 提交（`fix: register previewGroup in bin dialog state` 与 `feat: add native sliding lid support for hollow and shelled bins`），并补齐 `documentation/wiki/Bin-generator-options.md` 全量 `# Sliding lid` 章节（`wikiPages.py check` 0 遗漏）。
