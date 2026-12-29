# AGENTS.md

## 專案概述
本專案為 Python 3.12 儀器自動化控制與測試系統（Instrument Automation Studio），包含兩套執行入口：
1. **GUI 序列自動化介面（`gui_main.py`）**：以 PySide6 搭配 Profile 驅動引擎（`core/`、`gui/`）執行可編輯的測試序列、上下電安全管理、即時手動控制與結果紀錄。
2. **CLI 實機腳本入口（`main.py`）**：透過無狀態（stateless）VISA 探索自動載入 `tests/*.py` 並執行測試。

## 最新目標目錄結構（取消 Project 概念）
```text
Instrument_Automation_Studio/
├── Instruments/
│   ├── instruments.json          # 全域共用設備清單（Logical Role、Profile、Serial、VISA Address）
│   └── drivers/
│       ├── ITECH_IT6412.json     # 各型號 SCPI Profile（schema_version: 1）
│       ├── ITECH_IT6432.json
│       ├── Keysight_DSOS054A.json
│       ├── Picotest_M3500A.json
│       └── *.py                  # 舊版 Python Driver，暫時保留並逐步清除
├── Scripts/
│   ├── Script_A/
│   │   ├── script_settings.json  # 單一腳本設定檔（整合原 project/sequence/criteria/log_template）
│   │   └── log/                  # 該 Script 專屬 Log 資料夾（不建 SN 子資料夾）
│   │       ├── SN001_20261229_100000_PASS_<run_id>.csv
│   │       └── SN001_20261229_100000_<run_id>_execution.jsonl
│   └── Script_B/
│       ├── script_settings.json
│       └── log/
├── common/
│   ├── bench.py
│   └── visa_base.py
├── core/
│   ├── criteria_engine.py
│   ├── instrument_driver.py
│   ├── log_manager.py
│   ├── manual_control.py
│   ├── safety_manager.py
│   └── sequence_engine.py
├── gui/
│   ├── criteria_editor.py
│   ├── instrument_editor.py
│   ├── log_formatter.py
│   ├── main_window.py
│   ├── manual_worker.py
│   └── sequence_editor.py
├── tests/
├── gui_main.py
├── instrument_discovery.py
├── main.py
├── pyproject.toml
├── README.md
└── Repo_Bundle.ps1
```

## 架構與設定檔規範

### 1. 完全取消 Project 概念
* 移除所有 `project`、`project.json` 與 `projects/` 層級概念與欄位。
* 以「一份獨立資料夾對應一份 Script」管理測試流程，每份 Script 固定使用檔名 `script_settings.json`；不同 Script 透過資料夾或任意磁碟路徑區分。

### 2. 全域共用設備與驅動（`Instruments/`）
* `Instruments/instruments.json` 為全域共用的 Bench Registry，記錄 `Logical Role`、`profile`、`serial` 與 `address`。
* 載入 `Instruments/instruments.json` 與 `Instruments/drivers/` 時，一律以主程式根目錄（`Path(__file__).resolve().parent.parent`）定位，不可相對於目前開啟的 Script 資料夾解析，確保開啟任意外部路徑（例如 `D:\Test\Script_A\script_settings.json`）時仍能共用同一份設備清單。
* SCPI Profile（`*.json`）統一存放於 `Instruments/drivers/`，由 `core/instrument_driver.py` 的 `load_profile()` 驗證（禁止分號、換行與未知佔位符，僅允許 `{channel}` 與 `{value}`）。
* 舊版 `*.py` Driver 暫時保留於 `Instruments/drivers/`，後續逐步清除。

### 3. 單檔腳本設定（`script_settings.json`）
* 將原本的 `project.json`、`sequence.json`、`criteria.json` 與 `log_template.json` 整合為單一 `script_settings.json`，讀取與儲存皆整份 JSON 一次讀寫：
```json
{
  "schema_version": 2,
  "script": {
    "name": "RF_Power_Test",
    "description": ""
  },
  "sequence": {
    "steps": [
      {
        "id": "step_001",
        "role": "PSU_CORE",
        "action": "set_voltage",
        "params": {
          "channel": 1,
          "value": 4.2
        }
      }
    ],
    "normal_shutdown": []
  },
  "criteria": {},
  "log_template": {
    "filename": "{SN}_{datetime}_{result}_{run_id}.csv",
    "columns": ["SN", "Step", "Item", "Value", "Unit", "Criteria", "Result"]
  }
}
```
* `script_settings.json` 內只引用 `Logical Role`，嚴禁複製儀器的 `serial`、VISA `address` 或 Profile 內容。

### 4. Log 儲存規則（自動跟隨 Script）
* 取消全域 `Log Path`（不使用 `QSettings` 記憶 Log 目錄）。
* Log 輸出目錄自動跟隨目前開啟的 `script_settings.json` 所在資料夾底下的 `log/`（例如開啟 `D:\Test\Script_A\script_settings.json`，自動寫入 `D:\Test\Script_A\log\`）。
* 不依 `SN` 建立子資料夾；所有 `SN` 的客戶端 `.csv` 與詳細 `execution.jsonl` 並存於同層 `log/`，每次執行使用獨立 `run_id`、`SN` 與時間戳避免覆蓋。
* `core/log_manager.py` 檔名模板移除 `{project}`，允許的 token 為 `{'SN', 'datetime', 'result', 'run_id'}`。

### 5. GUI 選單分工（`gui/main_window.py`）
* **`File` 選單**：
  * `New Script`：建立新 Script 資料夾與預設 `script_settings.json`
  * `Open Script`：透過 `QFileDialog` 選擇任意路徑的 `script_settings.json`
  * `Save Script`：整份覆寫目前 `script_settings.json`
  * `Save Script As`：選擇新資料夾並存為 `script_settings.json`（不修改原檔）
  * `New Instrument Profile`：於 `Instruments/drivers/` 建立唯讀預設 Profile JSON
* **`Paths` 選單**：
  * `Open Script Folder`
  * `Open Script Settings`
  * `Open Instruments Folder`
  * `Open Instruments Settings`
  * `Open Driver Profiles`
  * `Open Log Folder`（自動指向目前 Script 的 `log/`）

### 6. 硬體安全與分層邊界
* 底層 VISA 連線、超時與例外封裝統一維護於 `common/visa_base.py`；預設 `read_termination=None`、`write_termination='\n'`。
* 儀器即時探索（僅送 `*IDN?`）統一維護於 `instrument_discovery.py`；GUI 掃描與序列執行必須在背景 `QThread` 中進行，不可阻塞主執行緒。
* 執行序列前必須驗證：`role` 存在於 `Instruments/instruments.json`、對應 Profile 存在且支援該 `action`、`channel` 與數值在 Profile 允許範圍內、必要儀器唯一配對成功，且目標 `log/` 可寫入。
* 所有電源輸出操作必須經由 `core/safety_manager.py`（或 CLI 端 `common/bench.py` 的 `open_bench()`），在正常結束、停止或例外中斷時依逆序關閉輸出並驗證回讀狀態。
