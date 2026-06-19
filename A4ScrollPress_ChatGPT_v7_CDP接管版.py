
import os
import re
import time
import threading
import queue
from pathlib import Path
from datetime import datetime
from io import BytesIO
import tkinter as tk
from tkinter import filedialog, messagebox

from PIL import Image
from playwright.sync_api import sync_playwright

APP_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = Path.home() / "Desktop" / "ChatGPT_A4_PDF_Output_CDP"

DEFAULT_VIEW_W = 1500
DEFAULT_VIEW_H = 1800
DEFAULT_OVERLAP = 300
DEFAULT_WAIT = 0.4
DEFAULT_MAX_PAGES = 10000
DEFAULT_JPEG_QUALITY = 98

INFO_JS = r"""
() => {
  const candidates = [
    document.scrollingElement,
    ...document.querySelectorAll('main, div, section')
  ].filter(el => el && el.scrollHeight > el.clientHeight + 500);

  const scroller = candidates.sort((a, b) =>
    (b.scrollHeight - b.clientHeight) - (a.scrollHeight - a.clientHeight)
  )[0] || document.scrollingElement;

  return {
    top: Math.round(scroller.scrollTop),
    clientHeight: Math.round(scroller.clientHeight),
    scrollHeight: Math.round(scroller.scrollHeight),
    tag: scroller.tagName,
    className: String(scroller.className || "")
  };
}
"""

SCROLL_JS = r"""
(y) => {
  const candidates = [
    document.scrollingElement,
    ...document.querySelectorAll('main, div, section')
  ].filter(el => el && el.scrollHeight > el.clientHeight + 500);

  const scroller = candidates.sort((a, b) =>
    (b.scrollHeight - b.clientHeight) - (a.scrollHeight - a.clientHeight)
  )[0] || document.scrollingElement;

  scroller.scrollTop = y;

  return {
    top: Math.round(scroller.scrollTop),
    clientHeight: Math.round(scroller.clientHeight),
    scrollHeight: Math.round(scroller.scrollHeight),
    tag: scroller.tagName,
    className: String(scroller.className || "")
  };
}
"""

SIMPLE_MODE_JS = r"""
() => {
  const old = document.getElementById('a4scrollpress-cdp-simple-style');
  if (old) old.remove();
  const style = document.createElement('style');
  style.id = 'a4scrollpress-cdp-simple-style';
  style.textContent = `
    nav, aside, header, [data-testid="sidebar"], [class*="sidebar"], [class*="sticky"], [class*="fixed"] {
      visibility: hidden !important;
    }
    body { background: white !important; }
  `;
  document.documentElement.appendChild(style);
  return true;
}
"""

def now():
    return datetime.now().strftime("%H:%M:%S")

def log_put(q, msg):
    q.put(f"[{now()}] {msg}")

def extract_urls(text: str):
    pattern = r"https?://[^\s，,。；;<>\"']+"
    urls = re.findall(pattern, text)
    out, seen = [], set()
    for u in urls:
        u = u.strip().strip("。；;,，)）]")
        if "chatgpt.com" not in u and "chat.openai.com" not in u:
            continue
        if u not in seen:
            seen.add(u); out.append(u)
    return out

def safe_filename(s: str, n=80):
    s = re.sub(r'[\\/:*?"<>|]+', "_", s or "untitled")
    s = re.sub(r"\s+", " ", s).strip()
    return (s[:n] or "untitled")

