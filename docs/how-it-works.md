# 怎麼做的

一個網址走過五步：檢查網址 → 拆成兩種素材 → 分兩關問 AI → 問 Google → 存檔回應。

```text
IG 網址
  │ 1. 檢查：只收 instagram.com/[帳號/]p|reel|reels|tv/<代碼>，取出代碼後自己組回網址
  ▼
yt-dlp 抓貼文
  │ 2. 拆解：說明文字（貼文內文）、畫面（每 3 秒一格，最多 20 格）
  ▼
第一關 caption  ── Jev 讀說明文字 ──────────┐
第二關 frames   ── 看圖模型讀畫面上的字 ────┘ 3. 哪關找到就停
  ▼
Google Places Text Search
  │ 4. 用「店名 + 地址」查正式地址、經緯度
  ▼
200 地點資料（附命中哪一關、哪段原文）／404
```

## 1. 一個網址怎麼拆成文字與影片

IG 貼文沒有公開 API。`yt-dlp` 不登入就能讀公開貼文的中繼資料與影片檔：

- **說明文字**：中繼資料的 `description`，就是貼文內文。很多美食帳號會把地址直接寫在這裡（範例貼文有一行 `📍高雄市苓雅區光華一路164號`）。
- **影片**：下載 720p 以下的影片，存在每次請求專屬的暫存資料夾，請求結束就刪除。
- **畫面**：PyAV 在程式內解碼，取第 0 秒一格，之後每 3 秒一格，最多 20 格、寬度縮到 720 以下的 JPEG。第 0 秒一定取，因為標題字卡通常在開頭。

為什麼兩種都要：同一篇貼文裡兩者資訊量不同。範例貼文的畫面字幕寫「FAGO異法餐盒開來南高雄囉」，只有說明文字有完整地址。別的貼文可能反過來，地址只出現在畫面上。

> yt-dlp 要裝 `yt-dlp[default,curl-cffi]`。少了 `curl_cffi`，IG 會回「empty media response」，看起來像貼文不存在。

## 2. 抓到內容後怎麼定位：分關判斷

兩關由便宜到貴，**哪一關找到就停**，不跑後面：

| 關 | 素材 | 預設模型（`.env` 可換） | 為什麼選它 |
|---|---|---|---|
| caption | 說明文字 | `typesafe/jev-router` | 文字判斷，路由器自己挑夠用的便宜模型 |
| frames | 最多 20 格畫面，一次送出 | `qwen/qwen3.7-flash` | OpenRouter 上最便宜的看圖模型之一（每百萬輸入 token 0.03 美元） |

每關都要求模型只回一個 JSON：

```json
{"has_place": true, "name": "FAGO異法餐盒苓雅店", "address": "高雄市苓雅區光華一路164號", "evidence": "📍高雄市苓雅區光華一路164號"}
```

防止 AI 亂編的三道關：

1. **格式不對就當沒找到，沒有回答就是故障**：回散文、缺欄位、`frame_index` 指到不存在的畫面，一律視為這關沒找到。模型回空字串、被截斷或回錯誤內容時，這是 OpenRouter 故障，這關算故障，但不會擋住下一關：後面的關卡照跑，有一關找到就正常回結果；全部都沒找到、又有一關故障，才回 `502` 而且不寫快取，不會被當成「找不到」記 24 小時。
2. **文字關要對得上原文**：第一關回的店名或地址，必須逐字出現在說明文字裡（忽略空白、全形數字、台／臺），對不上的欄位直接丟掉；店名至少 3 個字、地址必須含門牌數字，只回「高雄」「高雄市」這種太籠統的不算；兩個都對不上就當這關沒找到，往下一關走。這樣模型編出來的地址不會被拿去查 Google。
3. **都靠 Google 把關**：畫面這一關沒有文字可以比對；任何一關給出的店名或地址，Google 查不到地點就當這關沒找到，下一關照跑（例如文字關的候選查不到，會再看畫面）。所有關卡都落空才回 `404`。

## 3. 用 Google 取得地點資訊

把「店名 地址」組成一句話送 Places API (New) Text Search，限定 `zh-TW`、`TW`、只取第一筆：

- 金鑰放在 `X-Goog-Api-Key` header，不放網址，不會出現在任何存取紀錄。
- `X-Goog-FieldMask` 只要 `id, displayName, formattedAddress, location, googleMapsUri`。欄位遮罩同時決定 Google 收費等級，只拿要用的欄位。
- 回 200 時把 Google 的正式地址、經緯度、地點編號、地圖連結放進 `place`，並保留模型原本擷取的 `extracted_name`、`extracted_address` 與原文 `evidence`，可以對照。

## 4. 存檔、快取與回應

- 每筆查詢存進 SQLite 的 `lookups` 表，綁定使用者；`GET /lookups/{id}` 用「編號 + 本人」一起查。紀錄本身存在就回 `200`，當時查詢的結果（200 或 404）放在 `status_code` 與 `response`。
- 同一人 24 小時內查同一篇，直接回上次結果（`cached: true`），不重抓 IG、不重付模型費。IG 擋抓取造成的 `post_unavailable` 不快取，下次會重試。

## 資料模型

| 表 | 欄位 | 說明 |
|---|---|---|
| `users` | `id`, `username`（唯一）, `password_hash` | 密碼用 Argon2id 雜湊 |
| `lookups` | `id`, `user_id` → `users.id`, `shortcode`, `status_code`, `response_json`, `cacheable`, `created_at` | 一次查詢與它回傳的完整 JSON；`(user_id, shortcode)` 有索引供快取查詢 |

## 程式結構

| 檔案 | 責任 |
|---|---|
| `src/core/instagram_url.py` | 網址檢查與組回網址 |
| `src/clients/instagram.py` | yt-dlp 抓貼文、PyAV 抽格（不起子行程） |
| `src/clients/ai_client.py` | OpenRouter 兩種呼叫與 JSON 解析 |
| `src/clients/google_places.py` | Google Places 呼叫 |
| `src/services/locate.py` | 分關流程與原文比對 |
| `src/services/place_service.py` | 一次查詢的完整流程、快取與紀錄查詢；不碰 HTTP，回傳型別化結果 |
| `src/services/auth_service.py` | 示範帳號、登入驗證、由權杖找使用者 |
| `src/core/security.py` | 密碼雜湊、權杖簽發與解碼；不依賴 FastAPI |
| `src/core/database.py` | 資料庫連線、`Base`、時間欄位型別 |
| `src/models/` | 資料表定義：`user`、`lookup`；`create_tables` 建表 |
| `src/schemas/` | Pydantic 請求與回應形狀：`place`、`lookup`、`auth`、`problem` |
| `src/api/deps.py` | FastAPI 依賴：設定、資料庫、外部服務、目前使用者、次數上限；共用的用 `scope="lifespan"` 在啟動時建一次、關閉時收掉 |
| `src/api/exceptions.py` | 所有錯誤轉成 RFC 9457 problem 文件 |
| `src/api/` | 路由，一個資源一個檔：`auth`、`places`、`lookups`、`meta` |
| `src/main.py` | 建立 `app`、掛路由與錯誤格式 |
