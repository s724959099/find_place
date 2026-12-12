## 發生什麼
`d-e1c9af76` Script printed stage ran/hit as None, so 'stage 3 not reached' was inference; d-e1c9af76 d-a5735dcd d-816483ff

## 不是哪一類
- `scenario-coverage`：這次的錯是「量測腳本沒取到關卡欄位」，不是「測的場景範圍太窄」
- `claim-without-measure`：這次的錯是「量測腳本沒取到關卡欄位」，不是「沒有量測就下結論」
- `unlabelled-output`：這次的錯是「量測腳本沒取到關卡欄位」，不是「列印時省略每關明細」