def write_pdf_from_images(image_paths, pdf_path: Path, jpeg_quality: int = 86):
    page_w = 600.0
    page_h = 720.0
    image_paths = list(image_paths)
    if not image_paths:
        raise RuntimeError("没有截图，无法生成 PDF。")

    catalog_id = 1
    pages_id = 2
    obj_count = 2 + 3 * len(image_paths)
    offsets = [0] * (obj_count + 1)

    def obj_ids(i):
        base = 3 + i * 3
        return base, base + 1, base + 2

    def write_obj(f, obj_id, body_bytes):
        offsets[obj_id] = f.tell()
        f.write(f"{obj_id} 0 obj\n".encode("ascii"))
        f.write(body_bytes)
        if not body_bytes.endswith(b"\n"):
            f.write(b"\n")
        f.write(b"endobj\n")

    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with open(pdf_path, "wb") as f:
        f.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        kids = " ".join(f"{obj_ids(i)[0]} 0 R" for i in range(len(image_paths)))
        write_obj(f, catalog_id, f"<< /Type /Catalog /Pages {pages_id} 0 R >>\n".encode("ascii"))
        write_obj(f, pages_id, f"<< /Type /Pages /Kids [{kids}] /Count {len(image_paths)} >>\n".encode("ascii"))

        for i, path in enumerate(image_paths):
            page_id, content_id, image_id = obj_ids(i)
            im_name = f"Im{i+1}"
            img = Image.open(path).convert("RGB")
            w, h = img.size
            bio = BytesIO()
            img.save(bio, format="JPEG", quality=int(jpeg_quality), optimize=True)
            jpg = bio.getvalue()

            page_body = (
                f"<< /Type /Page /Parent {pages_id} 0 R "
                f"/MediaBox [0 0 {page_w:.3f} {page_h:.3f}] "
                f"/Resources << /XObject << /{im_name} {image_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>\n"
            ).encode("ascii")
            write_obj(f, page_id, page_body)

            content = f"q\n{page_w:.3f} 0 0 {page_h:.3f} 0 0 cm\n/{im_name} Do\nQ\n".encode("ascii")
            offsets[content_id] = f.tell()
            f.write(f"{content_id} 0 obj\n".encode("ascii"))
            f.write(f"<< /Length {len(content)} >>\nstream\n".encode("ascii"))
            f.write(content)
            f.write(b"endstream\nendobj\n")

            offsets[image_id] = f.tell()
            f.write(f"{image_id} 0 obj\n".encode("ascii"))
            f.write((
                f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} "
                f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode "
                f"/Length {len(jpg)} >>\nstream\n"
            ).encode("ascii"))
            f.write(jpg)
            f.write(b"\nendstream\nendobj\n")

        xref_start = f.tell()
        f.write(f"xref\n0 {obj_count + 1}\n".encode("ascii"))
        f.write(b"0000000000 65535 f \n")
        for obj_id in range(1, obj_count + 1):
            f.write(f"{offsets[obj_id]:010d} 00000 n \n".encode("ascii"))
        f.write((
            f"trailer\n<< /Size {obj_count + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_start}\n%%EOF\n"
        ).encode("ascii"))

def open_folder(path: Path):
    try:
        os.startfile(str(path))
    except Exception:
        pass

def capture_url(page, url, out_dir, idx, total, cfg, log_q, stop_event):
    log_put(log_q, f"处理第 {idx}/{total} 个链接：{url}")
    page.set_viewport_size({"width": cfg["view_w"], "height": cfg["view_h"]})
    page.goto(url, wait_until="domcontentloaded", timeout=120000)
    time.sleep(15)

    if "/api/auth/error" in page.url:
        log_put(log_q, "警告：打开目标链接后落入 /api/auth/error。请确认这个 Edge 真实窗口已经登录 ChatGPT，且不要用深链接先登录。")
        return

    if cfg["simple_mode"]:
        try:
            page.evaluate(SIMPLE_MODE_JS)
            log_put(log_q, "已启用简洁模式。")
        except Exception as e:
            log_put(log_q, f"简洁模式失败：{e!r}")

    try:
        page.wait_for_selector("[data-message-author-role]", timeout=130000)
        log_put(log_q, "检测到 ChatGPT 消息块。")
    except Exception:
        log_put(log_q, "警告：没有检测到消息块，仍尝试截图。")

    title = safe_filename(page.title() or "chatgpt_capture")
    folder = out_dir / f"{idx:03d}_{title}"
    img_dir = folder / "pages"
    img_dir.mkdir(parents=True, exist_ok=True)

    info = page.evaluate(SCROLL_JS, 0)
    time.sleep(cfg["wait_after_scroll"])
    log_put(log_q, f"滚动容器：{info}")

    paths = []
    y = 0; page_no = 1; last_top = -1; stuck = 0

    while not stop_event.is_set():
        info = page.evaluate(SCROLL_JS, y)
        time.sleep(cfg["wait_after_scroll"])
        shot = img_dir / f"page_{page_no:04d}.png"
        page.screenshot(path=str(shot), full_page=False, timeout=60000)
        paths.append(shot)
        log_put(log_q, f"截图 {page_no:04d}: {info['top']} / {info['scrollHeight']}")

        info2 = page.evaluate(INFO_JS)
        top, ch, sh = info2["top"], info2["clientHeight"], info2["scrollHeight"]
        if top + ch >= sh - 5:
            break
        if top == last_top:
            stuck += 1
        else:
            stuck = 0
        if stuck >= 15:
            log_put(log_q, "滚动位置不变，停止，防止死循环。")
            break
        last_top = top
        y = top + max(200, ch - cfg["overlap"])
        page_no += 1
        if page_no > cfg["max_pages"]:
            log_put(log_q, f"达到最大页数 {cfg['max_pages']}，停止。")
            break

    if stop_event.is_set():
        log_put(log_q, "已停止，未生成 PDF。")
        return

    pdf = folder / f"{idx:03d}_{title}.pdf"
    log_put(log_q, "正在合成 PDF……")
    write_pdf_from_images(paths, pdf, cfg["jpeg_quality"])
    log_put(log_q, f"完成 PDF：{pdf}")

    if not cfg["keep_png"]:
        for p in paths:
            try: p.unlink()
            except Exception: pass
        try: img_dir.rmdir()
        except Exception: pass

