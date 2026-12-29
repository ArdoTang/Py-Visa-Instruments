# Instrument Automation Studio

一套以 Python 3.12 與 PyVISA 打造的儀器自動化控制與測試系統。專案內含 **GUI 序列自動化介面**（PySide6 + SCPI Profile JSON）與 **CLI 實機測試入口**，並內建上電安全確認、輸出回讀檢查與例外逆序關電機制。

---

## 快速啟動

### 1. 啟動 GUI 介面

```powershell
python gui_main.py
```

用於管理共用儀器清單、編輯測試序列（Main Sequence / Normal Shutdown）、設定量測上下限（Criteria）、執行單步手動控制，以及檢視即時與歷史 Log。

### 2. 執行 CLI 實機測試腳本

```powershell
# 開啟互動選單，選擇 tests/ 底下可用的實機腳本
python main.py

# 直接指定腳本名稱並傳入選用參數
python main.py --test test_script --opt tolerance_v=0.2
```

CLI 入口採用無狀態（stateless）即時 VISA 掃描，依腳本宣告的 `REQUIRE_SN` 決定是否提示掃描產品序號（`SN`），並依 `FIELDS` 將結果寫入 `log/`。

### 3. 執行單元與回歸測試

```powershell
python -m unittest tests.test_core_engine tests.test_criteria_regressions
QT_QPA_PLATFORM=offscreen python -m unittest tests.test_gui_regressions
```

以上測試涵蓋 Criteria 判定、Profile 範圍防護、逆序關電與 GUI 草稿操作。

---

## 目前支援儀器與驅動

| 廠牌與型號 | 類型 | JSON Profile（GUI 引擎） | Python Driver（CLI / 舊版保留） |
| :--- | :--- | :--- | :--- |
| ITECH IT6412 | 雙通道直流電源供應器 | `ITECH_IT6412.json` | `ITECH_IT6412.py` |
| ITECH IT6432 | 雙通道雙極性電源／電池模擬器 | `ITECH_IT6432.json` | `ITECH_IT6432.py` |
| Keysight DSOS054A | 4 通道示波器 | `Keysight_DSOS054A.json` | `Keysight_DSOS054A.py` |
| Picotest M3500A | 6.5 位數數位電表 | `Picotest_M3500A.json` | `Picotest_M3500A.py` |

> **備註**：`instrument_discovery.py` 目前僅掃描結尾為 `::INSTR` 的 VISA 資源（送出唯讀 `*IDN?`），不包含 LAN SOCKET 網路探索。若出現多台同型號且未指定序號，CLI 端支援互動選台或透過拔插通訊線辨識實體設備。

---

## 資料夾結構（目標架構 vs. 現況過渡）

專案正從舊版 `projects/` 結構重構為 **「全域共用設備（`Instruments/`）＋ 獨立腳本資料夾（`Scripts/`）」**，完全取消 `Project` 概念：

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
│   │   ├── script_settings.json  # 單檔腳本設定（整合序列、關電、Criteria 與 Log 模板）
│   │   └── log/                  # 該 Script 專屬 Log 目錄（不建 SN 子資料夾）
│   └── Script_B/
│       ├── script_settings.json
│       └── log/
├── common/                       # 底層 VisaInstrument 封裝與 CLI open_bench()
├── core/                         # 序列引擎、Profile 驗證、安全管理、Criteria 與 Log 輸出
├── gui/                          # PySide6 主視窗、序列編輯器、儀器綁定與手動控制
├── tests/                        # CLI 實機腳本與自動化回歸測試
├── gui_main.py                   # GUI 啟動入口
├── instrument_discovery.py       # VISA *IDN? 探索與拔插線辨識工具
└── main.py                       # CLI 啟動入口
```

> **現況提醒**：目前的程式碼檔案仍處於遷移前狀態（設定檔仍在 `projects/example/` 與 `projects/MyTest/`、Profile 仍在 `drivers/profiles/`、GUI 選單仍顯示 `Project` 相關字樣），待依 `Agents.md` 完成重構後即會全面對齊上述結構。

---

## 設定檔與日常操作流程

### 1. 綁定共用儀器（`Instruments/instruments.json`）

1. 在左側 **Bench / Instruments** 清單新增或點選邏輯角色（Logical Role，例如 `PSU_CORE`）並選擇對應的型號 Profile。
2. 點擊 **Scan & Select Instrument**，背景執行緒會以唯讀 `*IDN?` 掃描連線設備並自動排除已被其他角色佔用的儀器。
3. 明確選定實體設備後，點擊 **Save Instrument** 將 Serial 與 VISA Address 寫入清單（此動作不會開啟輸出，也不會檢查未完成的序列草稿）。

### 2. 編輯與儲存腳本（`script_settings.json`）

* 每份 Script 放在獨立資料夾內，使用單一 `script_settings.json`（`schema_version: 2`）整份一次讀寫，內含 `script`、`sequence`（`steps` 與 `normal_shutdown`）、`criteria` 與 `log_template`。
* 腳本只引用 `Logical Role`，不複製儀器序號、VISA 位址或 Profile 內容，方便不同測試流程共用同一套桌面設備。
* 支援的 Criteria 判定類型包含：`range`、`minimum`、`maximum`、`target_tolerance`、`equal`、`not_equal`；未設定 Criteria 時結果記為 `N/A`。
* GUI 選單規劃拆分為兩組：
  * **`File`**：`New Script`、`Open Script`（可選任意磁碟路徑的 `script_settings.json`）、`Save Script`、`Save Script As`、`New Instrument Profile`。
  * **`Paths`**：`Open Script Folder`、`Open Script Settings`、`Open Instruments Folder`、`Open Instruments Settings`、`Open Driver Profiles`、`Open Log Folder`。

### 3. Log 輸出規則

* Log 目錄自動跟隨目前開啟的 `script_settings.json`，儲存在同層的 `log/` 資料夾（例如開啟 `D:\Test\Script_A\script_settings.json` 時，自動寫入 `D:\Test\Script_A\log\`）。
* 不依 `SN` 建立子資料夾；所有 `SN` 的客戶端 `.csv` 報表與詳細 `execution.jsonl` 執行紀錄會並存在同一層 `log/`，並透過 `SN`、時間戳與獨立 `run_id` 避免覆蓋。

---

## 硬體操作安全說明

* **掃描不等於連線或安全關閉**：`Scan & Select Instrument` 僅查詢 `*IDN?`，不會確認輸出處於 `OFF` 狀態。
* **上電前確認**：啟動序列或手動點擊 `Output ON` 前都會跳出確認視窗；手動開啟輸出前會先回讀 `get_output_state`，確認為 `OFF` 才送出開啟指令。
* **例外逆序關電**：電源輸出會被追蹤記錄；無論正常結束、按下 `Stop` 或通訊中斷，系統都會依開啟的相反順序送出 `output_off` 並回讀驗證狀態。
* **Profile 範圍防護**：SCPI 指令範本禁止換行、分號與未知佔位符，且寫入數值必須落在 Profile 定義的上下限內。新建的 Profile 預設標記為 `READ ONLY / UNVERIFIED`，上電實測前請先核對原廠手冊與接線極性。
