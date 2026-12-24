# AGENTS.md

## 專案概述
本專案為 Python 3.12 儀器自動化控制與測試專案，透過 VISA 通訊層探索可用儀器、管理儀器驅動程式（目前包含 ITECH IT6412 與 Picotest M3500A），並以 `main.py` 作為統一入口呼叫 `tests/` 底下的各別測試腳本，最後將執行結果輸出為 CSV 紀錄檔。

## 目錄與檔案結構
```text
.
├── .gitignore
├── AGENTS.md
├── instrument_discovery.py   # 掃描並探索連接的儀器資源
├── main.py                   # 統一執行入口（載入並調度 tests/ 中的測試腳本）
├── selected_instrument.json  # 儲存已選定的儀器連線設定
├── common/
│   ├── __init__.py
│   └── visa_base.py          # 共用 VISA 通訊與基礎封裝類別
├── drivers/                  # 基於 visa_base.py所建立，不同廠牌型號的儀器driver
│   ├── __init__.py
│   ├── ITECH_IT6412.py       # ITECH IT6412 雙通道電源供應器驅動
│   └── Picotest_M3500A.py    # Picotest M3500A 數位電表驅動
├── log/                      # 測試結果 CSV 輸出目錄（命名格式：<項目>_<YYYYMMDD>_<HHMM>_<PASS|FAIL>.csv）
└── tests/                    # 實際測試腳本目錄（每個測試項目獨立存檔，由 main.py 呼叫執行）
```

## 忽略與排除項目（Agent 勿讀取或修改）
* `__pycache__/` 與所有 `*.pyc`（Python 編譯快取）
* `project.git/`（Git bare repository 內部物件與 hooks，嚴禁直接改動）
* `log/*.csv`（歷史測試執行紀錄，除非明確要求分析特定紀錄，否則勿修改或刪除）

## 開發與修改規範
1. **分層架構**
   * 儀器探索與資源列表邏輯放在 `instrument_discovery.py`，選定結果統一讀寫 `selected_instrument.json`。
   * 底層 VISA 連線、超時、查詢與錯誤處理統一維護在 `common/visa_base.py`，不要在個別驅動或測試腳本中重複實作底層連線細節。
   * 單一儀器的 SCPI 指令與功能封裝放在 `drivers/<Vendor>_<Model>.py`，並繼承或呼叫 `common/visa_base.py`。
   * `main.py` 只負責入口調度（選擇或執行指定測試腳本、傳入儀器資源與共用設定、彙整結果與寫入 `log/`），不要將個別測項的量測步驟直接堆疊在 `main.py`。
   * 實際測項邏輯一律獨立存檔於 `tests/` 目錄下，透過呼叫 `drivers/` 提供的介面完成控制與量測，避免寫死特定型號的原始 SCPI 字串。
2. **新增測試腳本原則**
   * 每個測試項目在 `tests/` 底下建立獨立 `.py` 檔，使用清楚的小寫蛇形命名（例如 `tests/power_rail_check.py`）。
   * 維持一致的入口函式與回傳格式（接收已初始化的儀器實例或設定，回傳量測數據與 `PASS` / `FAIL` 判定結果），方便 `main.py` 統一呼叫與記錄。
   * 新增測試腳本後，同步在 `main.py` 的測項註冊或選單清單中掛載。
3. **新增儀器驅動原則**
   * 沿用 `drivers/<Vendor>_<Model>.py` 命名格式（例如 `ITECH_IT6412.py`）。
   * 同步確認 `instrument_discovery.py` 的辨識對應與 `drivers/__init__.py` 的匯出設定。
4. **硬體與上下電安全**
   * 測試腳本涉及電源輸出時，確保例外中斷或測試結束時有妥善關閉輸出與釋放 VISA 資源（`try ... finally`）。
   * 調整電壓、電流上限或保護參數（OVP/OCP）前，先明確列出變更數值並等待確認。
5. **紀錄檔規範**
   * 維持 `log/` 底下既有檔名格式：`<名稱>_<YYYYMMDD>_<HHMM>_<PASS|FAIL>.csv`。

## 常用執行指令
```powershell
# 探索並更新可用儀器設定
python instrument_discovery.py

# 透過統一入口執行 tests/ 中的測試腳本
python main.py
```
