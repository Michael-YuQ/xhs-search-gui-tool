# 小红书搜索标题 GUI 工具

这是一个跨 Windows 和 macOS 的 Python 桌面工具，使用 `Tkinter + Playwright` 实现。

它可以完成这些事情：

- 打开浏览器，手动登录小红书并保存会话
- 抓取搜索相关请求头并保存到本地 JSON
- 获取某个搜索词前 10 条标题
- 按固定时间间隔定时批量抓取
- 将结果写入 `CSV` 和 `JSONL`

## 快速开始

Windows:

```bash
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
py -m playwright install chromium
py main.py
```

macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
python main.py
```

## 文件说明

- `main.py`：桌面 GUI 主程序
- `requirements.txt`：依赖列表
- `data/storage_state.json`：登录态
- `data/captured_headers.json`：抓到的请求头
- `data/xhs_titles.csv`：采集结果表
- `data/xhs_titles.jsonl`：采集结果日志

## 环境要求

- Python 3.10+
- Windows 或 macOS

## 安装

进入目录：

```bash
cd xhs_search_tool
```

创建虚拟环境：

Windows:

```bash
py -m venv .venv
.venv\Scripts\activate
```

macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

安装依赖：

```bash
pip install -r requirements.txt
```

安装 Playwright 浏览器：

Windows:

```bash
py -m playwright install chromium
```

macOS:

```bash
python -m playwright install chromium
```

## 启动 GUI

Windows:

```bash
py main.py
```

macOS:

```bash
python main.py
```

## GUI 里怎么用

推荐顺序：

1. 点击“1. 登录并保存会话”
2. 在浏览器里完成小红书登录
3. 返回窗口确认保存登录态
4. 点击“2. 抓请求头”
5. 点击“3. 单次抓取标题”确认能拿到结果
6. 点击“4. 开始定时抓取”

## 说明

- 这个工具依赖你自己的真实登录态，不内置 Cookie。
- 页面结构如果后续变化，可能需要调整提取标题的选择器。
- 请在遵守目标网站服务条款和适用法律的前提下使用。
