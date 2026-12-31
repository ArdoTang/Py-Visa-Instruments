# AGENTS.md

## 專案概述
本專案為 Python 3.12 儀器自動化控制與測試系統（Instrument Automation Studio），已全面收斂為單一 **PySide6 GUI 序列自動化介面（`main.py`）**，支援以 PyInstaller `--onedir --windowed`（`build_exe.ps1`）打包部署。舊版 CLI 入口（`common/bench.py`、`tests/test_script.py` 與 `*.py` Driver）已淘汰移除。

## 目前目錄結構
```text
Instrument_Automation_Studio/
├── app/
│   ├── __init__.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── visa/
│   │   │   ├── __init__.py
│   │   │   ├── instrument_discovery.py  # Read-only VISA *IDN? discovery (::INSTR)
│   │   │   └── visa_base.py             # PyVISA transport, timeout & exception wrapper
│   │   ├── criteria_engine.py           # Measurement limit evaluator
│   │   ├── instrument_driver.py         # SCPI Profile validator & command runner
│   │   ├── log_manager.py               # Customer CSV writer & format_criteria()
│   │   ├── manual_control.py            # Single-thread manual VISA session
│   │   ├── paths.py                     # get_app_root(), APP_ROOT & resolve_profile_path()
│   │   ├── safety_manager.py            # Active output tracking & reverse shutdown readback
│   │   └── sequence_engine.py           # Sequence validator, executor & JSONL logger
│   └── gui/
│       ├── __init__.py
│       ├── locales/
│       │   ├── __init__.py
│       │   ├── i18n.py                  # Lightweight JSON UI translation helper
│       │   ├── Languages_List.json      # Available language code -> display label map
│       │   └── languages/
│       │       ├── en.json
│       │       ├── zh_TW.json
│       │       ├── vi.json
│       │       └── id.json
│       ├── command_tester.py            # Standalone SCPI test & Profile saver dialog
│       ├── criteria_editor.py           # Per-measurement Criteria dialog (uses format_criteria)
│       ├── instrument_editor.py         # Role binding, auto-refresh Profile combo & VISA scan
│       ├── log_formatter.py             # Pure-Python GUI event formatter (zero Qt dependency)
│       ├── log_template_dialog.py       # log_template.columns editor dialog
│       ├── main_window.py               # PySide6 main window (File / Paths / Language)
│       ├── manual_worker.py             # Queued manual hardware worker thread
│       ├── profile_dialog.py            # NewProfileDialog to create validated driver JSON
│       └── sequence_editor.py           # Main Sequence / Normal Shutdown table editor
├── Instruments/
│   ├── doc/                             # Vendor SCPI manuals (PDF)
│   ├── drivers/
│   │   ├── ITECH_IT6412.json            # Dual-channel PSU Profile (schema_version: 1, channels:)
│   │   ├── ITECH_IT6432.json            # Single-channel PSU Profile (schema_version: 1, channels:)
│   │   ├── Keysight_DSOS054A.json       # 4-channel Scope Profile (schema_version: 1, channels:)
│   │   └── Picotest_M3500A.json         # DMM Profile (schema_version: 1, channels: [])
│   └── instruments.json                 # Shared bench registry (role -> profile/serial/address)
├── Scripts/
│   └── TestScript/
│       ├── script_settings.json         # Single-file script config (schema_version: 2)
│       └── log/                         # Script-local logs (no SN subfolders)
├── tests/
│   ├── __init__.py
│   ├── test_command_tester.py
│   ├── test_core_engine.py
│   ├── test_criteria_regressions.py
│   ├── test_gui_regressions.py
│   └── test_profiles.py
├── .gitignore
├── AGENTS.md
├── build_exe.ps1
├── InstrumentAutomationStudio.spec
├── main.py
├── pyproject.toml
├── README.md
└── Repo_Bundle.ps1
```


## 架構與設定檔規範

### 1. 套件邊界與根目錄定位
* 程式碼本體集中於 `app/`；根目錄定位與 Profile 路徑解析統一維護於 `app/core/paths.py`（`get_app_root()` 在 `getattr(sys, 'frozen', False)` 時回傳 `Path(sys.executable).resolve().parent`，開發模式回傳 `Path(__file__).resolve().parents[2]`）。
* `app/gui/log_formatter.py` 必須維持零 PySide6 依賴，以便未來無介面入口直接複用。
* 完全取消 `Project`、`project.json` 與 `projects/` 概念；啟動時讀取 `QSettings('InstrumentAutomationStudio', 'GUI')` 的 `last_script_path`，無紀錄或檔案不存在時維持空白草稿（`self.script_path = None`）。

### 2. 全域共用設備與驅動（`Instruments/`）
* `Instruments/instruments.json` 最外層直接以 `Logical Role` 為 key，對應包含 `profile`、`serial` 與 `address` 的物件（由 `load_bench()` 強制驗證）。
* `profile` 統一儲存相對於主程式根目錄的路徑（例如 `Instruments/drivers/ITECH_IT6412.json`），載入時相對於 `APP_ROOT` 解析。
* SCPI Profile（`*.json`）存放於 `Instruments/drivers/`，由 `app/core/instrument_driver.py` 的 `load_profile()` 驗證（禁止換行、分號與未知佔位符，僅允許 `{channel}` 與 `{value}`）。
* 單通道電源（`ITECH_IT6432.json`）在 `channels` 保留 `[1]` 供 `SafetyManager` 與通道驗證使用，但 SCPI 指令範本省略 `{channel}` 後綴。
* `InstrumentEditor` 的 `Profile` 下拉選單透過 `_ProfileComboBox.showPopup()` 展開時即時重掃 `Instruments/drivers/*.json`，右側 `+` 按鈕與 `File -> New Instrument Profile` 皆開啟 `NewProfileDialog`（`app/gui/profile_dialog.py`）。

