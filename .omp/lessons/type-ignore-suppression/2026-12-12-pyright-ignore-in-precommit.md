## 發生什麼
d-11b82604：把 pyright 接進 pre-commit 時，config.py:48 等三處 Settings(...) 的型別錯誤用 `# pyright: ignore[reportCallIssue]` 壓掉，沒修型別；同時 problems.py、media.py 早已有 7 處 `type: ignore`／`pyright: ignore` 沒人擋

## 不是哪一類
- `hook-env-leak`：那是 hook 環境變數漏進測試；這次是用註解壓掉型別檢查