def run_worker(urls, out_dir, cdp_url, cfg, log_q, stop_event):
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            log_put(log_q, f"正在连接已经登录的 Edge：{cdp_url}")
            browser = p.chromium.connect_over_cdp(cdp_url)
            if not browser.contexts:
                raise RuntimeError("已连接 CDP，但没有找到浏览器上下文。")
            context = browser.contexts[0]
            # Prefer an existing ChatGPT page if any, otherwise create a new page.
            pages = context.pages
            page = None
            for pg in pages:
                try:
                    if "chatgpt.com" in pg.url:
                        page = pg; break
                except Exception:
                    pass
            if page is None:
                page = context.new_page()
            log_put(log_q, "已接管真实 Edge。请确认这个 Edge 里已经登录 ChatGPT。")

            for i, url in enumerate(urls, 1):
                if stop_event.is_set(): break
                capture_url(page, url, out_dir, i, len(urls), cfg, log_q, stop_event)

            browser.close()
        if stop_event.is_set():
            log_put(log_q, "任务已停止。")
        else:
            log_put(log_q, "全部任务完成。")
            if cfg["open_output"]:
                open_folder(out_dir)
    except Exception as e:
        log_put(log_q, f"任务错误：{e!r}")
        log_put(log_q, "确认步骤：1 关闭所有 Edge；2 用带 --remote-debugging-port=9222 的命令重新打开 Edge；3 在该 Edge 中确认 ChatGPT 已登录；4 再点本工具开始。")

