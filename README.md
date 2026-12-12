# autoKards

KARDS（1939 Games 二战卡牌游戏）自动挂机升级脚本。

在原项目 [Bulubr/autoKards](https://github.com/Bulubr/autoKards) 基础上改进：加入窗口区域截图、单位能否行动识别、按兵种定位场上单位，以及一套可视化调试工具， 基本使用[溜溜梅](https://en.wikipedia.org/wiki/Large_language_model)编写·。

>[!CAUTION]
>项目仍在早期开发中，若您需要一个开箱即用且含GUI的脚本，推荐:https://github.com/yumehanab1/OCR-Kards-Auto

---

## 简介

本脚本使用纯视觉识别，模拟鼠标点击与拖动，不读任何进程与内存。

- 需要游戏以 **720P 窗口模式**运行，窗口标题包含 `kards`
- 窗口必须不被遮挡
- 识别基于模板匹配（OpenCV），所有素材位于 `icon/`

>[!IMPORTANT]
>### 免责声明
>
>仅用于学习与个人研究。自动化操作可能违反游戏服务条款，存在封号风险，请自行承担后果，建议使用小号，低调使用。


**主要能力**：

| 能力 | 说明 |
|---|---|
| 对局推进 | 自动开始对局、等待确认、循环回合、结算后重开 |
| 出牌 | 识别手牌费用点数是否亮起，只拖出付得起的牌，从左到右 |
| 上前线 | 只移动「本回合还能行动」的单位，按兵种定位 |
| 攻击 | 优先攻击敌方总部；总部被守护时改为攻击守护单位 |
| 可行动判定 | 读取单位费用徽章的橙色高亮，区分「已行动」与「可行动」 |
| 光标托管 | 每次拖拽后把光标移开，避免悬停面板遮挡卡面 |
| 胜负记录 | 写入 `record.txt` |

---

## 快速开始

### 1. 准备游戏

- 游戏设置为**窗口模式**，客户区分辨率 `1280×720`
- 停在能看到「开始」按钮的界面（卡组选择页面）
- 确认窗口标题包含 `kards`

### 2. 安装 Python

需要 Python **3.10 或更高**。推荐用 conda 建独立环境，避免和系统 Python 冲突，若看不懂，自行咨询AI：

```bash
conda create -n main python=3.11
conda activate main
```

### 3. 安装依赖

```bash
cd autoKardsAFK
python -m pip install -r requirements.txt
```

验证是否装好：

```bash
python -c "import cv2, numpy, pyautogui; print(cv2.__version__, numpy.__version__)"
```

预期输出类似 `4.9.0 1.26.4`。

### 4. 确认能识别到游戏窗口

```bash
python code/osd_tester.py --windows
```

在列表里找到你的游戏窗口标题。如果标题不是以 `kards` 开头，修改 [code/config.py](code/config.py) 里的 `WINDOW_TITLE`。

### 5. 开跑

```bash
python code/main.py
```

或者双击根目录的 `start.bat`。

运行时保持游戏窗口**可见**（不被其它窗口完全遮挡）。日志会打印当前截图区域：

```
[actions] capture window client 1280x720 at (489,283)
[main] our turn
[hand] drag (500,900) -> (470,780)
```

### 6. 停止

在终端按 `Ctrl+C`。脚本没有常驻后台进程，关掉终端即完全退出。

---

## 调试工具

调试工具`osd_tester.py`可以在不启动主程序的情况下，进行屏幕画面识别。工具会把识别结果实时叠加显示在游戏画面上（全屏透明叠加层，鼠标可穿透）。适合在调整threshold, offset时使用。

```bash
python code/osd_tester.py                # 默认：单位 + 手牌 + 参数卡
python code/osd_tester.py --actionable   # 只看单位：锚点/偏移/采样线/抓取点
python code/osd_tester.py --hand         # 只看手牌：K 标记 + 取色判定线
python code/osd_tester.py --templates    # 全模板命中矩阵
python code/osd_tester.py --once         # 只检测一次并打印，不开叠加层
python code/osd_tester.py --windows      # 列出所有可见窗口标题
```

按 `ESC` , 或在终端按 `Ctrl+C`退出。

显示内容由文件顶部的开关控制，直接改 `True`/`False` 后重新运行即可：

```python
SHOW_UNITS          = True   # 场上单位：兵种框 / 锚点 / 偏移 / 采样线 / 抓取点
SHOW_HAND           = True   # 手牌：K 标记 + 取色判定线
SHOW_LEGEND         = True   # 左上角参数卡（当前所有 offset 的值）
SHOW_SCORE_PANEL    = True   # 匹配不到单位时显示各模板最高分
SHOW_TEMPLATES      = False  # 叠加所有模板命中框（很吵）
CAPTURE_WINDOW_ONLY = True   # 只截游戏窗口（False 退回全屏）
```

### 校准顺序

换了分辨率或改了素材后，按这个顺序调 [code/config.py](code/config.py)：

1. `--actionable` 看橙色的 `X5 Y-102` 点是否落在费用徽章上 → 调 `SCAN_X_OFFSET` / `SCAN_OFFSET_Y`
2. 看采样线是否整条在徽章内、`hits` 是否 ≥ 2 → 调 `SCAN_WIDTH`
3. 看洋红色 `grab` 点是否在卡片内部 → 调 `UNIT_GRAB_X_OFFSET` / `UNIT_GRAB_Y_OFFSET`
4. `--hand` 看青色判定线位置 → 调 `K_LEFT_X_FROM` / `K_LEFT_X_TO`
5. 漏识别兵种时 → 降低 `UNIT_TYPES` 里对应模板的阈值

---

## 项目结构

```
autoKardsAFK/
├── code/
│   ├── config.py       参数与图片路径（改参数只改这里）
│   ├── vision.py       识别：模板匹配、可行动判定、目标定位
│   ├── actions.py      动作：截图、移动、点击、拖拽
│   ├── window.py       找游戏窗口、取客户区坐标（ctypes，无需额外依赖）
│   ├── osd.py          调试叠加层
│   ├── osd_tester.py   调参台（可视化调试）
│   └── main.py         编排：回合流程、重试、胜负记录
├── icon/               模板素材
│   └── CN/             中文界面专用素材（*_CN.png）
├── requirements.txt
├── start.bat
└── record.txt          胜负记录（运行后自动生成）
```

依赖方向单向：`main → actions → vision → config`。`vision` 只在需要截图时延迟导入 `actions`，避免循环导入。

---

## 更新内容

### 窗口区域截图

只截游戏窗口客户区（`window.py`，纯 ctypes），识别面积减少约 4.4 倍。窗口几何只在关键节点重新测量（开始 / 确认 / 结束回合 / Continue），不是每帧查询。

### 兵种图标定位

场上单位改用兵种图标（`artillery` / `bomber` / `fighter` / `infantry` / `tank`）定位，一次匹配同时得到卡片位置和兵种；同一张卡命中多个兵种时取分数最高者。

### 可行动判定

读取单位费用徽章的橙色高亮（`BGR(69,167,222)`，相似度 90%），只拖动本回合还能行动的单位。以前会把已经行动过的灰徽章单位也拖一遍。

### 统一拖拽循环

三个动作（出牌 / 上前线 / 攻击）共用同一结构：

```
识别全屏 → 筛可拖动 → 无则结束 → 拖 x 最左边的一个 → 重复
```

每轮重新识别；同一位置最多尝试 2 次（半径 30px 去重，容忍卡牌抖动），连续失败自动跳过。

### 结束回合稳定性

判定与点击共用同一阈值（`ENDTURN_THRESHOLD`），点击前先把光标移出悬停区，点完轮询确认按钮真的消失，最多重试 4 次。修复了「认为可以行动、但一次都点不中按钮」导致回合无法结束的问题。

### 手牌变体合并

`k.png` 与 `k_2.png` 是同一标记的两种字形，两者都参与匹配，但同一张牌只计一次（按 `K_MIN_DIST` 合并）。

### 日志与命名

所有日志统一为英文 `[模块] 描述` 格式；函数命名为 snake_case 加动词前缀（`refresh_capture_region`、`find_actionable_units`、`click_end_turn`）。

### 模块拆分

原 `kards.py` 拆为 `main.py` / `vision.py` / `actions.py` / `config.py`，`detect.py` 改为 `osd_tester.py`。识别与动作分离，可以脱离完整对局单独调试。

---

## 已知限制

- 游戏窗口必须**可见**：截图走 `BitBlt`，被完全遮挡时截到的是遮挡物
- 游戏窗口移动后最多 1 秒内不跟随（主循环每秒检查一次窗口）
- 游戏窗口必须为1280*720分辨率
- 支援线上的单位目前也会被算作可攻击，拖到总部可能被游戏拒绝（消耗 2 次尝试后跳过）

---

## 致谢

- 原项目：[Bulubr/autoKards](https://github.com/Bulubr/autoKards)