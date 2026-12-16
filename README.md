<div align="center">

<img src="assets/app_icon.png" alt="微光点击 GlimmerClick" width="112" height="112" />

# 微光点击 · GlimmerClick

**轻盈优雅的 Windows 视觉识别自动点击与桌面自动化工具**

*专注「屏幕特征识别 + 动作编排」的精简版桌面自动化助手 · 提供完整版与极简版双形态*

<p>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-2563EB?style=flat-square&logo=windows" alt="Windows" />
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/UI-PySide6%20Fluent%20Acrylic-06B6D4?style=flat-square" alt="UI" />
  <img src="https://img.shields.io/badge/Vision-OpenCV%20%2B%20MSS-10B981?style=flat-square" alt="Vision" />
  <img src="https://img.shields.io/badge/License-MIT-64748B?style=flat-square" alt="License" />
</p>

[快速开始](#-快速开始) · [双版本对比](#-双版本对比) · [核心特性](#-核心特性) · [生成原生-exe](#-一键生成原生-exe) · [目录结构](#-项目结构)

</div>

---

## ✨ 简介

日常使用 Windows 软件时，经常会遇到周期性弹窗、确认提示、重复流程点击等繁琐操作。**微光点击（GlimmerClick）** 去掉了重型 RPA 的臃肿模块，专注于**极速区域找图 + 灵活条件触发 + 多步动作链**，同时提供 **完整版（高颜值毛玻璃桌面软件）** 与 **极简版（小巧纯白边角工具）** 两种形态，按需即开即用。

---

## 🔀 双版本对比

| 特性 | 💎 完整版 (`main.py`) | ⚡ 极简版 (`auto_clicker.py`) |
| :--- | :--- | :--- |
| **定位** | 精简版桌面自动化软件（类 PAD 体验） | 点开即用的单任务轻量小工具 |
| **视觉风格** | Win11 Fluent Design + 亚克力毛玻璃半透明（浅色/深色） | 316px 超小巧纯白圆角框，贴边不挡屏 |
| **监控规则** | 多规则同时监控，独立开关 / 复制 / 编辑 | 单规则极速配置，自动记忆上次设置 |
| **触发条件** | 多条件组合（支持「出现」与「未出现」反向条件） | 单特征图出现即触发 |
| **动作能力** | 多步动作链：点特征 / 点固定点 / 等待新元素 / 延时 / 自定义快捷键 | 自动点击特征中心 |
| **执行控制** | 限次执行 / 持续监控、防闪现时长、冷却支持设为 `0 秒` | 持续监控、滚轮微调间隔与冷却（支持 `0 秒`） |
| **日常体验** | **迷你悬浮模式**、系统托盘常驻、全局自定义热键、运行日志 | 窗口始终置顶、点完鼠标自动归位 |

---

## 🌟 核心特性

- **🖥️ 完美兼容多显示器与异构 DPI 缩放**
  - 为每块显示器独立创建全屏遮罩，彻底解决笔记本高分屏 + 外接显示器分辨率/缩放不同导致的框选截断或点偏问题。
  - 坐标采集与点击直接基于 Windows 物理像素，点击精准无偏移。
- **🧩 直观三步流，零学习门槛**
  - **第一步 · 监控区域**：先画出要盯着的窗口范围，下方条件与动作默认全部在此区域内识别。
  - **第二步 · 触发条件**：自由添加多条「出现 / 未出现」特征条件（例如：出现确认按钮且未出现加载图标），支持忽略颜色（灰度匹配）。
  - **第三步 · 触发后动作链**：自由编排点击特征中心、拾取固定坐标点、等待并点击新元素、等待延时、自定义录制键盘快捷键，并支持单步测试。
- **🪟 极致清爽的桌面质感**
  - 完整版采用 Win11 亚克力毛玻璃半透明背景与磨砂圆角卡片，支持一键切换**迷你悬浮小窗**（仅显示运行规则与已点击次数，几乎不遮挡工作区）。
  - 极简版仅 `316px` 宽，数字框支持鼠标滚轮直接微调，放在屏幕角落毫无存在感。
- **⚡ 轻量极速，纯本地离线**
  - 基于 `mss` 毫秒级截屏 + `OpenCV` 模板匹配 + Windows 原生 `SendInput` 键鼠指令，不联网、无广告、内存占用低。

---

## 🧭 工作流示意

```mermaid
flowchart LR
    A["1. 框选主监控区域"] --> B["2. 截取触发条件特征<br/>出现 / 未出现"]
    B --> C{"全部条件满足?<br/>可选持续满 N 秒"}
    C -- 否 --> B
    C -- 是 --> D["3. 按顺序执行动作链<br/>点特征 / 固定点 / 延时 / 快捷键"]
    D --> E["鼠标归位 & 冷却"]
    E --> B
```

---

## 🚀 快速开始

### 1. 环境准备

- **操作系统**：Windows 10 / Windows 11
- **Python**：3.10 及以上

```bash
git clone https://github.com/jmvbj/GlimmerClick.git
cd GlimmerClick
pip install -r requirements.txt
```

### 2. 启动软件

- **启动完整版**：直接双击 `启动自动点击器.bat`，或命令行运行：
  ```bash
  python main.py
  ```
- **启动极简版**：直接双击 `启动极简版.bat`，或命令行运行：
  ```bash
  python auto_clicker.py
  ```
- **目标软件以管理员权限运行时**：请双击 `管理员模式启动.bat` 提权启动，确保系统允许模拟点击。

---

## 📦 一键生成原生 `.exe`

仓库内置了无黑框原生启动器构建脚本，利用 Windows 自带的 .NET 编译器，**3 秒即可生成带高清图标、仅约 90KB、双击秒开的原生 `.exe`**（无需庞大的冻结打包）：

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

运行后将在当前目录自动生成：
- `微光点击.exe`（完整版日常启动）
- `微光点击_管理员版.exe`（自动请求 UAC 提权）
- `微光点击_极简版.exe`（极简小窗版）

可直接右键发送到桌面快捷方式或固定到任务栏。

---

## 📁 项目结构

```text
GlimmerClick/
├── main.py                  # 完整版程序入口
├── auto_clicker.py          # 极简版独立程序
├── app/
│   ├── models.py            # 规则、条件、动作数据模型与持久化
│   ├── engine.py            # 后台视觉匹配与动作链执行引擎
│   ├── win_input.py         # Windows 原生键鼠模拟、DPI 感知与全局热键
│   ├── overlay.py           # 多显示器独立全屏框选器与坐标拾取器
│   ├── key_recorder.py      # 自定义按键与组合快捷键录制控件
│   ├── ui_main.py           # 完整版毛玻璃主窗体、托盘与迷你悬浮小窗
│   └── ui_editor.py         # 三步式规则编辑器界面
├── assets/
│   ├── app_icon.png         # 高清应用图标 (512×512)
│   └── app_icon.ico         # Windows 多尺寸图标 (16~256px)
├── build_exe.ps1            # 一键编译原生无黑框 .exe 启动器
├── 启动自动点击器.bat
├── 管理员模式启动.bat
├── 启动极简版.bat
├── requirements.txt
└── LICENSE
```

---

<div align="center">

Made with ❤️ for smoother daily Windows workflows

</div>
