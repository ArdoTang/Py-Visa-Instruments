# AGENTS.md

## 專案概述
本專案為 Python 3.12 儀器自動化控制與測試專案，透過 VISA 通訊層即時探索可用儀器、管理儀器驅動程式（目前包含 ITECH IT6412 與 Picotest M3500A），並以 `main.py` 作為統一入口自動掃描並呼叫 `tests/` 底下的各別實機測試腳本，最後依各測項的 `FIELDS` 將執行結果輸出為 CSV 紀錄檔。

## 目錄與檔案結構
```text
.
├── .gitignore
├── AGENTS.md
├── instrument_discovery.py   # 即時掃描與拔插線辨識連接的儀器資源（無狀態）
├── main.py                   # 統一執行入口（自動掃描 tests/ 並調度執行與記錄 CSV）
├── README.md                 # 專案說明、測試流程與參數設定文件
├── common/
│   ├── __init__.py
│   ├── bench.py              # 無設定檔角色配對、安全確認與自動關電 context manager（open_bench）
│   └── visa_base.py          # 共用 VISA 通訊、基礎封裝類別與 TTY ANSI 著色工具
├── drivers/                  # 基於 visa_base.py 所建立，不同廠牌型號的儀器 driver
│   ├── __init__.py
│   ├── ITECH_IT6412.py       # ITECH IT6412 雙通道電源供應器驅動
│   └── Picotest_M3500A.py    # Picotest M3500A 數位電表驅動
├── Instrument_Guides/        # 儀器原廠操作與 SCPI 指令手冊（唯讀參考）
│   ├── M3500A.pdf            # Picotest M3500A 手冊
│   └── Series IT6400.pdf     # ITECH IT6400 系列手冊
├── log/                      # 測試結果 CSV 輸出目錄
└── tests/                    # 實際測試腳本目錄（每個測試項目獨立存檔，由 main.py 自動載入執行）
    └── test_test_script.py   # IT6412 + M3500A 上電序列實機測試腳本
```

<!-- ## 忽略與排除項目（Agent 勿讀取或修改）
* `__pycache__/` 與所有 `*.pyc`（Python 編譯快取）
* `project.git/`（Git bare repository 內部物件與 hooks，嚴禁直接改動）
* `log/*.csv`（歷史測試執行紀錄，除非明確要求分析特定紀錄，否則勿修改或刪除）
* `Instrument_Guides/*.pdf`（原廠手冊僅供查詢 SCPI 指令與規格，勿修改或刪除） -->

## 開發與修改規範
1. **分層架構**
   * 儀器探索、序號比對與拔插通訊線辨識邏輯放在 `instrument_discovery.py`；採無狀態（stateless）即時掃描，不使用 `selected_instrument.json` 或任何本地連線快取檔。
   * 多儀器角色綁定（支援多台同型號依序號或互動選台）、重複位址防護、上電安全確認與結束逆序關電統一維護在 `common/bench.py` 的 `open_bench()`。
   * 底層 VISA 連線、超時、查詢、錯誤處理與終端機 ANSI 著色工具（`RED`、`GREEN`、`YELLOW`、`CYAN`、`RESET`、`colorize()`）統一維護在 `common/visa_base.py`，不要在個別驅動或測試腳本中重複實作。
   * 單一儀器的 SCPI 指令、功能封裝與易讀別名放在 `drivers/<Vendor>_<Model>.py`，並繼承或呼叫 `common/visa_base.py`；預設 `read_termination=None`、`write_termination='\n'`，避免 USBTMC 結尾無換行時觸發 PyVISA `UserWarning`。
   * `main.py` 以 `Path(__file__).resolve().parent` 鎖定專案根目錄與 `log/` 路徑，只負責自動探索 `tests/*.py`、互動選單或 `--test` 調度、依測項 `REQUIRE_SN` 決定是否輸入 `SN`，以及依 `FIELDS` 寫入 `log/`，不要將個別測項的實機連線與量測步驟放進 `main.py`。
   * 實際實機測試邏輯一律獨立存檔於 `tests/` 目錄下，透過 `open_bench()` 與 `drivers/` 提供的介面完成控制與量測，避免寫死特定型號的原始 SCPI 字串；不保留假儀器（`Fake*`）或 `--dry-run` 模擬模式。
2. **新增測試腳本原則（自動探索介面）**
   * 每個測試項目在 `tests/` 底下建立獨立 `.py` 檔，使用清楚的小寫蛇形命名（非 `_` 開頭，例如 `tests/power_rail_check.py`），`main.py` 會自動掃描並載入，無須手動修改註冊表。
   * 每個測項模組必須匯出兩個介面，並可依需求宣告選用設定：
     * `FIELDS`：該測項專屬的 CSV 欄位名稱 tuple/list。
     * `run_test(sn: str, **options) -> tuple[list[dict], str]`：透過 `with open_bench(...) as bench:` 執行儀器配對、上電安全確認與量測流程，回傳 `(rows, status)`，其中 `status` 為 `'PASS'` 或 `'FAIL'`。
     * `REQUIRE_SN`（選用 `bool`，預設 `True`）：設為 `False` 時，`main.py` 會跳過 `SN` 掃描提示並傳入 `sn=''`。
   * 測項專屬參數以具預設值的 keyword argument 接收（可透過 `main.py --opt KEY=VALUE` 傳入）。
3. **新增儀器驅動原則**
   * 沿用 `drivers/<Vendor>_<Model>.py` 命名格式（例如 `ITECH_IT6412.py`）。
   * 開發或修改 SCPI 指令時，優先核對 `Instrument_Guides/` 內對應型號的原廠手冊。
   * 同步確認 `common/bench.py` 的 `DRIVERS` 註冊對應與 `drivers/__init__.py` 的匯出設定。
4. **硬體與上下電安全**
   * 測試腳本涉及電源輸出時，一律透過 `open_bench()` 與 `try ... finally` 確保例外中斷或測試結束時依逆序執行電源關閉並釋放 VISA 資源。
   * 調整電壓、電流上限或保護參數（OVP/OCP）前，先明確列出變更數值並等待確認。
5. **紀錄檔規範**
   * `log/` 底下 CSV 檔名格式：有輸入 `SN` 時為 `<SN>_<YYYYMMDD>_<HHMMSS>_<PASS|FAIL>.csv`；`REQUIRE_SN = False`（`sn == ''`）時為 `<YYYYMMDD>_<HHMMSS>_<PASS|FAIL>.csv`（由 `main.py` 依據該測項的 `FIELDS` 寫入）。

## 常用執行指令
```powershell
# 顯示互動選單並執行 tests/ 中的測試腳本（無效輸入會提示並重新詢問）
python main.py

# 直接指定測項並傳入選用參數
python main.py --test test_test_script --opt tolerance_v=0.2
```
