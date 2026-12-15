"""config.py - 所有图片路径、阈值和魔法数集中在这里。

改参数只需要改这一个文件：
  * 图片路径 -> 新增素材时只改这里
  * 模板阈值/去重距离 -> 调识别的松紧
  * 拖拽落点偏移 -> 调手感（这些值是按 2560x1600 实测出来的）
"""

import os

# ---------------------------------------------------------------- 目录
CODE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(CODE_DIR)
ICON_DIR = os.path.join(ROOT_DIR, "icon")
CN_DIR = os.path.join(ICON_DIR, "CN")   # 中文语言专用素材（_CN 结尾）

# ---------------------------------------------------------------- 图片路径
# 语言不敏感的素材直接放 icon；中文专用素材放 icon/CN
continue_image_path = os.path.join(CN_DIR, "continue_CN.png")
start_image_path = os.path.join(CN_DIR, "start_CN.png")
confirm_image_path = os.path.join(CN_DIR, "confirm_CN.png")
endturn_image_path = os.path.join(CN_DIR, "endturn_CN.png")
endturn2_image_path = os.path.join(CN_DIR, "endturn2_CN.png")
surrender_image_path = os.path.join(CN_DIR, "surrender_CN.png")
defeated_image_path = os.path.join(CN_DIR, "defeated_CN.png")
victory_image_path = os.path.join(CN_DIR, "victory_CN.png")
receive_image_path = os.path.join(CN_DIR, "receive_CN.png")
decline_image_path = os.path.join(CN_DIR, "decline_CN.png")

setting_image_path = os.path.join(ICON_DIR, "setting.png")
No_image_path = os.path.join(ICON_DIR, "No.png")
chat_image_path = os.path.join(ICON_DIR, "chat.png")
HQ_image_path = os.path.join(ICON_DIR, "HQ.png")
guard_image_path = os.path.join(ICON_DIR, "guard.png")
be_guard_image_path = os.path.join(ICON_DIR, "be_guard.png")
be_guard2_image_path = os.path.join(ICON_DIR, "be_guard_2.png")
veteran_image_path = os.path.join(ICON_DIR, "veteran.png")

# ---------------------------------------------------------------- 兵种（单位）模板
# 场上单位用"兵种图标"定位：一次匹配既得到卡片位置，也顺便识别出兵种。
# 同一张卡可能同时命中多个兵种模板（图标形状相近），所以按 UNIT_MIN_DIST
# 合并去重，分数最高的那个兵种胜出。
artillery_image_path = os.path.join(ICON_DIR, "artillery.png")
bomber_image_path = os.path.join(ICON_DIR, "bomber.png")
fighter_image_path = os.path.join(ICON_DIR, "fighter.png")
infantry_image_path = os.path.join(ICON_DIR, "infantry.png")
tank_image_path = os.path.join(ICON_DIR, "tank.png")

# (兵种名, 图片路径, 阈值)
UNIT_TYPES = [
    ("artillery", artillery_image_path, 0.85),
    ("bomber", bomber_image_path, 0.90),
    ("fighter", fighter_image_path, 0.90),
    ("infantry", infantry_image_path, 0.90),
    ("tank", tank_image_path, 0.88),
]
UNIT_MIN_DIST = 30          # 跨兵种合并去重距离（同一张卡只能算一个单位）
UNIT_SAME_TYPE_MIN_DIST = 12  # 同兵种内部去重（同一图标的多峰）

# ---------------------------------------------------------------- 各模板阈值
HQ_THRESHOLD = 0.7
HQ_MIN_DIST = 200
GUARD_THRESHOLD = 0.85
GUARD_MIN_DIST = 30
BE_GUARD_THRESHOLD = 0.85
BE_GUARD_MIN_DIST = 30
VETERAN_THRESHOLD = 0.9
VETERAN_MIN_DIST = 50

