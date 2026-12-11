## 發生什麼
pre-push 跑 pytest 時 git 匯出 GIT_DIR，測試在暫存 repo 的 git add 寫進了真 repo 的 index（.env、假金鑰檔被暫存）
