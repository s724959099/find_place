## 發生什麼
qwen/qwen3.7-flash 用 reasoning exclude/effort=low 仍把 1000 token 全花在思考，回 finish=length 空答案；假資料測試測不出

## 不是哪一類
- `hook-env-leak`：那是 git hook 環境變數漏進測試；這次是外部模型參數用錯，跟 hook 無關
- `missing-optional-extras`：那是缺 Python 套件選項；這次套件齊全，是送給 API 的參數讓模型回空
