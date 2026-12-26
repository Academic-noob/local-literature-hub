# Local Literature Hub · 本地学术文献全自动流水线与离线检索系统

一套面向科研人员的**本地化、零云端依赖、双击即用**学术文献管理与离线全文检索工具链，打通：

- **文献采集**：每日自动查新 + 邮件 PDF 附件只读监控 + 科研通（AbleSci）求助链接只下载监控
- **双引擎 PDF → 本地数据**：`pypdf` 逐页容错 + Poppler `pdftotext` 自动兜底 + 英文跨行断词修复 + 无锁 Zotero WAL 快照读取
- **元数据与摘要补全**：Crossref + OpenAlex + arXiv 自动回填（含完整摘要），事务级回滚保护写入 Zotero
- **离线检索网页（macOS / Windows 通用）**：浅色/深色双主题、吸顶搜索栏、中英领域词自动拆分、标题/摘要/全文高亮、相关度/年份/命中数排序、一键复制 BibTeX、增量 `fulltext_delta.js` 分片加载与 `127.0.0.1:8765` 热重载零复制 PDF 预览服务

---

## 整体流水线架构

```mermaid
flowchart TD
    A["邮件附件 / 科研通只下载 / 手动拖入"] --> B["PDF_Library/inbox/"]
    B --> C["双引擎 PDF 提取 (pypdf + pdftotext)"]
    C --> D["Crossref + OpenAlex + arXiv 元数据与摘要补全"]
    D --> E["Zotero 本地库 (含 abstractNote + 自动备份回滚)"]
    E --> F["RAG 增量索引 / 离线库增补 (append-only)"]
    F --> G["publish-local (1秒刷新 HTML + fulltext_delta.js)"]
    G --> H["本机常驻检索服务 http://127.0.0.1:8765/ (支持热重载 & #page=N 跳页)"]
    G -.-> I["对外纯静态 ZIP 分享包 (Windows / macOS 解压双击即用)"]
```

---

## 双击快速上手

### macOS
1. 双击 **`一键自动化控制台.command`**：
   - 输入 `1`：自动检测 Python / Poppler / Node.js / Mail.app，生成你的本机 `config.local.json` 并初始化 `~/Documents/PDF_Library/inbox/`；
   - 输入 `5`：一键安装开机常驻检索服务（`127.0.0.1:8765`，热重载）；
   - 输入 `2`（或直接双击 **`打开文献检索.command`**）：自动在浏览器打开检索界面并支持直接点开和跳页预览全部 PDF。

### Windows
1. 双击 **`start_windows.bat`** 进行初始化、体检或刷新网页；
2. 双击 **`open_search_windows.bat`** 启动本地检索服务并在 Edge / Chrome 中打开；
3. 如果收到已打包好的纯静态分享包（`Library_*.zip`），**完整解压后直接双击 `index.html`** 即可零依赖使用（无需安装 Python）。

### 分享给他人（极简离线包：文献库 + 网页检索 + 一键更新）
使用 `python3 modules/offline_library/library_manager.py publish --force` 生成的 `Library_日期_时间.zip` 仅包含收件人需要的极简结构，不含任何个人配置、数据库或后台脚本：
- `index.html` + `fulltext4.js` + `fulltext_delta.js` + `PDF/`（解压后直接双击 `index.html` 零依赖全文检索与看 PDF）
- `待入库PDF/` + `一键更新文献库_Windows.bat` / `一键更新文献库_Mac.command` + `一键更新文献库.py`（对方后续只需把新 PDF 丢进 `待入库PDF/` 再双击即可自动补全元数据并更新网页）
- `使用说明.txt`

---

## 目录结构

```text
local-literature-hub/
├── 一键自动化控制台.command         # macOS 双击交互式控制台
├── 打开文献检索.command             # macOS 一键打开检索网页
├── start_windows.bat                # Windows 双击交互式控制台
├── open_search_windows.bat          # Windows 一键打开检索网页
├── setup_hub.py                     # 跨平台初始化、体检与服务编排器
├── config.example.json              # 脱敏配置模板（运行时复制为 config.local.json）
├── modules/
│   ├── config_loader.py             # 统一配置加载（零硬编码路径）
│   ├── pdf_extractor.py             # 双引擎 PDF 解析 + 跨行断词修复 + 无锁 Zotero WAL 快照
│   ├── offline_library/
│   │   ├── library_manager.py       # 离线库扫描 / 准备 / 本机秒级发布 / 热重载 HTTP 服务
│   │   └── ui_template.py           # 零外部依赖现代化离线前端（浅/深双主题 + BibTeX + 排序）
│   ├── mail_watch/
│   │   └── mail_watcher.py          # macOS Mail.app 只读监控（PDF 附件 + 科研通链接提链与校验）
│   └── metadata/
│       └── zotero_importer.py       # Crossref + OpenAlex + arXiv 元数据与摘要解析
├── skills/                          # 本地 AI（Hermes 等）Agent 技能规范
│   ├── offline-library-sync/SKILL.md
│   └── ablesci-mail-download/SKILL.md
└── scripts/
    └── backup_to_external.sh        # 外置硬盘增量 rsync 备份脚本
```

---

## 隐私与安全设计

- **仓库零个人数据**：`.gitignore` 严格屏蔽 `config.local.json`、`*.pdf`、`*.zip`、`*.sqlite*`、`*state*.json`、`fulltext*.js`、`logs/` 等全部个人与运行态文件。
- **只读与非破坏性**：邮件监控使用 `shutil.copy2` 绝不修改 Mail.app 缓存；Zotero 查询全部通过临时 WAL 快照只读进行；离线检索服务仅绑定 `127.0.0.1` 且按严格白名单映射 PDF。
- **Agent 红线**：科研通自动流程严格遵循**仅下载 PDF**（绝不自动采纳/改状态、绝不存储密码或绕过验证码）；PDF 正文与元数据均视作不可信数据以防提示词注入。

---

## 环境要求

- Python 3.10+（推荐安装 `pypdf`：`pip install pypdf`）
- Poppler（`pdftotext` / `pdfinfo`；macOS：`brew install poppler`）
- Node.js（可选，用于在刷新离线网页前自动运行 `node --check` 校验 JS 语法）
