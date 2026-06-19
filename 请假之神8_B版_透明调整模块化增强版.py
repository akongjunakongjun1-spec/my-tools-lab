# leave_god_macro_b.py
# 请假之神 8.0 B版：模块化编排 + 透明调整增强版
#
# 核心思想：
# - 一个步骤 Step 不再只是“一个坐标 + 一个动作”
# - 一个步骤 Step = 一个锚点坐标 + 多个子动作 Operations
#
# 例子：
# 步骤1：移动到输入框中心
#   1. 左键点击
#   2. 等待 0.2 秒
#   3. Ctrl+A
#   4. 粘贴文字
#   5. Tab
#   6. 等待 0.5 秒
#
# 取消方式：
# - 按 Esc
# - 鼠标移动到屏幕左上角
#
# 说明：
# - 使用 Windows API：GetCursorPos / SetCursorPos / SendInput / Clipboard
# - 比 pyautogui 更底层，不额外依赖第三方库
# - 仍然无法保证 UAC 安全桌面、锁屏、登录界面、反作弊游戏、安全控件等特殊场景

import ctypes
import copy
import json
import os
import sys
import time
from pathlib import Path
from ctypes import wintypes


# =========================
# 用户可调参数
# =========================

AUTO_ELEVATE = True

DEFAULT_WAIT_AFTER_STEP = 3.0
DEFAULT_CLICK_COUNT = 1
DEFAULT_VERTICAL_WHEEL_STEPS = -5
DEFAULT_HORIZONTAL_WHEEL_STEPS = 5
DEFAULT_WAIT_SECONDS = 0.2
DEFAULT_TEXT_BEFORE_WAIT = 0.2
DEFAULT_TEXT_AFTER_WAIT = 0.2

AFTER_MOVE_DELAY = 0.08
INNER_CLICK_INTERVAL = 0.10
COUNTDOWN_PRINT_INTERVAL = 1.0
FAILSAFE_CORNER_PIXELS = 5
WHEEL_DELTA = 120

SCRIPT_DIR = Path(__file__).resolve().parent
# 兼容旧版：如果你以前只用过一个默认模板，它仍然会从这里找。
DEFAULT_TEMPLATE_PATH = SCRIPT_DIR / "leave_god_macro_loop_template.json"
# 新版：把多个模板统一放进模板库，并记录“上次使用的模板”。
TEMPLATE_DIR = SCRIPT_DIR / "leave_god_macro_templates"
TEMPLATE_SETTINGS_PATH = SCRIPT_DIR / "leave_god_macro_settings.json"
MAX_TEMPLATE_LIST_COUNT = 30
DEFAULT_MULTILINE_END_MARKER = "END"


# =========================
# Windows API 定义
# =========================

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x01000

KEYEVENTF_KEYUP = 0x0002

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21  # PageUp
VK_NEXT = 0x22   # PageDown
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_DELETE = 0x2E
VK_F6 = 0x75
VK_F7 = 0x76
VK_F8 = 0x77
VK_F9 = 0x78

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

VK_NAME_MAP = {
    "BACKSPACE": VK_BACK,
    "BACK": VK_BACK,
    "TAB": VK_TAB,
    "ENTER": VK_RETURN,
    "RETURN": VK_RETURN,
    "SHIFT": VK_SHIFT,
    "CTRL": VK_CONTROL,
    "CONTROL": VK_CONTROL,
    "ALT": VK_MENU,
    "ESC": VK_ESCAPE,
    "ESCAPE": VK_ESCAPE,
    "SPACE": VK_SPACE,
    "PAGEUP": VK_PRIOR,
    "PGUP": VK_PRIOR,
    "PAGEDOWN": VK_NEXT,
    "PGDN": VK_NEXT,
    "END": VK_END,
    "HOME": VK_HOME,
    "LEFT": VK_LEFT,
    "UP": VK_UP,
    "RIGHT": VK_RIGHT,
    "DOWN": VK_DOWN,
    "DELETE": VK_DELETE,
    "DEL": VK_DELETE,
    "F1": 0x70,
    "F2": 0x71,
    "F3": 0x72,
    "F4": 0x73,
    "F5": 0x74,
    "F6": 0x75,
    "F7": 0x76,
    "F8": 0x77,
    "F9": 0x78,
    "F10": 0x79,
    "F11": 0x7A,
    "F12": 0x7B,
}

for i in range(10):
    VK_NAME_MAP[str(i)] = 0x30 + i
for i, ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    VK_NAME_MAP[ch] = 0x41 + i


if ctypes.sizeof(ctypes.c_void_p) == 8:
    ULONG_PTR = ctypes.c_ulonglong
else:
    ULONG_PTR = ctypes.c_ulong


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", INPUT_UNION),
    ]


class POINT(ctypes.Structure):
    _fields_ = [
        ("x", wintypes.LONG),
        ("y", wintypes.LONG),
    ]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT

user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.GetCursorPos.restype = wintypes.BOOL

user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL

user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short

shell32.IsUserAnAdmin.argtypes = []
shell32.IsUserAnAdmin.restype = wintypes.BOOL

user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE

kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = wintypes.LPVOID
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalSize.restype = ctypes.c_size_t


# =========================
# 基础工具函数
# =========================

def is_admin():
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin():
    script = os.path.abspath(sys.argv[0])
    params = " ".join([f'"{arg}"' for arg in sys.argv[1:]])

    if "--elevated" not in sys.argv:
        params = params + ' "--elevated"'

    result = shell32.ShellExecuteW(None, "runas", sys.executable, f'"{script}" {params}', None, 1)

    if result <= 32:
        print("请求管理员权限失败。错误码：", result)
        print("可以右键 PowerShell / Windows Terminal，选择“以管理员身份运行”，再运行脚本。")
        input("按回车退出...")
        sys.exit(1)

    sys.exit(0)


def get_cursor_position():
    pt = POINT()
    if not user32.GetCursorPos(ctypes.byref(pt)):
        err = ctypes.get_last_error()
        raise ctypes.WinError(err)
    return pt.x, pt.y


def set_cursor_position(x, y):
    if not user32.SetCursorPos(int(x), int(y)):
        err = ctypes.get_last_error()
        raise ctypes.WinError(err)


def is_key_down(vk_code):
    return bool(user32.GetAsyncKeyState(vk_code) & 0x8000)


def wait_key_release(vk_code):
    while is_key_down(vk_code):
        time.sleep(0.03)


def check_cancel():
    if is_key_down(VK_ESCAPE):
        print("检测到 Esc，已取消。")
        sys.exit(0)

    x, y = get_cursor_position()
    if x <= FAILSAFE_CORNER_PIXELS and y <= FAILSAFE_CORNER_PIXELS:
        print("检测到鼠标在左上角安全区，已取消。")
        sys.exit(0)


def ask_float(prompt, default_value):
    raw = input(prompt).strip()
    if raw == "":
        return float(default_value)
    try:
        return float(raw)
    except ValueError:
        print("输入不合法，请输入数字。")
        sys.exit(1)


def ask_int(prompt, default_value):
    raw = input(prompt).strip()
    if raw == "":
        return int(default_value)
    try:
        return int(raw)
    except ValueError:
        print("输入不合法，请输入整数。")
        sys.exit(1)


def ask_yes_no(prompt, default=False):
    default_text = "Y/n" if default else "y/N"
    raw = input(f"{prompt}（{default_text}）：").strip().lower()
    if raw == "":
        return default
    if raw in ["y", "yes", "1", "是", "对", "好"]:
        return True
    if raw in ["n", "no", "0", "否", "不"]:
        return False
    print("输入不对，请输入 y 或 n。")
    sys.exit(1)


def pause_with_cancel(seconds):
    if seconds <= 0:
        return
    start = time.perf_counter()
    end = start + seconds
    while time.perf_counter() < end:
        check_cancel()
        time.sleep(0.03)


def ask_choice(prompt, valid_choices, default=None):
    valid_choices = [str(choice) for choice in valid_choices]
    default = str(default) if default is not None else None
    while True:
        suffix = f"，直接回车默认 {default}" if default is not None else ""
        raw = input(f"{prompt}{suffix}：").strip()
        if raw == "" and default is not None:
            return default
        if raw in valid_choices:
            return raw
        print("输入不对，可选：" + " / ".join(valid_choices))


def preview_text_for_console(text, limit=240):
    text = text or ""
    preview = text.replace("\r\n", "\n").replace("\r", "\n")
    if len(preview) > limit:
        preview = preview[:limit] + "..."
    return preview


def confirm_text_content(text, title="文字"):  # 给固定文字录入用，防止粘错/少粘。
    print()
    print(f"【{title}预览】共 {len(text)} 个字符，{text.count(chr(10)) + 1 if text else 0} 行")
    print("-" * 50)
    print(preview_text_for_console(text))
    print("-" * 50)
    return ask_yes_no("确认使用这段文字吗", default=True)


def read_multiline_text(title="多行文字", end_marker=None, ask_marker=True, confirm=True):
    """
    从控制台读取多行文字。
    - 默认使用 END 作为结束标记，仍兼容旧习惯：单独一行 . 也会结束。
    - 允许空行，适合粘贴完整段落。
    - confirm=True 时会显示预览，输错可以重来。
    """
    while True:
        print()
        print(f"请输入【{title}】。可以直接把整段文字粘进这个黑色窗口。")
        marker = end_marker or DEFAULT_MULTILINE_END_MARKER
        if ask_marker:
            raw_marker = input(f"结束标记直接回车默认 {marker!r}；也兼容单独一行 '.'：").strip()
            if raw_marker:
                marker = raw_marker
        print(f"开始输入。最后单独输入一行 {marker!r}，然后回车结束。")
        print("提示：正文里可以有空行；只有整行完全等于结束标记时才会结束。")

        lines = []
        while True:
            line = input()
            if line == marker or line == ".":
                break
            lines.append(line)

        text = "\n".join(lines)
        if not confirm or confirm_text_content(text, title):
            return text
        print("好，重新输入这一段。")


def read_fixed_text_interactive(title="固定文字"):
    """录制模板时输入固定文字：单行、多行、剪贴板三种路。"""
    while True:
        print()
        print(f"请选择【{title}】输入方式：")
        print("1 = 单行输入")
        print("2 = 多行输入（推荐长请假理由/说明）")
        print("3 = 直接读取当前剪贴板")
        print()
        choice = ask_choice("请输入 1 / 2 / 3", ["1", "2", "3"], default="2")

        if choice == "1":
            text = input(f"请输入【{title}】：")
            if "\n" not in text and "\\n" in text:
                if ask_yes_no("检测到文本里有字面量 \n，是否把它转换成真正换行", default=True):
                    text = text.replace("\\n", "\n")
        elif choice == "2":
            text = read_multiline_text(title=title, ask_marker=True, confirm=False)
        else:
            text = get_clipboard_text()
            if text is None:
                print("剪贴板读取失败，可能被其他程序占用。")
                continue

        if confirm_text_content(text, title):
            return text
        print("已放弃这次输入，重新选择输入方式。")


