## 發生什麼
`d-61bd0b21` problems.py 審查時主張 ApiProblem 與 problem_response 重複組 body，實際兩者都呼叫同一個 problem_body；raise 數也數錯。重構建議須點名兩處真正重複的行號，否則刪掉。
