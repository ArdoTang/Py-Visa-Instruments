# AGENTS.md

## 專案概述
本專案為 Python 3.12 儀器自動化控制與測試系統（Instrument Automation Studio），已全面收斂為單一 **PySide6 GUI 序列自動化介面（`gui_main.py`）**，舊版 CLI 入口（`main.py`、`common/bench.py`、`tests/test_script.py` 與 `*.py` Driver）已淘汰移除。

## 目前目錄結構
```text
Instrument_Automation_Studio/
├── app/
│   ├── __init__.py
│   ├── instrument_discovery.py   # 唯讀 VISA *IDN? 即時探索
│   ├── visa_base.py              # 底層 PyVISA 連線、超時與例外封裝
│   ├── core/
│   │   ├── __init__.py
│   │   ├── criteria_engine.py    # 量測上下限判定引擎
│   │   ├── instrument_driver.py  # SCPI Profile 驗證與指令執行器
│   │   ├── log_manager.py        # 客戶端 CSV 輸出（允許 SN/datetime/result/run_id）
│   │   ├── manual_control.py     # 手動控制單執行緒 VISA 工作階段
│   │   ├── safety_manager.py     # 上電追蹤與例外逆序關電驗證
│   │   └── sequence_engine.py    # 序列驗證、執行與 Log 寫入引擎
│   └── gui/
│       ├── __init__.py
│       ├── criteria_editor.py    # 單項 Criteria 設定對話框
│       ├── instrument_editor.py  # 儀器角色綁定與 VISA 掃描選台
│       ├── log_formatter.py      # GUI 執行紀錄格式化顯示
│       ├── main_window.py        # PySide6 主視窗（File / Paths 選單）
│       ├── manual_worker.py      # 手動控制背景執行緒佇列
│       └── sequence_editor.py    # Main Sequence / Normal Shutdown 視覺化表格
├── Instruments/
│   ├── instruments.json          # 全域共用設備清單（Logical Role -> profile/serial/address）
│   └── drivers/
│       ├── ITECH_IT6412.json     # 各型號 SCPI Profile（schema_version: 1）
│       ├── ITECH_IT6432.json
│       ├── Keysight_DSOS054A.json
│       └── Picotest_M3500A.json
├── Scripts/
│   ├── Script_A/
│   │   ├── script_settings.json  # 單檔腳本設定（schema_version: 2）
│   │   └── log/                  # 該 Script 專屬 Log（不建 SN 子資料夾）
│   └── TestScript/
│       ├── script_settings.json
│       └── log/
├── tests/
│   ├── __init__.py
│   ├── test_core_engine.py
│   ├── test_criteria_regressions.py
│   └── test_gui_regressions.py
├── .gitignore
├── AGENTS.md
├── gui_main.py
├── pyproject.toml
├── README.md
└── Repo_Bundle.ps1
```

## 架構與設定檔規範

### 1. 套件邊界與根目錄定位
* 程式碼本體集中於 `app/`（`app.core.*`、`app.gui.*`、`app.visa_base`、`app.instrument_discovery`）；根目錄只保留 `gui_main.py`、`Instruments/`、`Scripts/`、`tests/` 與專案設定文件。
* `app/core/sequence_engine.py` 與 `app/gui/main_window.py` 位在根目錄下兩層，定位主程式根目錄一律使用 `Path(__file__).resolve().parents[2]`。
* 完全取消 `Project`、`project.json` 與 `projects/` 概念；每份 Script 使用獨立資料夾內的 `script_settings.json`，並支援透過 `File -> Open Script` 開啟任意磁碟路徑。

### 2. 全域共用設備與驅動（`Instruments/`）
* `Instruments/instruments.json` 最外層直接以 `Logical Role` 為 key，對應包含 `profile`、`serial` 與 `address` 的物件（不包外層 `instruments` 鍵）。
* `profile` 統一儲存相對於主程式根目錄的路徑（例如 `Instruments/drivers/ITECH_IT6412.json`），載入時一律相對於 `APP_ROOT` 解析，確保開啟外部路徑的 Script 時仍共用同一份設備清單。
* SCPI Profile（`*.json`）存放於 `Instruments/drivers/`，由 `app/core/instrument_driver.py` 的 `load_profile()` 驗證（禁止換行、分號與未知佔位符，僅允許 `{channel}` 與 `{value}`）。