def ask_runtime_text_mode():
    print()
    print("执行时文字录入方式：")
    print("1 = 单行输入")
    print("2 = 多行输入")
    print("3 = 执行到这里时读取剪贴板")
    print()
    choice = ask_choice("请输入 1 / 2 / 3", ["1", "2", "3"], default="2")
    if choice == "1":
        return "single"
    if choice == "2":
        return "multiline"
    return "clipboard"


# =========================
# 剪贴板函数
# =========================

def open_clipboard_with_retry(retries=20, interval=0.05):
    for _ in range(retries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(interval)
    return False


def get_clipboard_text():
    if not open_clipboard_with_retry():
        return None
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        locked = kernel32.GlobalLock(handle)
        if not locked:
            return ""
        try:
            return ctypes.wstring_at(locked)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def set_clipboard_text(text):
    if not open_clipboard_with_retry():
        raise RuntimeError("无法打开剪贴板。可能有其他程序正在占用剪贴板。")

    try:
        user32.EmptyClipboard()
        data = text + "\0"
        size = len(data.encode("utf-16-le"))
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())

        locked = kernel32.GlobalLock(handle)
        if not locked:
            raise ctypes.WinError(ctypes.get_last_error())

        try:
            ctypes.memmove(locked, data.encode("utf-16-le"), size)
        finally:
            kernel32.GlobalUnlock(handle)

        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            raise ctypes.WinError(ctypes.get_last_error())
        # SetClipboardData 成功后，系统接管 handle，不能再释放。
    finally:
        user32.CloseClipboard()


# =========================
# SendInput：鼠标与键盘
# =========================

def send_mouse_input(dw_flags, mouse_data=0):
    inputs = (INPUT * 1)()
    inputs[0].type = INPUT_MOUSE
    inputs[0].union.mi = MOUSEINPUT(0, 0, mouse_data, dw_flags, 0, 0)
    sent = user32.SendInput(1, inputs, ctypes.sizeof(INPUT))
    if sent != 1:
        err = ctypes.get_last_error()
        raise RuntimeError(
            f"SendInput 鼠标事件失败，只发送了 {sent}/1 个事件。Windows 错误码：{err}。"
        )


def send_keyboard_input(vk_code, key_up=False):
    inputs = (INPUT * 1)()
    inputs[0].type = INPUT_KEYBOARD
    flags = KEYEVENTF_KEYUP if key_up else 0
    inputs[0].union.ki = KEYBDINPUT(vk_code, 0, flags, 0, 0)
    sent = user32.SendInput(1, inputs, ctypes.sizeof(INPUT))
    if sent != 1:
        err = ctypes.get_last_error()
        raise RuntimeError(
            f"SendInput 键盘事件失败，只发送了 {sent}/1 个事件。Windows 错误码：{err}。"
        )


def send_key_press(vk_code):
    send_keyboard_input(vk_code, key_up=False)
    time.sleep(0.02)
    send_keyboard_input(vk_code, key_up=True)


def send_hotkey(vk_codes):
    for vk in vk_codes:
        send_keyboard_input(vk, key_up=False)
        time.sleep(0.015)
    for vk in reversed(vk_codes):
        send_keyboard_input(vk, key_up=True)
        time.sleep(0.015)


def parse_key_combo(combo_text):
    parts = [p.strip().upper() for p in combo_text.replace("+", " ").split() if p.strip()]
    if not parts:
        raise ValueError("快捷键不能为空。")
    vk_codes = []
    for part in parts:
        if part not in VK_NAME_MAP:
            raise ValueError(f"未知按键：{part}。支持 A-Z、0-9、Ctrl、Alt、Shift、Enter、Tab、Esc、方向键、F1-F12 等。")
        vk_codes.append(VK_NAME_MAP[part])
    return vk_codes, "+".join(parts)


def send_left_click_once():
    send_mouse_input(MOUSEEVENTF_LEFTDOWN)
    time.sleep(0.02)
    send_mouse_input(MOUSEEVENTF_LEFTUP)


def send_right_click_once():
    send_mouse_input(MOUSEEVENTF_RIGHTDOWN)
    time.sleep(0.02)
    send_mouse_input(MOUSEEVENTF_RIGHTUP)


def send_vertical_wheel(steps):
    send_mouse_input(MOUSEEVENTF_WHEEL, int(steps * WHEEL_DELTA))


def send_horizontal_wheel(steps):
    send_mouse_input(MOUSEEVENTF_HWHEEL, int(steps * WHEEL_DELTA))


# =========================
# 宏动作数据结构与描述
# =========================

def make_step(x, y, name):
    return {
        "version": 3,
        "name": name,
        "x": int(x),
        "y": int(y),
        "operations": [],
        "wait_after_step": DEFAULT_WAIT_AFTER_STEP,
    }


def op_description(op):
    kind = op.get("kind")

    if kind == "left_click":
        return f"左键点击 {op.get('count', 1)} 次"
    if kind == "right_click":
        return f"右键点击 {op.get('count', 1)} 次"
    if kind == "vertical_wheel":
        steps = int(op.get("steps", 0))
        direction = "向上" if steps > 0 else "向下"
        return f"垂直滚动 {direction} {abs(steps)} 格"
    if kind == "horizontal_wheel":
        steps = int(op.get("steps", 0))
        direction = "向右" if steps > 0 else "向左"
        return f"水平滚动 {direction} {abs(steps)} 格"
    if kind == "wait":
        return f"等待 {op.get('seconds', 0)} 秒"
    if kind == "hotkey":
        return f"按快捷键 {op.get('combo', '')}"
    if kind == "key_press":
        return f"按单键 {op.get('key', '')}"
    if kind == "paste_text":
        source = op.get("source", "fixed")
        if source == "fixed":
            text = op.get("text", "")
            preview = text.replace("\n", "\\n")
            if len(preview) > 28:
                preview = preview[:28] + "..."
            return f"粘贴固定文字：{preview!r}"
        if source == "file":
            return f"粘贴文件内容：{op.get('path', '')}"
        if source == "runtime":
            mode = op.get("runtime_input_mode")
            if mode is None:
                mode = "multiline" if op.get("multiline", False) else "single"
            mode_text = {"single": "单行", "multiline": "多行", "clipboard": "剪贴板"}.get(mode, mode)
            return f"执行时询问文字：{op.get('label', '未命名输入')}（{mode_text}）"
        return "粘贴文字"
    if kind == "confirm":
        return f"暂停确认：{op.get('message', '确认后继续')}"

    return f"未知子动作：{kind}"


def describe_step(step):
    lines = []
    lines.append(f"{step.get('name', '步骤')}：锚点=({step['x']}, {step['y']})")
    ops = step.get("operations", [])
    if not ops:
        lines.append("    （没有子动作）")
    else:
        for i, op in enumerate(ops, start=1):
            lines.append(f"    {i}. {op_description(op)}")
    lines.append(f"    步骤结束后等待：{step.get('wait_after_step', 0)} 秒")
    return "\n".join(lines)


def make_repeat_block(name):
    return {
        "kind": "repeat",
        "name": name,
        "times": 1,
        "items": [],
    }


def item_is_repeat(item):
    return isinstance(item, dict) and item.get("kind") == "repeat"


def item_is_step(item):
    return isinstance(item, dict) and not item_is_repeat(item)


def describe_item(item, indent=0, index_text=""):
    prefix = "    " * indent

    if item_is_repeat(item):
        name = item.get("name", "重复块")
        times = int(item.get("times", 1))
        children = item.get("items", [])
        lines = [f"{prefix}{index_text}{name}：重复 {times} 次"]
        if not children:
            lines.append(f"{prefix}    （重复块为空）")
        else:
            for i, child in enumerate(children, start=1):
                lines.append(describe_item(child, indent + 1, f"{i}. "))
        return "\n".join(lines)

    text = describe_step(item)
    lines = text.splitlines()
    if index_text:
        lines[0] = index_text + lines[0]
    return "\n".join(prefix + line for line in lines)


def show_items(items):
    print()
    print("已记录宏步骤 / 重复块列表：")
    print("=" * 70)
    for index, item in enumerate(items, start=1):
        print(describe_item(item, indent=0, index_text=f"[{index}] "))
    print("=" * 70)
    print()


def show_steps(steps):
    # 兼容旧名字：现在 steps 实际上可以是普通步骤，也可以是重复块。
    show_items(steps)


def current_record_list(root_items, repeat_stack):
    if repeat_stack:
        return repeat_stack[-1]["items"]
    return root_items


def record_depth_text(repeat_stack):
    if not repeat_stack:
        return "当前在：主流程"
    names = " > ".join(block.get("name", "重复块") for block in repeat_stack)
    return f"当前在重复块内：{names}"


# =========================
# 子动作配置菜单
# =========================

def build_click_op(button):
    count = ask_int(f"{button}键点击几次？直接回车默认 {DEFAULT_CLICK_COUNT} 次：", DEFAULT_CLICK_COUNT)
    if count <= 0:
        print("点击次数必须大于 0。")
        sys.exit(1)
    return {"kind": "left_click" if button == "左" else "right_click", "count": count}


def build_wheel_op(vertical=True):
    if vertical:
        steps = ask_int(
            f"垂直滚动格数？正数=向上，负数=向下，直接回车默认 {DEFAULT_VERTICAL_WHEEL_STEPS}：",
            DEFAULT_VERTICAL_WHEEL_STEPS,
        )
        kind = "vertical_wheel"
    else:
        steps = ask_int(
            f"水平滚动格数？正数=向右，负数=向左，直接回车默认 {DEFAULT_HORIZONTAL_WHEEL_STEPS}：",
            DEFAULT_HORIZONTAL_WHEEL_STEPS,
        )
        kind = "horizontal_wheel"

    if steps == 0:
        print("滚动格数不能为 0。")
        sys.exit(1)
    return {"kind": kind, "steps": steps}


def build_wait_op():
    seconds = ask_float(f"等待几秒？直接回车默认 {DEFAULT_WAIT_SECONDS} 秒：", DEFAULT_WAIT_SECONDS)
    if seconds < 0:
        print("等待时间不能小于 0。")
        sys.exit(1)
    return {"kind": "wait", "seconds": seconds}


def build_hotkey_op():
    print("示例：Ctrl+A、Ctrl+V、Enter、Tab、Alt+F4、Shift+Tab")
    combo = input("请输入按键或快捷键：").strip()
    try:
        vk_codes, normalized = parse_key_combo(combo)
    except ValueError as e:
        print(e)
        sys.exit(1)

    if len(vk_codes) == 1:
        key = normalized
        return {"kind": "key_press", "key": key, "vk_codes": vk_codes}
    return {"kind": "hotkey", "combo": normalized, "vk_codes": vk_codes}


