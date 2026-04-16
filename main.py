from __future__ import annotations

import csv
import json
import os
import subprocess
import threading
import time
import tkinter as tk
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk
from typing import Callable, Iterable
from urllib.parse import quote

from playwright.sync_api import BrowserContext, Page, TimeoutError, sync_playwright


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STORAGE_STATE_PATH = DATA_DIR / "storage_state.json"
HEADERS_PATH = DATA_DIR / "captured_headers.json"
CSV_PATH = DATA_DIR / "xhs_titles.csv"
JSONL_PATH = DATA_DIR / "xhs_titles.jsonl"
SEARCH_URL_TEMPLATE = "https://www.xiaohongshu.com/search_result?keyword={keyword}&source=web_explore_feed"


@dataclass
class NoteResult:
    keyword: str
    rank: int
    title: str
    url: str
    captured_at: str


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def build_search_url(keyword: str) -> str:
    return SEARCH_URL_TEMPLATE.format(keyword=quote(keyword))


def open_context(headless: bool = False) -> tuple:
    ensure_data_dir()
    playwright = sync_playwright().start()
    browser = playwright.chromium.launch(headless=headless)

    context_args = {
        "viewport": {"width": 1440, "height": 960},
        "locale": "zh-CN",
        "timezone_id": "Asia/Shanghai",
    }
    if STORAGE_STATE_PATH.exists():
        context_args["storage_state"] = str(STORAGE_STATE_PATH)

    context = browser.new_context(**context_args)
    return playwright, browser, context


def save_storage_state(context: BrowserContext) -> None:
    ensure_data_dir()
    context.storage_state(path=str(STORAGE_STATE_PATH))


def wait_for_search_results(page: Page) -> None:
    selectors = [
        'section.note-item',
        '[data-testid="note-item"]',
        'a[href*="/explore/"]',
        'a[href*="/discovery/item/"]',
    ]
    for selector in selectors:
        try:
            page.wait_for_selector(selector, timeout=15000)
            return
        except TimeoutError:
            continue
    page.wait_for_timeout(4000)


def normalize_text(value: str) -> str:
    return " ".join(value.split()).strip()


def extract_results_from_dom(page: Page, keyword: str, limit: int) -> list[NoteResult]:
    js = """
    (limit) => {
      const selectors = [
        'section.note-item',
        '[data-testid="note-item"]',
        'div.note-item',
        'div[class*="note-item"]',
      ];

      const seen = new Set();
      const rows = [];

      function pickTitle(node) {
        const titleSelectors = [
          '[class*="title"]',
          '[class*="desc"]',
          'a[title]',
          'img[alt]',
          'span',
          'p',
        ];

        for (const selector of titleSelectors) {
          const match = node.querySelector(selector);
          if (!match) {
            continue;
          }

          const title =
            match.getAttribute('title') ||
            match.getAttribute('alt') ||
            match.textContent ||
            '';
          const cleaned = title.replace(/\\s+/g, ' ').trim();
          if (cleaned) {
            return cleaned;
          }
        }

        const cleaned = (node.textContent || '').replace(/\\s+/g, ' ').trim();
        return cleaned.slice(0, 120);
      }

      function pushFromNode(node) {
        const link = node.querySelector('a[href*="/explore/"], a[href*="/discovery/item/"]');
        if (!link) {
          return;
        }

        const href = link.href || link.getAttribute('href') || '';
        if (!href || seen.has(href)) {
          return;
        }

        const title = pickTitle(node);
        if (!title) {
          return;
        }

        seen.add(href);
        rows.push({ title, url: href });
      }

      for (const selector of selectors) {
        document.querySelectorAll(selector).forEach(pushFromNode);
      }

      if (rows.length === 0) {
        document
          .querySelectorAll('a[href*="/explore/"], a[href*="/discovery/item/"]')
          .forEach((link) => {
            const href = link.href || link.getAttribute('href') || '';
            const title =
              (link.getAttribute('title') || link.textContent || '').replace(/\\s+/g, ' ').trim();
            if (!href || !title || seen.has(href)) {
              return;
            }
            seen.add(href);
            rows.push({ title, url: href });
          });
      }

      return rows.slice(0, limit);
    }
    """
    raw_rows = page.evaluate(js, limit)
    captured_at = datetime.now().isoformat(timespec="seconds")
    results: list[NoteResult] = []
    for index, row in enumerate(raw_rows, start=1):
        title = normalize_text(row.get("title", ""))
        url = row.get("url", "").strip()
        if not title or not url:
            continue
        results.append(
            NoteResult(
                keyword=keyword,
                rank=index,
                title=title,
                url=url,
                captured_at=captured_at,
            )
        )
    return results


