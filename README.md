# Instrument Automation Studio

一套以 Python 3.12、PySide6 與 PyVISA 打造的儀器自動化控制與測試系統。透過 JSON 格式的 SCPI Profile 驅動桌面儀器，提供視覺化測試序列編輯、量測上下限（Criteria）判定、四語系介面、SCPI Profile 建立／單條實測／整份指令可用性驗證工具、零 PySide6 依賴的無介面執行入口 `cli_run.py`，以及上電安全確認與例外逆序關電機制。

---

## 快速啟動

### 1. 啟動 GUI 主程式
```powershell
python main.py
```
啟動後會自動記住並載入上一次開啟的 `script_settings.json`；若無紀錄或檔案已移動，則停在空白草稿狀態，可直接從 `File -> Open Script` 或 `File -> New Script` 開始。

### 2. 無介面執行測試序列（`cli_run.py`）
不載入 `PySide6`，複用 `app.core.sequence_engine.execute()` 與 `app.gui.log_formatter.display()`，支援按下 `Ctrl+C`（`SIGINT`）觸發安全停止與逆序關電：
```powershell
python cli_run.py Scripts/TestScript/script_settings.json --sn SN001 --confirm
```
可加上 `--detail` 輸出完整 JSON 事件內容，或以 `--app-root` 指定包含 `Instruments/instruments.json` 的根目錄。

### 3. 執行離線回歸測試
不需要連接實體儀器，共涵蓋 8 個測試模組、27 項離線測試（Criteria 判定、SCPI Profile 範圍防護、逆序關電順序、CSV 輸出格式、指令測試與驗證視窗、Profile 建立骨架、無介面 CLI 入口、四語系字典一致性與 GUI 防呆邏輯）：
```powershell
python -m unittest tests.test_core_engine tests.test_criteria_regressions tests.test_profiles tests.test_command_tester tests.test_profile_verifier tests.test_profile_dialog tests.test_cli_run tests.test_gui_regressions -v
```

