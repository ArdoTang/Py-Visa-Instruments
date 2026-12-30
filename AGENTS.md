# AGENTS.md

## 專案概述
本專案為 Python 3.12 儀器自動化控制與測試系統（Instrument Automation Studio），已全面收斂為單一 **PySide6 GUI 序列自動化介面（`main.py`）**，舊版 CLI 入口（`common/bench.py`、`tests/test_script.py` 與 `*.py` Driver）已淘汰移除。

## 目前目錄結構
```text
Instrument_Automation_Studio/
|-- app/
|   |-- __init__.py
|   |-- instrument_discovery.py   # Read-only VISA *IDN? discovery
|   |-- visa_base.py              # PyVISA transport, timeout & exception wrapper
|   |-- core/
|   |   |-- __init__.py
|   |   |-- criteria_engine.py    # Measurement limit evaluator
|   |   |-- instrument_driver.py  # SCPI Profile validator & runner
|   |   |-- log_manager.py        # Customer CSV writer (SN/datetime/result/run_id)
|   |   |-- manual_control.py     # Single-thread manual VISA session
|   |   |-- safety_manager.py     # Output tracking & reverse shutdown readback
|   |   `-- sequence_engine.py    # Sequence validator, executor & JSONL logger
|   `-- gui/
|       |-- __init__.py
|       |-- locales/
|       |   |-- en.json
|       |   |-- zh_TW.json
|       |   |-- vi.json
|       |   `-- id.json
|       |-- command_tester.py     # Standalone SCPI test & Profile saver dialog
|       |-- criteria_editor.py    # Per-measurement Criteria dialog
|       |-- i18n.py               # Lightweight JSON UI translation helper
|       |-- instrument_editor.py  # Role binding & VISA scan/select widget
|       |-- log_formatter.py      # Human-readable GUI event formatter
|       |-- log_template_dialog.py # log_template.columns editor dialog
|       |-- main_window.py        # PySide6 main window (File / Paths / Language)
|       |-- manual_worker.py      # Queued manual hardware worker thread
|       `-- sequence_editor.py    # Main Sequence / Normal Shutdown table editor
|-- Instruments/
|   |-- doc/                      # Vendor SCPI manuals (PDF)
|   |-- instruments.json          # Shared bench registry (role -> profile/serial/address)
|   `-- drivers/
|       |-- ITECH_IT6412.json     # Dual-channel PSU Profile (schema_version: 1, channels: [1, 2])
|       |-- ITECH_IT6432.json     # Single-channel PSU Profile (schema_version: 1, channels: [1])
|       |-- Keysight_DSOS054A.json # 4-channel Scope Profile (schema_version: 1, channels: [1, 2, 3, 4])
|       `-- Picotest_M3500A.json  # DMM Profile (schema_version: 1, channels: [])
|-- Scripts/
|   `-- TestScript/
|       |-- script_settings.json  # Single-file script config (schema_version: 2)
|       `-- log/                  # Script-local logs (no SN subfolders)
|-- tests/
|   |-- __init__.py
|   |-- test_command_tester.py
|   |-- test_core_engine.py
|   |-- test_criteria_regressions.py
|   |-- test_gui_regressions.py
|   `-- test_profiles.py
|-- .gitignore
|-- AGENTS.md
|-- main.py
|-- pyproject.toml
|-- README.md
`-- Repo_Bundle.ps1
```

## 架構與設定檔規範
* 程式碼本體集中於 `app/`；`app/core/sequence_engine.py` 與 `app/gui/main_window.py` 以 `Path(__file__).resolve().parents[2]` 定位根目錄。
* 完全取消 `Project` 概念；啟動時讀取 `QSettings('InstrumentAutomationStudio', 'GUI')` 的 `last_script_path`，無紀錄或檔案不存在時維持空白草稿（`self.script_path = None`）。
* `Instruments/instruments.json` 最外層直接以 `Logical Role` 為 key，`profile` 存相對根目錄路徑。
* 量測步驟支援步驟級 `step['criteria']`（UI 以隱藏的 `Step ID` 綁定，允許同名 `Save As`）；`Window.load_script()` 必須先呼叫 `set_criteria()` 再呼叫 `load_data()`。
* Log 自動跟隨 `script_settings.json` 同層 `log/`，不建 `SN` 子資料夾；CSV `Step` 欄記 1-based 列號，`Criteria` 欄經 `format_criteria()` 輸出可讀格式，並以 `used_indices` 逐筆配對同名量測。
* UI 多語系由 `app/gui/i18n.py` 與 `app/gui/locales/{en,zh_TW,vi,id}.json` 管理，切換語言且無執行中任務時會同步 `QSettings` 並自動重啟 `main.py`。
* 回歸測試指令：`python -m unittest tests.test_core_engine tests.test_criteria_regressions tests.test_profiles tests.test_command_tester tests.test_gui_regressions -v`

## 目前修改進度（2026-12-30）
* 已完成 `app/` 套件重構、4 份 SCPI Profile JSON、`CommandTesterDialog`（含 `readback` 存在性檢查）與 `LogTemplateDialog`。
* 已完成四語系（`en`、`zh_TW`、`vi`、`id`）JSON 字典與切換語言自動重啟。
* 已更新 `.gitignore`，移除暫存 `patch_i18n.ps1`，並補齊 `tests/test_core_engine.py`、`tests/test_gui_regressions.py` 與 `tests/test_command_tester.py`。

## 後續待辦清單
1. 精簡 `app/instrument_discovery.py` 與 `app/visa_base.py` 中未再使用的終端機 ANSI 著色輔助程式碼。
2. 新增複用現有核心引擎的輕量 CLI 入口 `cli_run.py`（呼叫 `app.core.sequence_engine.execute()` 與 `app.gui.log_formatter.display()`，支援 `--script`、`--sn`、`--detail`、`--yes` 與 Ctrl+C 逆序關電）並補離線測試與更新 `README.md`。
