## 發生什麼
`d-fd13cf2b` d-fd13cf2b：review problems.py 時只看該檔，沒查呼叫端，漏掉 places.py 的 404 是 return JSONResponse，與其他錯誤 raise ApiProblem 並存。審查錯誤處理要 grep 全專案的 JSONResponse／HTTPException／raise 對照。

## 證明
```text
```

```text
```
