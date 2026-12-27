# 版本紀錄

## 未發版 — 2026-12-27

- 修正`daily_signals.data_status`：改與「應有的最新交易日」比較，不再與執行當下的日期比較。備援排程常延到隔日凌晨才執行，先前會把完整資料覆寫成「資料日期未齊」。
- 此欄位僅供顯示，未參與訊號、票數、預測日曆或績效計算；canonical research rules 不變。
- 已知缺口：2026-12-03、2026-12-04 因官方休市日曆長度不足而執行失敗，`daily_signals`缺這兩列；`signal_events`已於12-07以BACKFILL補齊（各67筆）。

## v2.0.0 — 2026-09-30

- 建立 canonical research registry，遷移市場廣度、期貨、法人現貨與融資融券 master summary，保留 RETAINED／RETEST／REJECTED 與完整 provenance。
- 新增 canonical signal events、economic-signal 去重、臺灣交易日 Forecast Calendar 與 O1→C1/C3/C5/C10/C20 outcome。
- Streamlit 改為 Forecast Calendar、Latest Signals、Historical Validation、Research Evidence、System Health 五頁；Email 與 Google Sheet 共用同一 event source。
- 新增 `signal_events`、`forecast_calendar`、`run_audit` Sheet schema、completion manifest、freshness check、run archive 與 Actions 最終驗證。
- 移除會在未執行 business pipeline 時仍顯示成功的 scheduled guard，排程統一為臺北時間20:13。
- 更新 Colab Run All、Drive archive、README 與研究 migration 文件。

## v1.6.4 — 2026-09-04

- 修正Colab proxy能載入Streamlit HTML、但WebSocket未連線而永久停在灰色skeleton的問題。
- Colab啟動模式明確關閉CORS、XSRF與WebSocket compression，並停用file watcher以提高反向代理相容性。
- Streamlit啟動失敗時直接顯示log末段；成功時提示log位置，方便區分程式錯誤與網路WebSocket封鎖。

## v1.6.3 — 2026-09-04

- 修正Colab重跑初始化cell時，刪除目前所在repository後造成`git clone`回傳exit status 128。
- Clone前固定切回`/content`並停止舊Streamlit程序，使Notebook可安全重複執行。

## v1.6.2 — 2026-09-04

- Colab Notebook新增Streamlit啟動cell，透過Google Colab內建port proxy提供臨時介面，不依賴Streamlit Community Cloud或ngrok。
- `Run all`預設在完成研究預覽後顯示可點擊的Streamlit網址；網址僅於該次Colab runtime存活期間有效。
- 可用`LAUNCH_STREAMLIT=False`關閉介面啟動，不影響原有preview／cloud_daily模式。

## v1.6.1 — 2026-09-04

- 法人現貨A級證據改為四態燈號：綠燈為偏多A級命中、紅燈為偏空A級命中、灰燈為未命中、黃燈為資料不足或品質警告。
- 每日Email同時呈現各候選的原始Buy／Sell／Turnover、正式累積比例、無前視PR、A級門檻、參考視窗、資料品質與研究證據文字。
- 新增pytest專案路徑設定及Email燈號測試，支援從Colab等乾淨環境執行測試。
- 燈號只表達A級研究條件是否命中，不新增現貨溫度、權重或操作建議，也不改變既有綜合判讀。

## v1.6.0 — 2026-09-04

- 新增法人現貨Phase 2 A級證據監測，保留上市自營商Net、上櫃三大法人Sell與上市外資Net三個signal family。
- 顯示原始買進／賣出／市場成交金額、正式累積比例、504／756日無前視百分位及A級條件是否命中。
- 同一family的多個視窗只計一次，不建立法人現貨總分、權重、預期報酬或交易行動。
- 新增獨立`spot_signal_daily`長表；法人現貨標記為`research_only`，不影響既有綜合判讀。
- 嚴格使用上市外資正式欄位，拒絕fallback至資料期間不一致的「上市外資」欄位。

## v1.5.0 — 2026-08-20

- 新增私人GitHub Actions雲端排程：週一至週五台北時間20:00執行，也可手動觸發。
- 新增Google Sheet每日訊號帳本，以資料日期去重；普通日與極端日都會紀錄。
- 舊紀錄會在資料成熟後自動補上0050未來1、3、5、10、20個交易日報酬。
- Google Sheet另建`run_log`分頁，保留成功、失敗與實際執行時間。
- Gmail支援逗號分隔的多位收件者，逐人獨立寄送以避免暴露地址。
- FinLab Token、Gmail應用程式密碼與Google服務帳號憑證只存於GitHub Secrets。
- 保留v1.4.1 Windows工作排程，作為本機備援。

