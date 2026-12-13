# 留一杯 · 桌角小酒馆

一只住在 Windows 桌面右下角的 Femme·Soule 桌宠。点一杯蜂蜜酒，让她陪你专注 25 分钟。忙完了，碰个杯，给今天盖个「搞定了」的章。放着不管，她偶尔也会沿着你的窗口散步。

**[下载 Windows x64 安装包](https://github.com/kkl-bot/Femme_Soule_on_Desktop/releases/latest/download/Femme-Soule-Desktop-Setup-x64.exe)**　·　[版本记录与校验值](https://github.com/kkl-bot/Femme_Soule_on_Desktop/releases)　·　[反馈问题](https://github.com/kkl-bot/Femme_Soule_on_Desktop/issues)

## 第一次开门

1. 下载并运行 `Femme-Soule-Desktop-Setup-x64.exe`。安装包已包含运行环境和美术资源，无需安装 Python。
2. 在开始菜单打开「留一杯」。酒桌固定在主屏右下角，任务栏托盘里会出现一个小酒杯。
3. 试着戳两下她的头，或者点桌上的沙漏，看看今天想喝什么。

已在 Windows 11 x64 上测试。程序可离线使用，不注册开机启动。更新或卸载前，请右键托盘酒杯，选择「退出留一杯」。卸载可从 Windows 的「设置 → 应用 → 已安装的应用」进入。

> **关于美术素材**
>
> 角色动画、酒瓶、桌面贴图等美术资源仅随安装版内置。源码仓库不含美术原文件、预览图或独立素材包。GitHub 自动生成的 `Source code` 压缩包只供查看和开发代码。美术权利归各自权利人所有，本项目不授予素材的独立使用或再分发许可。

## 在桌边能做什么

| 想做的事 | 操作 |
| --- | --- |
| 打个招呼 | 点她的头发、角或脸。半秒内连戳两下，立即换一个待机动作。 |
| 点一杯 | 点铃铛、上半身或桌上沙漏。在「常点」「试手气」「特调」之间切换。按 `Esc` 或 8 秒不选会收起酒单。 |
| 猜一杯 | 点桌上的酒杯。记住点数，洗杯后 15 秒内选一杯，点数低的赢。 |
| 藏到屏幕边缘 | 右键选「隐藏酒桌」，或左键点托盘酒杯。点边缘的手、袖子或空中的小杯即可回来。 |
| 出去逛逛 | 右键打开「离桌巡游」，选窗口上沿或屏幕下沿。点她、点空桌的杯子或选「叫她回来」都能召回。 |
| 调整大小 | 右键进入「整体大小」，在 75% 到 150% 之间按 5% 调节。酒桌位置固定，不支持拖动。 |

**找不到她了？** 展开任务栏的隐藏图标，左键点小酒杯。开启「整只穿透」后也能这样恢复交互。再运行一次程序会唤回已有实例。全屏应用在前台时，酒桌会自动避让。

### 今晚的酒单

| 酒单 | 编号 | 饮品 | 微醺变化 | 这一杯会发生什么 |
| --- | ---: | --- | ---: | --- |
| 常点 | 21 | 贝尔芬格蜂蜜酒 | +1 | 陪坐 25 分钟，可暂停或提前结束。到点亮一颗星，点星碰杯。 |
| 常点 | 17 | 阿斯莫德杏仁酒 | +1 | 举杯庆祝，选「搞定了」「撑过了」或「没理由」盖章。 |
| 常点 | 19 | 别西卜波本 | +5 | 看一眼今天的杯垫，确认打烊后收进托盘。下次开门可以取回。 |
| 试手气 | 16 | 玛门君度 | +5 | 想好 A、B 两个选项，让她抛硬币。正面选 A，反面选 B。 |
| 试手气 | 22 | 地狱生命之水 | +9 | 掷一颗六面骰，试试看摇出六点时她会怎么笑。 |
| 试手气 | 04 | 水 | −3 | 抽一张今晚的签。八张签抽完一轮再洗牌。 |
| 特调 | 18 | 利维坦阿夸维特 | +5 | 跟着星星吸气 3 秒、呼气 4 秒。 |
| 特调 | 20 | 撒旦伏特加 | +5 | 等杯子飞起来、按钮变粉再点「接住」，测测你的反应速度。 |
| 特调 | 15 | 路西法苦艾酒 | +1 | 点一下叫醒她，或等 6 秒让她多睡一会儿。 |
| 特调 | 23 | 阿斯塔龙舌兰 | ×2 | 倒数三秒一起比耶，定格 4 秒。全程不调用摄像头，也不截屏。 |

「试手气」和「特调」可以点「再来」，也可以按 `Esc` 或点「收杯」回到桌边。陪坐计时会保持原来的运行或暂停状态。编号和酒款参考 Wikily 的[成就图鉴](https://wikily.gg/zh-cn/drunken-goddess-reflux/achievements)与[饮品表](https://wikily.gg/zh-cn/drunken-goddess-reflux/drinks)。

### 猜杯和微醺

三杯分别是 10、30、60 点。她会从你留下的两杯里随机选一杯，第三杯不参与结算。她输了会举杯、喝酒，再从五段醉酒反应中选一段。她赢了会得意庆祝。选杯前取消或超时不计输赢，选定后可以提前收杯。只有她喝的那一杯会增加微醺值，分别加 1、5、9 点。

微醺值在 0 到 20 之间，每满 2 分钟减 1 点，隐藏、打烊和退出程序期间也计时。酒单和右键菜单都可以手动重置。回到已有的陪坐不会重复加点，波本在确认打烊后计入。

每个待机动作循环 2 分钟。换姿势时先按微醺值抽取系列，再从该系列里选动作。连续两轮不会重复，清醒时也有机会看到 C 类。

| 微醺值 | A 类 · 17 种 | B 类 · 3 种 | C 类 · 5 种 |
| --- | ---: | ---: | ---: |
| 低 · 0–4 | 70% | 25% | 5% |
| 中 · 5–9 | 5% | 70% | 25% |
| 高 · 10–20 | 5% | 25% | 70% |

### 藏起来，或去散步

- 「隐藏位置」可选四条屏幕边缘。挥手 `Standby_C05` 和抛杯 `Standby_C06` 专用于隐藏状态，每 2 分钟交替。隐藏期间陪坐继续计时。
- 连续待机 3 分钟后，每分钟有 20% 的机会自动巡游。可调至 10% 或关闭。窗口上方空间不足时会改走屏幕下沿，约 30 秒后回桌，冷却 10 分钟。
- 「减弱动态」会让角色保持静帧并关闭自动巡游。「打烊」会收进托盘，左键点托盘酒杯即可重新开门。

## 本地数据与隐私

偏好、微醺值、计时起点和一张待返还的杯垫保存在 `%LOCALAPPDATA%\LiuYiBei\settings.json`。确认打烊后才保存杯垫，下次开门展示一次。关闭「记住杯垫」会清空记录。未完成的猜杯和陪坐计时不会跨进程保存。卸载会保留这个设置文件。

巡游只检查窗口的位置、尺寸、类别、遮挡和显示状态。程序不读取其他窗口的标题或内容。快捷键只在自身窗口内生效。

## 从源码开发

开发环境为 Windows 11 x64、Python 3.13.7、PySide6 6.11.1。以下命令使用 PowerShell 7。

```powershell
git clone https://github.com/kkl-bot/Femme_Soule_on_Desktop.git
cd Femme_Soule_on_Desktop
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
```

没有美术素材时，测试会自动跳过需要本地图片或动画的用例，仍可验证点单、微醺、猜杯和巡游等逻辑。

```powershell
& $py -m unittest discover -s tests -v
```

### 本地资源约定

运行界面、完整测试或构建安装版前，需自行准备有使用权限的兼容素材。默认目录为项目根目录的 `assets/`，Git 会忽略此目录。启动时也可用 `--assets` 指向外部素材根目录。

| 相对路径 | 规格 |
| --- | --- |
| `Femme·Soule_GIF/` | 56 段 GIF，文件名与时长见 [动画清单](src/animations.py) 中的 `CLIP_MS` 和 `gif_filename` |
| `cup&liquor/cup.png` | 128 × 160 的酒杯 |
| `cup&liquor/Achievement_XX.png` | 编号 04 和 15–23 共 10 张酒瓶图，优先使用 `liquor/` 下的同名图 |
| `table/counter.png` | 352 × 80 的酒桌 |
| `fx/poof.png` | 1152 × 96 的横向烟雾序列帧 |

```powershell
& $py -m src.main
& $py -m unittest discover -s tests -v
```

<details>
<summary>代码结构、桌面验证与打包</summary>

| 位置 | 职责 |
| --- | --- |
| [main.py](src/main.py)、[session.py](src/session.py)、[tray.py](src/tray.py) | 启动、单实例、窗口切换与托盘 |
| [scene.py](src/scene.py)、[layout.py](src/layout.py)、[cards.py](src/cards.py)、[assets.py](src/assets.py) | 绘制、点击区域、缩放与 GIF 解码 |
| [behavior.py](src/behavior.py)、[drinks.py](src/drinks.py)、[buzz.py](src/buzz.py)、[round.py](src/round.py) | 待机、点单、微醺与猜杯 |
| [roam.py](src/roam.py)、[windows.py](src/windows.py) | 巡游路径、窗口跟随和回退 |
| [tests/](tests/)、[tools/](tools/) | 自动化测试、预览、原生窗口验证与打包 |

在未锁屏、无遮挡的 Windows 桌面运行 `tools/check_desktop.py` 和 `tools/check_host.py` 可检查原生窗口与鼠标命中。前者支持 `--surfaces-only`、`--motion-only`、`--edge-only` 和 `--drinks-only`。安装构建依赖后，`tools/preview.py` 和 `tools/preview_motion.py` 可在本地生成预览，输出目录不会提交到 Git。

先退出正在运行的目录版。安装 [NSIS 3](https://nsis.sourceforge.io/Download) 并将 `makensis.exe` 所在目录加入 PATH，或给安装包脚本传入 `-MakeNSIS` 路径。

```powershell
& $py -m pip install -r requirements-build.txt
pwsh -NoProfile -File .\tools\build.ps1 -Python $py
pwsh -NoProfile -File .\tools\installer.ps1 -Version 0.1.0
```

[PyInstaller 配置](tools/shot.spec) 只收集运行所需的动画和图片，封装成 Qt 资源包。目录版位于 `dist\留一杯\`，可用 `留一杯.exe --check` 检查动画解码和托盘启动。面向用户的安装程序输出到 `dist\Femme-Soule-Desktop-Setup-x64.exe`。发布时只将安装程序附到 GitHub Release，`assets/`、`reference/`、`output/`、`build/` 和 `dist/` 均留在本地。

</details>
