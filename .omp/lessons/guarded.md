# 已有檢查擋住的錯

這些類別已有檢查在擋，不必背；再踩一次就補強那道檢查。次數是 `.omp/lessons/<類別>/` 的檔案數。

|類別|錯在哪、該怎麼做|擋住它的|
|---|---|---|
|`type-ignore-suppression`|型別錯誤要修型別：pydantic-settings 用 `Settings.model_validate`，FastAPI 錯誤處理用 `app.exception_handler(X)(handler)`，第三方選項用字面 dict；lint 規則也一樣：子行程改用函式庫（PyAV）、git 留在 shell、誤判改寫法；不寫任何形式的 `noqa`（含整檔 `# ruff: noqa`）、`type: ignore`，也不寫 `# pyright:` 註解（不分大小寫）|`scripts/verify.sh` 的 git grep（pre-commit 與 pre-push）|
