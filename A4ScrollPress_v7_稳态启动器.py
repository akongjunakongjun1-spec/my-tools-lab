# -*- coding: utf-8 -*-
"""
A4ScrollPress v7 稳态启动器（纯 Python 版）

作用：
1. 自动按 9222 调试端口启动 Microsoft Edge，并打开 https://chatgpt.com
2. 自动定位你的 A4ScrollPress v7 CDP 接管版 Python 主程序
3. 备份并写入稳态默认参数：
   - 简洁模式默认关闭
   - 6:5 页面比例：1500 x 1800
   - 大重叠：700 px，宁可多页也尽量不漏字
   - 滚动等待：0.8 秒，不超过 1 秒
   - JPEG 质量：98
   - 最大页数：10000
   - PDF 页面比例同步改为 600 x 720（6:5）
4. 启动 v7 主程序

只用 Python，不用 bat。
"""

from __future__ import annotations

import os
import re
import sys
import time
import json
import shutil
import socket
import subprocess
import urllib.request
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import messagebox, filedialog
except Exception:
    tk = None
    messagebox = None
    filedialog = None


# ====== 这里是你的 v7 工具目录 ======
TARGET_DIR = Path(r"C:\Users\Administrator\Documents\新建文件夹\新建文件夹 (2)\A4ScrollPress_ChatGPT_v7_CDP接管版")

# ====== 你要的稳态参数 ======
STABLE_VIEW_W = 1500
STABLE_VIEW_H = 1800          # 高/宽 = 6/5
STABLE_OVERLAP = 300          # 重叠大：宁可多页，不要漏印
STABLE_WAIT = 0.4             # 不超过 1 秒
STABLE_MAX_PAGES = 10000
STABLE_JPEG_QUALITY = 98
PDF_PAGE_W = 600.0
PDF_PAGE_H = 720.0            # 高/宽 = 6/5

CDP_PORT = 9222
CDP_URL = f"http://127.0.0.1:{CDP_PORT}"
START_URL = "https://chatgpt.com"

REPORT_NAME = "A4ScrollPress_v7_稳态启动器_运行报告.txt"


def log(lines: list[str], msg: str) -> None:
    print(msg)
    lines.append(msg)


def wait_enter_if_console() -> None:
    if sys.stdout and sys.stdout.isatty():
        try:
            input("\n按 Enter 退出……")
        except Exception:
            pass


def message_yes_no(title: str, text: str) -> bool:
    if messagebox:
        root = tk.Tk()
        root.withdraw()
        try:
            return bool(messagebox.askyesno(title, text))
        finally:
            root.destroy()
    print(title)
    print(text)
    ans = input("输入 y 继续，其他键取消：").strip().lower()
    return ans == "y"


def message_info(title: str, text: str) -> None:
    if messagebox:
        root = tk.Tk()
        root.withdraw()
        try:
            messagebox.showinfo(title, text)
        finally:
            root.destroy()
    else:
        print(title)
        print(text)


def find_edge_exe() -> Path | None:
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / r"Microsoft\Edge\Application\msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / r"Microsoft\Edge\Application\msedge.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / r"Microsoft\Edge\Application\msedge.exe",
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def is_port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def cdp_version_ok() -> bool:
    try:
        with urllib.request.urlopen(f"{CDP_URL}/json/version", timeout=1.5) as r:
            data = r.read(2048).decode("utf-8", "replace")
            return "Browser" in data or "webSocketDebuggerUrl" in data
    except Exception:
        return False


