# main.py 使用說明

`main.py` 是本專案的統一測試執行入口（Python 3.12），負責自動掃描 `tests/` 底下的實機測試腳本、處理測項選擇與 `SN` 輸入，並依各測項的 `FIELDS` 將測試結果輸出為 CSV 紀錄檔至 `log/`。

## 執行方式

請在專案根目錄執行（程式內部已透過 `Path(__file__).resolve().parent` 鎖定專案根目錄與 `log/` 路徑，從其他工作目錄呼叫也可正確解析）：

```powershell
# 互動執行（未指定 --test 時一律顯示編號選單，輸入無效會提示重試）
python main.py

# 直接指定測項（填入 tests/ 底下檔名，不含 .py）
python main.py --test test_test_script

# 指定測項並傳入額外參數（可重複使用多個 --opt）
python main.py --test test_test_script --opt tolerance_v=0.2
```

## CLI 參數

| 參數 | 說明 |
| --- | --- |
| `--test <NAME>` | 指定要執行的 `tests/<NAME>.py` 測項模組名稱。未提供時一律顯示互動編號選單。 |
| `--opt KEY=VALUE` | 傳遞 keyword argument 給測項的 `run_test(sn, **options)`，可重複指定。數值會自動轉為 `int` 或 `float`，其餘維持 `str`。 |

## 執行流程

1. 掃描 `tests/*.py`，忽略檔名以 `_` 開頭的檔案，載入具備可呼叫 `run_test` 與 `FIELDS` 的模組。
2. 依 `--test` 或互動選單選定測項（支援輸入編號或模組名稱；輸入錯誤會提示範圍並重新詢問）。
3. 解析 `--opt KEY=VALUE` 參數。
4. 檢查測項的 `REQUIRE_SN`（預設 `True`）：為 `True` 時提示掃描或輸入 `SN`（僅允許英數字、`_` 與 `-`，長度 1 到 64 字元）；為 `False` 時跳過並傳入 `''`。
5. 呼叫 `test_mod.run_test(sn, **options)`；測項內部透過 `common/bench.py` 的 `open_bench()` 即時掃描 VISA 裝置、依角色配對（不產生設定檔），並在結束或例外時逆序關閉電源輸出，回傳 `(rows, status)`。
6. 依測項的 `FIELDS` 將結果以 `utf-8-sig` 編碼寫入 `log/`，並在終端機以 ANSI 顏色顯示 `PASS` / `FAIL` 與輸出路徑（非互動 TTY 時自動關閉色碼）。

## CSV 輸出規範

* 輸出目錄：`log/`（不存在時自動建立）
* 檔名格式：
  * 需要 `SN`：`<SN>_<YYYYMMDD>_<HHMMSS>_<PASS|FAIL>.csv`
  * 免掃 `SN`（`REQUIRE_SN = False`）：`<YYYYMMDD>_<HHMMSS>_<PASS|FAIL>.csv`
* 寫入模式：獨佔建立（`open('x', ...)`），避免覆蓋既有測試紀錄。

## 新增測項介面要求

在 `tests/` 新增非 `_` 開頭的 `.py` 檔後，`main.py` 會自動探索載入，無須修改 `main.py`。連線配對交由 `open_bench()` 即時處理；多台同型號儀器可在互動時選擇編號／拔插線辨識，或直接在字典中指定 `serial`：

```python
from __future__ import annotations

from common.bench import open_bench

REQUIRE_SN = True  # 選用，未宣告時預設為 True
FIELDS = ('SN', 'psu1_v', 'voltage', 'status')


def run_test(sn: str = '', **options) -> tuple[list[dict], str]:
    layout = {
        'psu': 'IT6412',
        'dmm': 'M3500A',
    }
    with open_bench(layout) as bench:
        bench.psu.set_Voltage(1, 4.2)
        bench.psu.set_Current(1, 2)
        bench.psu.set_ocp(1, True)
        bench.psu.on(1)

        psu1_v = bench.psu.get_Voltage(1)
        bench.dmm.setMode('VDC')
        voltage = bench.dmm.get()

    status = 'PASS' if abs(voltage - 4.2) <= 0.2 else 'FAIL'
    rows = [{'SN': sn, 'psu1_v': psu1_v, 'voltage': voltage, 'status': status}]
    return rows, status
```

<<<<<<< HEAD
## 打包並提交給AGENTS
在 Powershell 執行Repo_Bundle.ps1，會產出repo_bundle.txt，裡面會包含所需所有檔案的文字檔，將其餵給Agent。
若遇到 .ps1 檔案無法執行，執行以下程式碼：
=======
## 打包並提交給 AGENTS
在 PowerShell 執行打包指令，會產出 `repo_bundle.txt`，包含所需所有檔案的文字內容供 Agent 讀取：
>>>>>>> Readable

```powershell
\$sb = [System.Text.StringBuilder]::new()
git ls-files -- "*.py" "*.md" ".gitignore" | ForEach-Object {
    [void]sb.AppendLine("===== FILE: _ =====")
    [void]sb.AppendLine((Get-Content -LiteralPath _ -Raw -Encoding UTF8))
    [void]\$sb.AppendLine("")
}
[System.IO.File]::WriteAllText(
    (Join-Path (Get-Location) "repo_bundle.txt"),
    \$sb.ToString(),
    [System.Text.UTF8Encoding]::new(\$false)
)
```

## 跨平台首次安裝
<<<<<<< HEAD
若在一個新環境搭建測試站，請先安裝python並執行以下，將會自動安裝所需library：
=======
若在一個新環境搭建測試站，請先安裝 Python 3.12 並執行以下指令安裝所需套件：
>>>>>>> Readable

```bash
pip install -e .
```
