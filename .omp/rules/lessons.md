---
name: lessons
description: 這個 repo 犯過、還沒有檢查擋住的錯；第一次改檔前載入。次數是 .omp/lessons/<類別>/ 的檔案數，已有檢查擋的列在 .omp/lessons/guarded.md
condition:
  - ".*"
scope:
  - "tool:edit"
  - "tool:write"
  - "tool:bash"
---
# 這個 repo 犯過的錯

|類別|錯在哪、該怎麼做|擋住它的|
|---|---|---|
|`scenario-coverage`|Scan many candidates by caption first, then lookup the ones with no address so stage 2 is reached; measure all stages.|還沒有|
|`stage-evidence`|Read stages[].ran/hit and the 502 service field; separate not-run from upstream-failed.|還沒有|
|`claim-without-measure`|State stage coverage only from measured ran/hit.|還沒有|
|`unlabelled-output`|Print stages for every 404 row.|還沒有|
|`missing-optional-extras`|第三方工具在 CLI 能跑、在專案 venv 不能跑時，先比對兩邊的 optional libraries（yt-dlp -v），不要先猜版本|還沒有|
|`hook-env-leak`|在 git hook 裡跑的測試若呼叫 git，subprocess 要去掉所有 GIT_* 環境變數；修完用 GIT_DIR=真 repo 重跑一次證明 index 不變|還沒有|
|`reasoning-budget-empty`|呼叫 OpenRouter 推理模型要送 reasoning.enabled=false，並用真金鑰打一次看 finish_reason 與 completion_tokens，不只信 mock|還沒有|
