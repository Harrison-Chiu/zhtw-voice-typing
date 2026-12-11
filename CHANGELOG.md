# 變更紀錄

倒序，一條一行；括號內 `(hash)` 可用 `git show <hash>` 看細節。
本檔只記「已完成」；待辦見 `TODO.md`。

## 2026-12-12

- docs(readme): README 從頭重寫——標題改成 repo 名 `zhtw-voice-typing`，拿掉 emoji、英文副標語、「為什麼有這個專案」與依賴授權清單；功能清單補浮動字幕條、候選字、工作台、辨識錯誤修正表，加「現況」一節 (b36c509)
- docs: 刪掉沒在用的 `docs/index.html`（停在 2026-06-18、沒開 GitHub Pages）與 `docs/index-html-gaps.md`，對外介紹只留 README；CLAUDE.md 模型下載量改成實測的 1.6GB (b36c509)
- chore(prompts): `scripts/prompts/pre-push-transcript-scan.md`——push 前掃新增內容有沒有逐字稿或個資；12-12 第一次用，4,663 行裡 3 句測試字串是真逐字稿（內容無個資，Harrison 決定不換） (b36c509)
- feat(overlay): 長條按鈕改成抗鋸齒圓角 4px（`ui/round_button.py`，Windows 11 控制項規格）、同高同字級；麥克風移到最右，錄音時整顆紅底，「取消」改紅字懸停才紅底；修改內距後長條寬度沒重算的問題 (fd0d710)
- fix(overlay): 長條右側改成固定欄位、長條寬度取實際量到的最寬狀態，麥克風與按鈕在各狀態不再移動（改前麥克風最多跳 107px） (cbd10d8)
- fix(overlay): 麥克風改成右側按鈕區第一個、取消／複製左邊的有底色按鈕；TODO 第 34 項記之後從新紀錄找辨識錯誤修正詞的做法 (c276fd9)
- feat(overlay): 改成長條閒置時淡色常駐（`ui.overlay.persistent_bar`），麥克風是長條的一格、點了開始／停止錄音，「微調 N」顯示上一筆候選字數；拿掉另外的小鈕視窗 (bbb9b5d)
- fix(processing): `tw_dict.yaml` 清成 13 條辨識錯誤修正（刪想像的同義詞；「以有」「轉入」擴成實際出錯的詞組），開關改名 `fix_misrecognitions` 並預設開；全部 7076 段過去輸出重跑 34 處修改都是錯字 (bbb9b5d)
- feat(overlay): 長條隱藏時原位留一顆小麥克風鈕（`ui.overlay.idle_button`）：點了開始／停止錄音，有候選字時顯示數字、點數字開「微調」；右鍵選單加「開始錄音」「微調上一筆」 (7267631)
- docs(TODO): 第 33 項查 `tw_dict.yaml` 每條的來源；整份詞表 08-18 起預設沒在作用，`以有→已有` 會改壞「所以有」 (7267631)
- feat(overlay): 錄完等模型載入時改顯示灰色「等模型載入・N 秒」（原本橘色「收斂中」，跟系統匣不一致），載入中錄音的字幕註明錄完會自動辨識；右鍵選單「回到預設位置」排到位置類第一項、加「字幕在 自動／上方／下方」（`ui.overlay.subtitle_position`）；從選單移動位置時長條滑過去 (218b817)
- fix(tray): 啟動時先初始化音訊驅動（PortAudio）再宣告可錄音；log 與 `jobs.metadata_json` 記開麥克風秒數、按下到第一筆音訊秒數，模型載入完成時記 Python 最長停頓。起因是開機後第一次錄音丟掉開頭（`TODO.md` 第 32 項），原因待下次冷開機的 log 確認 (958c0c9)
- fix(overlay): 候選字選單改用跟右鍵選單同一套自訂深色選單（原本是 Windows 原生選單），方向鍵／Enter 可選 (958c0c9)

## 2026-12-09

- feat(B9): 候選字（D34）：beam 的其他假設跟採用文字不同處標成候選，微調框畫底線可點選、錄完字幕窗提示「N 處可能聽錯」、工作台明細可直接改 Final、歷史可篩「有候選字」；`scripts/candidate_usage.py` 統計使用情形。GPU 成本 p50 0.23%、p95 9.72%，文字與退回不變，預設開 (b953b9a, 7dc8702, 1f0c702, 57176f1, 7c9a9ec, 08de7e6, 2878511)
- feat(vad): 整段含停頓超過 29.5 秒就切（D33），切點往回 3 秒找最安靜處（`streaming.cap_search_sec`）；重播 36 個錄音強制切在講話中 23/24 → 0/28 (f2335cf, 05b3de6)
- feat(overlay): 停頓時波形依離切段多近逐漸變暗；有段被捨棄時字幕窗加一行淡色「略過 N 段（原因）」 (e249d87, b716acb)
- fix(workbench): 回 401／403 前先讀完請求本文（Windows 偶發連線重設）；首頁 token 只替換值，修掉自 75d53fb 起的 inline script 語法錯誤 (9f58611, 13c008a)
- feat(eval): gold v2 計分（標記答案、錯誤／偏好分類、雙 target、塊狀 bootstrap）；daily_judge 替 10-21 後的段做音訊裁判（202 段可判） (c83b850, 3b31e44)
- feat(scripts): `find_segments.py` 依條件撈段、輸出不含文字的清單 (0c11891)
- docs(B線): FW 轉錄機制研究（30 秒視窗、prompt 排法、超過 30 秒多轉一窗）；前段文字接 prompt 不採用；接縫 1,463 個沒有辨識重複；停頓長短跟段尾「…」無關 (cc7213b, 81f68fe, 13690fc, f401fd5)
- docs(E線): 段層級錯段主要跟段長走，decode 訊號分不出；B9 在日常段的驗證 (2d81ce5, 415306d, 5904adf)
- exp: log 盤點都是「不必改」：重錄配對 7 對、簡體殘留 0、hotwords 多寫只在 D29 前、log 品質 D31 後全過、常錯詞只有寫法偏好、字元 n-gram 訊號只是罕見度 (1575685, 935e08e, 47f36a4, d8934f3, ff31c12, 5a5f0e8)
- docs(B6): README 重寫草稿（未動 README.md，附差異與待決項） (284d238)
- docs(B7): TODO 瘦身 633 → 285 行，大項原文搬到各規格文件 (2762715, 277ef02, ba82bd8)
- docs: 收尾——roadmap B／C／E 線、TODO 第 19／28／29／30 項更新；今晚新寫的 34 處來源標籤查證（對照題 4/4），改 2 處：D34 門檻數字改註明是助手提、停頓與段尾統計存進 `seam_stats.py` (7573591, 0a7542e, 1b91640)
- docs: 階段 2 結案：刪記憶資料夾（37 份）與工作檔 `docs/worklog-2026-10-record-principles.md`，引用處改指 git 歷史；D26 記 `wav_backup_sessions_2026-10-13/` 已不在。TODO 各項加狀態標籤（進行中、排定、本輪暫緩、不活躍……），記 Harrison 對第 15、20、21、24、25 項與 H 線分群的回覆，新增第 27 項（浮動條建議）、第 28 項（README 改版）；`asr-benchmark-proposal.md` 加 §3.4 gold v2 草案（標記式答案、差異分類計分、配對 bootstrap、用同一套機制挑 FW 轉錯的段、合成語音的定位） (653da3c)

## 2026-12-08

- chore: 清磁碟（Harrison 確認清單後刪）：HF 快取的 VibeVoice-ASR、LFM3-Audio-2B、Systran large-v2／v3、Qwen3-ASR-0.6B、zh-TW 微調 turbo、openai whisper-large-v3-turbo（HF 格式）、Cohere Nano、自動下載的 kernels-community 快取，`.external/VibeASR.cpp`、`models/vibeasr-eval`、`.venv-lfm3`、Breeze CT2 檔，約 C 槽 33.7 GB、D 槽 16.1 GB；不進 git，重跑 Breeze／LFM3 要重建的說明補進 `docs/faster-whisper-customization-plan.md` (4d70f3e)
- exp(cohere): Cohere Transcribe 2（2B、Nano）與 Gemini 4 Hydrogen 盲聽試 gold 7 段：`breeze_asr25.py` 加 `cohere2`、`cohere2_nano`（OpenRouter 無 ZDR 端點，只准跑 gold）、`gemini4h`；新增 `experiments/cohere_local.py`（`.venv-cohere` 本機跑與定長測速）。錯字率 FW 1.8%、Gemini 4 3.0%、2B 4.5%、Nano 8%，但 gold 偏向 FW；FW 各長度 0.24–0.42 秒，Nano 只在 5 秒以下略快。結果記進 `docs/faster-whisper-customization-plan.md`，TODO 加第 24 項（結果）、第 25 項（gold 改版）、第 26 項（FW 即時預覽）。收尾來源標籤查核〔實測〕：本階段改到的 15 個標記加 5 題對照題，Haiku 子代理照 `scripts/prompts/verify-source-tags.md` 盲查、對照題 5/5 抓到；主代理複查非一致者，改正 3 處把助手查到的事實或判斷併在 Harrison 標記裡的句子，補 2 處重現位置 (be043e4)

## 2026-12-07

- feat(ui): 拿掉浮動條的 `+N`／`濾N`／`待試N` 標記；roadmap 記下浮動條未做的建議與工作台偶發失敗的測試 (200c92c)
- feat(ui): 浮動字幕條出現淡入 0.15 秒、消失淡出 0.12 秒（照 Windows 動畫設定）、懸停淡化加快；預設位置改上方中央（選單改「移至底部中央」）；波形改亮度表示 VAD（說話亮、其他暗，色相留給狀態圓點）；音量改用 `LevelMeter`（高出噪音底的分貝）取代固定 0.025 滿格 (2eb0287)
- fix(ui): 浮動字幕條字體模糊：tray／離線示範啟動時宣告 system DPI aware（原本 DPI unaware，125% 螢幕上被 Windows 點陣放大），版面像素依 DPI 縮放、存的位置維持 96 dpi 邏輯座標；長條固定 368、字幕窗固定 462 邏輯像素，狀態文字、按鈕、段數、字幕長短都不再改變寬度；結果狀態收起波形 (9276e51)

