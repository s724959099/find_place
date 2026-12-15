# Find Place API

貼上一個公開的 Instagram 貼文網址，API 回傳貼文介紹的店家在哪裡（店名、Google 正式地址、經緯度、地圖連結）；找不到就回 `404`。

- 後端：Python 3.13、FastAPI、SQLite（SQLAlchemy ORM）
- 文件與操作介面：Swagger（`/docs`），用帳號密碼登入（OAuth2 password flow）
- AI：OpenRouter 上的便宜模型，分兩關判斷（文字 → 畫面）
- 地點：Google Places API (New) Text Search

怎麼做的見 [docs/how-it-works.md](docs/how-it-works.md)，資安風險與防護見 [docs/security.md](docs/security.md)。

## 程式結構

程式在 `src/`，依責任分成六個套件；只有 `api` 知道 HTTP，外部服務都包在 `clients` 後面，測試時換成假的。

| 套件 | 責任 |
|---|---|
| `api` | 路由、登入依賴、錯誤轉成 RFC 9457 格式 |
| `services` | 一次查詢的流程：快取、兩關判斷、問 Google、存紀錄 |
| `clients` | 外部服務：yt-dlp 抓 IG、OpenRouter、Google Places |
| `schemas` | 請求與回應的形狀（Pydantic） |
| `models` | 資料表：`users`、`lookups` |
| `core` | 設定、資料庫連線、網址驗證、密碼與權杖、次數上限 |

每個檔案的責任見 [docs/how-it-works.md 的程式結構](docs/how-it-works.md#程式結構)。

## 環境需求

| 項目 | 版本 | 用途 |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | 0.8+ | 安裝 Python 3.13 與套件 |
| ffmpeg | 6+ | 給 yt-dlp 處理影片格式（`brew install ffmpeg` / `apt install ffmpeg`）；抽格用 PyAV，在程式內解碼，不另起程式 |
| OpenRouter 金鑰 | — | https://openrouter.ai/settings/keys |
| Google Maps 金鑰 | — | Google Cloud 啟用 **Places API (New)**，金鑰限制只能用這個 API |

## 啟動

```bash
uv sync
cp .env.example .env
# 編輯 .env：填 OPENROUTER_API_KEY、GOOGLE_MAPS_API_KEY，
# JWT_SECRET 填一串亂數：python -c "import secrets;print(secrets.token_urlsafe(48))"
# DEMO_USERS 改成你自己的示範帳密，例如 alice:<密碼>,bob:<密碼>
git config core.hooksPath .githooks   # 提交前：lint、格式、型別、金鑰；推送前：完整驗證
uv run python src/main.py   # port 5000 by default
```

打開 http://127.0.0.1:5000/docs 。啟動時會依 `DEMO_USERS` 建立示範帳號（帳號已存在而密碼改了，就換成新密碼；仍是 `change-me-*` 範例密碼時拒絕啟動）。

## 驗收步驟

### 正常：範例貼文找到店家

1. Swagger 右上角 **Authorize**，`username` 填 `alice`、`password` 填 `.env` 裡 alice 的密碼 → Authorize。
2. 展開 `POST /places/lookup` → Try it out，body：

   ```json
   {"url": "https://www.instagram.com/p/C-jfnszynMf/"}
   ```

3. 預期 `200`：`place.address` 含「苓雅區光華一路164號」，`found_by` 是 `caption`，`stages` 顯示只跑了第一關。
4. 同一網址再送一次：`cached: true`，不重抓 IG、不再付費呼叫模型。

### 異常

所有錯誤都是 [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) problem 文件（`application/problem+json`），程式用 `code` 判斷，`detail` 是給人看的說明：

```json
{"type": "about:blank", "title": "Not Found", "status": 404, "code": "place_not_found",
 "detail": "No stage found a place in the post.", "lookup_id": 3, "stages": [...]}
```

| 操作 | 預期 |
|---|---|
| 沒按 Authorize 就呼叫 lookup | `401`，`code: not_authenticated` |
| `url` 填 `http://127.0.0.1/p/abc12/` 或 `https://instagram.com.evil.com/p/abc12/` | `422`，`code: validation_error`，`errors` 指出 `body.url`；伺服器沒有對外發出任何請求 |
| 貼文沒提到任何地點 | `404`，`code: place_not_found`，`stages` 列出兩關都跑過 |
| 一分鐘內送超過 `LOOKUP_RATE_PER_MINUTE`（預設 5）次 | `429`，`code: rate_limited`，帶 `Retry-After` |
| 用 bob 登入讀 alice 的 `GET /lookups/{id}` | `404`，`code: lookup_not_found`（看不出那筆存不存在） |

## 測試

```bash
sh scripts/verify.sh   # ruff lint + format check + pyright 型別檢查（禁用 noqa 與 type ignore 註解）+ pytest + 全 repo 金鑰掃描 + 所有提交過的檔案版本金鑰掃描 + 擋住 `.omp/` 檔進 Git
```

測試不連網、不花錢：外部服務在服務層換成假的（`clients` 本身不測）。

## API 一覽

| 方法 | 路徑 | 說明 |
|---|---|---|
| POST | `/auth/token` | 帳號密碼換 Bearer 權杖；回應帶 `expires_in`（秒，預設 30 分鐘） |
| POST | `/places/lookup` | IG 網址 → 地點；200 / 401 / 404 / 422 / 429 / 502。Demo 用：body 加 `"skip_caption": true` 只看影片畫面，不讀也不寫快取 |
| GET | `/lookups?limit=20&offset=0` | 自己的查詢紀錄，新的在前；回 `{items, total, limit, offset}`，`limit` 最多 100 |
| GET | `/lookups/{id}` | 自己的一筆紀錄，一律 `200`；`status_code` 是當時查詢回的 200 或 404，`response` 是當時的完整回應 |
| GET | `/health` | 存活檢查 |

`502`（`code: upstream_error`）代表 OpenRouter 或 Google 呼叫失敗（例如金鑰沒填、模型沒有回答）；某一關模型沒回答時，後面的關卡仍會跑，只有全部沒找到又有一關故障才回 `502`。這和「找不到地點」的 `404` 分開。時間欄位一律是 UTC，帶 `Z` 結尾（例如 `2026-12-11T14:15:15Z`）。

## 已知限制

- 只支援公開的影片貼文（Reels 也算）；純圖片貼文、限時動態、私人帳號回 `404 post_unavailable`。
- 抓 IG 不登入。IG 會擋同一 IP 的頻繁抓取，被擋時也回 `post_unavailable`，這種結果不快取。
- 次數上限存在記憶體，單一程序有效；多台部署要改用 Redis。