### 4. 打包 Windows 執行檔（`.exe`）
```powershell
# 預設打包（--onedir --windowed，自動複製 Instruments/ 與 Scripts/ 並排除 log/ 與 PDF 手冊）
.\build_exe.ps1

# 若需一併將 Instruments/doc/ 原廠手冊 PDF 帶入發布資料夾
.\build_exe.ps1 -IncludeDocs
```
成品位於 `dist/InstrumentAutomationStudio/InstrumentAutomationStudio.exe`。部署到其他測試電腦時，請將整個 `dist/InstrumentAutomationStudio/` 資料夾複製到具寫入權限的路徑（例如 `D:\Tools\`），不要放在 `C:\Program Files\`。

---

## 支援儀器 Profile

| 廠牌與型號 | 類型 | 通道設定 | 目前設定重點 | Profile 檔案 |
| :--- | :--- | :--- | :--- | :--- |
| ITECH IT6412 | 雙通道直流電源供應器 | `[1, 2]` | `timeout_ms: 5000`，`set_current` 範圍 `0.002 ~ 5.05 A` | `Instruments/drivers/ITECH_IT6412.json` |
| ITECH IT6432 | 單通道雙極性電源／電池模擬器 | `[1]`（指令無通道後綴） | `timeout_ms: 10000`，`set_current` 範圍 `0.002 ~ 5.05 A` | `Instruments/drivers/ITECH_IT6432.json` |
| Keysight DSOS054A | 4 通道示波器 | `[1, 2, 3, 4]` | `timeout_ms: 10000`，實機驗證精簡版（`VERIFIED SUBSET`） | `Instruments/drivers/Keysight_DSOS054A.json` |
| Picotest M3500A | 6.5 位數數位電表 | `[]` | `timeout_ms: 15000`（配合開路 4 線式電阻量測） | `Instruments/drivers/Picotest_M3500A.json` |

> **備註**：`app/core/visa/instrument_discovery.py` 目前掃描結尾為 `::INSTR` 的 VISA 資源（送出唯讀 `*IDN?`），不包含 LAN SOCKET 自動探索。

---

## 專案目錄結構

```text
PyVisaInstrument/
├── app/
│   ├── core/
│   │   ├── visa/
│   │   │   ├── instrument_discovery.py  # 唯讀 VISA *IDN? 即時探索
│   │   │   └── visa_base.py             # PyVISA 連線、超時與例外封裝
│   │   ├── criteria_engine.py           # 量測上下限判定引擎
│   │   ├── instrument_driver.py         # SCPI Profile 驗證與指令執行器
│   │   ├── log_manager.py               # 客戶端 CSV 輸出與 Criteria 格式化
│   │   ├── manual_control.py            # 單執行緒手動控制 VISA 工作階段
│   │   ├── paths.py                     # 根目錄定位（相容原始碼與 PyInstaller）
│   │   ├── safety_manager.py            # 上電追蹤與例外逆序關電驗證
│   │   └── sequence_engine.py           # 序列驗證、執行與 JSONL 紀錄引擎
│   └── gui/
│       ├── locales/
│       │   ├── Languages_List.json      # 可用語言清單與顯示名稱
│       │   ├── i18n.py                  # 輕量 JSON 多語系載入器
│       │   └── languages/               # en / zh_TW / vi / id 翻譯字典
│       ├── command_tester.py            # 單條 SCPI 實測與寫入 Profile 對話框
│       ├── criteria_editor.py           # 單步 Criteria 設定對話框
│       ├── instrument_editor.py         # 儀器角色綁定、VISA 掃描選台與驗證入口
│       ├── log_formatter.py             # 執行紀錄單行可讀格式轉換（零 Qt 依賴）
│       ├── log_template_dialog.py       # CSV 報表欄位增刪與排序對話框
│       ├── main_window.py               # PySide6 主視窗（File / Paths / Language）
│       ├── manual_worker.py             # 手動控制背景執行緒佇列
│       ├── profile_dialog.py            # 新增 SCPI Profile JSON 對話框
│       ├── profile_verifier.py          # 整份 Profile 指令實機可用性驗證與精簡重建對話框
│       └── sequence_editor.py           # Main Sequence / Normal Shutdown 表格編輯器
├── Instruments/
│   ├── drivers/                         # 各型號 SCPI Profile（*.json）
│   └── instruments.json                 # 全域共用設備清單（Logical Role -> profile/serial/address）
├── Scripts/
│   └── TestScript/
│       ├── script_settings.json         # 單檔腳本設定（schema_version: 2）
│       └── log/                         # 該 Script 專屬 Log 目錄（不建 SN 子資料夾）
├── tests/                               # 離線單元與 GUI 回歸測試（8 個模組、27 項測試）
├── build_exe.ps1                        # PyInstaller 一鍵打包腳本
├── cli_run.py                           # 無介面序列執行入口（零 PySide6 依賴）
├── InstrumentAutomationStudio.spec
├── main.py                              # GUI 啟動入口
├── pyproject.toml
├── README.md
├── AGENTS.md
└── Repo_Bundle.ps1
```

---

## 日常操作流程

### 1. 綁定共用儀器、新增與實機驗證 Profile
1. 在左側 **Bench / Instruments** 新增或點選邏輯角色（Logical Role，例如 `IT6412`、`M3500A`、`KeysightDSOS054A`）。
2. 展開中間 **Profile** 下拉選單時會自動重掃 `Instruments/drivers/*.json`；若要建立新型號，可點選右側 **`+`** 按鈕或頂部 `File -> New Instrument Profile` 開啟設定視窗。
3. 點擊 **Scan & Select Instrument**（背景執行緒送出唯讀 `*IDN?`，自動排除已被其他角色佔用的設備），確認選取後點擊 **Save Instrument** 寫入 `Instruments/instruments.json`。
4. 若需一次確認目前 Profile 內各條指令是否被實機型號接受，可點擊 **Verify Profile Commands...**（須先綁定 VISA 位址）：
   * 連線後會先核對 `*IDN?` 型號（忽略大小寫，不符立即中止），並嘗試送出 `*CLS` 清除既有錯誤佇列。
   * 勾選包含寫入或輸出指令時，執行前會跳出移除負載／DUT 確認提示。
   * 驗證器採「指令接受度檢查」模式：直接送出渲染後的 `query`／`command`（含 `{channel}` 時逐通道測試），僅將逾時／通訊例外與 `SYST:ERR?` **負數錯誤碼（`< 0`）** 判為 `UNSUPPORTED`，不因回傳格式或正數狀態提示碼（`> 0`）誤判。
   * 結束或中斷時會嘗試關閉輸出、送出 `*RST` 重設並中斷連線；不支援清單顯示於可編輯複製的文字框，並可按 **Rebuild Driver (Supported Only)...** 另存僅含可用指令的精簡 Profile。

### 2. 編輯與管理腳本（`script_settings.json`）
* 每份 Script 放在獨立資料夾內，使用單一 `script_settings.json`（`schema_version: 2`）整份一次讀寫，內含 `script`、`sequence`（`steps` 與 `normal_shutdown`）、`criteria` 與 `log_template`。
* 腳本只引用 `Logical Role`，不複製儀器序號、VISA 位址或 Profile 內容，不同測試流程可共用同一套桌面設備。
* 支援的 Criteria 類型：`range`、`minimum`、`maximum`、`target_tolerance`、`equal`、`not_equal`；未設定時判定為 `N/A`。每個量測步驟可各自保存 Criteria，因此多個電壓點可以共用相同的 `Save As` 名稱（例如都命名為 `M_V`）而不互相覆蓋。
* 序列區底部按鈕：`Reload Script`（切回視窗時偵測外部檔案變更並提示 `*`）、`Log Columns`（調整 CSV 欄位與順序）、`Save Script`、`Save As`。
* 頂部選單：
  * **`File`**：`New Script`、`Open Script`（可選任意磁碟路徑的 `script_settings.json`）、`Save Script`、`Save Script As`、`New Instrument Profile`。
  * **`Paths`**：`Open Script Folder`、`Open Script Settings`、`Open Instruments Folder`、`Open Instruments Settings`、`Open Driver Profiles`、`Open Log Folder`。
  * **`Language`**：支援 `English`、`繁體中文`、`Tiếng Việt`、`Bahasa Indonesia`；無執行中任務時切換會自動儲存設定並重新啟動視窗。

### 3. Log 輸出規則
* Log 目錄自動跟隨目前開啟的 `script_settings.json`，寫入同層的 `log/` 資料夾（例如開啟 `D:\Test\Script_A\script_settings.json` 時，自動輸出至 `D:\Test\Script_A\log\`）。
* 不依 `SN` 建立子資料夾；所有 `SN` 的客戶端 `.csv` 報表與 `_execution.jsonl` 執行紀錄並存於同層 `log/`，透過 `SN`、時間戳與 8 碼 `run_id` 避免覆蓋。
* CSV 的 `Step` 欄記錄 1-based 步驟列號，`Criteria` 欄輸出可讀格式（例如 `1.0 +/- 0.1 V`、`0.9 ~ 1.1 V`、`>= 0.9 V`、`<= 1.1 V`）。

---

## 硬體操作安全說明

* **掃描不等於安全關閉**：`Scan & Select Instrument` 僅送出唯讀 `*IDN?`，不會確認輸出處於 `OFF` 狀態。
* **上電前確認**：啟動序列、執行 `cli_run.py --confirm` 或手動開啟輸出前皆會要求確認接線、極性與限流設定；手動 `Output ON` 前會先回讀 `get_output_state`，確認為 `OFF` 才送出開啟指令。
* **例外逆序關電**：所有開啟的電源通道皆會被追蹤記錄；無論正常結束、按下 `Stop`、送出 `SIGINT` 或通訊中斷，系統都會依開啟的相反順序送出 `output_off` 並回讀驗證。
* **Profile 範圍防護**：SCPI 指令範本禁止換行、分號與未知佔位符，寫入數值必須落在 Profile 定義的上下限內；新建的 Profile 預設標記為 `READ ONLY / UNVERIFIED`（預設 `set_current` 下限 `0.002 A`），實測前請先核對原廠手冊。