def scrape_titles(context: BrowserContext, keyword: str, limit: int) -> list[NoteResult]:
    page = context.new_page()
    try:
        page.goto(build_search_url(keyword), wait_until="domcontentloaded")
        wait_for_search_results(page)
        page.mouse.wheel(0, 1400)
        page.wait_for_timeout(1500)
        return extract_results_from_dom(page, keyword, limit)
    finally:
        page.close()


def save_results(results: list[NoteResult]) -> None:
    ensure_data_dir()

    new_file = not CSV_PATH.exists()
    with CSV_PATH.open("a", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=["captured_at", "keyword", "rank", "title", "url"],
        )
        if new_file:
            writer.writeheader()
        for item in results:
            writer.writerow(asdict(item))

    with JSONL_PATH.open("a", encoding="utf-8") as jsonl_file:
        for item in results:
            jsonl_file.write(json.dumps(asdict(item), ensure_ascii=False) + "\n")


def capture_headers(keyword: str) -> dict[str, object]:
    playwright, browser, context = open_context(headless=False)
    captured: dict[str, object] = {}

    def handle_request(request) -> None:
        url = request.url
        if "xiaohongshu.com" not in url:
            return
        target_keywords = ["search", quote(keyword), keyword]
        if not any(token in url for token in target_keywords):
            return
        captured["url"] = url
        captured["method"] = request.method
        captured["headers"] = request.headers
        captured["captured_at"] = datetime.now().isoformat(timespec="seconds")

    context.on("request", handle_request)
    try:
        page = context.new_page()
        page.goto(build_search_url(keyword), wait_until="domcontentloaded")
        wait_for_search_results(page)
        page.wait_for_timeout(8000)
        if not captured:
            raise RuntimeError("没有自动捕获到搜索请求头，请在打开的浏览器中手动滚动或刷新后再重试。")

        ensure_data_dir()
        with HEADERS_PATH.open("w", encoding="utf-8") as file:
            json.dump(captured, file, ensure_ascii=False, indent=2)
        return captured
    finally:
        context.close()
        browser.close()
        playwright.stop()


class XhsGuiApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("小红书搜索标题采集工具")
        self.root.geometry("980x720")
        self.root.minsize(900, 640)

        self.monitor_stop_event = threading.Event()
        self.monitor_thread: threading.Thread | None = None
        self.busy = False

        self.keyword_var = tk.StringVar(value="咖啡")
        self.limit_var = tk.StringVar(value="10")
        self.interval_var = tk.StringVar(value="30")
        self.rounds_var = tk.StringVar(value="")
        self.headless_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="就绪")

        self._build_layout()
        ensure_data_dir()
        self.log("程序已启动。建议先点击“1. 登录并保存会话”。")

    def _build_layout(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        top = ttk.Frame(self.root, padding=16)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        top.columnconfigure(3, weight=1)

        ttk.Label(top, text="关键词").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=6)
        ttk.Entry(top, textvariable=self.keyword_var).grid(row=0, column=1, sticky="ew", pady=6)

        ttk.Label(top, text="抓取数量").grid(row=0, column=2, sticky="w", padx=(12, 8), pady=6)
        ttk.Entry(top, textvariable=self.limit_var, width=12).grid(row=0, column=3, sticky="ew", pady=6)

        ttk.Label(top, text="间隔(分钟)").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=6)
        ttk.Entry(top, textvariable=self.interval_var).grid(row=1, column=1, sticky="ew", pady=6)

        ttk.Label(top, text="轮次(留空=无限)").grid(row=1, column=2, sticky="w", padx=(12, 8), pady=6)
        ttk.Entry(top, textvariable=self.rounds_var, width=12).grid(row=1, column=3, sticky="ew", pady=6)

        ttk.Checkbutton(top, text="无头模式", variable=self.headless_var).grid(
            row=2,
            column=0,
            sticky="w",
            pady=(8, 0),
        )

        button_bar = ttk.Frame(self.root, padding=(16, 0, 16, 12))
        button_bar.grid(row=1, column=0, sticky="nsew")
        button_bar.columnconfigure(0, weight=1)
        button_bar.rowconfigure(1, weight=1)

        actions = ttk.Frame(button_bar)
        actions.grid(row=0, column=0, sticky="ew", pady=(0, 12))

        self.login_button = ttk.Button(actions, text="1. 登录并保存会话", command=self.start_login)
        self.login_button.pack(side="left", padx=(0, 8))

        self.header_button = ttk.Button(actions, text="2. 抓请求头", command=self.start_capture_headers)
        self.header_button.pack(side="left", padx=(0, 8))

        self.fetch_button = ttk.Button(actions, text="3. 单次抓取标题", command=self.start_fetch_once)
        self.fetch_button.pack(side="left", padx=(0, 8))

        self.monitor_button = ttk.Button(actions, text="4. 开始定时抓取", command=self.start_monitor)
        self.monitor_button.pack(side="left", padx=(0, 8))

        self.stop_button = ttk.Button(actions, text="停止定时任务", command=self.stop_monitor, state="disabled")
        self.stop_button.pack(side="left", padx=(0, 8))

        self.open_data_button = ttk.Button(actions, text="打开数据目录", command=self.open_data_dir)
        self.open_data_button.pack(side="left")

        columns = ("rank", "title", "url", "captured_at")
        self.table = ttk.Treeview(button_bar, columns=columns, show="headings", height=14)
        self.table.heading("rank", text="排名")
        self.table.heading("title", text="标题")
        self.table.heading("url", text="链接")
        self.table.heading("captured_at", text="采集时间")
        self.table.column("rank", width=70, anchor="center")
        self.table.column("title", width=320)
        self.table.column("url", width=360)
        self.table.column("captured_at", width=160, anchor="center")
        self.table.grid(row=1, column=0, sticky="nsew")

        table_scroll = ttk.Scrollbar(button_bar, orient="vertical", command=self.table.yview)
        table_scroll.grid(row=1, column=1, sticky="ns")
        self.table.configure(yscrollcommand=table_scroll.set)

        log_frame = ttk.LabelFrame(self.root, text="运行日志", padding=12)
        log_frame.grid(row=2, column=0, sticky="nsew", padx=16, pady=(0, 16))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)

        self.log_text = scrolledtext.ScrolledText(log_frame, wrap="word", height=12)
        self.log_text.grid(row=0, column=0, sticky="nsew")
        self.log_text.configure(state="disabled")

        status_bar = ttk.Label(self.root, textvariable=self.status_var, anchor="w", padding=(16, 8))
        status_bar.grid(row=3, column=0, sticky="ew")

    def log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{timestamp}] {message}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def set_status(self, text: str) -> None:
        self.status_var.set(text)

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.login_button.configure(state=state)
        self.header_button.configure(state=state)
        self.fetch_button.configure(state=state)
        self.monitor_button.configure(state=state if self.monitor_thread is None else "disabled")
        self.stop_button.configure(state="normal" if self.monitor_thread is not None else "disabled")

    def get_form_values(self) -> tuple[str, int, float, int | None, bool]:
        keyword = self.keyword_var.get().strip()
        if not keyword:
            raise ValueError("关键词不能为空。")

        limit = int(self.limit_var.get().strip() or "10")
        if limit <= 0:
            raise ValueError("抓取数量必须大于 0。")

        interval_minutes = float(self.interval_var.get().strip() or "30")
        if interval_minutes <= 0:
            raise ValueError("间隔分钟数必须大于 0。")

        rounds_text = self.rounds_var.get().strip()
        rounds = None if not rounds_text else int(rounds_text)
        if rounds is not None and rounds <= 0:
            raise ValueError("轮次必须大于 0。")

        return keyword, limit, interval_minutes, rounds, self.headless_var.get()

    def run_worker(self, title: str, func: Callable[[], None], keep_busy: bool = False) -> None:
        if self.busy:
            messagebox.showinfo("请稍候", "当前还有任务在运行。")
            return

        self.set_busy(True)
        self.set_status(title)
        self.log(title)

        def worker() -> None:
            try:
                func()
            except Exception as exc:  # noqa: BLE001
                self.root.after(0, lambda: self._handle_worker_error(exc))
            else:
                if not keep_busy:
                    self.root.after(0, self._handle_worker_success)

        threading.Thread(target=worker, daemon=True).start()

    def _handle_worker_error(self, exc: Exception) -> None:
        self.set_busy(False)
        self.set_status("任务失败")
        self.log(f"任务失败: {exc}")
        messagebox.showerror("执行失败", str(exc))

    def _handle_worker_success(self) -> None:
        self.set_busy(False)
        self.set_status("完成")
        self.log("任务完成。")

    def update_table(self, results: Iterable[NoteResult]) -> None:
        for item in self.table.get_children():
            self.table.delete(item)
        for result in results:
            self.table.insert(
                "",
                "end",
                values=(result.rank, result.title, result.url, result.captured_at),
            )

    def start_login(self) -> None:
        def task() -> None:
            playwright, browser, context = open_context(headless=False)
            try:
                page = context.new_page()
                page.goto("https://www.xiaohongshu.com", wait_until="domcontentloaded")
                self.root.after(
                    0,
                    lambda: messagebox.showinfo(
                        "请登录",
                        "浏览器已经打开，请在其中完成小红书登录。\n登录成功后点击“确定”，程序会保存会话。",
                    ),
                )
                while True:
                    time.sleep(0.2)
                    dialog_closed = {"done": False}

                    def mark_done() -> None:
                        dialog_closed["done"] = True

                    self.root.after(
                        0,
                        lambda: (
                            messagebox.showinfo(
                                "保存会话",
                                "确认你已经登录完成后，点击“确定”保存登录态。",
                            ),
                            mark_done(),
                        ),
                    )
                    while not dialog_closed["done"]:
                        time.sleep(0.2)
                    break
                save_storage_state(context)
                self.root.after(0, lambda: self.log(f"登录态已保存到 {STORAGE_STATE_PATH}"))
            finally:
                context.close()
                browser.close()
                playwright.stop()

        self.run_worker("正在打开浏览器等待登录...", task)

    def start_capture_headers(self) -> None:
        try:
            keyword, _, _, _, _ = self.get_form_values()
        except Exception as exc:  # noqa: BLE001
            messagebox.showwarning("参数错误", str(exc))
            return

        def task() -> None:
            captured = capture_headers(keyword)
            self.root.after(0, lambda: self.log(json.dumps(captured, ensure_ascii=False, indent=2)))
            self.root.after(0, lambda: self.log(f"请求头已保存到 {HEADERS_PATH}"))

        self.run_worker(f"正在抓取“{keyword}”的请求头...", task)

    def start_fetch_once(self) -> None:
        try:
            keyword, limit, _, _, headless = self.get_form_values()
        except Exception as exc:  # noqa: BLE001
            messagebox.showwarning("参数错误", str(exc))
            return

        def task() -> None:
            playwright, browser, context = open_context(headless=headless)
            try:
                results = scrape_titles(context, keyword, limit)
                save_results(results)
                self.root.after(0, lambda: self.update_table(results))
                self.root.after(0, lambda: self.log_results(results))
                self.root.after(0, lambda: self.log(f"结果已写入 {CSV_PATH} 和 {JSONL_PATH}"))
            finally:
                context.close()
                browser.close()
                playwright.stop()

        self.run_worker(f"正在抓取“{keyword}”前 {limit} 条标题...", task)

    def log_results(self, results: list[NoteResult]) -> None:
        if not results:
            self.log("没有抓到标题，请检查登录状态或页面结构。")
            return
        for item in results:
            self.log(f"{item.rank:02d}. {item.title}")
            self.log(f"    {item.url}")

    def start_monitor(self) -> None:
        if self.monitor_thread is not None:
            messagebox.showinfo("任务运行中", "定时任务已经在运行。")
            return

        try:
            keyword, limit, interval_minutes, rounds, headless = self.get_form_values()
        except Exception as exc:  # noqa: BLE001
            messagebox.showwarning("参数错误", str(exc))
            return

        self.monitor_stop_event.clear()
        self.set_busy(True)
        self.set_status("定时任务运行中")
        self.log(
            f"开始定时抓取: 关键词={keyword}，数量={limit}，间隔={interval_minutes} 分钟，"
            f"轮次={'无限' if rounds is None else rounds}"
        )

        def monitor_task() -> None:
            playwright, browser, context = open_context(headless=headless)
            current_round = 0
            try:
                while not self.monitor_stop_event.is_set():
                    current_round += 1
                    now_label = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    self.root.after(0, lambda n=now_label, r=current_round: self.log(f"[{n}] 开始第 {r} 次抓取"))
                    try:
                        results = scrape_titles(context, keyword, limit)
                        save_results(results)
                        self.root.after(0, lambda rows=results: self.update_table(rows))
                        self.root.after(0, lambda rows=results: self.log_results(rows))
                    except Exception as exc:  # noqa: BLE001
                        self.root.after(0, lambda e=exc, r=current_round: self.log(f"第 {r} 次抓取失败: {e}"))

                    if rounds is not None and current_round >= rounds:
                        break

                    wait_seconds = max(1, int(interval_minutes * 60))
                    for remaining in range(wait_seconds, 0, -1):
                        if self.monitor_stop_event.is_set():
                            break
                        if remaining % 30 == 0 or remaining <= 10:
                            self.root.after(
                                0,
                                lambda sec=remaining: self.set_status(f"定时任务运行中，{sec} 秒后继续"),
                            )
                        time.sleep(1)
                    if self.monitor_stop_event.is_set():
                        break
            finally:
                context.close()
                browser.close()
                playwright.stop()
                self.root.after(0, self._finish_monitor)

        self.monitor_thread = threading.Thread(target=monitor_task, daemon=True)
        self.monitor_thread.start()
        self.stop_button.configure(state="normal")
        self.monitor_button.configure(state="disabled")

    def _finish_monitor(self) -> None:
        self.monitor_thread = None
        self.monitor_stop_event.clear()
        self.set_busy(False)
        self.set_status("定时任务已结束")
        self.log("定时任务已结束。")

    def stop_monitor(self) -> None:
        if self.monitor_thread is None:
            return
        self.monitor_stop_event.set()
        self.set_status("正在停止定时任务...")
        self.log("已请求停止定时任务，正在等待当前轮次结束。")

    def open_data_dir(self) -> None:
        ensure_data_dir()
        path = str(DATA_DIR)
        self.log(f"数据目录: {path}")
        try:
            if os.name == "nt":
                os.startfile(path)
            else:
                subprocess.run(["open", path], check=False)
        except Exception as exc:  # noqa: BLE001
            messagebox.showinfo("数据目录", f"{path}\n\n自动打开失败: {exc}")


def main() -> None:
    root = tk.Tk()
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    app = XhsGuiApp(root)
    root.protocol("WM_DELETE_WINDOW", lambda: on_close(app, root))
    root.mainloop()


def on_close(app: XhsGuiApp, root: tk.Tk) -> None:
    if app.monitor_thread is not None:
        if not messagebox.askyesno("退出确认", "定时任务仍在运行，确定要退出吗？"):
            return
        app.monitor_stop_event.set()
    root.destroy()


if __name__ == "__main__":
    main()