def start_edge_cdp(lines: list[str]) -> None:
    edge = find_edge_exe()
    if not edge:
        raise FileNotFoundError("没有找到 Microsoft Edge：msedge.exe")

    log(lines, f"[Edge] 使用：{edge}")

    # 先尝试直接启动。若 Edge 已经普通方式开着，端口可能不会生效。
    args = [
        str(edge),
        f"--remote-debugging-port={CDP_PORT}",
        "--remote-allow-origins=*",
        START_URL,
    ]

    log(lines, f"[Edge] 启动 CDP：{CDP_URL}")
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(3)

    if cdp_version_ok():
        log(lines, "[Edge] CDP 端口正常。")
        return

    # 如果端口没有起来，大概率是 Edge 已经普通方式启动，占用了单例。
    should_kill = message_yes_no(
        "Edge 调试端口未开启",
        "检测到 9222 调试端口没有成功开启。\n\n"
        "通常是因为 Edge 已经以普通方式运行，后续再加 --remote-debugging-port 不会生效。\n\n"
        "是否关闭所有 Edge 并重新以 CDP 模式启动？\n\n"
        "点“是”：自动关闭 Edge 并重启。\n"
        "点“否”：不关闭，但 v7 可能无法接管。"
    )

    if not should_kill:
        log(lines, "[Edge] 用户取消关闭 Edge，继续启动 v7。若接管失败，请重新运行并允许关闭 Edge。")
        return

    log(lines, "[Edge] 正在关闭所有 msedge.exe……")
    subprocess.run(["taskkill", "/F", "/IM", "msedge.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)

    log(lines, "[Edge] 重新以 CDP 模式启动 Edge……")
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(3)

    if cdp_version_ok():
        log(lines, "[Edge] CDP 端口正常。")
    else:
        log(lines, "[Edge] 警告：CDP 端口仍未正常响应。v7 可能接管失败。")


def choose_target_file() -> Path:
    if TARGET_DIR.exists():
        # 优先匹配 v7 / CDP 名字
        patterns = [
            "*v7*CDP*.py",
            "*v7*.py",
            "*CDP*.py",
            "A4ScrollPress*.py",
            "*.py",
        ]
        for pat in patterns:
            files = [p for p in TARGET_DIR.glob(pat) if p.is_file() and p.name != Path(__file__).name and "启动器" not in p.name and "恢复" not in p.name]
            if files:
                files.sort(key=lambda p: (len(p.name), p.name))
                return files[0]

    # 找不到就让用户选
    if filedialog:
        root = tk.Tk()
        root.withdraw()
        try:
            file = filedialog.askopenfilename(
                title="请选择 A4ScrollPress v7 CDP 接管版 Python 文件",
                initialdir=str(TARGET_DIR) if TARGET_DIR.exists() else str(Path.home()),
                filetypes=[("Python 文件", "*.py"), ("所有文件", "*.*")]
            )
        finally:
            root.destroy()
        if file:
            return Path(file)

    raise FileNotFoundError(f"没有在目录中找到 v7 Python 文件：{TARGET_DIR}")


def read_text_guess(path: Path) -> tuple[str, str]:
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return path.read_text(encoding=enc), enc
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace"), "utf-8"


def replace_regex(text: str, pattern: str, repl: str, desc: str, results: list[str], flags=re.MULTILINE) -> str:
    new, n = re.subn(pattern, repl, text, count=0, flags=flags)
    results.append(f"{'OK' if n else 'MISS'} | {desc} | 替换 {n} 处")
    return new


def patch_v7_defaults(target: Path, lines: list[str]) -> None:
    text, enc = read_text_guess(target)
    original = text

    backup = target.with_suffix(target.suffix + ".original.bak")
    latest = target.with_suffix(target.suffix + ".before_stable_launcher.bak")
    if not backup.exists():
        shutil.copy2(target, backup)
        log(lines, f"[备份] 已创建原始备份：{backup}")
    shutil.copy2(target, latest)
    log(lines, f"[备份] 已创建本次修改前备份：{latest}")

    results: list[str] = []

    # 常量默认值
    text = replace_regex(text, r"^DEFAULT_VIEW_W\s*=\s*\d+", f"DEFAULT_VIEW_W = {STABLE_VIEW_W}", "默认宽度 1500", results)
    text = replace_regex(text, r"^DEFAULT_VIEW_H\s*=\s*\d+", f"DEFAULT_VIEW_H = {STABLE_VIEW_H}", "默认高度 1800（6:5）", results)
    text = replace_regex(text, r"^DEFAULT_OVERLAP\s*=\s*\d+", f"DEFAULT_OVERLAP = {STABLE_OVERLAP}", "默认重叠 700px", results)
    text = replace_regex(text, r"^DEFAULT_WAIT(?:_AFTER_SCROLL)?\s*=\s*[0-9.]+", f"DEFAULT_WAIT = {STABLE_WAIT}", "默认滚动等待 0.8 秒", results)
    text = replace_regex(text, r"^DEFAULT_MAX_PAGES\s*=\s*\d+", f"DEFAULT_MAX_PAGES = {STABLE_MAX_PAGES}", "默认最大页数 10000", results)
    text = replace_regex(text, r"^DEFAULT_JPEG_QUALITY\s*=\s*\d+", f"DEFAULT_JPEG_QUALITY = {STABLE_JPEG_QUALITY}", "默认 JPEG 质量 98", results)

    # UI 默认简洁模式关闭。兼容常见写法。
    text = replace_regex(
        text,
        r"(self\.simple_var\s*=\s*tk\.BooleanVar\(value=)True(\))",
        r"\1False\2",
        "简洁模式默认关闭",
        results
    )

    # 若有 ttk/tk 布尔变量不是 tk. 前缀，也试一下。
    text = replace_regex(
        text,
        r"(simple_var\s*=\s*(?:tk\.)?BooleanVar\(value=)True(\))",
        r"\1False\2",
        "简洁模式默认关闭（宽松匹配）",
        results
    )

    # PDF 页面尺寸：把常见 A4 points 改成 6:5。
    # 只改 write_pdf 函数常见变量名，避免误伤截图尺寸。
    text = replace_regex(
        text,
        r"(page_w\s*=\s*)595\.276",
        rf"\g<1>{PDF_PAGE_W}",
        "PDF page_w 改为 600",
        results
    )
    text = replace_regex(
        text,
        r"(page_h\s*=\s*)841\.890",
        rf"\g<1>{PDF_PAGE_H}",
        "PDF page_h 改为 720（6:5）",
        results
    )

    # 若 v7 用其它 A4 点数写法，也尝试。
    text = replace_regex(
        text,
        r"(page_w\s*=\s*)595(?:\.0+)?",
        rf"\g<1>{PDF_PAGE_W}",
        "PDF page_w 改为 600（宽松）",
        results
    )
    text = replace_regex(
        text,
        r"(page_h\s*=\s*)842(?:\.0+)?",
        rf"\g<1>{PDF_PAGE_H}",
        "PDF page_h 改为 720（宽松）",
        results
    )

    if text != original:
        target.write_text(text, encoding=enc)
        log(lines, f"[修改] 已写入稳态默认参数：{target}")
    else:
        log(lines, "[修改] 文件内容没有变化：可能 v7 变量名不同，需要手动检查。")

    report = target.parent / REPORT_NAME
    report.write_text(
        "A4ScrollPress v7 稳态启动器运行报告\n"
        f"时间：{time.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"目标文件：{target}\n"
        f"编码：{enc}\n\n"
        "参数目标：\n"
        f"- 简洁模式：默认关闭\n"
        f"- 截图宽高：{STABLE_VIEW_W} x {STABLE_VIEW_H}，长宽比 6:5\n"
        f"- PDF 页面：{PDF_PAGE_W} x {PDF_PAGE_H}，长宽比 6:5\n"
        f"- 重叠：{STABLE_OVERLAP}px\n"
        f"- 滚动等待：{STABLE_WAIT}s\n"
        f"- JPEG质量：{STABLE_JPEG_QUALITY}\n"
        f"- 最大页数：{STABLE_MAX_PAGES}\n\n"
        "替换结果：\n" + "\n".join(results) + "\n\n"
        "启动日志：\n" + "\n".join(lines) + "\n",
        encoding="utf-8"
    )
    log(lines, f"[报告] {report}")


def launch_v7_python(target: Path, lines: list[str]) -> None:
    # 用当前 Python 解释器启动 v7
    py = sys.executable
    log(lines, f"[Python] 使用解释器：{py}")
    log(lines, f"[v7] 启动：{target}")

    # 不阻塞，保留 v7 窗口运行。
    subprocess.Popen([py, str(target)], cwd=str(target.parent))


def main():
    lines: list[str] = []
    try:
        log(lines, "=== A4ScrollPress v7 稳态启动器（纯 Python）===")
        target = choose_target_file()
        log(lines, f"[目标] {target}")

        patch_v7_defaults(target, lines)
        start_edge_cdp(lines)
        launch_v7_python(target, lines)

        message_info(
            "A4ScrollPress v7 已启动",
            "已完成：\n"
            "1. 写入稳态参数\n"
            "2. 启动 Edge CDP 9222\n"
            "3. 启动 v7 Python\n\n"
            "进入 v7 后直接粘贴链接、开始接管即可。\n"
            "注意：简洁模式默认已关闭。"
        )

    except Exception as e:
        err = f"启动器发生错误：{type(e).__name__}: {e}"
        print(err)
        if messagebox:
            root = tk.Tk()
            root.withdraw()
            try:
                messagebox.showerror("A4ScrollPress v7 启动器错误", err)
            finally:
                root.destroy()
        wait_enter_if_console()


if __name__ == "__main__":
    main()