# "总部被守护"标记的多个变体（be_guard.png / be_guard_2.png 形状只差 1px）。
# 与 UNIT_TYPES、K_VARIANTS 同一套模式：全部都匹配，再按距离合并去重，
# 避免同一处标记被算两次。
BE_GUARD_VARIANTS = [
    (be_guard_image_path, BE_GUARD_THRESHOLD),
    (be_guard2_image_path, BE_GUARD_THRESHOLD),
]

# 手牌：找 K 字形，再取它左侧的底色判断这张牌付不付得起。
# k.png 与 k_2.png 是同一个标记的两种字形，两张都要比，但同一张牌只算一次。
k_image_path = os.path.join(ICON_DIR, "k.png")
k2_image_path = os.path.join(ICON_DIR, "k_2.png")
K_VARIANTS = [
    (k_image_path, 0.88),
    (k2_image_path, 0.88),
]
K_MIN_DIST = 20
K_MAIN_BGR = (56, 148, 208)     # 能出牌时的琥珀色（BGR）
K_COLOR_THRESHOLD = 50          # BGR 欧氏距离
K_LEFT_X_FROM = -12             # 采样线：相对 K 左边框向左的起点
K_LEFT_X_TO = -2                # 采样线：相对 K 左边框向右的终点（不含）
# 采样线横向长度 = K_LEFT_X_TO - K_LEFT_X_FROM（默认 6px），纵向 1px，
# 高度取 K 图标的中线。OSD 上会画成一条线，而不是一排准星。

# ---------------------------------------------------------------- 可行动判定
# KARDS 里费用徽章是橙色高亮 = 本回合没行动过且付得起行动费。
# 基准点从原来的"卡底边细条"换成"兵种图标的左上角"，采样线为
# 横向 SCAN_WIDTH、纵向 SCAN_LINE_H 像素
AVAILABLE_BGR = (45, 144, 212)      # 能行动时的橙色（BGR）
AVAILABLE_SIMILARITY = 0.9          # 颜色相似度门槛（1 = 完全一致）
AVAILABLE_MIN_PIXELS = 2            # 采样线上至少命中这么多像素
SCAN_OFFSET_Y = 105                 # 兵种图标顶边 向上 到费用徽章那条线的距离
SCAN_OFFSET_X = -38                   # 兵种图标左边 向右 的偏移
SCAN_WIDTH = 10                     # 采样线长度
SCAN_LINE_H = 1                     # 采样线高度

#是否忽略特定兵种
IGNORE_TYPE_ADVANCE_FRONTLINE = ["artillery", "bomber", "fighter"]  #这些兵种不上前线

# ---------------------------------------------------------------- 拖拽落点
# 手牌：从 K 字形处抓起，向上拖出牌区
HAND_DRAG_DX = -30
HAND_DRAG_DY = -120
HAND_X_OFFSET_A = 150               # 偶数次成功后的横向偏移增量
HAND_X_OFFSET_B = -180              # 奇数次
MAX_HAND_DRAWS = 2                  # 一回合最多出几张手牌

# 支援阵线 -> 前线：落点相对 setting 图标
SUPPORT_LINE_Y_MIN_OFFSET = 500     # 支援阵线 y 带（相对 setting_y）
SUPPORT_LINE_Y_MAX_OFFSET = 580
FRONTLINE_X_OFFSET = -550           # 前线落点（相对 setting 坐标）
FRONTLINE_Y_OFFSET = 300

