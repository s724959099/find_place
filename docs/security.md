# 資安：風險、防護與驗證

第 9、10 項靠設計限制，其餘各項都有自動測試；`sh scripts/verify.sh` 會全部跑一次，推上 GitHub 後 GitHub Actions 再跑一次。

| # | 風險 | 防護 | 驗證（測試） | 結果 |
|---|---|---|---|---|
| 1 | **金鑰外洩**：OpenRouter／Google 金鑰被提交進 git | `.env` 列在 `.gitignore`，只提交 `.env.example`；`pre-commit` hook 掃描暫存檔，擋下 Google、OpenRouter、OpenAI、GitHub 金鑰格式與私鑰，也擋任何 `.env*`（`.env.example` 除外）；`pre-push` 再掃一次全 repo，並掃過==所有分支每一個提交過的檔案版本==（後來刪掉的金鑰在公開 repo 的歷史裡仍讀得到）；GitHub Actions 在伺服器端跑同一套檢查，沒裝本機 hook 的推送也會被標紅 | `tests/test_secret_scan.py`：假 Google 金鑰放 `.py`、假 OpenRouter 金鑰放 `.md`、強制加入的 `.env` 都被擋，輸出不含金鑰本身；`test_installed_pre_commit_hook_blocks_a_real_commit` 走真的 `git commit` 經過 hook，commit 沒有產生；`tests/test_history_secret_scan.py`：之後被刪掉的金鑰、被移出版控的 `.env`、只在另一條分支上的金鑰都被找到 | 通過 |
| 2 | **SSRF（伺服器替人打內網）**：使用者送 `http://127.0.0.1/...`、雲端中繼資料網址或假網域，讓伺服器去抓 | 只接受 `instagram.com`、`www.`、`m.` 三個主機、預設連接埠、無帳密、路徑必須是 `[/<帳號>]/p|reel|reels|tv/<代碼>`；伺服器從不抓使用者給的網址，而是只取代碼、自己組回 `https://www.instagram.com/p/<代碼>/` | `tests/test_ig_url.py` 14 種攻擊網址全部拒絕；`tests/test_lookup_api.py` 確認回 `422` 且抓取函式一次都沒被呼叫 | 通過 |
| 3 | **越權存取**：B 讀 A 的查詢紀錄 | 查詢條件永遠帶 `user_id = 目前登入者`；別人的紀錄與不存在的紀錄都回同一個 `404` | `test_users_cannot_read_each_others_lookups` | 通過 |
| 4 | **未登入或偽造權杖** | OAuth2 密碼流程；JWT 固定 `HS256`（擋 `alg=none` 與換演算法攻擊）、必帶 `exp` 與 `sub`、30 分鐘到期；`JWT_SECRET` 至少 32 字元，否則程式拒絕啟動 | `test_tampered_and_expired_tokens_are_401`：竄改、過期、用別的密鑰簽的權杖都回 `401`；沒權杖時不會抓 IG | 通過 |
| 5 | **密碼外洩與帳號猜測** | 密碼只存 Argon2id 雜湊；帳號不存在時也跑一次雜湊比對，回應與耗時和密碼錯誤相同；每個帳號每分鐘最多 10 次登入，同一來源位址每分鐘最多 50 次（擋換帳號名猜）；`DEMO_USERS` 若還是 `.env.example` 的 `change-me-*` 範例密碼，程式拒絕啟動；改了 `.env` 的密碼，下次啟動就換成新密碼 | `test_passwords_are_stored_hashed`、`test_wrong_password_and_unknown_user_look_the_same`、`test_login_attempts_are_rate_limited`、`test_login_spraying_many_usernames_is_limited_per_client`、`test_example_demo_passwords_refuse_to_start`、`test_changing_demo_password_in_env_takes_effect` | 通過 |
| 6 | **SQL Injection** | 全部透過 SQLAlchemy ORM，查詢參數化，沒有字串拼接的 SQL | `test_sql_in_the_username_cannot_sign_in_as_someone_else`：帳號填 `alice' --` 或 `nobody' OR username='alice' --`、密碼填 alice 的真密碼，都回 `401`；把查詢改成字串拼接時，這兩組會登入成功（200），測試就失敗 | 通過 |
| 7 | **錯誤回應洩漏內部資訊** | 所有錯誤是固定格式的 problem 文件；未預期錯誤統一回 `500`、`code: internal_error`，堆疊只寫伺服器日誌；外部服務失敗回 `502` 只帶服務名稱，不帶對方的錯誤訊息（可能含金鑰）；`422` 只回欄位位置與訊息，不回送使用者輸入 | `test_unexpected_error_is_500_problem_without_internals`（錯誤訊息裡的密碼沒出現在回應）、`test_upstream_failure_is_502_problem_with_service_name`（502 只帶服務名稱） | 通過 |
| 8 | **濫用造成費用暴增**：有人狂打 API，燒 OpenRouter／Google 額度 | 每人每分鐘最多 5 次查詢（`429` + `Retry-After`）；同人同篇 24 小時內回快取；分關判斷找到就停 | `test_lookups_are_rate_limited_per_user`、`test_repeat_lookup_returns_cached_result_without_refetching`、`test_caption_hit_skips_the_paid_vision_call` | 通過 |
| 9 | **未授權資料** | 只抓公開貼文，不登入 IG、不使用 cookie；下載的影片與畫面放在每次請求的暫存資料夾，結束即刪除，資料庫只存回應 JSON | 架構限制（`src/clients/instagram.py` 沒有登入參數） | 設計 |
| 10 | **惡意或超長影片拖垮服務** | 下載前依中繼資料拒絕超過 `MAX_VIDEO_SECONDS` 的影片，檔案上限 100 MB；中繼資料沒有長度時，PyAV 解碼到 `MAX_VIDEO_SECONDS` 就停，抽格另有 `MAX_FRAMES` 上限。代價：解碼在服務程序內執行（沒有另起 ffmpeg 程序），解碼器若當掉會影響服務本身，也沒有獨立的逾時；影片若完全沒有時間戳記（只有刻意做壞的檔才會），秒數上限無效，只剩 100 MB 下載上限 | 架構限制與程式碼檢查（`src/clients/instagram.py` 的長度、格數、檔案大小上限）；沒有自動測試 | 設計 |

## 不在範圍內

- HTTPS：本機 demo 用 HTTP；部署時放在反向代理（例如 Caddy）後面終結 TLS。
- 次數上限存在記憶體，重啟歸零，多台部署要改 Redis。
- 送給 OpenRouter 的是公開貼文內容；若要處理私人內容，需另外評估模型供應商的資料保留政策。