## 2026-12-05

- feat(ui): 強化浮動條高對比預設（`0.90/0.92`）、以像素精確換行 `tk.Label` 修正多行中文字幕截斷、加入滑鼠穿透區靠近自動淡避（Hover-to-Ghost `0.12`）、無邊框主題化右鍵快捷選單（含主題切換／即時字幕開關／頂部或底部中央停靠）及工作區感知定位 (b85c360)
- feat(ui): 打磨浮動字幕條體驗：改以 `smoke` 深霧＋`pill` 極簡膠囊為預設、移除懸停／辨識文字導致的寬度跳動（分段辨識改以狀態點＋波形閃琥珀色提示）、加入水平中心對稱伸縮／拖曳 `±24px` 磁吸／雙擊與選單「水平置中（維持目前高度）」、右鍵快捷選單（工作台／預覽切換／置中／重設）及平順懸停透明度緩動 (4119c8e)
- feat(ui): 重構浮動字幕條 HUD 為「極簡半透明控制條＋獨立滑鼠穿透字幕窗（`WS_EX_TRANSPARENT`）」，修正拖曳後位置記憶與全條可拖曳（支援底部對齊展開）、無字時隱藏空字幕框、懸停淡入與可熱切換外觀（`frost`/`smoke`/`glass` 主題與 `bar`/`pill` 造型，含 Tray「浮動條外觀」與重設位置選單） (c2145e4)
- docs(nightly): 2026-12-05 浮動字幕與操作介面收工報告與主檔同步（補跑完整 .venv pytest 466 passed 並分段 commit） (ec0c2c1)
- feat(tray): 整合浮動字幕條、操作工作台、錄音取消（ctrl+shift+backspace）與送出前預覽模式至 tray.py，並安全補齊 config.yaml 預設鍵 (7345963)
- feat(ui): 新增本機安全 HTTP+SSE 操作工作台伺服器（workbench_server.py、workbench.py）與四合一離線 SPA（src/asr_input/ui/static/*） (75d53fb)
- feat(ui): 新增純 Python 歷史檢索與單段裁切播音、修正提煉與 tw_dict 影響預覽、後期處理實驗室與安全設定編輯器，抽離 build_text_pipeline() 並修正 history_store.py:analysis_entries() 被捨棄段誤顯 (a34b88d)
- feat(ui): 實作無焦點置頂浮動字幕條 HUD（overlay.py、win32_overlay.py）與離線示範（demo_overlay.py） (4e30503)
- feat(ui): 新增錄音取消生命週期（LifecycleMachine.cancel_capture、RecordingSession.abort）、VAD/串流事件勾子與純 Python UIEventBus／UIActions (58bb420)
- docs(ui): 建立三層操作介面架構規格 docs/ui-architecture-plan.md 與 2026-12-05 執行計畫 (20d4045)
- docs(nightly): 2026-12-05 非 GPU 自動任務收尾：彙整 `report.md` 與待決策清單，更新 `TODO.md`（階段 2、第 15/20/21 項、H 線第 1 項）、`docs/roadmap.md`（E 線）與 `CHANGELOG.md` (c30e8a7)
- docs(ui): 盤點 D/E/F/第 16 項久遠介面待辦與唯讀日常使用數據（2,979 jobs、avg 38.7/天），找出 `scripts/build_log_viewer.py` 與 `analysis_entries()` 5 處退化落差並產出 `docs/nightly/2026-12-05_非GPU分析收尾與介面盤點/ui_tray_proposals.md` (95a40d3)
- docs: 核對 2026-10-14 紀錄品質報告 9 題去處、刪除殘留 `grep.exe.stackdump`，並補記 `docs/index.html` L510 vs L381 矛盾至 `docs/index-html-gaps.md` (5aae882)
- docs(eval): 實測清點 10 個既有實驗資料集精確筆數與真值性質，於 `docs/asr-benchmark-proposal.md` §2.3 建立對照表與暫定標準代號（TODO 第 20 項） (c35526d)
- feat(eval): 新增 H 線來源家族錯誤相關性分群模組 `src/asr_input/eval/families.py`（`tests/test_families.py` 3/3）與本機試算 `experiments/source_families_trial.py`；以外部音訊裁判為參考穩定分出 `fw+fr | qw+f3 | aa` 三族（`docs/source-families-plan.md` 第 8 節、`docs/roadmap.md`） (27c75cf)
- feat(eval): 新增第 15 項對稱順序 diff 模組 `src/asr_input/eval/diff_compare.py`（`tests/test_diff_compare.py` 9/9）與快取音訊裁判驗證 `experiments/symmetric_diff_eval.py`，現行說明與實測結果寫入 `docs/error-labels-plan.md` 第 10 節 (babd2a4)
- exp(hotwords): 新增 `experiments/post_d31_hotwords_audit.py` 離線盤點 D31 上線後 464 jobs／1,508 段：慢段降至 `0.13%`（2/1508）、`prompt-echo=0`，7 個 hotwords 僅出現 `6/1508 (0.40%)`，匯出無逐字稿段索引供日後 GPU A/B（TODO 第 21 項） (df337cb)

## 2026-11-11

- exp(lfm3): LFM3-Audio-2B 本機試跑：另建 `.venv-lfm3`（transformers 5.x），加 `experiments/lfm3_audio.py`；gold 7 段錯字率 9.2%（FW 1.8%），system prompt 寫 Traditional Chinese／zh-TW／Taiwanese Mandarin 仍全是簡體（9.0–10.0%），不展開；結果記進 `docs/faster-whisper-customization-plan.md` 與 TODO 第 23 項 (bd33e93)

## 2026-11-04

- exp(nemotron): Nemotron 3.5 Transcribe 雲端恢復，gold 7 段錯字率 47.0%（FW 1.8%；2 段輸出英文翻譯，扣掉後 5.6% 對 0.9%），不展開；結果記進 `docs/faster-whisper-customization-plan.md` 與 TODO 第 22 項 (7cf1155)

## 2026-10-30

- exp(nemotron): Nemotron 3.5 Transcribe 試跑暫緩：`experiments/breeze_asr25.py` 加雲端引擎 `nemotron35`、`--groups`、`--max-cost`，OpenRouter 對所有音訊格式回 400；本機要 24 GB VRAM、NVFP4 只支援 Blackwell、GGUF 未公開；記恢復條件（`docs/faster-whisper-customization-plan.md`），TODO 加第 22 項 (86b1b12)

## 2026-10-27

- exp(breeze): 第三輪：拆開 initial_prompt 與 hotwords 跑 74 段，FW 幻覺段的迴圈主要來自 hotwords，initial_prompt 提供標點與繁體；加對照頁產生腳本 `experiments/breeze_compare_page.py`（輸出含逐字稿，gitignore）；TODO 加第 21 項（hotwords 要不要留）(4039fa8)
- exp(breeze): 第二輪：加跑原版 large-v2／v3（有無 prompt）、不給 prompt 的 turbo、本機 Qwen3-Omni 盲聽與 Silero 重算；FW 的迴圈來自 prompt＋hotwords，不給 prompt 換成字幕句幻覺，Breeze 兩種都沒有；large-v3 沒比 turbo 準；TODO 加第 20 項（測試段集合命名）(9447916)
- exp(breeze): Breeze-ASR-25 小型試用（官方 fp16 轉 CT2 float16，74 段反覆測過的段＋8 分鐘整檔，不走 fallback／捨棄）：正常段準確度跟 FW 差不多，慢 1.3–2.8 倍、VRAM 多 1.7 GB、幾乎沒標點；FW 迴圈的已知幻覺段它不迴圈；記微調可行性（`docs/faster-whisper-customization-plan.md`）(f08a9cd)
- docs: 分支規則改成一律在 main 做、不開分支 (fea3ce7)

## 2026-10-23

- docs: 第 18 項（短段）收尾查證〔實測〕：本階段（df47189 起）16 個來源標記，Haiku 盲查 Harrison 原話 10 題、其他標籤 11 題（各混 2 題對照題，4 題都抓到；語料 564 則訊息），主代理複查後修正：D31 的 3 秒停頓與往後併、D30 的不限段長改標成助手定的，D30 的 10-22 引文加補註；方法見 `scripts/prompts/verify-source-tags.md` (7a473b2)
- feat(streaming): 接起各段時，不是最後一段的段尾刪節號改成逗號（D32，暫時）；09-01 後 1222 個接縫會改 475 個 (42f39d7)
- feat(vad): 段落下限 1.5 秒（D31）：短段到了靜音門檻不切、併進下一段，停頓超過 3 秒才單獨送出；TODO 新增第 19 項（研究切在句尾） (52acf3c)
- exp(short): 短段第二組實驗：補靜音或多切前後錄音沒有穩定變好、偏慢段變兩倍（問題在話太少）；接縫標點跟依語意的參考一致 43%、併起來轉 66%，接縫刪節號 45 組參考都不是；往後併 ≈ 三段一起 (0a9eefe)
- feat(streaming): 整段只有「呃」的段捨棄文字（D30）；短段實驗：短於 1.5 秒的段併進下一段離參考較近、轉錄較快，刪節號多在非最後一段的段尾 (1b07720)
- feat(streaming): 輸出大半是 hotwords／initial_prompt 的回吐段捨棄文字（D29）；本機 Qwen3-Omni 盲聽查「不給熱詞重跑」，9 段只救回 3 段 (ad6a9b1、5b76350)
- feat(punct): FW 每個詞之間都有空格的密集段，只在語助詞、句尾助詞後與連接詞前留逗號（D28），兩個 Sonnet 盲判 49 段選進最自然 46 段；`prompt-echo` 改看熱詞佔比 (aed9104、9d46153)
- docs(todo): 排定逗號先、分級後；分級的範圍與 Harrison 對指標機制的要求（順序對調算錯、可開關、不用比例、門檻最後調）；舊審核頁與層級盲聽結案 (cd2adf5、13f43e9、4f97f7e、2362cb7)
- docs: 新增規則：計畫要追溯到 Harrison 的話、分級不用強錯／弱錯／乾淨；提到編號時附上它是什麼 (6fc6f8d、f088caf)
- experiments(audio_judge): 建 val 驗證集、score 加 `--pair`；Qwen3-Omni 本機單獨過、加 E4B 沒過；N 類 4 段人耳結果；雲端被 key 上限擋；記兩段式提案與本機其他音訊模型候選 (a473f0b、3b2c488、9a7c376、d6ea062、a385288、66f1d7c)
- docs(todo): 本機音訊裁判：Gemma 4 12B 在 llama.cpp 聽不到內容，調 sampling／思考上限都沒用；Qwen3-Omni-30B-A3B Q4_K_M 專家層放 CPU 約 38 tok/s、每次 3.4 秒，測試集主見只差 N 誤報 2 題沒過（那幾題可能是 N 標錯），重跑一致 30/30 (462d323、10fcb82)
- feat(experiments): Gemma 4 E4B QAT 測試集（每類 40 題）主見沒過：N 誤報 4/40、P5 37/40；盲聽 N 誤報 18/40；qwen3.8-omni-flash 主見過。`audio_judge_run.py run` 加 `--per-call`，給只放得下一部分到 GPU 的 12B 用（約 18.5 tok/s）(3b16c27)

## 2026-10-22

- docs(todo): Gemma 4 E4B 換 Google 官方 QAT Q4_0 重跑開發集：主見與 M2 判決比 Q4_K_M 好（主見只差 P5 一題），盲聽誤報不變 3/6 (b4661fc)
- feat(experiments): 音訊裁判可送本機 llama-server（模型名 `local/…`）；Gemma 4 E4B 跑開發集沒過：盲聽 N 誤報 3/6（關思考 4/6）、主見漏抓，開思考每段 7–14 秒；結果在 TODO H 第 7 項 (b5d5151)
- docs(todo): H 線本機音訊 LLM 實測：LM Studio 0.4.16 的 API 不收音訊（400）；llama.cpp b11804 的 llama-server 跑本機已有的 Gemma 4 E4B 音訊可用，單段 12 秒約 1 秒回應，好壞待開發集 (b4cb4b6、c1c5e41)
- docs: 開 H 線「來源家族」（錯誤相關性分群）：規格 `docs/source-families-plan.md`、roadmap 加 H 節、TODO 新組別併入 F3 家族、qwen-omni 一族一票、FW 兩版獨立性、本機音訊 LLM、層級投票 (dfb40ba、44ad464)
- feat(experiments): 夜間任務：音訊裁判驗證（qwen-omni 主見過門檻，真實短段會照抄 FW，改成盲聽＋主見一致才算）、9.3 層級驗證通過、嚴重排行改照規則挑、逐字加逗號不改 punct_norm、E4–E8／E12–E14；雲端額度用完，E3、E9–E11、E15 沒做 (d2f74fd)
- docs(rules): 問 Harrison 問題時問題與前後文寫在同一則；要人耳聽前先說明目的與替代方式、一次以幾段為限 (bb44d4e)
- docs(todo): 新待辦「逐字加逗號」：空格轉逗號規則把 FW 斷詞的空格也換成逗號，原始輸出有 ≥2 個這種空格的段約 6% (62f9c50、da1dd8e)
- docs: 併段撤回（理由是 Harrison 的第一性問題查下來沒有必要，不是延遲）；偵測方法的評法與暫定目標寫進 error-labels-plan 第 5 節 (62f9c50)
- feat(experiments): 重複檢查改用不靠重複定義的目標重算：壓縮比 >1.5 抓 7/21（之前 9/9 是循環論證）、語速上限 19/21 誤標 8/721，定為只做背景統計 (fa0e1f4)
- docs: 「短段不給 hotwords」撤回：hotwords 與 initial_prompt 同在解碼器前文位置，拿掉只換被抄的內容 (fa0e1f4、a26e4d7)
- docs: 「呃」盲聽結案：正規化規則只做背景統計、日常輸出不改；第 07 題是對照抽樣誤分 (517db01、5b4499a)
- docs: 「呃」盲聽 Harrison 標完 40 題：Qwen 寫呃、FW 沒寫的位置 19/20 聽到呃，對照 1/20（followup 第 11 節）；審核頁對答案加「跟分組對不上的題」 (3efe2b5)

## 2026-10-21

- docs: 「短段併段與語助詞」收工後重審（followup.md）：併段要解決的問題 09-01 後已不再出現、改建議不做；重複檢查改用目標錯誤當分母；短段不給 hotwords 撤回；層級指標的問題、過去違反第一性原則的題目；Harrison 的回答與決策路徑 (9364d0f)
- feat(experiments): 層級指標體檢、併段跟簡單做法的比較（字數上限的多吐字合計跟併段一樣）、本機審核頁（圖表、「呃」盲聽、案例試聽，回答寫進 answers.json） (9364d0f)
- docs(rules): 選題先用第一性原則、不做純數值競爭；看不懂 Harrison 的問題先問 (9364d0f)
- docs(rules): 自動任務的 GPU 改成「Harrison 沒提到就預設可以用、tray 可以關」，雲端每週 US$1 以內不用問寫進 CLAUDE.md (25de6e8)
- docs: 併段本身的換字底：1–3 秒一致內容換 20%（含對齊切錯）、離聽者更近 30 更遠 32，好處只在迴圈 2 例（自動任務「短段併段與語助詞」補項）(80b63f9)
- feat(experiments): <1 秒段只加 0.2 秒留白：0.5 秒的迴圈都不見、另 2 段冒出迴圈，調小 speech_pad 不會讓 <1 秒段變安全（自動任務「短段併段與語助詞」補項）(6665cbe)
- feat(experiments): 1–3 秒段只加 0.2 秒留白：換字 45 例（0.5 秒 50 例）、新迴圈 2 例，邊界一動就換字，跟留白多少關係不大（自動任務「短段併段與語助詞」補項）(b10cc2c)
- feat(experiments): 1–3 秒段只加前後留白：不掉內容、新迴圈 1 例，但 15% 換一兩個字、好壞各半，不是改善（自動任務「短段併段與語助詞」補項）(36fe9a2)
- feat(experiments): 熱詞真的被說到的 1–3 秒片段（從長段切 31 段）拿掉 hotwords，熱詞寫對 29 → 21，丟掉的多半是同音別字（自動任務「短段併段與語助詞」補項）(a74f3bd)
- feat(experiments): <1 秒段只加前後留白不併段：幻覺不消失（只有 FW 有 5 例還有字 4），還多出重複迴圈 4 例，不能取代併段（自動任務「短段併段與語助詞」補項）(46220af)
- feat(experiments): 「呃」的盲聽片段 40 段（Qwen 寫了呃、FW 右邊字被拉長 20，對照 20，打亂、答案另存，檔案在 gitignore 的 data/logs）（自動任務「短段併段與語助詞」補項）(f0eef15)
- feat(experiments): 現行離線訊號對 <3 秒強錯的覆蓋（不跑模型）：FW 比所有聽者都長的強錯 31 段已標到 19，`cps-high` 拿掉 2 秒下限只多 1 段，撤回前一條的建議；沒標到的多是字數相近的聽錯；initial_prompt 片段回吐全部歷史只有 1 段，不另加訊號（自動任務「短段併段與語助詞」補項）(c6ccd43、48c476c)
- feat(experiments): 短段字數對有聲秒數（不跑模型，<3 秒層級 745 段）：字/有聲秒不比字/段長好（AUC 0.80 對 0.82）；字/段長 ≥8 在 <2 秒段分得開幻覺（自動任務「短段併段與語助詞」補項）(64d1bfc、2f4b252、4fab658)
- feat(experiments): FW「右邊字被拉長」當漏字訊號（重用 170 段 CPU 逐字解碼）：Qwen 多寫 2–3 字內容的字界 54% 被拉長（對照 9%），但被拉長的字界大半是呃或停頓，內容字只佔 18／323；隨機 100 段重驗呃這邊成立（79%，對照 4%），內容字命中率 4%，不建議為此開 word_timestamps（自動任務「短段併段與語助詞」補項）(62e1094、9491e66、ed55ee8)
- feat(experiments): Qwen 多寫的「呃」在 FW 字界的聲音（CPU，110 段）：FW 不留停頓、把右邊的字拉長（每字 ≥0.4 秒 74%，對照 9%），但拉長那段是呃還是停頓，有聲量跟一樣被拉長的對照分不出（自動任務「短段併段與語助詞」補項）(7cab87a、2770ba0)
- feat(experiments): 「只有 FW」語助詞的逐字特徵（CPU，62 段，同段兩邊都寫的語助詞當對照）：字機率中位 0.46 對 0.79（AUC 0.31）、字長較短（AUC 0.30），能量與基頻分不出差別，不像沒聲音的幻覺（自動任務「短段併段與語助詞」B2）(7860450、804f415)
- feat(experiments): 短段不給 hotwords（CPU，113 段）：熱詞回吐 13／13 消失，但 <1 秒段改吐字幕套話與 prompt 字樣（12／50，有熱詞 2／50）；1–3 秒乾淨對照 53 段只變 5 段（自動任務「短段併段與語助詞」補項） (6680c15、52703b1)
- feat(experiments): 併段規則的成本估算（production 計時、不載模型）：一次解碼 ≈ 0.46 秒固定成本，可併的 309 對轉錄秒數 427 → 218 秒；最後一段併進前一段的 98／992 筆錄音，按停止後的等待中位 0.43 → 0.73 秒（自動任務「短段併段與語助詞」補項） (dbc6a2c)
- feat(experiments): 1–3 秒的段跟相鄰段一起辨識（CPU，340 例）：一致的內容 319／321 保留、同詞重複迴圈 2 例併段後消失；併進 ≥3 秒鄰段的 263 例只有 1 例弄壞鄰段，其他 11 例鄰段都 <3 秒（自動任務「短段併段與語助詞」A） (f63f6f8)
- feat(experiments): 語助詞換字時兩個模型的問句判斷：同寫「嗎」問號一致 95%；FW 嗎、Qwen 嘛的 245 個裡 154 個只有 FW 是問句，嘛→嗎 17 個全部只有 Qwen 是問句；正規化的 particle 步把這些分歧蓋掉（自動任務「短段併段與語助詞」補項） (cc16194)
- feat(experiments): 短段重複檢查候選規則對 2026-10-20 <3 秒層級：迴圈 ≥10 字擋到強錯 5／45、兩聽者不同 3／27、乾淨 0／631（自動任務「短段併段與語助詞」補項） (4247040)
- feat(experiments): 短段到鄰段的停頓與鄰段長度：<1 秒段 116 段停頓中位 1.05 秒，有「≥3 秒、停頓 ≤2 秒」鄰段的 83／116；併進 ≥3 秒鄰段的 67 例沒有弄壞鄰段（自動任務「短段併段與語助詞」補項） (c441972)
- docs(nightly): 不到 1 秒的段跟相鄰段一起辨識（CPU，85 例）：只有 FW 吐字的 3 例大量幻覺併段後消失、一致的內容 46／47 保留；真的弄壞相鄰段 2 起，其中 1 起是兩個短段互併（自動任務「短段併段與語助詞」A） (0fa5a76)
- feat(experiments): 短段文字重複檢查的誤殺風險：<3 秒段重複訊號標到 14 段，迴圈多 ≥10 字的 9 段 Qwen 都沒寫重複；2026-09-01 後 6 段全部不偏慢、現行規則放行（自動任務「短段併段與語助詞」補項） (a84471d)
- feat(experiments): 單次嚴重幻覺排行：估計多寫 ≥10 字的只有 17 段（10 月 1 段），現有訊號標到 16；2026-09-01 之後的 4 段都是短段重複迴圈，D15／D16 看轉錄時間抓不到（自動任務「短段併段與語助詞」補項） (f0345ec)
- feat(experiments): FW 與 Qwen 差異的拼音分類：<1 秒段的差異過半是只有 FW 寫的字，這些段每估計音節 8 字（一般 1.1）；盲判段裡「不同音＋近音」佔比分 FW 有錯／可用 AUC 0.75，同音 0.56（自動任務「短段併段與語助詞」C） (8aa1828)
- feat(experiments): 語助詞跨聽者一致度：FW 寫的 2546 個語助詞／語氣詞只有 63 個（2.5%）Qwen 同位置沒寫，差異主要是嗎／嘛這類寫法；反方向 Qwen 的「呃」1766 個 FW 只寫 113（自動任務「短段併段與語助詞」B1） (53a3032)
- perf(eval): 訊號掃描每段 22.7 ms → 160 µs：`detect_simplified` 每次都重建 OpenCC 轉換器，改成只建一次，4504 段命中不變；離線檢查各元件合計每段不到 1 ms（自動任務「短段併段與語助詞」D） (fa7d109)
- docs: 「最近準確率較低」結案：統計上不明顯，是單次幻覺造成的注意偏誤；之後說幻覺嚴重先找單次嚴重個案（TODO 階段 3 第 5 項、roadmap E 線） (8484661)
- docs: ≥ 10 秒段補本機 Qwen 到 1247/1979 段：差異 > 30% 只有 1 段，差異 > 10% 的 63 段訊號只標到 3 段，按月看不出 10 月變差（自動任務「正規化」補 27） (ef0837b)
- feat(experiments): 兩聽者盲判擴到 ≥ 10 秒：差異 10–30% 的 40 段 FW 被判有錯 15，現有訊號都沒標到；長段差異 > 30% 的只有 1/935（自動任務「正規化」補 28） (e04a688)
- feat(experiments): 兩聽者差異大的段盲判：FW 被判有錯的 12 段（> 30% 的 2/20、10–30% 的 10/40）現有訊號都沒標到，> 30% 的反而 Qwen 錯較多（5 比 2）（自動任務「正規化」補 26） (1aea0e2)
- feat(experiments): 3–10 秒段全部補本機 Qwen：差異 > 30% 的 20 段（1.2%）現有訊號一段都沒標到，訊號在這一帶只標 1.0%（自動任務「正規化」補 25） (c24b1ef)

## 2026-10-20

- feat(experiments): 各月隨機長段 FW／Qwen 逐字差異率，10 月下 2.51%（其他月 1.79–4.03%），聽錯沒有變多（自動任務「正規化」補 24） (c8489f4)
- feat(experiments): 長段 Qwen 基準可用 CPU 跑；10 月下 232 段 FW／QW 字數比 0.997，長段字數變少不是 FW 漏字（自動任務「正規化」補 23） (cb6a588)
- docs: 本場改到的 79 行來源標籤查核，對照題 5／5 抓到，補 9 處重現方法指向與 2 處原話用詞；`list_source_marks.py` 加列 error-labels-plan、JSON 帶整段（自動任務「正規化」補 22） (dcfaa5a)
- feat(experiments): E2 寫法裁判重判一致率：675 對一致 86.8%、kappa 0.80，兩次都判只差寫法的 170 對正規化收回 144（自動任務「正規化」補 21） (3bb63f5)
- feat(experiments): 長段上的正規化：≥ 3 秒段 FW／Qwen CER base 7.02% → 七步 3.21%，剩下的差異只差寫法約 3%（自動任務「正規化」補 20） (d168d82)
- feat(experiments): 長段 FW／本機 Qwen 字數比的基準（6 月到 10 月上都在 0.99）與 10 月下的現成檢查（要 GPU，約 7 分鐘）；查到 9 月以前 fallback 段的逐段文字是空的（自動任務「正規化」補 19） (089d857)
- feat(experiments): 準確率按月拆：短段錯誤率沒變差，10 月 12 日後長段每秒字數少約一成、原因未定（自動任務「正規化」補 18） (ab22625)
- docs: 極短段的現成開關是 `vad.min_speech_duration_ms`（含前後留白，改 330 就排除 ≤ 0.32 秒；自動任務「正規化」補 17） (bff78b8)
- feat(experiments): 極短段的轉錄時間成本（< 0.33 秒 14 段佔 2.7%，捨棄前每段先花 6–8 秒；自動任務「正規化」補 16） (7874eea)
- feat(experiments): FW 自我一致性在正規化前後的比較，步驟式只比去標點多收 1 段（自動任務「正規化」補 15） (578101e)
- refactor(eval): 併族規則搬進 `consensus.families`（聽者、基準對、比例都是參數），三支實驗腳本改用它，結果不變（自動任務「正規化」補 14） (0ecfd02)
- docs: 自動任務「正規化」補 13：E2 沒收回的 37 對分類（音譯 14、虛詞 11、同音字 7、數字串 5），沒有一類能安全收 (526f8bd)
- feat(eval): benchmark 加步驟式 CER 欄 `metrics.steps_cer`（9.8 正規化，不含語尾助詞與重複兩步）；乾淨段 QW 4.4% → 4.3%、AA 5.9% → 4.4% (e05ab8d)
- feat(experiments): `proposed_tiers.py` 加語意判斷交叉表：建議層級換的 24 段沒有跟 9.7 語意判斷矛盾，乾淨 641 段沒有意思不同 (75f7dac)
- feat(experiments): 口吃那步跟疊字詞 `experiments/reduplication.py`：兩種改法都比現行差（E2 收回 150 → 144／147），維持現行 (80226b9)
- feat(processing): 「呃、嗯」輸出開關 `processing.drop_hesitations`（預設關），刪完整理停頓標點；全部 4469 段檢查沒有怪標點 (e22749b)
- docs: 自動任務「正規化」補 8：診斷網頁在瀏覽器開過，新層級篩選的數字一致、沒有 JS 錯誤 (3045a5c)
- feat(experiments): kNN 特徵消融：拿掉轉錄耗時 AUC 0.917 → 0.734，kNN 分得開主要靠 D14 已在看的延遲 (6b15f38)
- feat(experiments): kNN 距離跟 FW 信心值合起來 `experiments/knn_plus_confidence.py`：AUC 0.917 → 0.929，但最可疑那一頭沒多抓到（重疊 19／25） (e9c7c41)
- feat(experiments): 合起來的建議層級 `experiments/proposed_tiers.py`：對凍結換 24 段，FW 信心值 AUC 0.878 → 0.896，之前的結論不用重算 (31e7f56)
- docs: 自動任務「正規化」補 4：聽者全空時 FW 每秒 10 字以上仍算強錯（乾淨段最多 7.8）；D15 上線後這類段都已被捨棄 (0963344)
- feat(eval): 層級規則加「同族一票」與「聽者全空另標」（預設關）；fish-audio 跟 Qwen 併成一族後加 F3 只多 2 段換層級，`experiments/correlated_sources.py` (e275975)
- docs: 自動任務「正規化」補 2：換層級的 35 段逐段讀過；F3 跟 QW 原文一致率高、不像獨立聽者，層級建議先只用 QW＋AA（19 段換層級） (7279cc7)
- docs: 自動任務「正規化」收尾：`docs/error-labels-plan.md` 9.8、roadmap、本場報告；`experiments/s2t_artifacts.py`：s2t 一對多轉換在真實資料造成的假差異 0 處 (a5ebe4a)
- feat(experiments): 語助詞開關風險（輸出端只有呃、嗯抽樣沒有該留的；語尾助詞幾乎全部有作用）與各家寫法習性表 (cdee5f5)
- feat(experiments): 不到 1 秒的段有沒有內容：聽者全空 35 段多是語助詞音，音訊特徵只能安全排除 ≤ 0.32 秒的 8 段 (c431f0a)
- feat(experiments): 診斷網頁加新正規化的層級與距離欄 (443bdd4)
- feat(eval): 步驟式正規化 `eval/normalize.py` 與 N 來源一致判定 `eval/consensus.py`；方法競爭 M3（s2t）三個評估集誤合併都是 0，見 `docs/error-labels-plan.md` 9.8 (d887489)
- feat(experiments): 多來源兩兩寫法差異盤點 (3a85423)
- docs(nightly): 自動任務「正規化」計畫 (74d327c)
- feat: 意思配對：只差寫法加語尾助詞、的得地、兩邊都只是語助詞；規則判不了的 411 對交給 Sonnet 子代理判語意（對照題 50／50 答對）；診斷網頁加「看之前先讀」、語意裁定圖表與篩選，見 `docs/error-labels-plan.md` 9.7 (8ab36ce)
- feat: 三聽者文字診斷：`eval/diagnose.py`（跨文字、語助詞、字形、錯的位置、聽者一致結構）、`experiments/three_way_diagnosis.py` 出主題×層級統計與本機網頁；第三聽者補到乾淨以外的所有層級；建議裁定見 `docs/error-labels-plan.md` 9.6 (fd8fc8e)
- docs: 自動任務「特徵蒐集」收工：`report.md`、`docs/error-labels-plan.md` 7.6 與 9.3 的結果、本場來源標籤查證 (072840f)
- feat(experiments): 聽者重現性（Qwen、AssemblyAI 各 20／20 相同）與第三聽者 `fish-audio/transcribe-1`（強錯 20／20、乾淨 0／20），9.3 前兩條通過；`blind_listen_queue.py` 產生 45 段人耳盲聽隊列 (e7f49a0)
- feat: 無傷大雅差異：評測加 `loose_cer`、對齊分類抽成 `eval/harmless.py`、`experiments/label_tiers.py` 可重跑報告；tray 在 OpenCC 後補 6 個台灣標準字形（`processing.tw_glyphs`，D27）；同音詞對只統計 (f87b714)
- feat: 音節估計改相對門檻（跟字數的 Spearman 0.08→0.79）；747 段補算特徵，解碼摘要＋音節估計是現有最好的組合，其他音訊特徵沒幫助 (1232103)
- feat: tray 每段存低成本音訊特徵（音節估計、有聲秒數、訊噪比、削波、頻譜平坦度、高頻比例、基頻比例），新鍵 `logging.audio_features`；`experiments/feature_cost.py` 量得合計約轉錄時間 4%（p90 7.7%），word_timestamps 會改文字所以不加 (56c712a)
- feat: faster-whisper 每次轉錄的解碼資訊（avg_logprob、temperature、compression_ratio、no_speech_prob、token 數、segment 起訖）跟著每次嘗試存進 `asr_attempts.metadata_json` 的 `decode`，不增加推論；自動任務「特徵蒐集」計畫 (21f0f9e)
- docs: `docs/error-labels-plan.md` 補第 7–9 節：特徵輸入盤點（含 tray 記錄 avg_logprob／temperature 的成本）、無傷大雅差異的字層級分類、凍結前的驗證機制與標籤分層；`experiments/label_robustness.py` 算門檻敏感度、FW 與聽者重現性、差異分類 (b5b34dd)
- docs: `docs/error-labels-plan.md` 錯誤標籤的把握與失效分型、工具清點、推測規劃；`experiments/disagreement_patterns.py` 分型並比對各型被哪個訊號抓到，`outlier_vs_listener.py` 抽出 `outlier_scores` (3230e7d)
- docs: 夜間任務「幻覺標籤」階段 3：FW 的 avg_logprob 分出兩聽者標的錯（前 91 段抓到 56，kNN 距離 58），補進 roadmap 與 report (64474e5)
- docs: 夜間任務「幻覺標籤」：歷史 747 段短段的第二聽者掃描、AssemblyAI 確認、離群分數比較，結論補進 roadmap E 線離群偵測段 (d064d0b)
- feat(experiments): `experiments/outlier_vs_listener.py` 用兩聽者標籤比離群分數；`experiments/fw_confidence.py` 重跑 FW 讀信心值欄位 (c30ec9a)
- feat(experiments): `experiments/scan_short_segments.py` 歷史 < 3 秒段逐步擴大的第二聽者掃描，`--confirm` 送第二個聽者確認 (b3fa7f5)
- feat(experiments): `second_listener.py` 加 `--preannotation-source`，Qwen 當第二聽者；OpenRouter adapter 讀回應逾時改丟 RuntimeError (b493977)
- docs: CLAUDE.md 加「批量逐步擴大、轉錄要有用途才轉」；roadmap 補上沒測的 ZDR 轉錄模型、gold 用 production 原文的限制，以及標點正規化的「空格→逗號」對雲端引擎會誤套 (933eefa)
- feat(experiments): `experiments/second_listener.py` 雲端轉錄當第二聽者：已知幻覺 18 段有 17 段和雲端分歧 ≥ 0.5，正常短段 19 段只有 1 段；結論與限制記在 roadmap E 線離群偵測段 (2e2c310)
- feat(scripts): `scripts/compare_transcribers.py` 一次送一段、一個 OpenRouter 轉錄模型，用 Harrison 在 marks.json 寫的逐字稿當答案算 CER，結果累積在 `data/logs/review/transcriber_compare/` (b8881aa)
- feat(eval): `scripts/api_judge.py` 用 OpenRouter 能聽音訊的模型當評審（plan 只估費用不送出、send 才上傳且要求 ZDR、score 對照 Harrison 的標記）；OpenRouter adapter 抽出 `read_credential`、`encode_wav` 共用 (0e398f3)
- docs: 記憶情境驗證找到的缺漏補進 repo：D6 加白名單不用比例門檻的原話、D4 加 `initial_prompt` 管不到的部分、CLAUDE.md 補 worktree 確認方法，並修正 pytest「動到程式碼才需要」與「每次都跑」的矛盾 (0c45156)

## 2026-10-14

- docs(nightly): 紀錄品質排查夜間任務：上一場 report 缺漏的原因 5 項、記憶情境驗證 37 題（答對 28，repo 缺 7 題、矛盾 1 題）；加 `experiments/list_memory_files.py` 與 `scripts/prompts/memory-probe.md` (7a43b1c, ef3dfed, 903bda1, db04957)
- data: c2d4 裡主庫沒有的 1 筆 2026-08-12 舊格式錄音用 `import_legacy_logs.py` 匯入（jobs 2373→2374），逐段音檔轉 FLAC；舊逐段 FLAC 1803 個、job 音檔 979 個的路徑都查過，0 缺檔 (e52fd57)

## 2026-10-13

- feat(scripts): `migrate_audio_to_flac.py --segments` 把 2026-08-12 以前的舊版逐段音檔 1802 個轉成 FLAC（670→283 MB，抽 60 個逐 sample 比對 0 不符，原 wav 搬到 `data/logs/wav_backup_sessions_2026-10-13/`），補測試 (cb2f40e)
- docs(nightly): 夜間任務收工報告與「早上要看」(02f7766, 3619456)
- feat(experiments): AI 主裁第一輪工具：`build_review_pool.py`（候選＋離群＋對照的審核母體）、`ai_review.py`（出題、計分、盲聽包）、裁判提示 `scripts/prompts/ai-review-judge.md`；計分結果記在夜間 progress (c6b7b1d, 13969cd, 1c0d61a)
- feat(experiments): `outlier_detection.py` 離群偵測與錯誤掃描候選的重疊分析 (fafcce4)
- docs: 記憶 36 份的去處核對清單（未刪）、CHANGELOG 補 2026-10-12／10-13 (6938604)
- feat(history): CLI 版錄音寫進 `history.sqlite3`（一次錄音一個 job、一段，失敗記 failed），移除只剩 CLI 在用的 `transcript_log.py` (3a5d0da)
- feat(storage): 轉錄紀錄的音訊改直接寫 FLAC（PCM16 無損，空錄音仍寫 wav），理由見 `docs/decisions.md` D26 (cb838fe)
- feat(scripts): `migrate_audio_to_flac.py` 把既有 888 個 wav 轉成 FLAC（逐 sample 驗證、DB 改指向、原 wav 搬到備份資料夾）(53bdeda)
- feat(scripts): `merge_history_db.py` 把其他 `history.sqlite3` 併入主庫；c2d4 worktree 的 155 個 job 已併入 (a9c38a7)
- fix(scripts): 舊 log 匯入改成一次錄音一個 job，session 分段併成它的 segments（原設計會多出 1802 個重複 job）(688d54b)
- feat(scripts): 來源查證工具：`extract_user_messages.py`（抽 Harrison 的訊息）、`list_source_marks.py`（列來源標記）、查證提示 `scripts/prompts/verify-source-tags.md` (0b58d47, c36cae9, 1ab8687, 49851b4, 0d05108)
- docs: 新增 `docs/decisions.md`（D1–D26 設計決策正本）與 `docs/rule-sources.md`（工作規則的來源與原話），CLAUDE.md 改成指向兩者 (891544e, a04b76b, d5b4840)
- docs: roadmap、TODO、規格文件改用新來源標記；gold 與審核改成 AI 主裁、人耳抽樣 (d643f4f, cf5913f, 0630db8, cc0b903)
- docs: 短段回歸集的標註者改成實情（Claude 2026-09-01 判讀、Harrison 未複核）(5cfec94)
- docs: 來源標記查證（Haiku 盲測＋對照題＋主代理覆核）後的修正，補 D26 量測腳本 `experiments/measure_flac_encode.py` (06f24fa)
- docs: CLAUDE.md 來源追溯定稿（標籤、引用原文、舊紀錄標籤）(fd90bb9)

## 2026-10-12

- docs(CLAUDE.md): 段 1 整理：重要記事、來源追溯、文件職責表合併成一份、關鍵檔案瘦身、停用版本號 (db4f2e8, 9a85ca8, 69832e1)
- docs: 從 Codex 未提交的 worktree 補回 `docs/faster-whisper-source-map.md` (75bdc44)
- docs(todo): 記下分階段工作與孤兒 job 的位置 (1e37d6d, c7c2501, 3f557e5)
- docs: 階段 2 工作檔 `docs/worklog-2026-10-record-principles.md` 的定案與分段紀錄（10-12～10-13，其餘 commit 見 `git log -- docs/worklog-2026-10-record-principles.md`）(8c70083 … 5a084fc)

## 2026-09-19

- feat(tray): 麥克風無資料流的偵測改以秒為門檻並加上警示音。原本的 watchdog 固定每 2 秒
  輪詢一次、連兩次沒有新 callback 才判定失敗，使用者最快也要 2 秒才被提醒、4 秒才會停下，
  而且所有通知都走 `_silent_notify`（無聲），對著沒有資料進來的麥克風講話時很容易整段講完
  才發現。改為記錄「距離上次收到 callback 幾秒」，門檻寫成
  `microphone.no_data_warning_sec`（預設 1.0，提醒但繼續錄）與 `no_data_error_sec`
  （預設 3.0，停止並保留已錄內容），輪詢頻率（`CAPTURE_POLL_SEC` 0.5 秒）與門檻脫鉤，
  改輪詢頻率不會連帶改變使用者等待的時間。另依 `callback_count` 是否仍為 0 區分
  「自始沒有資料」與「錄到一半中斷」兩種訊息。判斷依據仍只有「有沒有資料流」，
  與音量無關——安靜的房間照樣持續送出 callback，走的是既有的 near-zero RMS 提示路徑，
  不會誤觸此處 (64e523a)
- feat(platform): 新增 `platform/alert_sound.py`（Windows `winsound.MessageBeep`／
  macOS `osascript -e beep`／其他平台靜音），由 `select_alert_sound()` 依平台挑選。
  只有上述擷取故障會發聲，其餘通知維持靜音；後端一律不丟例外（回傳 bool），
  避免沒有音效裝置時把 watchdog 執行緒帶掉。可用 `microphone.alert_sound: false` 關閉 (64e523a)
- feat(tray): 裝置正常但「錄了等於沒錄」時也發出警示音。前一條只防資料流中斷；
  實測把麥克風關掉後裝置仍持續送出靜音資料，watchdog 完全不觸發，log 顯示
  `錄音完成：9.4s ... (0 個語音片段)`，使用者只有工作列一個 `!` 符號可看，
  9 秒與 14 秒的錄音就這樣白費。現在兩種情況會出聲：整段錄音從第一個 sample 起
  就持續近零（判斷條件是「從未有過高於門檻的音量」，所以講到一半停頓不會響），
  以及停止時完全沒有語音片段（此時另補一則通知，因為後續不會有結果通知）。
  每次錄音最多響一次，`microphone.alert_on_no_speech` 可關閉。
  同時移除 `test_near_zero_level_never_plays_the_alert_sound`——該測試斷言的
  「近零一律不出聲」正是本次修正的行為，其意圖由新的
  `test_pause_after_speaking_stays_silent` 承接 (b83a61e)
- feat(scripts): 新增 `scripts/test_alert_sound.py`，印出目前生效的警示音開關、後端與
  兩個門檻並試放一次。動機是上一輪交付的警示音沒有任何方式可以驗證——它只在真實故障時
  才響，無法手動觸發，導致「沒聽到」分不清是功能壞了還是根本沒觸發。腳本明確標示
  後端回傳的 `True` 只代表呼叫未拋例外、不保證真的出聲 (b83a61e)
- docs(todo): 移除已完成的待辦——repo 已改名為 `zhtw-voice-typing`、本機 remote URL 已更新，
  領先的 commit 也已推送 (64e523a)

## 2026-09-03

- experiment: 審核佇列多來源預標註排序（production／FW temperature=0／Qwen3-ASR-1.7B 三來源兩兩 normalized CER）——候選組平均分歧 0.853 vs 對照 0.065，但中位數僅 0.046 vs 0.027，差距由少數重複退化段拉開；量尺會摺疊標點，故純標點訊號在此必然低分歧 (ece7389)

- experiment: determinism 擴大重測（100 段種子分層隨機、不看標籤，每段每組 5 次）——production fallback 階梯 97/100 逐字一致、不一致的 3 段全在 <1s 且全是幻覺；固定 `temperature=0` 100/100 一致但只是把幻覺變穩定，且會讓 12 段的轉錄時間掉到 1.5 秒門檻以下、使現行幻覺偵測在部分短段失效 (b591c7c)

- docs: 修正 benchmark 提案與 roadmap 的實作位置記載——程式落在 `src/asr_input/eval/` 而非提案原寫的 `experiments/benchmark/`（理由：要被 `tests/` 匯入隨 pytest 跑），並把提案狀態改為「Phase 1／2 程式部分已落地、gold 仍是阻塞點」 (19f6f2b)
- 盤點 `docs/index.html` 的落差並寫成 `docs/index-html-gaps.md`（未改版，翻新屬 F 線）：
  該頁最後更新於 2026-06-18、內容停在 v0.1.0，仍寫預設引擎是 Qwen3-ASR-1.7B、
  OpenCC 用 `s2twp`、config 只有四個區塊（現行 12 個），且把 VAD／快捷鍵／串流列為
  「下一步」——三者都已上線。另記下結構性問題：頁面是第二份架構說明，翻新前要先定
  它與 `README.md`／`CLAUDE.md` 的職責邊界。頁面內無個人資料，不需額外隱私處理 (4a56599)
- roadmap 狀態拆成「規格」與「執行」兩軸：先前宣告的字彙（`ready`／`needs-decision`／
  `exploration`／`deferred`／`done`）與各線實際寫的值（`in_progress`／`ready after A`／
  `validation`）對不上，因為一條線可以規格完備但沒排到（B），也可以有半套實作而規格
  還在等實驗（C）。新增總表與 `blocked` 值，把跨線前置移到獨立欄位而非塞進狀態值；
  同時劃掉 D 線已由 F 線完成的「支援開機啟動」，並把 TODO 的 A 線與 G-Phase 0 入口
  更新為現況，新增「人工審核」為 A／E 共同瓶頸 (54e1a61)
- 評測骨架（A 線）：新增 `src/asr_input/eval/` 的 `metrics.py`／`manifest.py`／
  `environment.py`／`runner.py` 與 CLI `scripts/run_benchmark.py`。所有指標
  （Strict／Normalized CER、MER、Punctuation F1、錯誤型態分解、繁體一致性、重複退化、
  決定性）共用同一份 Levenshtein 對齊，tie-break 固定 sub → del → ins；
  Punctuation F1 按對齊位置計分，不是比標點數量。manifest 只放匿名 ID／標籤／時長／
  音訊 hash／split，帶 `audio_path`／`transcript`／`gold` 等鍵會被 `validate_manifest()`
  拒絕（repo 公開，逐字稿只進 `data/logs/` 下的私密對應檔）。彙總採 micro，
  單樣本失敗只記錄不中斷整輪，結果 JSON 只記「輸出是否為空」不記文字。
  新增 62 項測試（全套 315 passed）。已跑通 Smoke 層；真正的 gold 待人工審核 (17d5d55)
- benchmark 評分對象需與 gold 同一階段：同一批音訊，引擎原始輸出對「後處理過的 gold」
  是 Strict CER 7.96%／標點 recall 0.556，補上後處理後為 1.77%／1.0。
  `run_benchmark.py` 因此加 `--stage {processed,raw}`，預設 `processed`（使用者實際拿到的
  文字）並把 stage 記進結果 (17d5d55)
- FLAC 無損保存驗證（只驗證，未切換保存格式）：`experiments/verify_flac_roundtrip.py`
  對 `data/logs/audio/` 全量 542 檔做 PCM16 → FLAC → PCM16 往返，逐 sample 比對
  **539/539 bit-exact**（另 3 檔是 44 bytes、0 frames 的空 wav，libsndfile 無法為零長度
  串流開啟 FLAC 寫入——單變因確認 0 frames 失敗、1 frames 正常，屬邊界條件而非無損性失敗）。
  容量比 **0.522**（602.4 → 314.7 MiB），跨時長區間 0.45–0.53 幾乎持平；編碼 539 檔共 11.1s。
  另新增 `src/asr_input/storage/flac_archive.py`：先寫 `.tmp`、讀回逐 sample 驗證、通過才
  `os.replace()` 就位、最後才選擇性刪來源，任何前段失敗都不動原檔；**production 尚未呼叫它**。
  新增 9 項測試（共 245 passed），含四個失敗階段的參數化測試 `(e856623)`
- E 線錯誤候選篩選：新增 `src/asr_input/eval/signals.py`（18 條確定性訊號）、
  `scripts/scan_error_candidates.py`（掃 `history.sqlite3` 出候選 + 同時長分布對照組）與
  `scripts/build_review_queue.py`（可播音訊、三態標記的審核頁）。門檻取自當時 1425 段的實測
  分位數而非猜測；首掃 87 段候選（6.1%）+ 22 段對照。審核頁刻意隱藏「候選／對照」分組直到
  該筆被標記，否則審核者對已知被標記的段會判得更嚴，對照組就量不到訊號的漏抓率。
  幻覺訊號維持**絕對轉錄時間**，並補一條測試把「改成 transcribe/audio 比值」的回歸釘死
  （25.2s 音訊 3.5s 轉錄的已知幻覺，比值 0.14 反而比健康短段更好看）。
  新增 24 項測試（共 234 passed）`(4d70af0)`
- macOS 移植 Phase 0：建立 `src/asr_input/platform/` 平台抽象層，處理
  `docs/macos-port-plan.md` 的 A1–A3。`pyproject.toml` 的 torch／torchaudio CUDA index 加
  `sys_platform != 'darwin'` marker（Windows 解析結果不變，uv.lock 只多出 darwin 分支）；
  剪貼簿抽成後端協定，Windows 保留原本的 PowerShell `Set-Clipboard` 行為、macOS 走 `pbcopy`
  並以 stdin 餵入（文字不再進命令列，順帶消掉引號跳脫的脆弱點）；device／compute_type 改由
  `platform/device.py` 統一解析，config 明確指定優先、未指定才偵測 CUDA，且探測維持惰性
  （`import ctranslate2` 會連帶載入 torch）。另新增 `paths.py`，把 history／session log 的
  相對路徑改以套件位置解析——這是為 macOS LaunchAgent 不保證 cwd 做的**預防性**修正，
  Windows 兩條啟動路徑（`.vbs` 設 CurrentDirectory、`.bat` 有 `cd /d`）本來就正確，
  不是修既有故障。新增 22 項測試（共 210 passed）；不碰 `tray.py` `(1d02dfe)`
- 撤回文件中「幻覺門檻改用 RTF 相對比」的提案並收斂到單一決策點：該提案與 `docs/roadmap.md`
  E 線的明文禁令衝突，卻仍被反覆提起。追查後確認不是記憶問題而是文件問題——決策只寫在
  不會自動載入的 roadmap，而 `docs/macos-port-plan.md` 把 Phase 2 直接命名為「門檻 RTF
  相對化」、roadmap G 線的跨線依賴又照抄該階段名，前一次修正只改了論述段、漏掉階段名。
  三處已改為「門檻的裝置校準」並附撤回理由與驗算，決策本身寫進 `CLAUDE.md` `(1ab671f, 3777261)`

## 2026-09-01
- README 補「為什麼有這個專案」一節與四條技術功能：動機以一段改寫後的對話引言帶出
  （本地執行、繁體輸出、現成方案不夠好），後接四項實際耗時的問題與數據（短音訊幻覺、
  標點半形全形、冷啟動 18 秒、EcoQoS 慢 2.4 倍），並說明只轉字形不改詞彙的預設。
  功能段維持原有五條不動，新增分段串流辨識、非阻塞生命週期、幻覺防護、狀態圖示四條，
  沿用「名詞 — 技術說明」格式。串流一項明確寫成 segment-level pipelining
  （非逐字即時、段落內不輸出增量假設），避免被誤讀為 online ASR。
  開頭加一句英文摘要供搜尋 `(fc2944f)`
- 桌面捷徑腳本改成「預設一個、其餘選配」：`create_desktop_shortcut.ps1` 預設只建無視窗的
  「ASR Input」，有視窗的排錯版改由 `-WithDebugShortcut` 選配（不建捷徑也能直接雙擊
  `scripts\start_tray.bat` 排錯）。新增 `-Autostart` 在「啟動」資料夾放一份開機自動常駐的
  捷徑、`-Remove` 移除本腳本建立過的捷徑，並在缺 `.venv` 時提前警告而非等雙擊才跳錯誤框。
  `start_tray.vbs` 配合支援 `/autostart` 具名參數（未帶時仍為 `manual` 預載，行為不變），
  開機啟動因此走 lazy 模式、不在開機時占顯存；順帶正規化該檔混用的換行 `(e83d635)`
- 新增 `docs/macos-port-plan.md`：macOS 支援的評估正本——A 硬阻斷（torch 的 CUDA index、
  `device: cuda`、PowerShell 剪貼簿、pystray 私有 win32 API、Windows mutex）、B 行為差異
  （絕對秒數的幻覺門檻在不同硬體上會誤判並靜默丟棄短段、pystray 與 pynput 在 macOS 主
  執行緒可能衝突、TCC 權限、App Nap）、C 工具鏈，以及 Phase 0–4 順序與四項待實測未知數。
  每項判斷標注「讀碼確認」或「依套件行為推測（未在 macOS 實測）」。
  決策：單一 repo + 平台抽象層，不拆成兩個 repo `(ae6cb9f)`
- `docs/roadmap.md` 新增 G 線並標注跨線依賴（G-Phase 2 與 B 線同動 `streaming.py` 品質
  判斷路徑、G-Phase 3 與 D 線同動 `tray.py`、G-Phase 4 與 F 線範圍重疊）；
  `TODO.md` 加入 G-Phase 0 執行入口與「尚未建立 remote」的待辦 `(ae6cb9f)`

- 測試音檔定名為 `data/test_audio/隊伍簡報日_8分鐘.m4a`：保留原本的辨識度（機器人競賽的
  隊伍簡報日）與長度標示，且不含公司名。音檔本身不進版控（`data/test_audio/` 已 gitignore），
  但檔名字串會出現在被追蹤的文件與腳本中，故檔名仍需去識別化。去識別化已在全歷史完成，
  此次只動工作區與本機檔案 `(843bf0e)`
- 目錄職責歸位：`scripts/` 只留可重複使用的工具（測試驅動、log 工具、Windows 啟動器），
  三支一次性模型評測 `test_funasr_nano.py`／`test_funasr_nano_v2.py`／`test_hf_whisper_zhtw.py`
  移入 `experiments/`。原本同一個實驗的腳本被切在兩個目錄（CLAUDE.md 的決策條目就同時引用
  `scripts/` 與 `experiments/` 下的檔案），引用已一併更新 `(0939a0d)`
- 刪除 `scripts/test_full.py`：傳 `prompt=` 給 `QwenASREngine`，但該類別的參數是 `context`，
  執行即 `TypeError`；另寫死 Qwen 1.7B 與已改掉的 `s2twp`，功能由 `scripts/test_audio_file.py`
  取代（它驅動真正的 `main()`），且無任何文件引用 `(0939a0d)`
- 修死設定 `processing.tw_dict_path`：先前從未被讀，路徑寫死在 `tw_terms.py`。
  改由 `build_pipeline()` 傳入（相對專案根目錄，未設定則用內建預設），
  並補兩個測試釘住這條線，避免又退化成沒人驗證的設定 `(0939a0d)`
- 新增 `.gitattributes`：repo 內統一存 LF，`.bat`／`.vbs`／`.ps1` 強制 checkout 成 CRLF。
  先前換行只靠各機器的 `core.autocrlf`，在只有 Windows 時可行；為 macOS 支援預先寫死規則 `(0939a0d)`
- 修正 `scripts/test_streaming.py` docstring 的輸出路徑（`data/` → `experiments/results/`）`(0939a0d)`

- 準備公開發布：改寫 git 歷史移除 `experiments/results/`（及其早期路徑 `data/experiment_*.json`、
  `data/streaming_*`）——該目錄存的是作者本人語音的逐字稿語料，單一實驗檔含數千段轉錄文字。
  目錄改列 `.gitignore`、本機檔案保留，緣由寫在新增的 `experiments/README.md`；
  CHANGELOG 與 `experiments/autonomous_plan.md` 內 39 個 commit hash 依 filter-repo 的
  commit-map 自動更新為改寫後的值 `(909199d)`
- 準備公開發布：測試音檔檔名去識別化，移除檔名中的公司名（工作區與全歷史一併替換，
  本機檔案同步改名）；最終定名見下方條目 `(909199d)`
- 新增 `LICENSE`（MIT）與 README 授權章節；依賴授權讀自安裝後套件 metadata，
  其中 pystray／pynput 為 LGPLv3，以原始碼形式散布不影響本專案授權，
  打包成單一執行檔前需另行確認 `(909199d)`
- 修正短段幻覺直接進剪貼簿：`min_hallucination_audio_sec`（3.0s）原本讓 3 秒以下的段跳過整個
  幻覺偵測，實際 log 出現 0.26s 音訊輸出 60 字亂碼、0.29s 子段輸出「作詞・作曲・編曲 男高等部分」
  等文字被原樣貼給使用者。改為此門檻只切分「還救得回來／救不回來」：短段仍跑 RMS 正規化，
  救不回來就捨棄文字並在 log 保留原音訊、各次嘗試與 `hallucination-rejected` 標籤 `(780a35d)`
- 修正 fallback 切分用盡後仍採用已知偏慢子段：`fallback_succeeded=False` 時，仍超過 1.5s 且
  短於 `min_hallucination_audio_sec` 的子段不再併入輸出（`adopted=False` + `rejected=True`）；
  這正是 job 364bdc50 剪貼簿出現「作詞・作曲・編曲，男高等部分方向政府，強行固定中文名字。」
  的來源 `(780a35d)`
- 修正 fallback 段在 `segments` 表 `processed_text` 為 NULL：stat 補上 `raw`/`processed`，
  log 檢視器不再顯示「30 秒音訊、文字空白」的假象 `(780a35d)`
- 回歸集：`tests/data/short_segment_cases.json` 凍結 143 筆真實 <3s 辨識嘗試（Claude 逐筆標註，Harrison 未複核；2026-10-13 更正原寫的「人工標註」），
  產生器 `experiments/extract_short_segment_cases.py`，測試 `tests/test_short_segment_hallucination.py`
  （修正前 8 個失敗、修正後全過）`(780a35d)`
- 重現：`experiments/replay_short_segment_hallucination.py` 用存檔音訊重跑 job 364bdc50 seg3，
  0.29s→3.36s、0.52s→3.54s 皆輸出無關文字；文字跨 session 不同、延遲訊號穩定重現
  `(experiments/results/short_segment_hallucination_2026-09-01.md)` `(780a35d)`
- 移除 `startup.cuda_warmup`：暖機呼叫本身早已被拿掉，只剩 `tray.py` 把設定讀進 `self._cuda_warmup`
  卻無人使用，是死設定；2026-09-01 VAD 改走 ONNX、錄音路徑不再 import torch 後，「留給未來 PyTorch
  引擎或 GPU VAD」的理由也更弱。config.yaml 的 `startup:` 區塊與說明一併刪除 `(0a80935)`
- 啟動延遲：VAD 改用 ONNX Runtime 後端（`vad.backend`，預設 `onnx`），錄音路徑完全不 import torch；
  tray 從啟動到「可錄音」由數秒～數十秒降到約 0.4s（開發機、autostart 模式實測）`(pending)`
- 等價性驗證：`experiments/compare_vad_backends.py` 在 498 秒實際測試音檔（含 8 分鐘長檔）比對
  torch JIT 與 ONNX，逐窗機率最大差 4.7e-06、門檻決策零翻轉、`StreamingVAD` 切段邊界完全相同
  （長檔 32/32 段），推論本身也快約 2.2×；ONNX 模型載入 0.13s vs torch hub 2.28s `(pending)`
- 卸載路徑：`torch.cuda.empty_cache()` 改為只在 torch 已載入時才呼叫，避免 onnx 後端為了釋放
  「從未配置過的 PyTorch 記憶體」而付出完整 torch import 成本 `(pending)`
- 啟動可用性：快捷鍵監聽移到 `import torch` 與 VAD 載入之前註冊，啟動期間按下不再靜默無反應，
  改回報「啟動中（已 N 秒）」或既有啟動錯誤（3 秒節流）；錄音路徑仍需 VAD，故此階段只回報進度、
  不錄音 `(pending)`
- 啟動計時：新增帶時間戳的啟動橫幅、`import torch` 單獨計時、「可錄音就緒」總耗時與每次 Whisper
  載入／載入失敗的精確耗時，補上 roadmap D「記錄每次模型載入精確耗時」`(pending)`
- 啟動診斷：實測 `import torch` 為冷啟動主要成本且高度依賴 OS 檔案快取（2026-09-01 開發機：
  長時間閒置後首次 18.1s、快取熱時 1.7s）；`main.py` 匯入訊息由「正在載入 PyTorch」改為
  「正在載入語音模組」，因 tray 是先 `import torch` 才匯入 `main`，原訊息出現時 torch 早已載完 `(pending)`

## 2026-08-18
- 雲端實驗：加入預設停用的 OpenRouter STT adapter，key 由環境變數或 Windows Credential Manager 安全讀取，預設要求 ZDR，並記錄 usage／cost `(pending)`
- 模型評測：補跑 Qwen3-ASR 0.6B／1.7B 與 faster-whisper 五段同場比較；FW 維持預設，1.7B 保留研究選項，0.6B 不採用 `(pending)`
- 後處理：簡轉繁預設改為忠實字形 `s2t`；台灣詞彙本地化拆成獨立 `localize_tw_terms` 選項並預設關閉 `(pending)`
- 錄音診斷：PortAudio `input overflow` 通知改為說明可能短暫遺失音訊的中文訊息 `(pending)`

## 2026-08-17
- VibeVoice-ASR-BitNet standalone smoke 收尾：依序測試中英、機器人展示、隊伍簡報日，
  再測隊伍簡報日切出的五個 segments；只有機器人展示相對可用，其餘出現系統性錯詞／漏字／重複，
  長檔另有 RTF > 1 與 repetition degeneration，確認不採用、不整合主流程
  (`experiments/results/vibevoice_bitnet_smoke_2026-08-17.md`)

## 2026-08-02
- 計畫治理：建立 A–F 主路線圖作為 SSOT，TODO 降為執行入口；補齊 VAD E0–E6 正式規格、non-inferiority gate 與 A/B/C、D/E 平行開發邊界 (71f2bf1)
- Whisper 後端初測：加入可重跑的 sequential／batched／HF SDPA benchmark；RTX 4060 上 batched 對 10–13 秒短句僅快約 5–7%，長檔吞吐雖快約 2.4 倍但發生漏段與重複，不改 production 預設 (e5fc48e)
- 評測規劃：新增標準 benchmark 提案，定義分層資料集、雙 gold transcript、CER/MER、效能規範、採用 gate 與視覺報告 (e5fc48e)
- 底層研究：整理 Faster Whisper／CTranslate2 可修改層級、候選技術 backlog 與先上層調度後底層 runtime 的實施順序 (02f245a)

## 2026-07-31
- 後處理：依既有語音 log 加入「外餐→外參」單詞修正；「表點」仍採完整詞組規則，避免誤傷報表點選等正常用法；15 筆既有錯誤語境全數涵蓋 (3c86259)
- 實驗工具：新增音訊 codec 嚴格逐字回歸與錄音／模型並行載入探針；首輪確認 Faster Whisper temperature fallback 會讓疑難 WAV 本身不具完全決定性，完整 codec 結論留待基準問題處理後再跑 (c0dca3f)

## 2026-07-07
- fix(tray)：啟動時退出 Win11 EcoQoS（`SetProcessInformation` ProcessPowerThrottling）(pending)。start_tray.vbs 隱藏視窗啟動被 Win11 判為背景並節流，實測 faster-whisper 解碼中位數 ~1.1s（抖 0.7–1.4s）→ opt-out 後 ~0.46s（快 2.4 倍、變異幾乎歸零）。`timeBeginPeriod(1)` 實測無效已排除；單執行緒 CPU 探針測不到（節流打的是驅動 GPU 的多執行緒）

## 2026-07-01
- 後處理改善：CJK 間空格→逗號（8% 段受惠）、ASR 同音詞修正（辦形→半形、轉入→轉錄、以有→已有）(e019a4b)
- 實驗：prompt/decode 參數對逗號無效（5 組參數×7 段，逗號密度完全不變）；FW 內建品質門檻從未觸發（門檻太鬆）；8 分鐘測試音檔零幻覺（VAD 改善已從源頭消除）
- 實驗：logit manipulation 逗號研究（fb59801）— logit probe 診斷根因（逗號 rank=2 佔 9.1%、gap 極小）→ 固定規則 boost 天花板 51% 改善 @ 22% 副作用 → Bayesian decision + bigram prior 改善效率比但不改天花板 → 結論：模型層 logit 操作有根本上限，需外部標點模型
- 實驗：MCTS-lite 逗號搜索（pending）— Phase 0 診斷：45 個 near-miss 位置逗號路徑 log-prob 全部劣於 winner（0/45），模型 probability landscape 裡逗號就是 inferior path。Phase 1：外部標點獎勵可強制改善（9/9 問題段），但本質同 logit boost、副作用同等級（正常段 30-40% 內容變化）。結論：純搜索策略（MCTS/MCMC/best-of-N）對此問題理論上無效
- 問題段判定修正：原 23.5%（35/149, cjk>20）灌水嚴重 → 嚴格篩選（cjk>40 + 無任何標點）後為 9/149（6%），14 段邊界案例多數有句號/問號已足夠分句

## 2026-06-29
- viewer 改版：三態標籤篩選（包含/排除/不篩選）、預設全顯示、搜尋目標切換、fetch+blob 音訊播放、`--serve` 一鍵啟動 (pending)
- session log 系統：每段存 raw + processed + wav + config 快照，供離線實驗 (pending)
- log 品質掃描工具 + HTML 檢視器：確定性標籤掃描模型/後處理問題 (pending)
- 四引擎評測收尾：FW 整體最佳、維持預設，模型橫向比較告一段落 (6deef38)
- 桌面捷徑啟動 tray，免打指令（含有視窗排錯版 + README）(b3aad88)

## 2026-06-28
- 刪節號正規化：CJK 旁 `...` → `…` (fce4e50)
- CUDA 暖機改 config 可選、預設關 + tray 首載 ~27s 歸因分析 (917aed7)
- 修 tray 選單狀態不刷新（update_menu 收進 _set_state）(cd6e6bc)
- CLAUDE.md 加「記錄寫法」原則（記錄寫給零背景讀者）(b9c4e87)

## 2026-06-25
- 系統匣右鍵手動卸載/載入模型，釋放 ~2GB VRAM (3b34930)
- 狀態列配色拉開對比 + 串流時圖示疊加段數 (68fdf75)
- 啟動流程拆段計時（CUDA 暖機 / 載 Whisper / 載 VAD）(70a5e9a)
- 模型評測 4a（whisper-zh-TW）/ 4b（Fun-ASR-Nano）初評（結論 06-29 收斂）(f447b3d, 5a3f741)

## 2026-06-20
- 文件去重與職責釐清（單一真相來源）(13bdebb)

## 2026-06-19
- 導入 pytest + 明文化階段收尾流程 (b3d662a)

## 2026-06-18
- 幻覺 fallback：偵測轉錄 >1.5s 自動重切 → 逐步遞減 → RMS 正規化 + 音訊時長下限 (9cb053a)
- 整理專案結構，根目錄不再散落 .py (783d5b4)

## 2026-06-17
- 即時串流辨識：StreamingVAD 即時切句 + 逐句辨識 (901e2cb)
- 遞減靜音門檻 + 能量過濾防幻覺 (6d1e344)
- 智慧 OpenCC（偵測到簡體才轉換）+ 詞表清理 (79a0e25)
- hotwords 偏置常見辨識錯誤詞 (4c75a05)
- 上下文感知標點正規化（CJK 旁半形→全形）(5f4e1ac)
- JSONL 轉錄 log（data/logs/transcripts.jsonl）(0a39d3d)
- 串流測試 JSON 報告 + HTML 檢視器 (aaa3ac0)

## 2026-06-16（MVP 基礎）
- System Tray app + 全域快捷鍵（最終 Ctrl+Shift+Space）(33a4bc3)
- Silero VAD 長音訊切段 (c537305)
- 基礎鏈路：faster-whisper 辨識 + OpenCC 簡轉繁 + 麥克風錄音 + 剪貼簿輸出