### 3. 單檔腳本設定與步驟級 Criteria（`script_settings.json`）
* 每份 Script 使用單一 `script_settings.json`（`schema_version: 2`）整份一次讀寫，包含 `script`、`sequence`（`steps` 與 `normal_shutdown`）、`criteria` 與 `log_template`；嚴禁複製儀器序號、VISA 位址或 Profile 內容。
* 量測步驟支援步驟級 `step['criteria']`，UI 以隱藏的 `Step ID`（第 8 欄）為 key 綁定，允許不同量測列共用相同 `Save As`（如 `M_V`）而不互相覆蓋。
* 執行期優先讀取 `s.get('criteria')`，不存在時才退回頂層 `criteria.get(mid)`；`Window.load_script()` 必須先呼叫 `set_criteria()` 再呼叫 `load_data()`。
* 讀檔與驗證統一呼叫 `app/core/sequence_engine.py` 的 `ensure_unique_step_ids()` 自動補齊缺漏或重複 ID。

### 4. Log 儲存規則（自動跟隨 Script）
* Log 目錄自動指向目前開啟的 `script_settings.json` 同層 `log/`，不設全域 `Log Path`、不建 `SN` 子資料夾；未開啟 Script 時，`Manual Control` 暫存於 `Scripts/_manual_log/`。
* `app/core/log_manager.py` 僅允許 `{'SN', 'datetime', 'result', 'run_id'}` 四個檔名 token；CSV `Step` 欄記 1-based 步驟列號，`Criteria` 欄透過共用 `format_criteria()` 輸出可讀格式，並以 `used_indices` 逐筆配對同名量測。

### 5. UI 多語系與打包相容性
* 語系清單維護於 `app/gui/locales/Languages_List.json`，翻譯字典維護於 `app/gui/locales/languages/{en,zh_TW,vi,id}.json`（四份檔案的 key 集合必須保持完全一致，由 `tests/test_gui_regressions.py` 驗證）。
* `app/gui/locales/i18n.py` 在 frozen 模式下優先讀取 `.exe` 同層的 `locales/`，不存在時退回 `Path(sys._MEIPASS) / 'app' / 'gui' / 'locales'`。
* 切換語言且無執行中任務時，同步 `QSettings` 並依 `sys.frozen` 自動重啟 `[sys.executable]` 或 `[sys.executable, str(ROOT / 'main.py')]`。
* 只翻譯 UI 顯示文字（Qt 按鈕文字中的字面 `&` 須寫為 `&&`）；JSON 欄位鍵值、action key、單位與 CSV 結果代碼（`PASS` / `FAIL` / `ERROR` / `N/A`）維持英文常數。

### 6. 硬體安全與驗證指令
* 底層 VISA 連線、超時與例外封裝統一維護於 `app/core/visa/visa_base.py`；預設 `read_termination=None`、`write_termination='\n'`。
* 即時儀器探索（唯讀 `*IDN?`）統一維護於 `app/core/visa/instrument_discovery.py`；GUI 掃描、序列執行與手動控制一律在背景 `QThread` 執行。
* 所有電源輸出操作必須經由 `app/core/safety_manager.py`，在正常結束、停止或例外中斷時依開啟的相反順序關閉輸出並回讀驗證。
* 回歸測試指令：
  ```powershell
  python -m unittest tests.test_core_engine tests.test_criteria_regressions tests.test_profiles tests.test_command_tester tests.test_gui_regressions -v
  ```

### 7. Agents規範(嚴禁修改或刪除)
* 進行程式碼或檔案結構(資料夾結構)生成時，以 Powershell 執行腳本方式提供，若程式碼超過300行，為避免格式錯誤，直接生成 .ps1 檔案。
* 若有多個檔案須建立，每個腳本以建立一個檔案為目標。

## 目前狀態與待辦事項
* **已完成**：`app/` 模組整合（`paths.py`、`core/visa/`、`gui/locales/languages/` 與 `Languages_List.json`）、共用 `format_criteria()` 與 `ensure_unique_step_ids()`、ANSI 著色程式碼清理、`CommandTesterDialog`（含 `readback` 檢查）、`NewProfileDialog`（含 `+` 按鈕與下拉展開即時重掃）、`LogTemplateDialog`、步驟級 Criteria、四語系自動重啟與 `build_exe.ps1`。
* **待辦**：
  1. 補寫 `tests/test_profile_dialog.py`，離線驗證 `parse_channels()`、單／雙通道 PSU 骨架產生與 `load_profile()` 檢查。
  2. 視需求補齊 `NewProfileDialog`、`CommandTesterDialog` 與 `LogTemplateDialog` 的四語系翻譯 key（同步更新四份 `languages/*.json`）。
  3. 視需求新增複用 `app.core.sequence_engine.execute()` 與 `app.gui.log_formatter.display()` 的輕量無介面入口 `cli_run.py`（不載入 PySide6、支援 `SIGINT` 安全逆序關電）並補離線測試。
  4. 清理 `app/gui/main_window.py` 與 `app/gui/instrument_editor.py` 中重複的 `resolve_profile_path` / `tr` 匯入行，並視決定恢復或移除目前註解中的 `self.command_button` 版面加入行。
