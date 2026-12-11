## 發生什麼
`d-11b82604` 把 pyright 接進 pre-commit 時，config.py:48 等三處 Settings(...) 的型別錯誤用 # pyright: ignore 壓掉沒修型別；problems.py、media.py 另有 7 處 type ignore 沒人擋
