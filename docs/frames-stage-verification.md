# 看圖關單獨驗證

## 總結

只用影片畫面找店（不看貼文說明文字），11 篇真實貼文找到 7 篇正確店家，3 篇找到別家，1 篇回報找不到。人工逐篇看過影片後，4 篇沒對上的都是==影片畫面本身沒有足夠的店家資訊==，不是看圖的 AI 把畫面上清楚的字讀錯。

## 怎麼驗

- 標準答案：貼文作者在說明文字寫的店名與地址。
- 做法：把說明文字清空，只留影片畫面，走真的抓貼文、看圖 AI（`qwen/qwen3.7-flash`）與 Google Places 查詢。
- 判定：Google 回的地址和標準答案是不是同一處；店名寫法不同不算錯。
- 日期：2026-12-15，每篇跑一次（福園台菜第一次遇到 AI 服務限流，重跑一次）。

## 逐篇結果

| 貼文 | 標準答案 | 只看畫面找到 | 判定 | 人工看影片 |
|---|---|---|---|---|
| [C-jfnszynMf](https://www.instagram.com/p/C-jfnszynMf/) | 高雄市苓雅區光華一路164號 | FAGO異法餐盒 苓雅店：苓雅區光華一路164號 | 同一處 | - |
| [DVislfsCYKj](https://www.instagram.com/p/DVislfsCYKj/) | 豆花莊：臺北市大同區寧夏路49號 | 找不到 | 沒找到 | 影片完全沒有店名或地址 |
| [DGUUJeQS117](https://www.instagram.com/p/DGUUJeQS117/) | 小珍珠：台北市大安區金華街243巷25號 | 甜滿：大安區永康街31巷10號 | 不同家 | 畫面只出現「永康街」，AI 據此查到永康街的店 |
| [DMZOnnoTU37](https://www.instagram.com/p/DMZOnnoTU37/) | 台北市中正區八德路一段48號 | 丸舢拉麵 光華店：中正區八德路一段48號 | 同一處 | - |
| [DDotGifTHUG](https://www.instagram.com/p/DDotGifTHUG/) | 點八粵：台北市大安區敦化南路一段233巷32號1樓 | 點8號 星級名廚點心專賣 遠百店：桃園區中正路20號 | 不同家 | 畫面沒有完整店名與地址 |
| [C6OEwDEyKgb](https://www.instagram.com/p/C6OEwDEyKgb/) | 台北市大安區延吉街131巷26號 | 潮肉壽喜燒-忠孝店：大安區延吉街131巷26號 | 同一處 | - |
| [DFH9IHszABv](https://www.instagram.com/p/DFH9IHszABv/) | 台北市中山區樂群三路303號3樓 | 驢子餐廳 春大直店：中山區樂群三路303號3樓 | 同一處 | - |
| [DZ9d65tikFr](https://www.instagram.com/p/DZ9d65tikFr/) | 高雄市前金區成功一路266號9F | 福園台菜海鮮餐廳 高雄漢來店：前金區成功一路266號9F | 同一處 | - |
| [DdjDzmQhMdM](https://www.instagram.com/p/DdjDzmQhMdM/) | 高雄市鳳山區青年路二段307、309號 | 原燒 鳳山青年店：鳳山區青年路二段307、309號 | 同一處 | - |
| [DJnrW-_TDEM](https://www.instagram.com/p/DJnrW-_TDEM/) | 韓家雞：台北市中山區長安東路一段83之一號 | 英洙家｜韓式直火辣炒雞：中山區中山北路二段50巷19號 | 不同家 | 畫面上沒有地址資料 |
| [DU-TV2fEkMO](https://www.instagram.com/p/DU-TV2fEkMO/) | 高雄市前金區仁義街289號 | 囲 KAKOI 洋風居酒屋：前金區仁義街289號 | 同一處 | - |

## 沒對上的原因

- 4 篇都卡在影片畫面沒有足夠資訊；AI 讀到的就是畫面上有的字。
- 3 篇「不同家」是 Google 拿不完整的字（「永康街」「點八」「中山長安店」）回了別家；目前只檢查 Google 找不找得到，擋不住這種情況。
- 正式流程會先讀說明文字，這 4 篇的說明文字都有地址，所以正式結果不受影響。

## 費用

- 看圖 AI：11 次共 0.0016 美元，每篇約 0.005 元台幣。
- Google Places：10 次，在每月免費額度內。

## 自己重跑

`POST /places/lookup` 加 `skip_caption: true`，只用影片畫面找店；這種查詢不讀也不寫快取，每次都重新跑。

```json
{"url": "https://www.instagram.com/p/C-jfnszynMf/", "skip_caption": true}
```
