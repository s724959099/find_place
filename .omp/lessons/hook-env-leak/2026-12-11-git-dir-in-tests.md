## 發生什麼
pre-push 跑 pytest 時 git 匯出 GIT_DIR，測試在暫存 repo 的 git add 寫進了真 repo 的 index（.env、假金鑰檔被暫存）

## 不是哪一類
- `reasoning-budget-empty`：那是外部模型參數讓模型回空；這次是 git 環境變數漏進測試子程序