class App:
    def __init__(self, root):
        self.root = root
        root.title("A4ScrollPress v7 - 接管已登录 Edge/CDP")
        root.geometry("1080x800")
        self.log_q = queue.Queue()
        self.stop_event = threading.Event()
        self.thread = None

        tk.Label(root, text="粘贴 ChatGPT 链接：可一行一个，也可以写 1. 2. 3. 编号").pack(anchor="w", padx=10, pady=(8,2))
        self.url_text = tk.Text(root, height=7, wrap="word")
        self.url_text.pack(fill="x", padx=10)

        frame = tk.Frame(root); frame.pack(fill="x", padx=10, pady=6)
        tk.Label(frame, text="CDP地址：").pack(side="left")
        self.cdp_url = tk.StringVar(value="http://127.0.0.1:9222")
        tk.Entry(frame, textvariable=self.cdp_url, width=32).pack(side="left", padx=6)

        opts = tk.Frame(root); opts.pack(fill="x", padx=10, pady=6)
        self.simple_var = tk.BooleanVar(value=False)
        self.keep_png_var = tk.BooleanVar(value=True)
        self.open_output_var = tk.BooleanVar(value=True)
        tk.Checkbutton(opts, text="简洁模式：尝试隐藏侧栏/顶部栏/固定元素", variable=self.simple_var).grid(row=0,column=0,sticky="w")
        tk.Checkbutton(opts, text="保留每页 PNG 截图", variable=self.keep_png_var).grid(row=1,column=0,sticky="w")
        tk.Checkbutton(opts, text="完成后自动打开输出文件夹", variable=self.open_output_var).grid(row=2,column=0,sticky="w")

        self.view_w = tk.StringVar(value=str(DEFAULT_VIEW_W))
        self.view_h = tk.StringVar(value=str(DEFAULT_VIEW_H))
        self.overlap = tk.StringVar(value=str(DEFAULT_OVERLAP))
        self.wait = tk.StringVar(value=str(DEFAULT_WAIT))
        self.jpeg_quality = tk.StringVar(value=str(DEFAULT_JPEG_QUALITY))
        self.max_pages = tk.StringVar(value=str(DEFAULT_MAX_PAGES))
        labels = [("宽 px", self.view_w), ("高 px", self.view_h), ("重叠 px", self.overlap), ("滚动等待秒", self.wait), ("JPEG质量", self.jpeg_quality), ("最大页数", self.max_pages)]
        for r,(lab,var) in enumerate(labels):
            tk.Label(opts, text=lab).grid(row=r,column=1,padx=(50,5),sticky="e")
            tk.Entry(opts, textvariable=var, width=10).grid(row=r,column=2,sticky="w")

        out_frame = tk.Frame(root); out_frame.pack(fill="x", padx=10, pady=6)
        tk.Label(out_frame, text="输出文件夹：").pack(side="left")
        self.output_dir = tk.StringVar(value=str(DEFAULT_OUTPUT_DIR))
        tk.Entry(out_frame, textvariable=self.output_dir).pack(side="left", fill="x", expand=True, padx=5)
        tk.Button(out_frame, text="选择", command=self.choose_output).pack(side="left")

        help_text = "先用说明里的 PowerShell 命令启动真实 Edge（带 --remote-debugging-port=9222），并确认该 Edge 已登录 ChatGPT。"
        tk.Label(root, text=help_text, fg="#555").pack(anchor="w", padx=10)

        btn = tk.Frame(root); btn.pack(fill="x", padx=10, pady=6)
        tk.Button(btn, text="开始接管并截图", command=self.start).pack(side="left")
        tk.Button(btn, text="停止", command=self.stop).pack(side="left", padx=8)
        tk.Button(btn, text="打开输出文件夹", command=lambda: open_folder(Path(self.output_dir.get()).expanduser())).pack(side="left", padx=8)

        tk.Label(root, text="运行日志：").pack(anchor="w", padx=10)
        self.log_text = tk.Text(root, height=22, wrap="word")
        self.log_text.pack(fill="both", expand=True, padx=10, pady=(0,10))
        self.root.after(200, self.flush_logs)

    def choose_output(self):
        p = filedialog.askdirectory()
        if p: self.output_dir.set(p)

    def stop(self):
        self.stop_event.set()
        self.log("已请求停止。")

    def log(self,msg):
        self.log_text.insert("end", msg+"\n"); self.log_text.see("end")

    def flush_logs(self):
        while not self.log_q.empty():
            self.log(self.log_q.get())
        self.root.after(200, self.flush_logs)

    def start(self):
        if self.thread and self.thread.is_alive():
            messagebox.showwarning("正在运行", "已有任务正在运行。")
            return
        urls = extract_urls(self.url_text.get("1.0","end"))
        if not urls:
            messagebox.showerror("没有链接", "没有识别到 ChatGPT 链接。")
            return
        try:
            cfg = {
                "simple_mode": self.simple_var.get(),
                "keep_png": self.keep_png_var.get(),
                "open_output": self.open_output_var.get(),
                "view_w": int(self.view_w.get()),
                "view_h": int(self.view_h.get()),
                "overlap": int(self.overlap.get()),
                "wait_after_scroll": float(self.wait.get()),
                "jpeg_quality": int(self.jpeg_quality.get()),
                "max_pages": int(self.max_pages.get()),
            }
        except Exception:
            messagebox.showerror("参数错误", "宽/高/重叠/等待/JPEG质量/最大页数必须是数字。")
            return
        self.stop_event.clear()
        out = Path(self.output_dir.get()).expanduser()
        self.log("="*70)
        self.log(f"识别到 {len(urls)} 个链接。CDP={self.cdp_url.get()}")
        self.thread = threading.Thread(target=run_worker, args=(urls, out, self.cdp_url.get(), cfg, self.log_q, self.stop_event), daemon=True)
        self.thread.start()

def main():
    root = tk.Tk()
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