def build_paste_text_op():
    print()
    print("请选择文字来源：")
    print("1 = 录制时输入固定文字（会保存进模板）")
    print("2 = 从 txt 文件读取（执行时读取文件最新内容）")
    print("3 = 执行时再询问文字（适合每次不同的请假理由/日期）")
    print()

    choice = ask_choice("请输入 1 / 2 / 3", ["1", "2", "3"], default="1")

    op = {"kind": "paste_text"}

    if choice == "1":
        text = read_fixed_text_interactive("要粘贴的固定文字")
        op.update({"source": "fixed", "text": text})
    elif choice == "2":
        path = input("请输入 txt 文件路径：").strip().strip('"')
        if not path:
            print("文件路径不能为空。")
            sys.exit(1)
        path_obj = Path(path).expanduser()
        if not path_obj.exists():
            print(f"警告：当前没找到这个文件：{path_obj}")
            if not ask_yes_no("仍然保存这个路径吗？执行时如果不存在会报错", default=False):
                sys.exit(1)
        op.update({"source": "file", "path": str(path_obj)})
    else:
        label = input("给这个输入起个名字，例如 请假理由 / 开始日期：").strip()
        if not label:
            label = "运行时输入"
        runtime_mode = ask_runtime_text_mode()
        # multiline 字段保留给旧版模板/人工查看；新版优先 runtime_input_mode。
        op.update({
            "source": "runtime",
            "label": label,
            "runtime_input_mode": runtime_mode,
            "multiline": runtime_mode == "multiline",
        })

    op["restore_clipboard"] = ask_yes_no("粘贴后是否恢复原剪贴板", default=True)
    op["before_wait"] = ask_float(f"粘贴前等待几秒？直接回车默认 {DEFAULT_TEXT_BEFORE_WAIT} 秒：", DEFAULT_TEXT_BEFORE_WAIT)
    op["after_wait"] = ask_float(f"粘贴后等待几秒？直接回车默认 {DEFAULT_TEXT_AFTER_WAIT} 秒：", DEFAULT_TEXT_AFTER_WAIT)
    return op


def build_confirm_op():
    message = input("请输入暂停提示文字，直接回车默认“请确认后按 F9 继续”：").strip()
    if not message:
        message = "请确认当前状态，按 F9 继续，按 Esc 取消。"
    return {"kind": "confirm", "message": message}


def configure_operations_for_step(step):
    print()
    print(f"正在配置 {step['name']}，锚点坐标：({step['x']}, {step['y']})")
    print("这个步骤开始执行时，会先把鼠标移动到锚点。")
    print("然后按你添加的子动作顺序执行。")
    print()

    while True:
        print("请选择要添加的子动作：")
        print("1 = 左键点击")
        print("2 = 右键点击")
        print("3 = 垂直滚动")
        print("4 = 水平滚动")
        print("5 = 等待")
        print("6 = 粘贴/输入文字")
        print("7 = 按键/快捷键")
        print("8 = 暂停，等待人工确认")
        print("9 = 完成本步骤")
        print("0 = 删除本步骤最后一个子动作")
        print()

        choice = input("请输入选项：").strip()

        if choice == "1":
            op = build_click_op("左")
        elif choice == "2":
            op = build_click_op("右")
        elif choice == "3":
            op = build_wheel_op(vertical=True)
        elif choice == "4":
            op = build_wheel_op(vertical=False)
        elif choice == "5":
            op = build_wait_op()
        elif choice == "6":
            op = build_paste_text_op()
        elif choice == "7":
            op = build_hotkey_op()
        elif choice == "8":
            op = build_confirm_op()
        elif choice == "9":
            if not step["operations"]:
                if not ask_yes_no("这个步骤没有任何子动作，仍然保留吗", default=False):
                    return None
            step["wait_after_step"] = ask_float(
                f"这个步骤全部子动作执行完后等待几秒？直接回车默认 {DEFAULT_WAIT_AFTER_STEP} 秒：",
                DEFAULT_WAIT_AFTER_STEP,
            )
            if step["wait_after_step"] < 0:
                print("等待时间不能小于 0。")
                sys.exit(1)
            print("本步骤已完成。")
            print()
            return step
        elif choice == "0":
            if step["operations"]:
                removed = step["operations"].pop()
                print("已删除最后一个子动作：", op_description(removed))
            else:
                print("当前没有可删除的子动作。")
            print()
            continue
        else:
            print("输入不对，请重新选择。")
            print()
            continue

        step["operations"].append(op)
        print("已加入子动作：", op_description(op))
        print("当前步骤预览：")
        print(describe_step(step))
        print()


# =========================
# 录制步骤
# =========================

def begin_repeat_block(root_items, repeat_stack):
    target = current_record_list(root_items, repeat_stack)
    block = make_repeat_block(f"重复块 {len(target) + 1}")
    target.append(block)
    repeat_stack.append(block)
    print()
    print(f"已开始：{block['name']}")
    print("之后录制的步骤都会进入这个重复块。")
    print("需要结束重复块时，在录制菜单里输入 3，然后输入重复次数。")
    print(record_depth_text(repeat_stack))
    print()


def end_repeat_block(repeat_stack):
    if not repeat_stack:
        print()
        print("当前没有正在录制的重复块，不能结束。")
        print("请先在录制菜单里输入 2，开始一个重复块。")
        print()
        return

    block = repeat_stack[-1]
    if not block.get("items"):
        if not ask_yes_no("这个重复块里面还没有任何步骤，仍然结束并保留吗", default=False):
            repeat_stack.pop()
            print(f"已取消空重复块：{block.get('name', '重复块')}")
            print()
            return

    times = ask_int("这个重复块要重复几次？直接回车默认 2 次：", 2)
    if times <= 0:
        print("重复次数必须大于 0。")
        sys.exit(1)

    block["times"] = times
    repeat_stack.pop()
    print()
    print(f"已结束：{block.get('name', '重复块')}，执行时会重复 {times} 次。")
    print(record_depth_text(repeat_stack))
    print()


def capture_point_by_enter(label="锚点"):
    print()
    print(f"请把鼠标移动到{label}位置。")
    input("移动好后，回到这个黑色窗口按回车，脚本会读取当前鼠标坐标：")
    check_cancel()
    x, y = get_cursor_position()
    print(f"已读取{label}坐标：({x}, {y})")
    return x, y


def ask_record_menu(repeat_stack, mode_text):
    print()
    print(f"【{mode_text}录制菜单】")
    print(record_depth_text(repeat_stack))
    print("1 = 记录一个步骤")
    print("2 = 开始重复块")
    print("3 = 结束重复块，并输入重复次数")
    print("8 = 显示当前已记录内容")
    print("9 = 结束整个录制")
    print("0 = 取消脚本")
    print()
    return input("请输入选项：").strip()


def record_points_mode():
    items = []
    repeat_stack = []
    print()
    print("【点位宏步骤模式：数字菜单版】")
    print("不再用 F6 / F7 控制重复块，避免热键冲突。")
    print("录制流程全部用数字菜单控制：")
    print("1 = 记录步骤，2 = 开始重复块，3 = 结束重复块，9 = 结束录制。")
    print("记录步骤时，把鼠标移动到目标位置，再回到窗口按回车读取坐标。")
    print("按 Esc 或把鼠标移到左上角仍可取消。")
    print()

    while True:
        check_cancel()
        choice = ask_record_menu(repeat_stack, "点位宏步骤模式")

        if choice == "1":
            x, y = capture_point_by_enter("步骤锚点")
            target = current_record_list(items, repeat_stack)
            name = f"步骤 {len(target) + 1}"
            step = make_step(x, y, name)
            step = configure_operations_for_step(step)
            if step is not None:
                target.append(step)
                print("步骤已加入。")
            else:
                print("步骤未保留。")

        elif choice == "2":
            begin_repeat_block(items, repeat_stack)

        elif choice == "3":
            end_repeat_block(repeat_stack)

        elif choice == "8":
            show_items(items)

        elif choice == "9":
            if repeat_stack:
                print()
                print("还有重复块没有结束。请先输入 3 结束所有重复块，再输入 9 结束录制。")
                print(record_depth_text(repeat_stack))
                print()
                continue
            break

        elif choice == "0":
            print("已取消。")
            sys.exit(0)

        else:
            print("输入不对，请输入 1、2、3、8、9 或 0。")

    return items


def record_blocks_mode():
    items = []
    repeat_stack = []

    print()
    print("【区块中心宏步骤模式：数字菜单版】")
    print("不再用 F6 / F7 控制重复块，避免热键冲突。")
    print("每次选择 1 记录一个区块中心：")
    print("先移动到区块角点 A，回到窗口按回车；再移动到对角点 B，回到窗口按回车。")
    print("脚本会自动计算中心点作为锚点，再让你配置多个子动作。")
    print("录制流程全部用数字菜单控制：1 记录步骤，2 开始重复块，3 结束重复块，9 结束录制。")
    print("按 Esc 或把鼠标移到左上角仍可取消。")
    print()

    while True:
        check_cancel()
        choice = ask_record_menu(repeat_stack, "区块中心宏步骤模式")

        if choice == "1":
            x1, y1 = capture_point_by_enter("区块角点 A")
            x2, y2 = capture_point_by_enter("区块对角点 B")
            cx = int(round((x1 + x2) / 2))
            cy = int(round((y1 + y2) / 2))
            print(f"已计算区块中心：A=({x1}, {y1})，B=({x2}, {y2})，中心=({cx}, {cy})")

            target = current_record_list(items, repeat_stack)
            name = f"步骤 {len(target) + 1}"
            step = make_step(cx, cy, name)
            step = configure_operations_for_step(step)
            if step is not None:
                target.append(step)
                print("步骤已加入。")
            else:
                print("步骤未保留。")

        elif choice == "2":
            begin_repeat_block(items, repeat_stack)

        elif choice == "3":
            end_repeat_block(repeat_stack)

        elif choice == "8":
            show_items(items)

        elif choice == "9":
            if repeat_stack:
                print()
                print("还有重复块没有结束。请先输入 3 结束所有重复块，再输入 9 结束录制。")
                print(record_depth_text(repeat_stack))
                print()
                continue
            break

        elif choice == "0":
            print("已取消。")
            sys.exit(0)

        else:
            print("输入不对，请输入 1、2、3、8、9 或 0。")

    return items


# =========================
# 保存 / 加载模板
# =========================

def ensure_template_dir():
    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)


def resolve_user_path(raw):
    return Path(os.path.expandvars(raw)).expanduser()


def sanitize_filename(name):
    name = (name or "宏模板").strip()
    bad_chars = '<>:"/\\|?*'
    for ch in bad_chars:
        name = name.replace(ch, "_")
    name = " ".join(name.split())
    return name[:80] or "宏模板"


def make_unique_path(path):
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix or ".json"
    for i in range(2, 1000):
        candidate = path.with_name(f"{stem}_{i}{suffix}")
        if not candidate.exists():
            return candidate
    return path.with_name(f"{stem}_{int(time.time())}{suffix}")