## v1.4.1 — 2026-08-20

- 修正Windows PowerShell 5.1將UTF-8中文誤讀後造成排程安裝檔語法錯誤。
- 排程安裝腳本改為純ASCII文字，避免系統編碼差異。
- 新增`install_daily_email_task.bat`，可在已收到測試信後單獨完成排程安裝，不必重輸密碼與Token。
- 新增`change_daily_email_time.bat`，可輸入新的HH:MM時間並自動更新Windows排程。

## v1.4.0 — 2026-08-20

- 新增Gmail每日摘要：週一至週五20:00由Windows工作排程自動更新FinLab並寄送。
- Email包含綜合判讀、市場廣度、外資方向、累積淨部位、多單與空單變化及研究限制。
- 資料日期未對齊或當日尚未更新時仍會明確標示，不把舊資料冒充今日結果。
- 更新失敗時寄送錯誤通知，並保留本機log。
- Gmail應用程式密碼與FinLab Token存入Windows認證管理員，不寫入設定檔或Git。

## v1.3.2 — 2026-08-20

- 相容FinLab期貨資料中的`NaT`或空日期列：移除無日期列後處理有效時間序列。
- 不猜測日期、不forward fill；整張表都沒有有效日期時仍會停止更新。
- 新增混合有效／無效日期及全無有效日期的自動測試。

## v1.3.1 — 2026-08-20

- 外資期貨更新改為Dashboard內建的獨立FinLab loader，不再依賴`institutional_futures_oi_research`。
- 固定選取「臺股期貨_外資及陸資」，並驗證Long－Short＝Net。
- 欄位缺漏、日期異常、無共同交易日或公式不一致時停止更新並提供明確錯誤。
- 新增精確欄位選取、缺欄與公式不一致的自動測試。

## v1.3.0 — 2026-08-20

- 新增外資Long Change Ratio與Short Change Ratio的1、5、10、20日研究結果文字。
- 明示多單增加對隔日的正向證據，以及多單減少對10日的相對弱勢證據。
- 明示5日、20日與空單個別變化未通過FDR，避免把整體OI Change Ratio誤解為新增空單本身的效果。
- 頁尾顯示版本號，方便確認`start_dashboard.bat`開啟的是最新版。

## v1.2.0 — 2026-08-20

- 新增外資期貨研究錨點，固定條件為OI Change Ratio的252日無前視百分位最低5%。
- 顯示極端往空方調整後1、5、10、20日的歷史平均報酬與相對non-group差異。
- 將外資期貨主要觀察期改為「隔日為主；極端往空方時可延伸至20日」。
- 結論引擎區分一般偏空與最低5%極端偏空，避免對稱外推高分訊號。
- 明示法人資料盤後公布，研究報酬不等同可實現策略報酬。

## v1.1.0 — 2026-08-20

- 將容易誤認為載入進度的長條改為歷史百分位刻度。
- 明示百分位不是完成度，也不是預測勝率。
- 研究錨點標示固定觸發條件與今日是否觸發。
- 明示外資方向分數不等於累積部位已經淨多。
- `start_dashboard.bat` 使用實際Anaconda路徑、自動開啟瀏覽器並限制為本機連線。
- 加入 `charset-normalizer`，處理Requests相依套件警告。

## v1.0.0 — 2026-08-20

- 第一個可在Windows本機啟動的穩定版本。
- 整合市場廣度、外資期貨方向與綜合結論。
- 加入資料日期、覆蓋率及分類完整率保護。
- 保留市場廣度與外資期貨Raw資訊。
# 1.7.0

- 新增依 O1→C1／C2／C3／C5／C10 分開統計的每日 A／B 級多空證據表。
- 儀表板與每日 Email 只展開當日命中條件，包含原始 Buy／Sell／Turnover、正式比例、PR／Z、門檻、歷史結果與白話解釋。
- 同一經濟訊號跨 rolling window 去重，不將高度相關版本重複計票。
- 法人現貨改用研究正式口徑（rolling window 含當日），補入上櫃自營商、上櫃外資與整體外資條件。
- 市場廣度新增精確漲跌停參考價、252日 PR、單日下跌比例變化及 0050／MA60 市場狀態；缺少正式參考價時不近似猜測漲跌停。
- 新證據區為 research only，不輸出買賣或部位建議。
