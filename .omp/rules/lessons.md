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
