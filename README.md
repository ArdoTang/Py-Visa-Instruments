# Instrument Automation Studio

一套以 Python 3.12、PySide6 與 PyVISA 打造的儀器自動化控制與測試系統。透過 JSON 格式的 SCPI Profile 驅動儀器，提供視覺化序列編輯、量測上下限（Criteria）判定、單步手動控制，以及上電安全確認與例外逆序關電機制。

---

## 快速啟動

### 1. 啟動 GUI 主程式
```powershell
python gui_main.py
```
用於管理共用設備清單、編輯測試序列（Main Sequence / Normal Shutdown）、設定量測上下限、執行手動控制與檢視執行紀錄。

### 2. 執行單元與回歸測試
```powershell
python -m unittest tests.test_core_engine tests.test_criteria_regressions
$env:QT_QPA_PLATFORM = "offscreen"
python -m unittest tests.test_gui_regressions
```
測試涵蓋 Criteria 判定、SCPI Profile 範圍防護、逆序關電順序與 GUI 草稿操作，不需要連接實體儀器即可執行。

---

## 支援儀器 Profile

| 廠牌與型號 | 類型 | Profile 檔案 |
| :--- | :--- | :--- |
| ITECH IT6412 | 雙通道直流電源供應器 | `Instruments/drivers/ITECH_IT6412.json` |
| ITECH IT6432 | 雙通道雙極性電源／電池模擬器 | `Instruments/drivers/ITECH_IT6432.json` |
| Keysight DSOS054A | 4 通道示波器 | `Instruments/drivers/Keysight_DSOS054A.json` |
| Picotest M3500A | 6.5 位數數位電表 | `Instruments/drivers/Picotest_M3500A.json` |

> **備註**：`app/instrument_discovery.py` 目前僅掃描結尾為 `::INSTR` 的 VISA 資源（送出唯讀 `*IDN?`），不包含 LAN SOCKET 網路探索。

---

## 專案目錄結構

```text
Instrument_Automation_Studio/
├── app/                          # 程式本體套件
│   ├── instrument_discovery.py   # VISA *IDN? 即時探索
│   ├── visa_base.py              # 底層 PyVISA 連線封裝
│   ├── core/                     # 序列引擎、Profile 驗證、安全管理、Criteria 與 Log 輸出
│   └── gui/                      # PySide6 主視窗、序列編輯器、儀器綁定與手動控制
├── Instruments/
│   ├── instruments.json          # 全域共用設備清單（Logical Role、Profile、Serial、VISA Address）
│   └── drivers/                  # 各型號 SCPI Profile（*.json）
├── Scripts/
│   ├── Script_A/
│   │   ├── script_settings.json  # 單檔腳本設定（序列、關電、Criteria 與 Log 模板）
│   │   └── log/                  # 該 Script 專屬 Log 目錄（不建 SN 子資料夾）
│   └── TestScript/
│       ├── script_settings.json
│       └── log/
├── tests/                        # 離線單元與 GUI 回歸測試
├── gui_main.py                   # GUI 啟動入口
├── pyproject.toml
├── README.md
└── AGENTS.md
```

---

## 日常操作流程

### 1. 綁定共用儀器（`Instruments/instruments.json`）
1. 在左側 **Bench / Instruments** 清單新增或選擇邏輯角色（Logical Role，例如 `PSU_CORE`），並指定對應的 SCPI Profile。
2. 點擊 **Scan & Select Instrument**，背景執行緒會送出唯讀 `*IDN?` 掃描連線設備，並自動排除已被其他角色佔用的儀器。
3. 確認選取實體設備後點擊 **Save Instrument**，將 Serial 與 VISA Address 寫入 `Instruments/instruments.json`（不會開啟電源輸出，也不會驗證未完成的序列草稿）。

### 2. 編輯與管理腳本（`script_settings.json`）
* 每份 Script 放在獨立資料夾內，使用單一 `script_settings.json`（`schema_version: 2`）整份一次讀寫，內含 `script`、`sequence`（`steps` 與 `normal_shutdown`）、`criteria` 與 `log_template`。
* 腳本只引用 `Logical Role`，不複製儀器序號、VISA 位址或 Profile 內容，方便不同測試流程共用同一套桌面設備。
* 支援的 Criteria 類型：`range`、`minimum`、`maximum`、`target_tolerance`、`equal`、`not_equal`；未設定 Criteria 時判定為 `N/A`。
* 選單功能分工：
  * **`File`**：`New Script`、`Open Script`（可開啟任意磁碟路徑的 `script_settings.json`）、`Save Script`、`Save Script As`、`New Instrument Profile`。
  * **`Paths`**：`Open Script Folder`、`Open Script Settings`、`Open Instruments Folder`、`Open Instruments Settings`、`Open Driver Profiles`、`Open Log Folder`。

### 3. Log 輸出規則
* Log 目錄自動跟隨目前開啟的 `script_settings.json`，儲存在同層的 `log/` 資料夾（例如開啟 `D:\Test\Script_A\script_settings.json` 時，自動寫入 `D:\Test\Script_A\log\`）。
* 不依 `SN` 建立子資料夾；所有 `SN` 的 `.csv` 報表與 `_execution.jsonl` 執行紀錄並存在同一層 `log/`，透過 `SN`、時間戳與 8 碼 `run_id` 避免覆蓋。

---

## 硬體操作安全說明

* **掃描不等於安全關閉**：`Scan & Select Instrument` 僅查詢 `*IDN?`，不會確認輸出處於 `OFF` 狀態。
* **上電前確認**：執行序列或手動點擊 `Output ON` 前都會跳出確認視窗；手動開啟輸出前會先回讀 `get_output_state`，確認為 `OFF` 才送出開啟指令。
* **例外逆序關電**：所有開啟的電源通道會被追蹤記錄；無論正常結束、按下 `Stop` 或通訊中斷，系統都會依開啟的相反順序送出 `output_off` 並回讀驗證。
* **Profile 範圍防護**：SCPI 指令範本禁止換行、分號與未知佔位符，寫入數值必須落在 Profile 定義的上下限內。新建的 Profile 預設標記為 `READ ONLY / UNVERIFIED`，上電實測前請先核對原廠手冊與接線極性。
