# Phase C — Signal timing lag and regime inversion

## 開發指令 / Prompt（研究規約 v1）

目標 repo：`hh4832/taiwan-market-thermometer`；基準 main SHA `b1e92486d5d49c497d8443877854140bcd0d8f2a`；建議分支 `research/phase-c-timing-regime`。依 Notion「Github repo 設計基本要求」（2026-11-08）及 Multi-Signal Phase A/B、現有 AGENTS.md。只新增離線研究，不修改 production registry、PR/Z、threshold、horizon、formal/research votes、排程、Sheets、Email 或 Work Site。不得自行 commit/push/merge；本次須明確授權並先測試、檢查差異。GitHub 為程式碼唯一來源，Python 3.11 優先，Colab thin runner，資料及結果留 Drive。

## 研究問題

2026-12-08 封存正式驗證 27/72、最近 7/20、11 月 6/27、PRODUCTION 17/49。檢驗同一固定訊號方向是否出現 timing lag、反向或高波動低效率 regime dependency。這些是看過 11 月結果後提出的探索性假說，不是 untouched OOS。禁止依此調整正式票或宣稱交易 alpha。

## 固定來源及契約

- Phase A immutable run `20261112T003404Z`，signal_events.csv ID `1hiWfQ1rUysiyPH2_2ZJK27YfXDgHx8mQ`，daily_signal_matrix.csv ID `1ZwOJc2zXs5FgkGXP4MCqveJ0z3kW3RCg`（僅用於後續完整 eligible-date/control audit）。原始價格 ID `1CnCFTVY4e3eNiGo_A3kegLYSE9lT5uBr`，SHA256 `80d4a3c86436a40d7eca90061fbe5096ee3c181fd4d8b681a3f6425a464e5637`。Phase A 歷史樣本與 production ledger 分開，不拼成獨立 OOS。
- 固定上述 main SHA 的 `public/data/work_site_payload.json`，驗證其 data_date=2026-12-08。使用 historical_validation 已正式化訊號；重現 72/27、20/7、11 月 27/6、PRODUCTION 49/17。日期由官方交易日映射，原始價與新價核對報酬、entry/target，不混用調整方式。Phase A 價格日期只是 session proxy；未取得獨立官方歷年交易日清單不得標示完整日曆驗收 PASS。
- 價格輸入 `date,adjusted_open,adjusted_close`，可選 high/low；同 provider 同調整口徑。FinLab 使用既有 headless auth；保存 immutable raw snapshot、SHA、來源日期、套件版本；不得補價或忽略缺漏。官方 2026 closure 含颱風；長期日曆需獨立驗證。
- 每個 event 以 signal_date/economic_signal_id/direction/horizon（等價 target）去重；保留 signal_id、origin、研究版本。不同 family 或 horizon 不視為獨立。正式事件以原封存為準，研究事件另列。

## 實驗規格

C0：全部原始成熟樣本重算與對帳，報酬誤差 <=1e-8；任一不符停止正式診斷。FLAT 非 HIT；PENDING 與 DATA_UNAVAILABLE 分開。C1：shift 0/1/2/3/5，O(t+1+s)→C(t+n+s)，保持 horizon 不變；比較僅共同成熟且價格完整的事件；同時輸出原方向及反向、always-long/short、mean/median、N、HIT/MISS/FLAT。C2：event study D-5..D+10 的 close-close、overnight、open-close；前後資料不可混入 D0 regime。C3：D0 可得 RV20（close-close std）與 ER20（淨移動/絕對移動總和），各自相對前252個完整觀測值中位數，分四類；warmup NA，不默認低波動。分2015-06-01制度前後、月份、年份、family/horizon/origin；各組報 N、distinct dates、保守非重疊 N，少於30標 INSUFFICIENT_EVIDENCE。C4：先固定 primary contrast shift+1 vs 0、high-vol low-efficiency vs others；配對差、HAC/block bootstrap、FDR、年度敏感度、purged chronological evaluation；未完成者明標 NOT_PERFORMED。後續真正前瞻資料不得參與選模。成本與實際可成交性另驗，不由命中率推導。

## 工程交付與驗收

Python 模組化、向量化、bounded progress START/DONE/FAIL/elapsed；schema、重複、缺漏、時區、正價、完整 session、無前視、同樣本、去重、不可覆寫測試。Colab 首個 code cell 集中 Drive mount、Secrets、研究 mode 授權、Python/路徑/版本檢查及必要認證，失敗立即停止；後續無人工操作。Version Sync 印 remote/branch/remote SHA/checkout/pin/dirty/notebook version/import path，禁止 reset/clean/rm；pinned 正式研究不同於最新 branch。預設 smoke，pilot/validation/full 需顯式模式，資料只抓一次，不做大批 API。Colab Run All 未實跑不得宣稱通過。每次 Asia/Taipei timestamp+SHA 新 archive，raw/derived 分離，檔案 hash、source_manifest、run_info、audit、config、逐筆及 summary；失敗不能冒充完成。完整 CI 及真實資料 QA 分別報告。任何研究結論與 production activation 均維持 NO-GO，直到確認性研究完成。

## 本次實作範圍

本 patch 是 C0–C3 的離線第一版；C4 確認性統計、獨立歷年日曆/PIT、完整 Sheet ledger export、long-term eligible-date controls、交易成本及 Colab real run 均未完成。不能視為研究結案。以原始 snapshot 及 Phase A event CSV 執行，若沒有新價格或來源完整性檢查不過即停止。

## Authorized delivery 2026-12-09
User explicitly authorized commit/push to research/phase-c-timing-regime and a Draft PR only, no merge. Phase A event CSV SHA256: 1a68f88d251d5b4da0ab43b140c933756cb28bf9e0c12f5f40a41abb037d6f50. Paired delta and exploratory year-cluster bootstrap implemented; remaining C4 gates stay pending.