### 3. 單檔腳本設定（`script_settings.json`）
* 整合原本的序列、關電、Criteria 與 Log 模板為單一 `script_settings.json`（`schema_version: 2`），讀寫皆整份 JSON 一次處理：
```json
{
  "schema_version": 2,
  "script": {
    "name": "Script_A",
    "description": ""
  },
  "sequence": {
    "steps": [],
    "normal_shutdown": []
  },
  "criteria": {},
  "log_template": {
    "filename": "{SN}_{datetime}_{result}_{run_id}.csv",
    "columns": ["SN", "Step", "Item", "Value", "Unit", "Criteria", "Result"]
  }
}
```
* `script_settings.json` 只引用 `Logical Role`，嚴禁複製儀器序號、VISA 位址或 Profile 內容。

### 4. Log 儲存規則（自動跟隨 Script）
* 不設全域 `Log Path`，Log 目錄自動指向目前開啟的 `script_settings.json` 同層的 `log/`（例如 `D:\Test\Script_A\log\`）。
* 不建立 `SN` 子資料夾；所有 `SN` 的 `.csv` 報表與 `_execution.jsonl` 執行紀錄並存於同層 `log/`，共用 8 碼 `run_id`（`uuid.uuid4().hex[:8]`）搭配 `SN` 與時間戳避免覆蓋。
* `app/core/log_manager.py` 僅允許 `{'SN', 'datetime', 'result', 'run_id'}` 四個檔名 token。

### 5. GUI 選單分工（`app/gui/main_window.py`）
* **`File`**：`New Script`、`Open Script`、`Save Script`、`Save Script As`、`New Instrument Profile`
* **`Paths`**：`Open Script Folder`、`Open Script Settings`、`Open Instruments Folder`、`Open Instruments Settings`、`Open Driver Profiles`、`Open Log Folder`

### 6. 硬體安全與驗證規範
* 底層 VISA 連線、超時與例外封裝統一維護於 `app/visa_base.py`；預設 `read_termination=None`、`write_termination='\n'`。
* 即時儀器探索（唯讀 `*IDN?`）統一維護於 `app/instrument_discovery.py`；GUI 掃描、序列執行與手動控制一律在背景 `QThread` 中執行。
* 所有電源輸出操作必須經由 `app/core/safety_manager.py`，在正常結束、停止或例外中斷時依開啟的相反順序關閉輸出並回讀驗證。
* 回歸測試指令：
  * `python -m unittest tests.test_core_engine tests.test_criteria_regressions`
  * `QT_QPA_PLATFORM=offscreen python -m unittest tests.test_gui_regressions`

## 後續待辦清單
1. **新增複用現有核心引擎的輕量 CLI 入口（`cli_run.py`）**：
   * 放在專案根目錄（與 `gui_main.py` 同層），直接呼叫 `app.core.sequence_engine.execute()` 與 `app.gui.log_formatter.display()`，不載入 PySide6、不恢復舊版 CLI 架構。
   * 支援 `--script`（`script_settings.json` 或其資料夾，含任意外部磁碟路徑）、`--sn`、`--detail` 與 `--yes`（跳過互動安全確認提示）。
   * 以背景執行緒執行 `execute()`，捕捉 `SIGINT`（`Ctrl+C`）時僅觸發 `stop_event.set()` 等待逆序關電與回讀驗證完成；結束碼採 `0`（`PASS` / `N/A`）、`1`（`FAIL` / `ERROR`）、`2`（參數錯誤）、`130`（取消安全確認）。
   * 補寫 `cli_run.py` 離線單元測試，並同步更新 `README.md` 與目錄結構說明。