# 攻击：落点相对敌方总部；抓取点相对兵种图标左上角
ENEMY_HQ_X_OFFSET = 50
ENEMY_HQ_Y_OFFSET = -60
ENEMY_CUTOFF_Y_OFFSET = 100         # 敌方总部下方这么多像素以内算敌方单位
UNIT_GRAB_X_OFFSET = 10             # 抓取点（相对兵种图标左上角）
UNIT_GRAB_Y_OFFSET = -20
GUARD_X_OFFSET = -55                # 攻击守护单位时的落点偏移
GUARD_Y_OFFSET = 50
GUARD_WINDOW_X_BEFORE = 180         # 守护单位搜索窗口（相对敌方总部 x）
GUARD_WINDOW_X_AFTER = 300
BE_GUARD_WINDOW_X_AFTER = 130       # "总部被守护"判定窗口
MAX_UNIT_ADVANCES = 8               # 一回合最多上几个单位
MAX_ATTACKS = 8                     # 一回合最多攻击几次

# ---------------------------------------------------------------- 时序
DRAG_DURATION = 0.2
POST_DRAG_SLEEP = 1.5               # 拖完等游戏结算
SETTLE_BEFORE_DRAG = 0.3
ARROW_PARK_DX = -580                # 点完结束回合把光标挪开，避免悬停高亮

# 结束回合：判定和点击必须用同一个阈值。
# 判定用 0.7、点击用 0.8 时，分数落在中间就会出现"认为可以行动、但点不动按钮"。
ENDTURN_THRESHOLD = 0.7
ENDTURN_CLICK_TRIES = 4             # 点几次
ENDTURN_CLICK_GAP = 1.5             # 每次重试间隔
ENDTURN_VERIFY_SLEEP = 2.0          # 点完先等这么久（让动画开始）
ENDTURN_CONFIRM_TIMEOUT = 3.0       # 再轮询这么久确认按钮消失
ENDTURN_CONFIRM_POLL = 0.4          # 轮询间隔

# 同一张牌被拒绝后会有 1~2px 抖动，用精确坐标去重会把它当成新目标反复拖。
SKIP_RADIUS = 30                    # 同一位置的判定半径（像素）

# 拖完把光标停到 setting 图标上，避免鼠标压住卡牌、或在牌上触发出牌悬停。
# 找不到 setting 时退到屏幕的这个相对位置（右侧空白处）。
PARK_CURSOR_AFTER_DRAG = True
PARK_X_RATIO = 0.96
PARK_Y_RATIO = 0.35

# ---------------------------------------------------------------- OSD（调试）
USE_OSD = True                      # False = 完全不创建叠加层
OSD_HOLD_SECONDS = 3.0              # 识别框在屏幕上保留的时长
OSD_FRAME_INTERVAL = 0.5            # osd_tester 每帧间隔
OSD_COLOR_AVAILABLE = "#00ff00"     # 可行动
OSD_COLOR_SCAN = "#33aaff"          # 采样线（能否行动）
OSD_COLOR_HIT = "#ff8800"           # 命中像素
OSD_COLOR_TARGET = "#ff00ff"        # 拖拽落点
OSD_COLOR_K_LINE = "#00e5ff"        # 手牌 K 旁的取色判定线
OSD_COLOR_OK = "#00ff00"            # 判定通过
OSD_COLOR_FAIL = "#888888"          # 判定不通过
OSD_COLOR_ANCHOR = "#ffcc00"        # 基准点（锚点）
OSD_COLOR_GRAB = "#ff00ff"          # 拖拽抓取点

# ---------------------------------------------------------------- 窗口裁剪
# True = 只截游戏窗口客户区：识别更快（像素少 4 倍以上），
#        极小模板也不会在桌面图标上误命中。
# 坐标约定：窗口裁剪时，vision 返回的是**窗口内相对坐标**，
#          鼠标动作前由 actions.to_screen_coords() 换算回屏幕坐标。
# 窗口几何只在 main.py 的关键节点重新查询（start / endturn / continue / confirm），
# 不是每帧都查，避免频繁调用 Win32。
CAPTURE_WINDOW_ONLY = True
WINDOW_TITLE = "kards"              # 窗口标题，大小写不敏感，支持前缀匹配

# ---------------------------------------------------------------- 其他
RECORD_PATH = os.path.join(ROOT_DIR, "record.txt")