def read_template_settings():
    if not TEMPLATE_SETTINGS_PATH.exists():
        return {}
    try:
        data = json.loads(TEMPLATE_SETTINGS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_template_settings(data):
    try:
        tmp = TEMPLATE_SETTINGS_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(TEMPLATE_SETTINGS_PATH)
    except Exception as e:
        print(f"警告：模板设置写入失败：{e}")


def remember_template_path(path):
    data = read_template_settings()
    data["last_template_path"] = str(Path(path).resolve())
    data["last_used_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write_template_settings(data)


def get_last_template_path():
    raw = read_template_settings().get("last_template_path")
    if not raw:
        return None
    path = Path(os.path.expandvars(raw)).expanduser()
    return path if path.exists() else None


def list_template_files():
    ensure_template_dir()
    paths = []
    for folder in [TEMPLATE_DIR, SCRIPT_DIR]:
        if not folder.exists():
            continue
        for path in folder.glob("*.json"):
            if path == TEMPLATE_SETTINGS_PATH:
                continue
            if path not in paths:
                paths.append(path)
    paths.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    return paths[:MAX_TEMPLATE_LIST_COUNT]


def template_display_name(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        name = data.get("template_name") or data.get("name") or path.stem
        updated = data.get("updated_at") or data.get("created_at") or ""
        count = len(data.get("items") or data.get("steps") or [])
        extra = f"，{count} 个顶层项目" if count else ""
        when = f"，{updated}" if updated else ""
        return f"{name}{extra}{when}"
    except Exception:
        return path.stem


def load_template_from_path(path):
    path = Path(os.path.expandvars(str(path))).expanduser()
    if not path.exists():
        print(f"模板不存在：{path}")
        sys.exit(1)

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"模板 JSON 格式损坏：{path}")
        print("原因：", e)
        sys.exit(1)

    items = data.get("items")
    if items is None:
        # 兼容 3.0 旧模板。
        items = data.get("steps")
    if not isinstance(items, list):
        print("模板格式不正确：没有 items/steps 列表。")
        sys.exit(1)

    remember_template_path(path)
    name = data.get("template_name") or data.get("name") or path.stem
    print(f"已加载模板：{name}")
    print(f"路径：{path}")
    return items


def save_template(items):
    if not ask_yes_no("是否保存这套宏步骤 / 重复块为模板", default=True):
        return

    ensure_template_dir()
    default_name = f"宏模板_{time.strftime('%Y%m%d_%H%M%S')}"
    name = input(f"给模板起个名字，直接回车默认：{default_name}\n模板名：").strip() or default_name
    description = input("备注，可空，例如：教务系统请假流程 / 某网页固定流程：").strip()

    default_path = TEMPLATE_DIR / f"{sanitize_filename(name)}.json"
    raw = input(
        "请输入保存路径。\n"
        f"直接回车会保存到模板库：{default_path}\n"
        "也可以输入完整路径："
    ).strip().strip('"')

    path = resolve_user_path(raw) if raw else default_path
    if path.suffix.lower() != ".json":
        path = path.with_suffix(".json")
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists():
        if ask_yes_no("这个模板文件已存在，是否覆盖", default=False):
            pass
        else:
            path = make_unique_path(path)
            print(f"改为保存到新文件：{path}")

    data = {
        "program": "leave_god_macro_b_loop",
        "version": 7,
        "template_name": name,
        "description": description,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "items": items,
        # 保留 steps 字段，方便旧版人工查看；新版优先读取 items。
        "steps": items,
    }

    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(path)
    remember_template_path(path)
    print(f"模板已保存：{path}")
    print("下次选择“加载已有模板”时，可以直接加载上次模板，或从模板库编号选择。")


def load_template():
    ensure_template_dir()
    last_path = get_last_template_path()
    files = list_template_files()

    print()
    print("请选择要加载的模板：")
    if last_path:
        print(f"L = 加载上次使用的模板：{last_path}")
    if files:
        print("模板库：")
        for index, path in enumerate(files, start=1):
            print(f"{index:>2} = {template_display_name(path)}")
            print(f"     {path}")
    else:
        print("模板库暂时是空的。")
    print(f"D = 加载旧版默认路径：{DEFAULT_TEMPLATE_PATH}")
    print("P = 手动输入模板路径")
    print()

    raw = input("请输入编号 / L / D / P；直接回车优先加载上次模板，其次加载列表第 1 个：").strip()

    if raw == "":
        if last_path:
            return load_template_from_path(last_path)
        if files:
            return load_template_from_path(files[0])
        return load_template_from_path(DEFAULT_TEMPLATE_PATH)

    upper = raw.upper()
    if upper == "L":
        if not last_path:
            print("还没有可用的上次模板记录。")
            sys.exit(1)
        return load_template_from_path(last_path)
    if upper == "D":
        return load_template_from_path(DEFAULT_TEMPLATE_PATH)
    if upper == "P":
        manual = input("请输入模板路径：").strip().strip('"')
        if not manual:
            print("路径不能为空。")
            sys.exit(1)
        return load_template_from_path(manual)
    if raw.isdigit():
        index = int(raw)
        if 1 <= index <= len(files):
            return load_template_from_path(files[index - 1])
        print("编号超出范围。")
        sys.exit(1)

    # 兜底：用户直接把路径粘进来了，也认。
    return load_template_from_path(raw.strip('"'))



# =========================
# 模块化编排 / 数值批量调整 / 透明预览工作台
# =========================

ADJUST_PREVIEW_LIMIT = 40
UNDO_STACK_LIMIT = 12
WARN_LONG_WAIT_SECONDS = 600
WARN_SHORT_WAIT_SECONDS = 0.05
WARN_LARGE_REPEAT_TIMES = 200
WARN_LARGE_CLICK_COUNT = 20


def clone_macro_items(items):
    """把模板项目深拷贝一份，避免导入后改动污染原模板。"""
    return copy.deepcopy(items)


def walk_macro_items(items):
    for item in items:
        yield item
        if item_is_repeat(item):
            yield from walk_macro_items(item.get("items", []))


def walk_steps_in_items(items):
    for item in walk_macro_items(items):
        if item_is_step(item):
            yield item


def walk_repeats_in_items(items):
    for item in walk_macro_items(items):
        if item_is_repeat(item):
            yield item


def walk_operations_in_items(items):
    for step in walk_steps_in_items(items):
        for op in step.get("operations", []):
            yield op


def count_macro_stats(items):
    stats = {
        "top": len(items),
        "steps": 0,
        "repeats": 0,
        "operations": 0,
    }
    for item in walk_macro_items(items):
        if item_is_repeat(item):
            stats["repeats"] += 1
        elif item_is_step(item):
            stats["steps"] += 1
            stats["operations"] += len(item.get("operations", []))
    return stats


def show_macro_stats(items, title="当前流程"):
    stats = count_macro_stats(items)
    print(
        f"{title}：顶层 {stats['top']} 项，"
        f"步骤 {stats['steps']} 个，重复块 {stats['repeats']} 个，子动作 {stats['operations']} 个。"
    )


def flatten_item_paths(items, prefix=None):
    prefix = prefix or []
    result = []
    for index, item in enumerate(items, start=1):
        path = prefix + [index]
        if item_is_repeat(item):
            name = item.get("name", "重复块")
            text = f"{'.'.join(map(str, path))} = 重复块：{name}，重复 {item.get('times', 1)} 次"
            result.append((path, item, text))
            result.extend(flatten_item_paths(item.get("items", []), path))
        else:
            name = item.get("name", "步骤")
            text = f"{'.'.join(map(str, path))} = 步骤：{name}，锚点=({item.get('x')}, {item.get('y')})"
            result.append((path, item, text))
    return result


def get_item_by_path(items, path):
    current = items
    item = None
    for pos, index in enumerate(path):
        if index < 1 or index > len(current):
            return None
        item = current[index - 1]
        if pos < len(path) - 1:
            if not item_is_repeat(item):
                return None
            current = item.get("items", [])
    return item


def item_path_text(path):
    return ".".join(map(str, path))


def iter_items_with_paths(items, prefix=None):
    prefix = prefix or []
    for index, item in enumerate(items, start=1):
        path = prefix + [index]
        yield path, item
        if item_is_repeat(item):
            yield from iter_items_with_paths(item.get("items", []), path)


def iter_steps_with_paths(items):
    for path, item in iter_items_with_paths(items):
        if item_is_step(item):
            yield path, item


def iter_repeats_with_paths(items):
    for path, item in iter_items_with_paths(items):
        if item_is_repeat(item):
            yield path, item


def iter_operations_with_paths(items):
    for path, step in iter_steps_with_paths(items):
        ops = step.get("operations", [])
        for op_index, op in enumerate(ops, start=1):
            yield path + [op_index], step, op_index, op


def choose_top_level_index(items, prompt="请选择顶层项目编号"):
    if not items:
        print("当前没有顶层项目。")
        return None
    for i, item in enumerate(items, start=1):
        if item_is_repeat(item):
            print(f"{i} = 重复块：{item.get('name', '重复块')}，重复 {item.get('times', 1)} 次")
        else:
            print(f"{i} = 步骤：{item.get('name', '步骤')}，锚点=({item.get('x')}, {item.get('y')})")
    raw = input(f"{prompt}：").strip()
    if not raw.isdigit():
        print("输入不合法。")
        return None
    index = int(raw)
    if index < 1 or index > len(items):
        print("编号超出范围。")
        return None
    return index


def choose_any_item(items, prompt="请选择项目编号"):
    paths = flatten_item_paths(items)
    if not paths:
        print("当前没有可选项目。")
        return None
    for _, _, text in paths:
        print(text)
    raw = input(f"{prompt}，例如 1 或 2.1：").strip()
    if not raw:
        return None
    try:
        path = [int(part) for part in raw.split(".") if part.strip()]
    except ValueError:
        print("输入不合法。")
        return None
    item = get_item_by_path(items, path)
    if item is None:
        print("没有找到这个编号对应的项目。")
        return None
    return item


def choose_any_item_with_path(items, prompt="请选择项目编号"):
    paths = flatten_item_paths(items)
    if not paths:
        print("当前没有可选项目。")
        return None, None
    for _, _, text in paths:
        print(text)
    raw = input(f"{prompt}，例如 1 或 2.1：").strip()
    if not raw:
        return None, None
    try:
        path = [int(part) for part in raw.split(".") if part.strip()]
    except ValueError:
        print("输入不合法。")
        return None, None
    item = get_item_by_path(items, path)
    if item is None:
        print("没有找到这个编号对应的项目。")
        return None, None
    return path, item


def ask_numeric_mode(title):
    print()
    print(f"【{title}】数值变动方式：")
    print("1 = 直接设为某个值")
    print("2 = 在原值基础上加/减")
    print("3 = 按倍数缩放")
    return ask_choice("请选择 1 / 2 / 3", ["1", "2", "3"], default="2")


def transform_numeric_value(old_value, mode, value, integer=False, min_value=None, max_value=None):
    try:
        old_number = float(old_value)
    except Exception:
        old_number = 0.0

    if mode == "1":
        raw_new_number = float(value)
    elif mode == "2":
        raw_new_number = old_number + float(value)
    else:
        raw_new_number = old_number * float(value)

    clamped = False
    new_number = raw_new_number
    if min_value is not None and new_number < min_value:
        new_number = min_value
        clamped = True
    if max_value is not None and new_number > max_value:
        new_number = max_value
        clamped = True

    if integer:
        return int(round(new_number)), raw_new_number, clamped
    return round(float(new_number), 4), raw_new_number, clamped


def format_value(value):
    if isinstance(value, float):
        if abs(value - round(value)) < 1e-9:
            return str(int(round(value)))
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return repr(value) if isinstance(value, str) else str(value)


def warning_for_field(field, old, new, target=""):
    warnings = []
    try:
        new_num = float(new)
    except Exception:
        new_num = None

    if field in ["x", "y"] and new_num is not None and new_num < 0:
        warnings.append("坐标变成负数，可能跑到屏幕外")
    if field in ["wait_after_step", "seconds", "before_wait", "after_wait"] and new_num is not None:
        if new_num <= WARN_SHORT_WAIT_SECONDS:
            warnings.append("等待极短，网页/输入框可能来不及反应")
        if new_num >= WARN_LONG_WAIT_SECONDS:
            warnings.append("等待很长，确认不是输错分钟/秒")
    if field == "times" and new_num is not None:
        if new_num < 1:
            warnings.append("重复次数至少应为 1")
        if new_num >= WARN_LARGE_REPEAT_TIMES:
            warnings.append("重复次数很大，执行时间可能爆炸")
    if field == "count" and new_num is not None and new_num >= WARN_LARGE_CLICK_COUNT:
        warnings.append("点击次数很大，确认目标控件能承受")
    if field == "steps" and new_num == 0:
        warnings.append("滚轮格数为 0 等于没滚动")
    return warnings


def make_change(obj, field, old, new, path, label, note=""):
    warnings = warning_for_field(field, old, new, label)
    return {
        "obj": obj,
        "field": field,
        "old": old,
        "new": new,
        "path": path,
        "label": label,
        "note": note,
        "warnings": warnings,
    }


def summarize_numeric_changes(changes):
    if not changes:
        return "没有可修改项目。"
    values_old = []
    values_new = []
    for change in changes:
        try:
            values_old.append(float(change["old"]))
            values_new.append(float(change["new"]))
        except Exception:
            pass
    if not values_new:
        return f"将修改 {len(changes)} 处。"
    return (
        f"将修改 {len(changes)} 处。"
        f"旧值范围 {min(values_old):.4g} ~ {max(values_old):.4g}；"
        f"新值范围 {min(values_new):.4g} ~ {max(values_new):.4g}。"
    )


def estimate_item_duration(item):
    """粗略估算完整执行耗时。只估等待与固定动作小延迟，不猜网页加载。"""
    if item_is_repeat(item):
        times = int(item.get("times", 1))
        child_sum = sum(estimate_item_duration(child) for child in item.get("items", []))
        return max(times, 0) * child_sum

    total = AFTER_MOVE_DELAY + float(item.get("wait_after_step", 0) or 0)
    for op in item.get("operations", []):
        kind = op.get("kind")
        if kind in ["left_click", "right_click"]:
            count = int(op.get("count", 1) or 1)
            total += max(count, 1) * 0.02 + max(count - 1, 0) * INNER_CLICK_INTERVAL
        elif kind == "wait":
            total += float(op.get("seconds", 0) or 0)
        elif kind == "paste_text":
            total += float(op.get("before_wait", 0) or 0) + float(op.get("after_wait", 0) or 0) + 0.08
        elif kind in ["hotkey", "key_press"]:
            total += 0.05
        elif kind in ["vertical_wheel", "horizontal_wheel"]:
            total += 0.02
        elif kind == "confirm":
            # 人工确认不可预测，只标记 0 秒；执行计划里会提示。
            total += 0
    return total


def estimate_total_duration(items):
    return sum(estimate_item_duration(item) for item in items)


def seconds_to_hms(seconds):
    seconds = max(0, int(round(seconds)))
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    if h:
        return f"{h}小时{m}分{s}秒"
    if m:
        return f"{m}分{s}秒"
    return f"{s}秒"


def show_change_preview(changes, title="变更预览", before_duration=None, after_duration=None):
    print()
    print(f"【{title}】")
    print(summarize_numeric_changes(changes))
    if before_duration is not None and after_duration is not None:
        diff = after_duration - before_duration
        sign = "+" if diff >= 0 else ""
        print(
            f"粗略执行耗时：{seconds_to_hms(before_duration)} -> "
            f"{seconds_to_hms(after_duration)}（{sign}{seconds_to_hms(abs(diff))}）"
        )
    print("-" * 88)
    if not changes:
        print("没有命中任何可调整字段。")
    for i, change in enumerate(changes[:ADJUST_PREVIEW_LIMIT], start=1):
        warn_text = ""
        if change.get("warnings"):
            warn_text = "  ⚠ " + "；".join(change["warnings"])
        note = f"  {change['note']}" if change.get("note") else ""
        print(
            f"{i:>2}. {change['path']} | {change['label']} | {change['field']}："
            f"{format_value(change['old'])} -> {format_value(change['new'])}{note}{warn_text}"
        )
    if len(changes) > ADJUST_PREVIEW_LIMIT:
        print(f"... 还有 {len(changes) - ADJUST_PREVIEW_LIMIT} 处没有显示。")
    print("-" * 88)
    warnings_count = sum(1 for change in changes if change.get("warnings"))
    if warnings_count:
        print(f"可行性提醒：有 {warnings_count} 处带警告。不是禁止执行，只是建议你确认。")


def apply_changes(changes):
    changed = 0
    for change in changes:
        if change["old"] != change["new"]:
            change["obj"][change["field"]] = change["new"]
            changed += 1
    return changed


def preview_and_apply_changes(items, changes, title="变更预览", confirm=True):
    before_duration = estimate_total_duration(items)
    preview_items = clone_macro_items(items)
    # 用路径在克隆对象里也试算一遍耗时。若路径定位失败，不影响真实变更预览。
    try:
        for change in changes:
            # 真实对象引用不能直接用于克隆，所以这里只用“数量级提醒”；after_duration 另用复制完整 items 后匹配较繁琐。
            pass
        after_duration = before_duration
    except Exception:
        after_duration = None

    # 更准确：临时应用到真实对象，然后立刻还原，只用于估算。简单粗暴，但不保存、不执行。
    originals = [(c["obj"], c["field"], c["old"]) for c in changes]
    try:
        for c in changes:
            c["obj"][c["field"]] = c["new"]
        after_duration = estimate_total_duration(items)
    finally:
        for obj, field, old in originals:
            obj[field] = old

    show_change_preview(changes, title, before_duration, after_duration)
    if not changes:
        input("没有可应用的变更，按回车返回...")
        return False
    if confirm and not ask_yes_no("确认应用以上变更吗", default=True):
        print("已取消应用。")
        return False
    changed = apply_changes(changes)
    print(f"已应用 {changed} 处变更。")
    return changed > 0


def make_undo_snapshot(items, undo_stack, label):
    undo_stack.append({
        "label": label,
        "created_at": time.strftime("%H:%M:%S"),
        "items": clone_macro_items(items),
    })
    if len(undo_stack) > UNDO_STACK_LIMIT:
        del undo_stack[0]


def restore_last_undo(undo_stack):
    if not undo_stack:
        print("没有可撤销的修改。")
        return None
    snap = undo_stack[-1]
    print(f"准备撤销：{snap['created_at']} 保存的状态，原因：{snap['label']}")
    if not ask_yes_no("确认撤销到这个状态吗", default=True):
        print("已取消撤销。")
        return None
    undo_stack.pop()
    return clone_macro_items(snap["items"])


def collect_coord_offset_changes(items, dx, dy):
    changes = []
    for path, step in iter_steps_with_paths(items):
        if "x" in step and "y" in step:
            p = item_path_text(path)
            label = f"步骤 {step.get('name', '步骤')}"
            changes.append(make_change(step, "x", int(step.get("x", 0)), int(step.get("x", 0)) + dx, p, label))
            changes.append(make_change(step, "y", int(step.get("y", 0)), int(step.get("y", 0)) + dy, p, label))
    return changes


def collect_coord_scale_changes(items, sx, sy):
    changes = []
    for path, step in iter_steps_with_paths(items):
        if "x" in step and "y" in step:
            p = item_path_text(path)
            label = f"步骤 {step.get('name', '步骤')}"
            old_x = int(step.get("x", 0))
            old_y = int(step.get("y", 0))
            changes.append(make_change(step, "x", old_x, int(round(old_x * sx)), p, label))
            changes.append(make_change(step, "y", old_y, int(round(old_y * sy)), p, label))
    return changes


def collect_numeric_field_changes(targets, field, mode, value, integer=False, min_value=None, max_value=None):
    changes = []
    for path, obj, label, default_value in targets:
        old = obj.get(field, default_value)
        new, raw_new, clamped = transform_numeric_value(
            old, mode, value, integer=integer, min_value=min_value, max_value=max_value
        )
        note = ""
        if clamped:
            note = f"（原计算值 {format_value(raw_new)}，已按安全边界修正）"
        changes.append(make_change(obj, field, old, new, path, label, note))
    return changes


def ask_and_preview_coord_offset(items):
    dx = ask_int("所有步骤锚点 X 坐标偏移多少？正数=向右，负数=向左，默认 0：", 0)
    dy = ask_int("所有步骤锚点 Y 坐标偏移多少？正数=向下，负数=向上，默认 0：", 0)
    return collect_coord_offset_changes(items, dx, dy), f"坐标整体偏移 dx={dx}, dy={dy}"


def ask_and_preview_coord_scale(items):
    print()
    print("警告：坐标缩放适合屏幕分辨率/DPI整体变化的情况。")
    print("例如旧坐标按 1920x1080 录，新环境按 2560x1440，可尝试 X/Y 均乘 1.3333。")
    sx = ask_float("X 坐标缩放倍数，直接回车默认 1.0：", 1.0)
    sy = ask_float("Y 坐标缩放倍数，直接回车默认 1.0：", 1.0)
    return collect_coord_scale_changes(items, sx, sy), f"坐标缩放 sx={sx}, sy={sy}"


def ask_and_preview_wait_after_step(items):
    mode = ask_numeric_mode("步骤结束后等待")
    value = ask_float("请输入数值：", 0)
    targets = []
    for path, step in iter_steps_with_paths(items):
        targets.append((
            item_path_text(path),
            step,
            f"步骤 {step.get('name', '步骤')}",
            DEFAULT_WAIT_AFTER_STEP,
        ))
    return collect_numeric_field_changes(targets, "wait_after_step", mode, value, min_value=0), "修改步骤结束等待"


def ask_and_preview_wait_operation(items):
    mode = ask_numeric_mode("等待子动作")
    value = ask_float("请输入数值：", 0)
    targets = []
    for op_path, step, op_index, op in iter_operations_with_paths(items):
        if op.get("kind") == "wait":
            targets.append((
                item_path_text(op_path),
                op,
                f"{step.get('name', '步骤')} 的等待子动作 {op_index}",
                DEFAULT_WAIT_SECONDS,
            ))
    return collect_numeric_field_changes(targets, "seconds", mode, value, min_value=0), "修改等待子动作秒数"


def ask_and_preview_paste_wait(items):
    print()
    print("要修改粘贴动作的哪种等待？")
    print("1 = 粘贴前 before_wait")
    print("2 = 粘贴后 after_wait")
    print("3 = 两者都修改")
    target = ask_choice("请选择 1 / 2 / 3", ["1", "2", "3"], default="3")
    mode = ask_numeric_mode("粘贴等待")
    value = ask_float("请输入数值：", 0)
    fields = []
    if target in ["1", "3"]:
        fields.append(("before_wait", DEFAULT_TEXT_BEFORE_WAIT))
    if target in ["2", "3"]:
        fields.append(("after_wait", DEFAULT_TEXT_AFTER_WAIT))
    changes = []
    for op_path, step, op_index, op in iter_operations_with_paths(items):
        if op.get("kind") == "paste_text":
            for field, default_value in fields:
                targets = [(item_path_text(op_path), op, f"{step.get('name', '步骤')} 的粘贴子动作 {op_index}", default_value)]
                changes.extend(collect_numeric_field_changes(targets, field, mode, value, min_value=0))
    return changes, "修改粘贴前后等待"


def ask_and_preview_repeat_times(items):
    mode = ask_numeric_mode("重复块次数")
    value = ask_float("请输入数值：", 1)
    targets = []
    for path, block in iter_repeats_with_paths(items):
        targets.append((
            item_path_text(path),
            block,
            f"重复块 {block.get('name', '重复块')}",
            1,
        ))
    return collect_numeric_field_changes(targets, "times", mode, value, integer=True, min_value=1), "修改重复块次数"


def ask_and_preview_click_count(items):
    mode = ask_numeric_mode("点击次数")
    value = ask_float("请输入数值：", 1)
    targets = []
    for op_path, step, op_index, op in iter_operations_with_paths(items):
        if op.get("kind") in ["left_click", "right_click"]:
            targets.append((
                item_path_text(op_path),
                op,
                f"{step.get('name', '步骤')} 的{op_description(op)}",
                1,
            ))
    return collect_numeric_field_changes(targets, "count", mode, value, integer=True, min_value=1), "修改点击次数"


def ask_and_preview_wheel_steps(items):
    mode = ask_numeric_mode("滚轮格数")
    value = ask_float("请输入数值：", 0)
    changes = []
    for op_path, step, op_index, op in iter_operations_with_paths(items):
        if op.get("kind") in ["vertical_wheel", "horizontal_wheel"]:
            old = op.get("steps", 0)
            new, raw_new, clamped = transform_numeric_value(old, mode, value, integer=True, min_value=None)
            note = ""
            if new == 0:
                new = 1 if int(old or 0) >= 0 else -1
                note = "（避免 0 格滚轮，自动修正为 ±1）"
            changes.append(make_change(
                op, "steps", old, new, item_path_text(op_path),
                f"{step.get('name', '步骤')} 的{op_description(op)}", note
            ))
    return changes, "修改滚轮格数"


def numeric_transform_menu(items, title="所选内容"):
    if not items:
        print("没有可调整的内容。")
        return False

    changed_any = False
    while True:
        print()
        show_macro_stats(items, title)
        print(f"粗略完整执行耗时：{seconds_to_hms(estimate_total_duration(items))}")
        print("【数值批量调整菜单 · 透明预览版】")
        print("1 = 所有步骤坐标整体偏移 dx/dy")
        print("2 = 所有步骤坐标按比例缩放")
        print("3 = 修改“步骤结束后等待 wait_after_step”")
        print("4 = 修改“等待”子动作秒数")
        print("5 = 修改“粘贴文字”前后等待")
        print("6 = 修改所有重复块次数")
        print("7 = 修改所有点击次数")
        print("8 = 修改所有滚轮格数")
        print("9 = 返回")
        print()

        choice = ask_choice("请选择", ["1", "2", "3", "4", "5", "6", "7", "8", "9"], default="9")

        if choice == "1":
            changes, label = ask_and_preview_coord_offset(items)
        elif choice == "2":
            changes, label = ask_and_preview_coord_scale(items)
        elif choice == "3":
            changes, label = ask_and_preview_wait_after_step(items)
        elif choice == "4":
            changes, label = ask_and_preview_wait_operation(items)
        elif choice == "5":
            changes, label = ask_and_preview_paste_wait(items)
        elif choice == "6":
            changes, label = ask_and_preview_repeat_times(items)
        elif choice == "7":
            changes, label = ask_and_preview_click_count(items)
        elif choice == "8":
            changes, label = ask_and_preview_wheel_steps(items)
        elif choice == "9":
            return changed_any

        if preview_and_apply_changes(items, changes, label, confirm=True):
            changed_any = True


def ask_import_mode():
    print()
    print("请选择模板导入方式：")
    print("1 = 展开导入：把模板里的顶层步骤/重复块直接拼到当前流程")
    print("2 = 包装成新重复块：整个模板作为一个可重复模块")
    print("3 = 只导入模板里的某一个顶层项目")
    print()
    return ask_choice("请输入 1 / 2 / 3", ["1", "2", "3"], default="1")


def build_imported_module_items():
    print()
    print("准备导入一个已有模板作为模块。")
    imported = clone_macro_items(load_template())
    if not imported:
        print("这个模板是空的，不能导入。")
        return []

    print()
    print("导入模板内容预览：")
    show_items(imported)
    show_execution_plan(imported, title="导入模板执行计划预览", detail=False)

    mode = ask_import_mode()

    if mode == "1":
        result = imported

    elif mode == "2":
        default_name = "导入模块重复块"
        name = input(f"给这个模块重复块起名，直接回车默认：{default_name}\n名称：").strip() or default_name
        times = ask_int("这个导入模块要重复几次？直接回车默认 1：", 1)
        if times <= 0:
            print("重复次数必须大于 0。")
            sys.exit(1)
        result = [{
            "kind": "repeat",
            "name": name,
            "times": times,
            "items": imported,
        }]

    else:
        index = choose_top_level_index(imported, "请选择要导入的模板顶层项目编号")
        if index is None:
            return []
        result = [clone_macro_items([imported[index - 1]])[0]]

    if ask_yes_no("是否对这次导入的模块先做数值调整", default=False):
        numeric_transform_menu(result, "导入模块")

    print()
    print("即将插入的模块内容：")
    show_items(result)
    show_execution_plan(result, title="即将插入模块的执行计划", detail=False)
    if not ask_yes_no("确认插入当前流程吗", default=True):
        print("已取消本次导入。")
        return []

    return result


def insert_items_interactive(items, additions):
    if not additions:
        return False

    if not items:
        items.extend(additions)
        print(f"当前流程原本为空，已插入 {len(additions)} 个顶层项目。")
        return True

    print()
    print("请选择插入位置：")
    print("1 = 追加到当前流程末尾")
    print("2 = 插入到某个顶层项目之前")
    print("3 = 插入到某个顶层项目之后")
    choice = ask_choice("请输入 1 / 2 / 3", ["1", "2", "3"], default="1")

    if choice == "1":
        items.extend(additions)
        print(f"已追加 {len(additions)} 个顶层项目到末尾。")
        return True

    index = choose_top_level_index(items, "请选择参照的顶层项目编号")
    if index is None:
        return False

    insert_at = index - 1 if choice == "2" else index
    items[insert_at:insert_at] = additions
    print(f"已在位置 {insert_at + 1} 插入 {len(additions)} 个顶层项目。")
    return True


def delete_top_level_item(items):
    if not items:
        print("当前流程为空，没有可删除项目。")
        return False

    print()
    index = choose_top_level_index(items, "请选择要删除的顶层项目编号")
    if index is None:
        return False

    item = items[index - 1]
    print("准备删除：")
    print(describe_item(item, indent=0, index_text=f"[{index}] "))
    print(f"删除后粗略耗时将从 {seconds_to_hms(estimate_total_duration(items))} 变为 ", end="")
    temp = clone_macro_items(items)
    del temp[index - 1]
    print(seconds_to_hms(estimate_total_duration(temp)))
    if not ask_yes_no("确认删除这个顶层项目吗", default=False):
        print("已取消删除。")
        return False

    del items[index - 1]
    print("已删除。")
    return True


def edit_numeric_scope_interactive(items):
    if not items:
        print("当前流程为空，不能调整。")
        return False

    print()
    print("请选择数值调整范围：")
    print("1 = 整个当前流程")
    print("2 = 选择某一个项目：步骤或重复块，包括重复块内部")
    scope = ask_choice("请输入 1 / 2", ["1", "2"], default="1")

    if scope == "1":
        return numeric_transform_menu(items, "整个当前流程")

    item = choose_any_item(items, "请选择要调整的项目编号")
    if item is None:
        return False
    return numeric_transform_menu([item], item.get("name", "所选项目"))


def make_single_edit_change(obj, field, new_value, path, label):
    old = obj.get(field)
    return [make_change(obj, field, old, new_value, path, label)]


def edit_repeat_block_interactive(block, path_text):
    changed = False
    while True:
        print()
        print(f"【精细编辑重复块 {path_text}】")
        print(f"名称：{block.get('name', '重复块')}")
        print(f"重复次数：{block.get('times', 1)}")
        show_macro_stats(block.get("items", []), "内部内容")
        print("1 = 修改名称")
        print("2 = 修改重复次数")
        print("3 = 对内部内容做批量调整")
        print("9 = 返回")
        choice = ask_choice("请选择", ["1", "2", "3", "9"], default="9")
        if choice == "1":
            new_name = input("请输入新名称：").strip()
            if new_name:
                if preview_and_apply_changes([block], make_single_edit_change(block, "name", new_name, path_text, "重复块名称"), "修改重复块名称"):
                    changed = True
        elif choice == "2":
            new_times = ask_int("请输入新的重复次数，最小 1：", int(block.get("times", 1)))
            if new_times < 1:
                new_times = 1
            if preview_and_apply_changes([block], make_single_edit_change(block, "times", new_times, path_text, "重复块次数"), "修改重复块次数"):
                changed = True
        elif choice == "3":
            if numeric_transform_menu(block.get("items", []), f"{block.get('name', '重复块')} 内部内容"):
                changed = True
        elif choice == "9":
            return changed


def edit_operation_interactive(step, op, op_index, path_text):
    changed = False
    while True:
        print()
        print(f"【精细编辑子动作 {path_text}.{op_index}】")
        print("当前：" + op_description(op))
        kind = op.get("kind")
        print("1 = 修改这个子动作的主要数值/内容")
        if kind == "paste_text":
            print("2 = 修改粘贴前等待 before_wait")
            print("3 = 修改粘贴后等待 after_wait")
            print("4 = 修改是否恢复剪贴板")
        print("9 = 返回")
        valid = ["1", "9"] + (["2", "3", "4"] if kind == "paste_text" else [])
        choice = ask_choice("请选择", valid, default="9")

        if choice == "1":
            changes = []
            label = f"{step.get('name', '步骤')} 子动作 {op_index}"
            if kind in ["left_click", "right_click"]:
                value = ask_int("新的点击次数，最小 1：", int(op.get("count", 1)))
                value = max(1, value)
                changes = make_single_edit_change(op, "count", value, f"{path_text}.{op_index}", label)
            elif kind in ["vertical_wheel", "horizontal_wheel"]:
                value = ask_int("新的滚轮格数，不能为 0：", int(op.get("steps", 1)))
                if value == 0:
                    value = 1
                changes = make_single_edit_change(op, "steps", value, f"{path_text}.{op_index}", label)
            elif kind == "wait":
                value = ask_float("新的等待秒数，最小 0：", float(op.get("seconds", 0)))
                value = max(0.0, value)
                changes = make_single_edit_change(op, "seconds", value, f"{path_text}.{op_index}", label)
            elif kind == "key_press":
                try:
                    combo = input("请输入新的单键，例如 Enter / Tab / F9：").strip()
                    vk_codes, normalized = parse_key_combo(combo)
                    if len(vk_codes) != 1:
                        print("这里是单键子动作，不能输入组合键。")
                        continue
                    changes = [
                        make_change(op, "key", op.get("key"), normalized, f"{path_text}.{op_index}", label),
                        make_change(op, "vk_codes", op.get("vk_codes"), vk_codes, f"{path_text}.{op_index}", label),
                    ]
                except ValueError as e:
                    print(e)
                    continue
            elif kind == "hotkey":
                try:
                    combo = input("请输入新的快捷键，例如 Ctrl+A / Alt+F4：").strip()
                    vk_codes, normalized = parse_key_combo(combo)
                    if len(vk_codes) == 1:
                        print("这是快捷键子动作；如果只要单键，建议重新录制或改为单键。")
                    changes = [
                        make_change(op, "combo", op.get("combo"), normalized, f"{path_text}.{op_index}", label),
                        make_change(op, "vk_codes", op.get("vk_codes"), vk_codes, f"{path_text}.{op_index}", label),
                    ]
                except ValueError as e:
                    print(e)
                    continue
            elif kind == "paste_text":
                source = op.get("source", "fixed")
                print("当前文字来源：", source)
                print("1 = 改为固定文字")
                print("2 = 改为 txt 文件路径")
                print("3 = 改为运行时输入")
                sub = ask_choice("请选择", ["1", "2", "3"], default="1")
                if sub == "1":
                    text = read_fixed_text_interactive("新的固定文字")
                    changes = [
                        make_change(op, "source", op.get("source"), "fixed", f"{path_text}.{op_index}", label),
                        make_change(op, "text", op.get("text", ""), text, f"{path_text}.{op_index}", label),
                    ]
                elif sub == "2":
                    path = input("请输入 txt 文件路径：").strip().strip('"')
                    changes = [
                        make_change(op, "source", op.get("source"), "file", f"{path_text}.{op_index}", label),
                        make_change(op, "path", op.get("path", ""), path, f"{path_text}.{op_index}", label),
                    ]
                else:
                    runtime_label = input("运行时输入名称，例如 请假理由 / 日期：").strip() or op.get("label", "运行时输入")
                    runtime_mode = ask_runtime_text_mode()
                    changes = [
                        make_change(op, "source", op.get("source"), "runtime", f"{path_text}.{op_index}", label),
                        make_change(op, "label", op.get("label", "运行时输入"), runtime_label, f"{path_text}.{op_index}", label),
                        make_change(op, "runtime_input_mode", op.get("runtime_input_mode"), runtime_mode, f"{path_text}.{op_index}", label),
                        make_change(op, "multiline", op.get("multiline", False), runtime_mode == "multiline", f"{path_text}.{op_index}", label),
                    ]
            elif kind == "confirm":
                message = input("新的暂停提示文字：").strip() or op.get("message", "请确认当前状态，按 F9 继续，按 Esc 取消。")
                changes = make_single_edit_change(op, "message", message, f"{path_text}.{op_index}", label)
            else:
                print("未知子动作类型，暂不支持精细编辑。")
                continue

            if changes and preview_and_apply_changes([step], changes, "精细修改子动作"):
                changed = True

        elif choice in ["2", "3"]:
            field = "before_wait" if choice == "2" else "after_wait"
            value = ask_float(f"请输入新的 {field} 秒数，最小 0：", float(op.get(field, 0)))
            value = max(0.0, value)
            if preview_and_apply_changes([step], make_single_edit_change(op, field, value, f"{path_text}.{op_index}", f"粘贴子动作 {field}"), f"修改 {field}"):
                changed = True
        elif choice == "4":
            value = ask_yes_no("粘贴后是否恢复原剪贴板", default=bool(op.get("restore_clipboard", True)))
            if preview_and_apply_changes([step], make_single_edit_change(op, "restore_clipboard", value, f"{path_text}.{op_index}", "恢复剪贴板"), "修改恢复剪贴板设置"):
                changed = True
        elif choice == "9":
            return changed


def edit_step_interactive(step, path_text):
    changed = False
    while True:
        print()
        print(f"【精细编辑步骤 {path_text}】")
        print(describe_step(step))
        print("1 = 修改步骤名称")
        print("2 = 修改锚点 X/Y 坐标")
        print("3 = 重新读取当前鼠标位置作为锚点")
        print("4 = 修改步骤结束后等待 wait_after_step")
        print("5 = 编辑某个子动作")
        print("6 = 删除最后一个子动作")
        print("9 = 返回")
        choice = ask_choice("请选择", ["1", "2", "3", "4", "5", "6", "9"], default="9")

        if choice == "1":
            new_name = input("请输入新步骤名称：").strip()
            if new_name:
                if preview_and_apply_changes([step], make_single_edit_change(step, "name", new_name, path_text, "步骤名称"), "修改步骤名称"):
                    changed = True
        elif choice == "2":
            new_x = ask_int("新的 X 坐标：", int(step.get("x", 0)))
            new_y = ask_int("新的 Y 坐标：", int(step.get("y", 0)))
            changes = [
                make_change(step, "x", step.get("x"), new_x, path_text, "步骤锚点"),
                make_change(step, "y", step.get("y"), new_y, path_text, "步骤锚点"),
            ]
            if preview_and_apply_changes([step], changes, "修改步骤锚点"):
                changed = True
        elif choice == "3":
            x, y = capture_point_by_enter("新的步骤锚点")
            changes = [
                make_change(step, "x", step.get("x"), x, path_text, "步骤锚点"),
                make_change(step, "y", step.get("y"), y, path_text, "步骤锚点"),
            ]
            if preview_and_apply_changes([step], changes, "重新读取锚点"):
                changed = True
        elif choice == "4":
            value = ask_float("新的步骤结束等待秒数，最小 0：", float(step.get("wait_after_step", DEFAULT_WAIT_AFTER_STEP)))
            value = max(0.0, value)
            if preview_and_apply_changes([step], make_single_edit_change(step, "wait_after_step", value, path_text, "步骤结束等待"), "修改步骤结束等待"):
                changed = True
        elif choice == "5":
            ops = step.get("operations", [])
            if not ops:
                print("这个步骤没有子动作。")
                continue
            for i, op in enumerate(ops, start=1):
                print(f"{i} = {op_description(op)}")
            raw = input("请选择子动作编号：").strip()
            if not raw.isdigit() or int(raw) < 1 or int(raw) > len(ops):
                print("编号不合法。")
                continue
            if edit_operation_interactive(step, ops[int(raw) - 1], int(raw), path_text):
                changed = True
        elif choice == "6":
            ops = step.get("operations", [])
            if not ops:
                print("没有可删除的子动作。")
                continue
            removed = ops[-1]
            print("准备删除最后一个子动作：", op_description(removed))
            if ask_yes_no("确认删除吗", default=False):
                ops.pop()
                changed = True
                print("已删除。")
        elif choice == "9":
            return changed


def fine_edit_interactive(items):
    if not items:
        print("当前流程为空，不能精细编辑。")
        return False
    print()
    path, item = choose_any_item_with_path(items, "请选择要精细编辑的步骤或重复块")
    if item is None:
        return False
    path_text = item_path_text(path)
    if item_is_repeat(item):
        return edit_repeat_block_interactive(item, path_text)
    return edit_step_interactive(item, path_text)


def show_execution_plan(items, title="执行计划 / 耗时估算", detail=True):
    print()
    print(f"【{title}】")
    show_macro_stats(items, "流程统计")
    print(f"粗略完整执行耗时：{seconds_to_hms(estimate_total_duration(items))}")
    print("说明：这里只估算脚本内等待、点击间隔、粘贴前后等待；人工确认和网页真实加载不可预测。")
    if not detail:
        return
    print("-" * 88)
    for path, item in iter_items_with_paths(items):
        p = item_path_text(path)
        if item_is_repeat(item):
            print(f"{p} 重复块：{item.get('name', '重复块')} × {item.get('times', 1)}，估算 {seconds_to_hms(estimate_item_duration(item))}")
        else:
            print(f"{p} 步骤：{item.get('name', '步骤')}，锚点=({item.get('x')}, {item.get('y')})，估算 {seconds_to_hms(estimate_item_duration(item))}")
            for i, op in enumerate(item.get("operations", []), start=1):
                print(f"    {p}.{i} {op_description(op)}")
            print(f"    结束等待：{item.get('wait_after_step', 0)} 秒")
    print("-" * 88)
    input("按回车返回工作台...")


def composition_workbench(items):
    """执行前的模块化编排工作台：导入、拼接、数值批量调整、精细编辑、撤销、保存。"""
    items = items if items is not None else []
    dirty = False
    undo_stack = []

    while True:
        print()
        print("【模块化编排工作台 · 透明增强版】")
        show_macro_stats(items, "当前流程")
        print(f"粗略完整执行耗时：{seconds_to_hms(estimate_total_duration(items))}")
        print("1 = 显示当前流程详情")
        print("2 = 导入已有模板，作为模块拼接进来")
        print("3 = 对当前流程/某个模块做数值批量调整（先预览，后确认）")
        print("4 = 删除一个顶层项目")
        print("5 = 保存当前编排为新模板")
        print("6 = 撤销上一次修改")
        print("7 = 显示执行计划 / 耗时估算")
        print("8 = 精细编辑某一步 / 某个子动作")
        print("9 = 完成编排，进入执行前等待设置")
        print("0 = 取消脚本")
        print()

        choice = ask_choice("请选择", ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"], default="9")

        if choice == "1":
            show_items(items)

        elif choice == "2":
            additions = build_imported_module_items()
            if additions:
                make_undo_snapshot(items, undo_stack, "导入模板前")
            if insert_items_interactive(items, additions):
                dirty = True
                show_macro_stats(items, "导入后当前流程")

        elif choice == "3":
            make_undo_snapshot(items, undo_stack, "数值批量调整前")
            if edit_numeric_scope_interactive(items):
                dirty = True
            else:
                # 没改动就拿掉无用快照。
                if undo_stack and undo_stack[-1]["label"] == "数值批量调整前":
                    undo_stack.pop()

        elif choice == "4":
            make_undo_snapshot(items, undo_stack, "删除顶层项目前")
            if delete_top_level_item(items):
                dirty = True
            else:
                if undo_stack and undo_stack[-1]["label"] == "删除顶层项目前":
                    undo_stack.pop()

        elif choice == "5":
            if not items:
                print("当前流程为空，不能保存。")
            else:
                save_template(items)
                dirty = False

        elif choice == "6":
            restored = restore_last_undo(undo_stack)
            if restored is not None:
                items = restored
                dirty = True
                print("已撤销。")
                show_macro_stats(items, "撤销后当前流程")

        elif choice == "7":
            show_execution_plan(items, detail=True)

        elif choice == "8":
            make_undo_snapshot(items, undo_stack, "精细编辑前")
            if fine_edit_interactive(items):
                dirty = True
            else:
                if undo_stack and undo_stack[-1]["label"] == "精细编辑前":
                    undo_stack.pop()

        elif choice == "9":
            if not items:
                print("当前流程还是空的。请先导入模板或录制步骤。")
                continue
            print()
            show_execution_plan(items, title="执行前最后预览", detail=False)
            if not ask_yes_no("确认当前编排可以进入执行前等待设置吗", default=True):
                continue
            if dirty and ask_yes_no("当前编排有改动，是否先保存成模板", default=True):
                save_template(items)
                dirty = False
            return items

        elif choice == "0":
            print("已取消。")
            sys.exit(0)


# =========================
# 执行宏步骤
# =========================

def resolve_paste_text(op):
    source = op.get("source", "fixed")
    if source == "fixed":
        return op.get("text", "")
    if source == "file":
        path = Path(os.path.expandvars(op.get("path", ""))).expanduser()
        if not path.exists():
            raise RuntimeError(f"文本文件不存在：{path}")
        return path.read_text(encoding="utf-8")
    if source == "runtime":
        label = op.get("label", "运行时输入")
        mode = op.get("runtime_input_mode")
        if mode is None:
            # 兼容旧模板：旧版只有 multiline 布尔值。
            mode = "multiline" if op.get("multiline", False) else "single"

        print()
        print(f"请输入【{label}】的内容。")
        if mode == "clipboard":
            input("请先把要粘贴的内容复制到剪贴板，然后回到这里按回车读取：")
            text = get_clipboard_text()
            if text is None:
                raise RuntimeError("剪贴板读取失败，可能被其他程序占用。")
            print(f"已从剪贴板读取 {len(text)} 个字符。")
            return text
        if mode == "multiline":
            return read_multiline_text(title=label, ask_marker=True, confirm=True)
        return input("内容：")
    raise RuntimeError(f"未知文字来源：{source}")


def perform_operation(op):
    kind = op.get("kind")

    if kind == "left_click":
        count = int(op.get("count", 1))
        for i in range(count):
            check_cancel()
            send_left_click_once()
            if i < count - 1:
                pause_with_cancel(INNER_CLICK_INTERVAL)

    elif kind == "right_click":
        count = int(op.get("count", 1))
        for i in range(count):
            check_cancel()
            send_right_click_once()
            if i < count - 1:
                pause_with_cancel(INNER_CLICK_INTERVAL)

    elif kind == "vertical_wheel":
        send_vertical_wheel(int(op.get("steps", 0)))

    elif kind == "horizontal_wheel":
        send_horizontal_wheel(int(op.get("steps", 0)))

    elif kind == "wait":
        pause_with_cancel(float(op.get("seconds", 0)))

    elif kind == "key_press":
        vk_codes = op.get("vk_codes")
        if not vk_codes:
            vk_codes, _ = parse_key_combo(op.get("key", ""))
        send_key_press(int(vk_codes[0]))

    elif kind == "hotkey":
        vk_codes = op.get("vk_codes")
        if not vk_codes:
            vk_codes, _ = parse_key_combo(op.get("combo", ""))
        send_hotkey([int(vk) for vk in vk_codes])

    elif kind == "paste_text":
        before_wait = float(op.get("before_wait", 0))
        after_wait = float(op.get("after_wait", 0))
        restore = bool(op.get("restore_clipboard", True))

        pause_with_cancel(before_wait)
        text = resolve_paste_text(op)
        old_clipboard = get_clipboard_text() if restore else None
        set_clipboard_text(text)
        send_hotkey([VK_CONTROL, VK_NAME_MAP["V"]])
        pause_with_cancel(after_wait)
        if restore and old_clipboard is not None:
            set_clipboard_text(old_clipboard)

    elif kind == "confirm":
        message = op.get("message", "请确认当前状态，按 F9 继续，按 Esc 取消。")
        print()
        print(message)
        print("等待中：按 F9 继续，按 Esc 取消，鼠标移到左上角也可取消。")
        while True:
            check_cancel()
            if is_key_down(VK_F9):
                wait_key_release(VK_F9)
                print("已确认，继续执行。")
                break
            time.sleep(0.05)

    else:
        raise RuntimeError(f"未知子动作类型：{kind}")


def perform_step(step, index_text=""):
    x = step["x"]
    y = step["y"]
    name = step.get("name", "步骤")

    print()
    if index_text:
        print(f"正在执行 {index_text}：{name}，锚点=({x}, {y})")
    else:
        print(f"正在执行：{name}，锚点=({x}, {y})")

    set_cursor_position(x, y)
    pause_with_cancel(AFTER_MOVE_DELAY)

    ops = step.get("operations", [])
    for op_index, op in enumerate(ops, start=1):
        check_cancel()
        print(f"  子动作 {op_index}/{len(ops)}：{op_description(op)}")
        perform_operation(op)

    wait_after = float(step.get("wait_after_step", 0))
    if wait_after > 0:
        print(f"步骤结束，等待 {wait_after} 秒。")
        pause_with_cancel(wait_after)


def execute_item(item, index_text=""):
    if item_is_repeat(item):
        name = item.get("name", "重复块")
        times = int(item.get("times", 1))
        children = item.get("items", [])
        print()
        print(f"进入 {index_text}{name}：共 {len(children)} 个项目，重复 {times} 次。")
        for round_index in range(1, times + 1):
            check_cancel()
            print()
            print(f"--- {name}：第 {round_index}/{times} 轮开始 ---")
            for child_index, child in enumerate(children, start=1):
                execute_item(child, f"{index_text}{name} 第{round_index}轮.{child_index}")
            print(f"--- {name}：第 {round_index}/{times} 轮结束 ---")
        print(f"离开 {name}。")
        return

    perform_step(item, index_text=index_text)


def execute_steps(items):
    print()
    print("开始执行宏步骤 / 重复块。")
    print("=" * 70)

    for index, item in enumerate(items, start=1):
        check_cancel()
        execute_item(item, f"第 {index}/{len(items)} 项")

    print("=" * 70)
    print("全部宏步骤 / 重复块执行完成。")


# =========================
# 总等待与主菜单
# =========================

def ask_start_mode():
    print()
    print("请选择启动方式：")
    print("1 = 新建录制")
    print("2 = 加载已有模板")
    print("3 = 模块化编排：从空流程开始拼接多个模板")
    print()

    while True:
        choice = input("请输入 1 / 2 / 3：").strip()
        if choice == "1":
            return "record"
        if choice == "2":
            return "load"
        if choice == "3":
            return "compose"
        print("输入不对，请输入 1、2 或 3。")


def ask_record_mode():
    print()
    print("请选择录制模式：")
    print("1 = 点位宏步骤模式：每次记录一个锚点")
    print("2 = 区块中心宏步骤模式：每次记录两个角点并计算区块中心")
    print()

    while True:
        choice = input("请输入 1 或 2：").strip()
        if choice == "1":
            return "points"
        if choice == "2":
            return "blocks"
        print("输入不对，请输入 1 或 2。")


def ask_delay():
    raw = input("请输入总等待秒数，例如 10、60、300，直接回车默认 0：").strip()
    if raw == "":
        return 0.0
    try:
        value = float(raw)
        if value < 0:
            raise ValueError
        return value
    except ValueError:
        print("输入不合法，请输入非负数字。")
        sys.exit(1)


def wait_until_time(delay_seconds):
    if delay_seconds <= 0:
        print("总等待时间为 0，将立即执行。")
        return

    start = time.perf_counter()
    end = start + delay_seconds
    next_print = start

    print()
    print("脚本已进入总等待。")
    print("等待期间请不要锁屏，不要切到 UAC 安全桌面。")
    print("按 Esc 可取消，鼠标移到左上角也可取消。")
    print()

    while True:
        now = time.perf_counter()
        remaining = end - now
        if remaining <= 0:
            break

        check_cancel()

        if now >= next_print:
            x, y = get_cursor_position()
            print(f"剩余约 {remaining:.1f} 秒，当前鼠标位置：({x}, {y})")
            next_print = now + COUNTDOWN_PRINT_INTERVAL

        time.sleep(0.05)


def main():
    print("请假之神 8.0 B版：模块化编排 + 透明调整增强版")
    print("=" * 60)

    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

    if AUTO_ELEVATE and not is_admin() and "--elevated" not in sys.argv:
        print("当前不是管理员权限。")
        print("为了尽可能点击管理员窗口，脚本将请求管理员权限重新运行。")
        print("如果弹出 UAC，请手动点“是”。")
        relaunch_as_admin()

    print("管理员权限：", "是" if is_admin() else "否")

    start_mode = ask_start_mode()

    if start_mode == "load":
        steps = load_template()
    elif start_mode == "compose":
        steps = []
    else:
        record_mode = ask_record_mode()
        if record_mode == "points":
            steps = record_points_mode()
        else:
            steps = record_blocks_mode()

    if not steps and start_mode != "compose":
        print("没有任何宏步骤 / 重复块，脚本退出。")
        input("按回车退出...")
        return

    # 8.0：执行前进入“模块化编排工作台”，支持透明预览、精细编辑、撤销。
    # 这里可以把多个旧模板像积木一样拼接，或者对坐标、等待、重复次数等数值做批量调整。
    steps = composition_workbench(steps)

    if not steps:
        print("没有任何宏步骤 / 重复块，脚本退出。")
        input("按回车退出...")
        return

    show_steps(steps)

    delay = ask_delay()
    a_time = time.strftime("%H:%M:%S")
    print()
    print(f"A 时间点：{a_time}")
    print(f"总等待时间：{delay} 秒")
    print(f"B 时间点 = A + {delay} 秒")

    wait_until_time(delay)

    b_time = time.strftime("%H:%M:%S")
    print()
    print(f"到达 B 时间点：{b_time}")

    try:
        execute_steps(steps)
    except Exception as e:
        print()
        print("执行宏步骤 / 重复块时失败。")
        print("原因：", e)
        print()
        print("常见原因：")
        print("1. 目标窗口权限比脚本更高。")
        print("2. 目标是 UAC 安全桌面。")
        print("3. 目标是游戏、反作弊、安全软件、银行控件。")
        print("4. 屏幕锁定、远程桌面最小化、屏保启动。")
        print("5. 坐标位置变化，目标按钮或输入框不在原来的地方。")
        print("6. 输入框没有获得焦点，可以在粘贴前加：左键点击 + 等待 0.2 秒。")
        print("7. 网页还没加载完，可以在相关步骤前加等待或人工确认。")

    input("按回车退出...")


if __name__ == "__main__":
    main()
