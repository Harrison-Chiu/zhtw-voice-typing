# ASR Input 主路線圖

本文件是專案未來工作的單一事實來源（SSOT）。它只管理路線、狀態、依賴、責任邊界
與決策；各項實驗的參數和驗收細節只寫在對應規格文件，不在此複製。

## 文件責任

各文件的分工只在 [`CLAUDE.md`](../CLAUDE.md)「文件職責分工」維護一份（2026-10-12 合併）。

## 狀態標示

狀態分兩軸記，因為「規格夠不夠清楚可以動手」和「實際做到哪」是兩件會各自變動的事：
一條線可以規格完備但還沒排到（B），也可以已經有半套實作但規格還在等實驗結果（C）。
先前只用單一欄位時，各線實際寫的是 `in_progress`／`ready after A`／`validation`
等混合值，跟宣告的字彙對不上。

| 軸 | 值 | 意義 |
|---|---|---|
| 規格 | `spec-ready` | 規格足以直接執行，不必再決定方向 |
| | `needs-decision` | 卡在一個待人決定的問題，決定前不宜開工 |
| | `exploration` | 規格本身要靠實驗才寫得出來 |
| 執行 | `not-started` | 尚未動工 |
| | `in-progress` | 有已合併的實作，仍有明列的剩餘交付 |
| | `validation` | 實作完成，等實機／人工驗收 |
| | `blocked` | 已動工但被外部條件擋住（機器、人工審核、他線） |
| | `done` | 本線範圍內無剩餘交付 |
| | `deferred` | 刻意不做，等某個觸發條件 |

兩軸互相獨立，不要用執行狀態推規格狀態。跨線前置（例如「A 完成前不動 B」）寫在各線
的「前置」欄，不塞進狀態值。完成的執行結果移入 CHANGELOG；不在多份文件同步勾選。

| 線 | 規格 | 執行 | 前置／擋住的原因 |
|---|---|---|---|
| A 評測基礎 | `spec-ready` | `blocked` | 骨架已上線；gold 改走 AI 主裁、人耳抽樣，方法驗證中（TODO 階段 3） |
| B ASR／CT2 | `spec-ready` | `not-started` | 等 A 的量尺 |
| C VAD／音訊 | `exploration` | `in-progress` | ONNX 後端已上線；E0–E6 等 A 的 fixture／schema |
| D 啟動／Tray | `spec-ready` | `deferred` | 2026-10-12 列為不活躍：日常運作正常，遇到問題再拿出來 |
| E Log／回饋 | `exploration` | `in-progress` | 資料底座與訊號已上線；AI 主裁審核進行中，用來算 precision／recall（TODO 階段 3） |
| F 發布工程 | `needs-decision` | `deferred` | 等「確定對外發布」的決定 |
| G macOS | `spec-ready` | `in-progress` | Phase 0 完成；Phase 1+ 等取得機器 |
| H 來源家族 | `exploration` | `in-progress` | 2026-10-22 開線；2026-12-05 完成錯誤相關性模組與現有資料試算，待決策是否採納 |

## 已確立共識

- 互動式預設維持 faster-whisper `large-v3-turbo` sequential。
- batching 先限於離線／佇列；不得用漏段換吞吐。
- 先完成 A 線量尺，再採用 B/C 的任何產品變更。
- `外餐→外參` 用單詞替換〔Harrison 2026-07-31〕，原話只針對這一個誤辨識，不是通則：
  > 「那外參就直接單詞替換好了，畢竟看起來這樣比較合理」
  「表點」用完整詞組後處理，同一天稍早〔Harrison 2026-07-31〕：
  > 「不然你就完整詞組確認一下有沒有都涵蓋到，就不用單詞了」
- Gold 與審核以 AI 裁決為主，人耳只作抽樣校驗、不當必經關卡〔Harrison 2026-10-12〕。AI 裁決用多來源比對是助手的做法（`TODO.md` 階段 3 第 7 項）。
  2026-09-03 的舊寫法是「只由人工裁決高價值分歧」。
  > 「但我要說用多模態的語言模型聽以及經過思考的結果不會比人耳聽還要差，就算完全處理不了的不代表人耳聽得出來，所以就當作耳朵是當作較驗或是抽樣的而已，不要當作必經的阻礙」〔補註：「較驗」即「校驗」〕

  原話講的是讓多模態模型「聽」。〔推測〕Claude 子代理目前不能直接聽音訊，依據：2026-10-06 版 API 文件的能力欄位沒有音訊輸入，
  沒有實際呼叫驗證。所以現行做法是讓模型讀幾個 ASR 來源的文字與訊號來裁決，跟原話設想的不完全相同，見 `TODO.md` 階段 3
- 優先使用 faster-whisper／CT2 公開能力；有最小重現與 benchmark 證據才 fork。
- 大型 UI、模型微調與 CT2 kernel 修改不是近期前置工作。

## 路線與順序

```text
A 評測基礎（共同前置）
├─ B ASR／CT2 優化
└─ C VAD／音訊

D 啟動／Tray／生命週期 ─┐
E Log／回饋／歷史介面 ──┴─ 可在邊界凍結後平行

F 發布工程（確定對外發布時啟動）
G macOS 支援（取得 mac 後啟動；Phase 0 可先做，不需要機器）
H 來源家族（獨立；結果供 A 的 gold 與 E 的層級、審核共識使用）
```

### A — 評測基礎

狀態：規格 `spec-ready`／執行 `blocked`（卡在 gold）。
2026-09-03 落地骨架：`src/asr_input/eval/` 下的
`metrics.py`（所有指標共用同一份 Levenshtein 對齊）、`manifest.py`（公開 manifest／
私密對應檔的 schema 與驗證）、`environment.py`（環境指紋）、`runner.py`（引擎無關的
runner），CLI 為 `scripts/run_benchmark.py`。已用 5 段短音訊跑通 Smoke 層。

**卡在 gold transcript**：目前唯一能用的「gold」是既有的已採用輸出，量到的是重現性
而非準確率。原本規劃由人聽音訊做 gold，2026-10-12 改成 AI 主裁、人耳抽樣（見「已確立共識」），
與 E 線的審核是同一件工作。

剩餘交付：

1. ~~environment fingerprint~~（已完成）；Smoke/Core/Stress manifest 仍待真實語料。
2. 多引擎預標註、風險分層與雙 target gold。2026-12-08 試新模型時發現現行 `marks-gold-7` 偏向 FW、會把寫法偏好算成錯，
   改版做法（gold 版本號、差異先分「錯誤／寫法偏好」再計分、多家共識）見 `TODO.md` 第 25 項；Harrison 2026-12-09 同意，做法草案在 `asr-benchmark-proposal.md` §3.4。
3. ~~CER/MER、錯誤類型、決定性~~（已完成）；P95 latency、VRAM 尚未收集。
4. ~~JSON schema、Markdown 摘要~~（已完成）；互動 HTML dashboard 未做。
5. 保存 baseline，讓 B/C 候選可用同一 gate 比較。

詳細規格：`docs/asr-benchmark-proposal.md`。

### B — ASR／CT2 優化

狀態：規格 `spec-ready`／執行 `not-started`。前置：A 線量尺。

順序：

1. 解碼參數與 temperature fallback 決定性。
2. compute type（含 `int8_float16`）。
3. VAD 片段 dynamic batching、length bucketing、worker/queue。
4. token/segment diagnostics。
5. 確認 API 缺口才 fork faster-whisper；profiler 證明 kernel 瓶頸才研究 CT2 fork。

2026-10-27 小型試用 Breeze-ASR-25（台灣華語微調的 large-v2）：正常段準確度跟 FW 差不多，慢 1.3–2.8 倍、幾乎沒標點，
不換；FW 迴圈的段它不迴圈。第二輪對照原版 large-v2／v3 與不給 prompt 的 turbo：迴圈是 prompt＋hotwords 在近乎無聲的短段帶出來的，
不給 prompt 會換成「感謝觀看」這類字幕句，Breeze 兩種都沒有（微調的效果）；這些段現行規則已捨棄，不改 production。結果與微調可行性見 `docs/faster-whisper-customization-plan.md`「候選模型：Breeze-ASR-25 小型試用」。
拆開 prompt 後，迴圈主要來自 hotwords，initial_prompt 提供標點與繁體；hotwords 要不要留待決定（`TODO.md` 第 21 項）。
2026-10-30 想試 Nemotron 3.5 Transcribe（34B MoE、啟用 4.3B）：雲端端點對所有音訊回 400、這台跑不動官方格式，暫緩。2026-11-04 雲端恢復，gold 7 段錯字率 47%（FW 1.8%，有 2 段輸出英文翻譯），不展開（`TODO.md` 第 22 項）。
2026-11-11 試 LFM3-Audio-2B（LiquidAI 2B 端到端音訊語言模型，本機）：gold 7 段錯字率 9.2%（FW 1.8%），指定繁體的寫法仍輸出簡體，不展開（`TODO.md` 第 23 項）。
2026-12-08 試 Cohere Transcribe 2（2B、Nano，本機與雲端）與 Gemini 4 Hydrogen 盲聽：gold 7 段錯字率 FW 1.8%、Gemini 4 3.0%、Cohere 2B 4.5%、Nano 8%，
但 gold 的答案多取自 FW 輸出、又沒收口語重複，數字偏向 FW；先改 gold（`TODO.md` 第 25 項）再判斷。Harrison 2026-12-09 接受不換 production、Nano 不當預覽（第 24 項）。

2026-12-09 夜間：讀 FW 原始碼整理轉錄機制（30 秒視窗、prompt 排法；`docs/faster-whisper-source-map.md` §7）。據此加上整段含停頓 29.5 秒上限
（D33，切點往回 3 秒找最安靜處）；beam 的其他假設做成候選字（D34，預設開，GPU 成本 p50 0.23%）；前段文字接 prompt 只救極短幻覺段，不採用（§7.5）；
1,463 個接縫沒有辨識重複，重疊投票不做（§7.6）。

延後研究：台灣語料微調/LoRA、Fun-ASR 繁體鷹架補測、SenseVoice 等新引擎。既有模型橫評已收斂，
沒有新需求或 A 線證據時不重啟模型競賽。標點 prompt／suppress tokens 不列在這裡：已有實驗結論，
見 `docs/decisions.md` D5、D24。

詳細規格：`docs/faster-whisper-customization-plan.md`。

### C — VAD／音訊

狀態：規格 `exploration`／執行 `in-progress`。前置：E0–E6 需要 A 線的 fixture／schema。

包含：

1. E0–E6：固定能量、oracle、自適應 noise tracking、robust statistics、頻譜規則與
   WebRTC，對照 Silero JIT/ONNX。
2. 連續壓力錄音、VAD-only sweep 與 Whisper 下游測試。語音區間的評估 2026-10-12 改走不依賴人工標註的方法
   （見 `TODO.md` 階段 3）。
3. Codec 嚴格逐字交叉測試；先處理 production fallback 不決定性。
4. 只有通過 non-inferiority gate 才取代 Silero；否則保留 Silero 並優先評估 ONNX。

2026-09-01：ONNX 評估完成並已上線為預設（`vad.backend`）。這是同一份 Silero v5 權重換 runtime，
不是換 VAD，因此不套用上述 non-inferiority gate；改用的理由是啟動延遲（錄音路徑不再 import
torch，tray 到「可錄音」約 0.4s）。等價性證據見 `experiments/compare_vad_backends.py` 與
`experiments/results/vad_backend_compare_*.json`：498 秒實際音檔、逐窗機率最大差 4.7e-06、
門檻決策零翻轉、切段邊界完全相同。E0–E6 的替代演算法評估不受影響，仍待執行。

2026-10-23：切段規則改了兩處，都用重播原音訊＋本機音訊 LLM 參考驗過（`docs/vad-experiment-plan.md`「短段與接縫實驗」）：段落下限 1.5 秒，
短段併進下一段（D31）；接縫的段尾刪節號改逗號（D32，暫時）。下一步是研究讓 VAD 切在句子結束處（TODO 階段 3 第 19 項），
做出來後 D32 要檢討。2026-12-09：停頓長短跟 FW 段尾「…」無關（各組 26–43%），第 19 項不能靠拉長靜音門檻，要看文字或語意
（`docs/faster-whisper-source-map.md` §7.6）。

詳細規格：`docs/vad-experiment-plan.md`。

### D — 啟動／Tray／生命週期

狀態：規格 `spec-ready`／執行 `deferred`。2026-10-12 起列為不活躍〔Harrison 2026-10-12〕：
> 「d 線先暫緩好了，反正目前正常運作，欸，我其實有印象有對話有討論過，說不定有都驗收過還是怎麼樣，但我忘記了，且看起來沒有記錄到嗎？所以說我可能先戰換這部份嗎？反正沒有影響，應該主要是如果有遇到問題再拿出來看，目前可以當作不活躍的任務。」〔補註：「戰換」即「暫緩」〕

以下保留原規格與進度，遇到問題再拿出來時從這裡接。

狀態機、主要生命週期實作與自動化測試已落地，正在做 Windows 實機情境
驗收與 16×16 Tray 可讀性收斂；未完成項目仍保留在本節，不以單元測試通過冒充整條路線完成。

已同意方向：

- 桌面捷徑啟動後應先建立 Tray 圖示與基本狀態，再於背景 import／初始化重量級元件；不得讓
  PyTorch、OpenCC、Whisper 或 VAD 的載入阻塞第一個可見回饋。啟動前段失敗也要留下可辨識
  的錯誤狀態，避免使用者因看不到反應而重複啟動。
- 啟動策略必須區分使用者意圖，不以「有沒有終端視窗」猜測。使用者從終端、桌面一般捷徑或
  除錯捷徑主動啟動時，Tray 與 CPU VAD ready 後立即在背景預載 Whisper；使用者已主動開程式，
  不應再把約數十秒的冷載延遲推到第一次錄音。未來由 Windows 開機自動啟動的項目則明確傳入
  `autostart`／lazy 模式，只載錄音與 CPU VAD，不占用模型顯存。兩種模式都必須先顯示 Tray，
  且模型尚未 ready 時仍可立即錄音、完整保留開頭。實際建立 Windows 開機啟動項目屬 F 線；
  D 線先提供可測試的明確啟動模式與桌面／終端的一般預載行為。
- 第一次按快捷鍵後立即錄音，同時在背景載入 Whisper；不得為等待模型而漏掉開頭音訊。
- 錄音先結束而模型尚未 ready 時，自動保留音訊並排隊，ready 後依序辨識；取消是額外操作，
  不是正常流程必答問題。
- 快捷鍵採按鍵鎖存／邊緣觸發：同一次實體按住期間，即使作業系統重複送出 key-down 也只觸發
  一次；按鍵放開後再次按下仍立即切換開始／停止，不使用會吞掉正常第二次操作的時間式 debounce。
- 錄音與辨識是獨立工作。模型載入中或前一段正在辨識時，仍可開始並完成下一段錄音；每次
  start→stop 形成獨立 FIFO job，ASR 單 worker 依序處理，完成一段就更新剪貼簿與通知。模型
  載入只允許一個共享中的 future，重複 job 不得重複載入模型。
- 獨立不代表延後辨識：模型已 ready 且沒有更早 job 時，每個主要 VAD 片段一切出就立即送入
  ASR；模型在錄音途中才 ready 時，先依序追趕已累積片段，再銜接後續即時片段。停止快捷鍵只
  flush 尾段並等待尚未完成工作，不得把整次錄音重新送入或等到停止後才開始逐段辨識。
- 多個 job 依序完成時，現有 `ClipboardOutput` 只會覆寫目前剪貼簿，不能假設每位使用者都已
  啟用 Windows 剪貼簿歷程。應用程式另保存文字型最近結果（預設 20 筆，不含音訊），Tray 只
  增加一個巢狀「最近結果」選單顯示最近 5 筆摘要，點選即複製；不把 5 筆平鋪在主選單，也不
  因此提前實作完整歷史 UI。筆數與停用選項保留為設定。
- Tray 圖示必須能直接區分未載入、載入中、可用、錄音中、辨識中與錯誤；tooltip/選單文字
  提供同一狀態的文字說明，避免只靠顏色辨識。
- 支援閒置卸載，初版預設為完成最後一次辨識後 30 分鐘；Tray 提供永不卸載、15/30/60
  分鐘及立即卸載。卸載後的下一次快捷鍵沿用相同的「立即錄音 + `ensure_model_loaded()` + FIFO」
  路徑自動重載，不要求使用者先進選單，讓釋放顯存前後的操作方式維持一致。
- 支援單一實例。~~支援開機啟動~~（2026-09-01 由 F 線完成：`create_desktop_shortcut.ps1 -Autostart`
  在「啟動」資料夾建立捷徑，經 `start_tray.vbs /autostart` 傳入 lazy 模式）。直接輸出到游標
  位置維持暫緩，現階段輸出仍以剪貼簿為準。
- 載入失敗、CUDA 不可用與麥克風錯誤都必須進入可辨識且可重試的狀態，不得卡在載入中，
  也不得靜默丟棄已錄音訊。
- 啟動復原時，`pending` 與前次 `failed` 工作都自動排入 FIFO 並各重試一次，不要求先進 Tray
  手動按重試；同一次執行中新失敗的工作仍保留明確錯誤與手動重試入口，避免無限重試迴圈。
  工作日後重試成功時也必須保留原始 error history，不能因目前狀態改為 completed 就抹除診斷
  證據。
- 錄音中以低頻率動態圖示表示 callback 持續收到輸入，讓使用者不必開設定即可確認麥克風仍
  在工作。裝置 API 回報斷線或 stream error 時立即切到錯誤狀態；只有長時間近零但 callback
  正常時，顯示「未偵測到聲音／可能靜音」，不可把安靜直接誤判為斷線。callback status、連續
  frame 數與缺口也要送進開發版 log，避免 UI 只變色卻沒有可追查的 capture 證據。
- Windows Tray handle 的建立／替換／釋放必須序列化；音量、ASR partial、模型載入計時等純 UI
  observer 的例外不得穿透 PortAudio callback 或使 ASR worker 失敗。若即時 segment observer
  暫時失敗，停止時需由完整 capture 的主要 segment 清單補送，避免 UI 故障演變成漏辨識。
- 圖示各層只負責一種訊號：主圓以同一灰藍色系表示未載入／載入中、綠色表示 ready、紅色表示
  錄音；live ASR 開始處理片段時，即使 capture 仍開啟也短暫切成橘色，完成後回紅色，整次工作
  完成後回綠色。這些立即變化用來降低主觀等待感，但不得改變實際錄音、queue 或 worker 行為。
- 中央數字表示 VAD 已切出的主要語音片段數，讓使用者在 ASR 完成前就能確認錄音正在前進；
  pending backlog 另以單一小型 queue 點表示，精確數量留在 tooltip／選單，不在 16px 圖示塞
  第二組數字。中央 `!`／`×` 分別表示近零警告與硬體／stream error，不得只靠顏色。
- Tray 主圓以約 15×15 實際像素、單字元字級至少相當於 64 px 畫布的 44 px 為基準。麥克風
  輸入強弱以同一紅／橘色系的外緣亮度／脈動表示，只使用主圓外側原已保留的抗鋸齒空間，不得
  縮小主圓或中央文字，也不使用與紅／橘主狀態衝突的跳色藍環。
- 錄音停止後白圈立即出現，保留到該次錄音的尾段辨識完成；開始下一次錄音時立即清除，即使
  前次仍有 backlog 也不阻礙新的停止回饋。白圈、queue 點與錯誤符號是獨立訊號，可在語意同時
  成立時疊加。圖示仍須在實際 Windows 96 DPI、16×16 工作列與深／淺背景驗證；近零警告未通過
  麥克風情境驗收前，不得寫成「麥克風斷線」。
- 待辨識音訊的故障復原與完整診斷 log 是兩件事。可提供獨立開關，將尚未成功辨識的工作寫入
  暫存檔，成功後立即清除；異常結束後可於下次啟動恢復或刪除。初版預設開啟，但不設定自動
  到期時間；正常完成不留下復原音訊，關閉時只保留於記憶體，程式結束即放棄。
- 背景載入、模型 ready 後消化、閒置卸載後重載及異常重啟恢復共用同一個 job repository；
  復原關閉時 payload 在記憶體，開啟時使用故障安全暫存。queue 容量上限與接近上限的警告門檻
  暫不設定，留待 FLAC／音訊容量與 retention 實驗一起決定；無論最後門檻為何，都不得靜默刪除
  舊 job。

規格與實作需明確處理並測試：重複快捷鍵、載入中取消、卸載計時與新錄音競態、未來容量上限、
程式結束時尚未處理的音訊、麥克風中途斷線、啟動／轉錄／後處理／log 寫入執行緒例外，以及
模型載入失敗後的重試。任何 worker 失敗都要收斂到可見狀態並保留可恢復工作，不得只結束執行緒
後回傳部分結果。預熱後卸載僅列為實驗候選；只有實測證明能穩定縮短下次載入且沒有不合理的
記憶體或啟動成本，才考慮加入設定，不作為預設。

D 線除單元測試外，固定保留以下操作情境作 Windows 實機驗收；每次 Tray／生命週期大改都依序
走完並記錄結果，避免只驗個別函式而漏掉使用流程：

1. 冷啟動立即錄音：圖示先出現；模型未 ready 仍完整錄到開頭，途中 ready 後追趕並銜接即時
   辨識，停止只等待尾段。
2. ready 後長錄音：多次 VAD 切句在停止前完成辨識；紅／橘狀態、中央主要切句數、RMS 外環及
   停止白圈依實際流程切換，UI 更新錯誤不得使錄音或 ASR 失敗。
3. 連續工作：前一段辨識中再錄下一段，結果依原始錄音時間 FIFO 寫入最近結果與剪貼簿，沒有
   重複、漏段或同時使用兩個 ASR worker。
4. 卸載重載：立即卸載及 30 分鐘 idle 卸載後，下一次快捷鍵操作不變，自動重載並處理錄音。
5. 異常復原：分別在模型載入、錄音停止後寫入、ASR 中途強制結束；重啟後 pending／failed 依
   原始建立時間自動重試一次，成功後仍留 error history，持續失敗不無限循環。
6. 麥克風狀態：正常語音、安靜、Windows 靜音、拔除／停用裝置及 callback 中斷；近零只能提示
   可能靜音，硬錯誤需停止並保存，無效 ADC time 不得製造假 gap。
7. 關閉與單一實例：錄音中／辨識中／待命時分別退出，不留 listener、不重複啟動，也不再出現
   pystray setup timeout 或 CFFI callback 視窗。

2026-09-01 補充（啟動延遲歸因）：「模型未 ready 仍可立即錄音」只延後了 Whisper，未延後
PyTorch 與 Silero VAD；快捷鍵原本要等兩者載完才註冊，實測冷啟動主要成本在 `import torch`
（開發機長時間閒置後首次 18.1s、OS 檔案快取熱時 1.7s）。已先讓快捷鍵提前註冊並在啟動期間
回報進度，並補齊各階段計時；要真正縮短「按下就在錄」的等待，需把錄音路徑與 torch 解耦
（Silero ONNX，見 C 線）或改為先緩衝音訊、VAD ready 後再接上切句器。

目前進度（2026-08-07）：Tray-first 啟動、lazy model、即時錄音與途中接回 live ASR、單一 FIFO
worker、最近結果、手動／idle 卸載、單一實例、pending／failed 重啟復原、麥克風事件記錄，以及
Tray／observer 例外隔離均已實作並有分層測試。實機已確認快速出圖、冷啟動可立即錄音、live
切句、卸載後自動重載、最近結果與正常結束；曾觀察到的 pystray `WinError 1402`、UI 例外造成
假性辨識失敗及無效 ADC time 造成假 gap 已有針對性修正。仍需完成：不同麥克風硬錯誤／靜音
情境、強制中斷後自動復原、連續多 job FIFO、實際等待 30 分鐘 idle，以及最新主圓、粗體數字與
RMS 外環在 Windows 深／淺背景的最終視覺驗收。queue 容量與 codec 依前述決策延後，不算 D 線
本輪缺漏。

2026-12-05 三層操作介面整合〔Harrison 2026-12-05〕〔實測 2026-12-05〕：依 Harrison 確認的方向將 `TrayApp` 串接純 Python `UIEventBus`、無焦點置頂浮動字幕條 HUD（`src/asr_input/ui/overlay.py`）、錄音緊急取消（`LifecycleMachine.cancel_capture()`＋`RecordingSession.abort()`＋`hotkey.cancel_combination`）、可切換「送出前預覽編輯」、消除 `_refresh_state` 雙重 Win32 重繪、補齊被捨棄段靜音通知，並從 Tray 開啟本機操作工作台（規格見 `docs/ui-architecture-plan.md`，進度與實測見 `docs/nightly/2026-12-05_浮動字幕與操作介面/report.md`）。待實機與熱鍵／Tk 視窗手感驗收。

2026-12-07 浮動字幕條實機試用後的修正（規格見 `docs/ui-architecture-plan.md`）：宣告 DPI 感知修正字糊、長條與字幕窗固定寬度、
淡入淡出、預設上方中央、波形以亮度表示 VAD、音量改相對噪音底換算、拿掉 `+N`／`濾N`／`待試N` 標記〔Harrison 2026-12-07〕。
還沒做、Harrison 沒拒絕也還沒定的〔建議〕（Harrison 2026-12-09 逐條的回覆與排程見 `TODO.md` 第 27 項）：
- 被捨棄的段在字幕窗「最新一段」位置暫時顯示灰字說明（取代原本的 `濾N`）
- 停頓時波形逐漸變暗、暗到底即切段；需 `StreamingVAD` 提供目前靜音秒數與當下門檻（門檻 1.0→0.3 秒隨段長遞減）
- 主題／造型只留一組（Harrison 在用 `smoke`＋`pill`）；Harrison〔Harrison 2026-12-07〕「選項太多是確實」，但刪不刪還沒定
- 長條要不要常駐（變淡、滑鼠靠近才亮）：用途 2026-12-12 確認是用滑鼠點開始／停止錄音、長條消失後仍點得到候選字（`TODO.md` 第 27 項）；閒置形態待 Harrison 決定。放上方中央常駐會擋分頁列與標題列
- ~~工作台測試 `test_workbench_server_auth_origin_and_full_api_lifecycle` 偶發失敗~~（2026-12-09 修好：回 401／403 前先讀完請求本文，9f58611）

### E — Log／回饋／歷史介面

狀態：規格 `exploration`／執行 `in-progress`（AI 主裁審核，見 `TODO.md` 階段 3）。
Phase 1 的資料底座已落地。2026-09-03 補上真實 log 的篩選工具：
`src/asr_input/eval/signals.py`（18 條確定性訊號，門檻取自當時 1425 段的實測分位數）、
`scripts/scan_error_candidates.py`（掃描 + 同時長分布對照組）與 `scripts/build_review_queue.py`
（可播音訊、三態標記的審核佇列）。首次掃描 1425 段得 87 段候選（6.1%）+ 22 段對照。
下一步是審核：訊號的 precision／recall 要有裁決結果才算得出來，也才知道哪些訊號該調整。
2026-10-12 起改由 AI 主裁、人耳抽樣（見「已確立共識」）。凍結回歸集、codec 實驗、修正學習與完整 viewer 尚未完成。
2026-10-13 夜間任務跑了 AI 主裁第一輪〔實測〕（`experiments/ai_review.py`，提示 `scripts/prompts/ai-review-judge.md`）：
170 題、兩個 Haiku 裁判盲判，κ 0.75；production 判有錯的比例候選 12/60、對照組 4/40、只被離群挑到 2/40，
陽性對照（詞表回吐或同字連續重複的文字）25/25、陰性對照 15/15。裁判只看文字，漏抓率要等人耳盲聽（24 段）才估得出來，所以還不能當 precision／recall。
對照組與離群組的錯都是同音字錯誤，現有訊號抓不到。細節見 `docs/nightly/2026-10-13_紀錄原則與階段3/report.md`。
2026-10-22 夜間任務改用音訊裁判（qwen3.8-omni-flash，盲聽＋給文字後的聽寫兩種一致才算）〔實測〕：文字裁判判可用的 55 題音訊判錯 3（只算得到 73/170 題，偏短段）；掃描訊號只有 109/337 段有結果，重複類判錯 19、乾淨 0，轉錄偏慢跟對照組差不多。雲端額度用完，正式 precision 等下週補跑。細節見 `docs/nightly/2026-10-22_音訊裁判層級逗號/report.md`。
2026-10-20 按月查「最近準確率較低」（`TODO.md` 階段 3 第 5 項）〔實測〕：短段凍結強錯比例沒變高（`experiments/accuracy_trend.py`）；
10 月 12 日以後 ≥ 3 秒段每秒字數少約一成，但本機 Qwen 在同一批段寫出的字數一樣（FW／QW 0.997，`experiments/long_segment_qwen.py`），
每月隨機 50 段的 FW 對 Qwen 逐字差異 10 月下 2.51%、其他月 1.79–4.03%（`experiments/monthly_disagreement.py`），整體看不出變差。
2026-12-09 夜間〔實測〕：10-21 後 202 段音訊裁判標籤上，段層級錯段主要跟段長走，decode 訊號（logprob、壓縮比、字／秒、SNR）分不出；
字元 n-gram 驚訝度的訊號只是字的罕見度。找錯改走字層級：beam 候選字（D34）標出錯段約一半、標出的段約三分之一有用得上的候選
（`docs/error-labels-plan.md` 7.7）。log 盤點（重錄配對、簡體殘留、hotwords 多寫、資料品質、常錯詞）都不需要改；
`scripts/find_segments.py` 可依條件撈段給擴 gold 或實驗用。細節見 `docs/nightly/2026-12-09_gold改版與全log偵測/`。
細節見 `docs/nightly/2026-10-20_正規化/report.md`「補 18」「補 23」「補 24」。
2026-10-21 3–10 秒 1719 段全部補上本機 Qwen 對照訊號〔實測〕（`experiments/mid_segment_qwen.py`）：七步正規化後差異 > 30% 的 20 段，訊號一段都沒標到；訊號在這一帶只標 1.0%。差異大的段給兩個 Haiku 盲判（`experiments/disagreement_judge.py`，對照組全對）：FW 被判有錯的 12 段（> 30% 的 2/20、10–30% 的 10/40）多是同音錯字，訊號同樣都沒標到；> 30% 的反而 Qwen 錯較多。〔建議〕3–10 秒的審核候選改用「第二個聽者有差異＋文字裁判」來挑，不靠差異率排序，依據是上面的比例，樣本 60 段、沒有人耳確認。≥ 10 秒段（當時有 Qwen 的 935 段）同樣做法：差異 > 30% 的只有 1 段，10–30% 抽 40 段 FW 被判有錯 15，訊號都沒標到。≥ 10 秒段補到 1247/1979 段有 Qwen（`mid_segment_qwen.py --min-sec 10`）：差異 > 10% 的 63 段訊號只標到 3 段，比差異 ≤ 10% 的段（12.2%）還低，訊號跟兩聽者差異沒有正相關。細節見同一份 report「補 25」到「補 28」。
「最近準確率較低」2026-10-21 結案〔Harrison 2026-10-21〕：統計上不明顯，是單次幻覺吸引注意造成的偏誤；之後說「幻覺嚴重」時先找單次嚴重的個案。原話見 `TODO.md` 階段 3 第 5 項。
2026-12-05 完成第 15 項（錯誤分級／對稱比對）原型〔實測〕：新增 `src/asr_input/eval/diff_compare.py` 與 `experiments/symmetric_diff_eval.py`，在 `< 3s` 音訊裁判一致集上 `P2_+語尾助詞 >= 2 字` 抓到 78/80、誤標 17/619（細節見 `docs/error-labels-plan.md` 第 10 節），待 Harrison 定容許開關、門檻與名稱。同日並盤點 Tray／歷史 Viewer 介面現況與體驗改進提案（`docs/nightly/2026-12-05_非GPU分析收尾與介面盤點/ui_tray_proposals.md`）。同日稍晚依 Harrison 指示實作三層介面之操作工作台（`src/asr_input/ui/workbench_server.py`＋`history_repo.py`＋`corrections.py`＋`postprocess_lab.py`＋`config_editor.py`＋離線 SPA），補齊歷史倒序分頁檢視、單段裁切播音、人工修正提煉與 `tw_dict.yaml` 影響預覽、`history_store.py:analysis_entries()` 被捨棄段誤顯修正、即時後期處理實驗室與安全設定編輯（詳見 `docs/ui-architecture-plan.md`）。

2026-09-03 另補上審核佇列的**排序訊號**（`experiments/preannotate_review_queue.py`，
結果 JSON 在 gitignore 的 `data/logs/review/`，含逐字稿）。做法是對同一段音訊取三個獨立
來源——production 既有輸出、faster-whisper 固定 `temperature=0`、Qwen3-ASR-1.7B（不同
backend）——兩兩算 `normalized_cer`，以平均分歧排序。**這只是排序訊號**：不寫任何 corpus
標籤、不裁決 gold，也不把任何來源當正確答案；分歧高只代表「值得先聽」。
- 〔實測〕候選組平均分歧 0.853（n=87），對照組 0.065（n=22）。但平均值被少數極端段
  拉開（最高 38.3，來自重複退化使某來源長度暴增），**中位數其實接近**：候選 0.046 vs
  對照 0.027。9/87 候選超過對照組的最大值 0.667，那批是最明確該先聽的。
- 〔實測〕47/87 候選的三來源分歧 <0.05，其中 40 段的訊號是 `no-comma-long`。
- **量尺盲區**：`normalized_cer` 會先摺疊空白、標點與字體再比對，
  所以**純標點類訊號在這個量尺上必然接近零分歧**——`no-comma-long` 得分低是量尺看不見標點
  造成的，不能拿來當「該訊號誤報」的證據。要評 `no-comma-long` 要用
  `punctuation_f1`，而那需要 gold。
- 〔推測〕三來源一致也不等於正確，所以低分歧只能用來決定審核順序，不能用來免除審核。
  依據：共同偏誤仍可能一致（三來源中兩個同為 faster-whisper）。
- **容易出錯的地方**〔實測〕：faster-whisper（CTranslate2）與 Qwen（torch）各自帶 cuDNN，同一個
  process 先後載入會在 `Could not load symbol cudnnGetLibConfig` 直接中止直譯器，先
  `unload()` 也無效（DLL 已常駐）。腳本因此讓每個引擎跑各自的子行程。

核心目的不是保存一般使用歷史，而是從真實使用資料建立可重現的錯誤案例與回歸集，供後續
ASR、VAD、後處理及 codec 實驗驗證。錯誤型態、案例價值與保留規則不得只靠想像設計；需要
大量分析時，另開獨立工作使用便宜模型掃描實際 log，再由 AI 主裁、人耳抽樣校驗（2026-10-12 改，
原寫「由人工抽查」）。新規則與 schema 欄位的來源照 CLAUDE.md「來源追溯」標（2026-10-13 起取代本節原本的
`observed`／`derived`／`hypothesis` 三層），重點一樣是不把 AI 提案或直覺假設寫成實驗結論。

版本與資料邊界：

- 現階段只維護一套程式與設定，不為「開發版／公開版」建立分叉邏輯。以
  `logging.mode: off/errors/full` 控制音訊與診斷資料；目前個人開發環境使用 `full`，真正發布時
  再由 F 線決定新安裝的初始預設，既有使用者設定不被覆寫。D 線未完成工作暫存與文字型最近
  結果都不等同於完整診斷 log。
- metadata 體積小且包含實驗必要上下文，原則上保留；音訊 retention 另行管理。開發版音訊預算
  暫定 2 GiB，但這只是容量護欄，不代表超限時一律按時間刪除。
- 音訊應優先保留經實際輸出、AI 初審或人工複核支持的辨識錯誤、能重現問題的片段與必要的正常
  對照組。哪些自動標籤真正有效、各類比例及淘汰順序，必須先讀取現有大量 log 後再決定；
  現階段不寫死「錯誤率」公式。

舊版 session log 並不是一次快捷鍵開始到停止的完整原始錄音。舊路徑的麥克風 callback 只把 chunk 送入
StreamingVAD；只有通過最短時長與 RMS 門檻、經過前後 padding／靜音裁切並送進 ASR 的片段，
才會在辨識後寫成 `seg_NNN.wav`。未進入 speech、被判定過短／低能量、segment 間靜音與尚未
寫 log 就異常結束的音訊都無法由舊版 session log 還原；fallback log 雖保留 fallback 前的
ASR 片段，仍不是整次錄音，也沒有保存完整的 VAD 決策與每次 intervention。

新 SQLite history 已以「完整 capture 音訊 + 派生事件」為可重現基礎：

- 每次開始到停止保留一份連續 session audio；segment、被淘汰候選與 fallback 子段以 sample
  offset／長度參照同一來源，避免重複存放多份音訊。
- 記錄 VAD 邊界、emit／discard 原因、RMS、必要的 probability 摘要、capture status／frame
  coverage，以及每次 ASR 嘗試使用的設定、輸出、耗時與採用結果。
- 完整 capture 只屬開發／明確診斷模式；公開版維持預設不保存。先量測增加的容量，再與 2 GiB
  retention 一起決定保存粒度（FLAC 已於 2026-10-13 切換，`docs/decisions.md` D26）。

Metadata 已採 SQLite 作為新 history SSOT，音訊維持外部檔案：

- 使用 Python 內建 `sqlite3`、schema version、foreign keys、WAL、busy timeout 與單一 writer，
  讓 session、segment、ASR attempt、correction、label、recent result 及 audio asset 可用 transaction
  一致寫入與查詢，不需安裝或維護 SQL server。
- 舊 JSONL／WAV 不搬移、不覆寫、不刪除；提供 idempotent importer，以來源路徑與穩定識別避免
  重複匯入。過渡期工具統一經 repository API 讀 SQLite，新資料不再雙寫兩套 SSOT。
- SQLite 不適合直接用文字編輯器閱讀，因此保留 JSONL／JSON 匯出與備份工具；資料庫損壞、
  migration 中斷與舊 log 相容必須有測試。個人 transcript、資料庫與音訊繼續位於 gitignore 的
  使用者資料目錄。

目前進度（2026-08-07）：已建立具 schema version、foreign keys、WAL、busy timeout 與寫入鎖的
SQLite repository；完整 capture 以外部 PCM16 WAV 原子寫入，job、segment、ASR attempts、
VAD／capture／gap metadata、error history、correction candidate、corpus label 與最近文字結果均
可稽核。已提供舊 JSONL／WAV idempotent importer、repository-based 搜尋／viewer 讀取、JSON
匯出與一致備份；2 GiB rolling audio 回收會保留 metadata 並避開已升格 corpus。自動候選目前只
標示實際 fallback／fallback exhausted、絕對轉錄時間超標及 capture warning，尚未證明足以涵蓋
真實錯誤，因此不視為 corpus 已完成。尚待工作是讀取真實大量 log、建立高 recall 候選與正常
對照、人工／AI 複核流程、凍結 engine-specific／cross-model／capture-VAD 回歸集、codec 驗收、
修正規則確認流程及最後期 viewer。

資料保留分成一個循環池與三種可升格的固定 corpus，避免用同一套標籤回答不同問題：

- rolling capture/log：開發版先完整收集，受 2 GiB 音訊容量護欄限制，是候選來源而非永久集。
- engine-specific corpus：針對目前 faster-whisper 模型、版本與解碼設定，保存 >1.5 秒、
  fallback、重試／切分結果等可重現故障；更換模型或設定時仍保留其 provenance，不冒充跨模型
  gold。
- cross-model acoustic/content corpus：保存本身難辨識的詞、口音、噪音、中英混合及人工／AI
  確認的 target，供不同模型公平比較，不以某一模型的耗時 heuristic 當唯一選樣依據。
- capture/VAD corpus：保存完整錄音、麥克風狀態與 VAD 邊界，用來驗證漏收、誤觸、錯切及
  callback continuity；它與單純 ASR 錯詞案例的資料需求不同。

目前 `scripts/search_logs.py` 與 viewer 的分類不是常駐系統，只在手動執行時依半形標點、簡體、
空格、重複、長段無逗號、短輸出及後處理差異產生標籤；它不會自動升格或永久保留案例。下一版
應保留這些 deterministic tags 作候選訊號，但 corpus promotion 必須是明確、可稽核的動作。

既有 1.5 秒絕對轉錄時間門檻的依據、為什麼不改成轉錄時間÷音訊長度、要變更時要先拿出什麼證據，
見 `docs/decisions.md` D14。它是高相關偵測訊號，不等於對所有錯誤型態的完整定義。

`min_hallucination_audio_sec=3.0` 的歷史理由則較窄：32 段實驗中一個 2.15 秒的正常「呃……」
花 2.22 秒，為避免該假陽性而加入短音訊排除。但後續真實 log 已出現 0.26 秒音訊轉錄 18.32
秒並輸出 132 字等明顯異常，因此「3 秒以下一律不檢查」必須重驗。

**2026-09-01 已處理**（決策正本 `docs/decisions.md` D15）。依上述要求先建測試再改規則：`tests/data/short_segment_cases.json`
凍結 history log 中全部 143 筆 < 3 秒的辨識嘗試，由 Claude 逐筆標註、Harrison 未複核（產生器
`experiments/extract_short_segment_cases.py`）。這份資料上，判為可用輸出的段最慢 1.24 秒，
7 筆明顯幻覺中 6 筆 >= 1.57 秒，既有 1.5 秒門檻零誤殺、單一漏抓是 0.80 秒→1.03 秒的
`Duh.`（延遲落在正常範圍，需另一種訊號才抓得到，暫列已知限制）。因此採分級門檻而非新訊號：
`min_hallucination_audio_sec` 不再關閉偵測，改為切分「還救得回來／救不回來」——短於它的段
仍跑 RMS 正規化，但沒有第二個靜音間隙可切，重切救不了，仍偏慢就捨棄文字並保留證據。
以真實音訊重跑（`experiments/replay_short_segment_hallucination.py`）：0.29 秒子段 3.36 秒、
0.52 秒子段 3.54 秒，輸出皆與語音無關；幻覺文字跨 session 不同，延遲訊號穩定重現。

現有 fallback 在所有切分門檻用盡後，即使最後仍有子段超過 1.5 秒，也會回傳並採用最後一組
結果。下一版必須把 `fallback_succeeded` 與 `fallback_exhausted` 分開；後者保留原始音訊、
各次嘗試與可見警告，不可把「已執行 fallback」誤記成「問題已解決」。

**2026-09-01 已處理**（決策正本 D16）。兩個旗標本就分開記錄，缺的是「用盡之後怎麼辦」：仍偏慢且短於
`min_hallucination_audio_sec` 的子段不再併入輸出（`adopted=False` + `rejected=True`），
原音訊、每次嘗試與 CLI 警告照舊保留，並寫入 `hallucination-rejected` corpus label
（有標籤的 job 不受 2 GiB 容量護欄淘汰，證據不會被回收）。較長的偏慢子段仍然採用——
丟掉數十秒真實內容的代價高於留下一段可疑文字，這條界線刻意只畫在「沒有其他救法」的短段。
順帶修正 fallback 段在 `segments` 表 `processed_text` 為 NULL、log 檢視器顯示成
「30 秒音訊、文字空白」的問題。

音訊格式現況與下一步：

- 2026-10-13 起新錄音直接寫 FLAC（PCM16 無損），既有 wav 已轉檔並改指向，決策與量測見
  `docs/decisions.md` D26。前提是 2026-09-03 的三項驗證（全量 542 檔，539/539 有內容的檔 bit-exact，
  容量比 0.522，寫入失敗保留原檔，見 `src/asr_input/storage/flac_archive.py`）。
  0 frames 的錄音無法編成 FLAC，仍寫 wav。
- Opus／MP3 等有損格式只有在固定且可重現的 Whisper 解碼設定下，對真實錯誤案例做嚴格逐字
  交叉測試全部通過後才列入候選。
- 2026-07-31 前置實驗從 120 段中抽 16 段各重跑 3 次，只有一個疑難 WAV 出現兩種文字；該段
  在預設 temperature fallback 下重跑 10 次產生 7 種近似輸出，beam size 1 仍未穩定；固定
  `temperature=0` 後同一段 10 次一致。這只證明特定疑難段在 fallback 設定下不具逐字決定性，
  不代表一般 WAV 無法重現同類錯誤，也尚不足以得出任何 codec 通過結論。下一次 codec 實驗需
  擴大固定解碼條件下的穩定樣本，再比較 FLAC、Opus 與 MP3。原實驗的前 16 段全帶有硬編碼
  `known_asr_error` 標籤，只有一段同時是 fallback；下一輪不得沿用這個排序截斷取樣。
- 2026-09-03 擴大重測（`experiments/measure_determinism.py`，結果 JSON 在 gitignore 的
  `experiments/results/` 內，含逐字稿）。取樣改為**只看時長的種子分層隨機抽樣**：五個時長帶
  （<1s／1-3s／3-8s／8-20s／>=20s）各 20 段共 100 段，選取過程完全不看標籤，標籤只在事後
  報告組成。每段在兩組設定下各跑 5 次，唯一變因是 `temperature`：production 的 fallback
  階梯 `(0.0, 0.2, …, 1.0)` vs 固定 `(0.0,)`；其餘皆為 production config，音訊直接由 job
  的完整錄音 wav 依 `start_sample:end_sample` 切出。
  - 〔實測〕production 組 97/100 逐字一致，3 段不一致且全部落在 <1s 帶（該帶 20 段中
    3 段，其餘四帶 0/80），不一致的段都是 5 次跑出 5 種輸出。固定 `temperature=0` 後
    100/100 一致。這證實 2026-07-31 的方向性結論，並補上前次做不到的普遍性：**在預設
    fallback 下，不具逐字決定性的是極短音訊，不是一般音訊**。
  - 〔實測〕這也是不能只看決定性的理由：那 3 段的內容全是幻覺（沒有可用文字），固定
    `temperature=0` 只是把它們變成**穩定的**幻覺——三段的 pinned 輸出都是 config 裡的
    hotwords 被整串回吐（「詞表 詞表 詞表…」）。決定性與正確性是兩件事，不可用「輸出一致」
    當品質改善的證據。
  - 〔實測〕固定 temperature 也大幅改變轉錄耗時。production 組有 29 段的 median
    轉錄時間 >=1.5 秒，其中 **12 段在 pinned 後掉到 1.5 秒以下**（多為 <1s 音訊，
    production 端跑掉 2.8–15.2 秒，pinned 只要 0.4–0.7 秒）；反向也有 7 段由 <1.5s 變成
    >=1.5s。原因是 fallback 階梯在門檻不過時會逐一提高 temperature 重解，耗時來自重試次數。
  - 〔推測〕現行幻覺偵測用的是**絕對轉錄時間 >1.5 秒**，而上述 12 段裡有 2 段正是
    production 靠 `hallucination-rejected` 擋下來的。因此**把 temperature 固定成 0 會讓這個
    偵測訊號在部分短段失效**，幻覺反而會直接進剪貼簿。這是由 median 時間是否跨越門檻推得，
    尚未實際跑一次完整 pipeline 端到端驗證。**結論：`temperature=0` 可作為 codec／回歸實驗
    的受控條件，但不可當成 production 設定的改善提案**；若真要提，必須先補上短段幻覺的
    替代偵測訊號。
  - **限制**：樣本取自本機既有 `history.sqlite3`，不是獨立語料；只量逐字一致性，完全沒量
    正確率；時間以 5 次的 median 代表，單次仍有抖動。

Codec／fallback 回歸集應先從真實 log 的 fallback、絕對轉錄時間 >1.5 秒、極短音訊異常、
嚴重重複／輸出長度異常與已知問題挑選，再依序驗證：(1) production 設定重跑時是否重現同類
錯誤；(2) 單純重試、固定 temperature、RMS 正規化與重切各自是否改善；(3) FLAC／Opus／MP3
是否改變逐字結果、錯誤重現率或 intervention 成功率。每次只改一個因素；RMS 已達 target 時
再次轉錄屬「單純重試」對照，不可記成 RMS 正規化成功。

建議分期：

1. 收斂 log schema、故障安全寫入、2 GiB 容量統計及可供分析工具讀取的穩定資料介面。
2. 依真實 log 建立高 recall 的候選集，優先降低漏掉真正錯誤的 false negative，容許初篩有較多
   false positive；以多來源 AI 裁決為主，人耳抽樣校驗（2026-10-12 改，原寫「由人工複核」）。
   人工抽樣超過三段時應使用批次 viewer／審核佇列，不以逐檔手工作業作長期流程。
3. 將確認後的代表性錯誤與少量正常對照升格為獨立、凍結的回歸集；rotating log 受 2 GiB
   限制照常回收，不靠「永遠不要刪特定 live log」維持測試資料。再依實際分析結果決定 retention
   標籤與淘汰策略。
4. 從多次人工修正提出替換字／完整詞組候選；使用者確認後才寫入替換規則。短詞全域替換
   必須先排除同音異義風險，有歧義時只允許完整詞組，且需做整句回歸。hotwords 是獨立功能，
   不從修正紀錄自動產生或修改。
5. 最後才做完整歷史 viewer：搜尋、播放、raw/processed/final、從任意紀錄複製與修正。D 線
   只先提供最近 5 筆的 Tray 巢狀選單作多 job 安全網，不另做「複製上一筆」快捷鍵，也不提前
   擴張成大型 Web UI。

不靠人工標註的離群偵測〔建議〕：對每段算特徵（轉錄秒數、音訊長度、每秒字數、avg logprob、
no_speech_prob、壓縮比、重複率等），用 kNN 距離、isolation forest 這類快速方法挑離群段，
取代手標或「3 秒」這類人工定的門檻。主題是 Harrison 2026-10-13 提的：
> 「實際上或許，像是說如果安排的第三階段做完（喔對，你檔名不可以只標階段，會重名， stage2 這個 md 需要改名一下，差異化），的話，或許可以用比較可用的方式嗎？像是找一些指標去 knn 或 k mean 之類的？舉例啦，就是比較快的分析模型？或印象有些離群的數據分析辨識方式？就不用人工標這種三秒之類的？但要快的之類的。嗯，好主題，看要不要進待辦。」

排在錯誤掃描之後，依據：特徵來自同一批掃描，也能當 D15 那 143 筆助手標籤的獨立交叉檢查。
離群不等於錯誤，挑出來的仍要經 AI 主裁與人耳抽樣；絕對轉錄秒數是特徵之一，不是被取代（D14）。
2026-10-13 夜間任務做了第一輪〔實測〕（`experiments/outlier_detection.py`，沒有 avg logprob／no_speech_prob，DB 沒存）：
前 5% 離群段落在錯誤掃描候選的比例是全庫的約 6 倍，另外抓到掃描漏掉的 11 段 <1.5 秒、純英文的短輸出；
其餘沒被候選的離群段多半只是標點比例高的極短句，是不是錯誤待 AI 主裁判斷。細節見 `docs/nightly/2026-10-13_紀錄原則與階段3/report.md`。
D15 那 143 筆的交叉檢查還沒做。
<1.5 秒、純英文的輸出不另寫成錯誤掃描的規則，留在離群偵測這條線處理〔Harrison 2026-10-14〕：
> 「我們暫時不加規則化的錯誤掃描，你可以說看到一些行為之類的，但是那個應該會安排在類似KNN的系列裡面」

雲端轉錄當「第二聽者」，用來產生幻覺標籤〔實測 2026-10-20〕：同一段音訊送 OpenRouter 的
AssemblyAI（`assemblyai/universal-3-6-pro`，ZDR），算本機輸出和雲端輸出的分歧（OpenCC s2t、去標點與贅詞後，
編輯距離÷較長那邊的字數）。重現：`experiments/second_listener.py --model assemblyai/universal-3-6-pro`，
結果在 `experiments/results/second_listener/`。
- 已知幻覺 18 段（D15 助手標的 6 段＋被 1.5 秒門檻擋下的 12 段）有 17 段分歧 ≥ 0.5；正常短段固定抽 19 段，
  只有 1 段 ≥ 0.5（兩邊聽成不同的詞，哪邊對未查）。44 段 161 秒，US$0.013
- 沒被標出的 1 段是門檻擋下、但雲端聽到同一個英文詞的段，比較像門檻誤殺而不是幻覺〔推測〕。
  依據：兩個不同引擎獨立聽出同一個詞；沒有人耳確認
- 限制：樣本小；幻覺標籤是助手判讀或規則擋下的，Harrison 沒複核。雲端在近乎靜音時也會吐出單一英文字，
  所以雲端文字只能當「有分歧」的訊號，不能直接當答案。7 段 gold 的答案多半就是 production 原文，雲端保留
  贅詞與重複字會被扣分，那組的錯誤率不能用來比誰準
- 選 AssemblyAI 的依據：同一段（Harrison 在 marks.json 寫了逐字稿的 9.5 秒段）試了 6 個 ZDR 轉錄模型，
  它的 CER 2.6%，本機三個來源都是 5.1%，Chirp 3 5.1%、Scribe v2 與 Deepgram nova-3 15.4%；
  Deepgram 不給 `language=zh` 會回空白，Parakeet 不支援中文回空白，Voxtral mini 沒有 ZDR endpoint。
  只有一段，不足以說它整體比本機準（`scripts/compare_transcribers.py`）。
  OpenRouter 上 26 個轉錄模型逐一的測試結果與沒測／沒選的理由，見
  `docs/nightly/2026-10-20_幻覺標籤/progress.md` 的模型表（沒有 ZDR 的 7 個沒送）
- 那 7 段 gold 有 5 段是拿 Harrison 標「可用」的 production 原文當答案，違反 `docs/asr-benchmark-proposal.md`
  §3.1「不以任何單一候選輸出直接當答案」，只能當粗略對照
- 雲端引擎接進 tray／CLI 的落差〔實測 2026-10-20〕：延遲類的幻覺偵測與 fallback 都有用
  `transcription_latency_is_quality_signal` 擋掉，雲端不會套到；但 `PunctuationNormalizer` 的
  「CJK 字 空格 CJK 字 → 逗號」是針對 Whisper 把逗號輸出成空格的規則，對雲端照樣套用。AssemblyAI 會在詞中間
  斷空格、Chirp 3 每個字之間都有空格，套上去會變成「重，疊」「理，論，上」。上面的實驗沒經過 pipeline，不受影響；
  `asr.engine: openrouter` 預設停用，目前也沒有人在用
- Qwen3-ASR 當第二聽者，同樣 44 段的判定跟 AssemblyAI 逐段一致（幻覺 17/18、正常 1/19）〔實測 2026-10-20〕。
  44 段裡 32 段用 preannotation 已有的本機 Qwen 輸出，其餘 12 段送雲端 qwen3-asr（同模型）
- 歷史短段掃描〔實測 2026-10-20〕：被採用的 < 3 秒段扣掉上面 44 段共 747 段，逐步 50 → 200 → 747 段送 Qwen，
  分歧 ≥ 0.5 的再送 AssemblyAI 確認（另抽沒標出的當對照）。722 段有結果，102 段被 Qwen 標出，90 段 AssemblyAI
  也 ≥ 0.5；40 段對照兩邊都 < 0.5。雲端合計約 US$0.022。重現：`experiments/scan_short_segments.py`，
  結果在 `experiments/results/scan_short/`；逐步的數字與判讀見 `docs/nightly/2026-10-20_幻覺標籤/progress.md`
  - 看得出的類型：1 秒左右輸出英文短句或感嘆詞、hotwords 重複輸出、同字重複、極短段出長句、同音錯字〔推測〕。
    依據：只讀文字，沒有人耳
- 這 90 段當正例、兩聽者都 < 0.5 的 620 段當負例，比較離群分數〔實測 2026-10-20〕
  （`experiments/outlier_vs_listener.py --limit 747`，特徵沿用 `outlier_detection.py`）：
  kNN 平均距離 AUC 0.871、isolation forest 0.852；取前 90 段時 kNN 距離抓到 58 段、只看音訊最短抓到 41 段。
  監督式 kNN（留一）0.79，沒有比非監督好。特徵不看音訊，同音錯字抓不到〔推測〕
- AI 評審（`scripts/api_judge.py`，gemini-3.8-flash）不適合單獨當確認：跟 Harrison 的 8 段標記一致 5 段，
  還在 5 個評語裡指出不存在的「時間戳」〔實測 2026-10-20〕，所以確認改用第二個獨立聽者
- FW 自己的信心值也分得開〔實測 2026-10-20〕（`experiments/fw_confidence.py --limit 747`，用 config.yaml 設定重跑 FW）：
  逾時重送後的 730 段（錯 91），avg_logprob 最低的前 91 段抓到 56 段（同一組上 kNN 距離 58），AUC 0.876；temperature > 0 的 97 段裡 59 段是錯。
  no_speech_prob 全為 0，沒用。這些值 tray 本來就會算、目前沒存
- 標籤的把握、錯 91 段的失效類型與各型被哪個訊號抓到、工具清點、推測的後續規劃與待討論點子，見 [`docs/error-labels-plan.md`](error-labels-plan.md)（2026-10-20）。重點：兩個訊號互補，各取前 91 段的聯集抓到 72；乾淨標籤只代表沒有大錯，0.2–0.5 那 74 段裡 64 段有詞不同〔實測〕
- 同一份文件第 7–9 節（2026-10-20）：FW 同設定重跑，錯的段 34%（31／91）文字會變、乾淨段 2.7%（17／639），自我一致性可當訊號；標籤門檻 0.4–0.5 穩定（8 段不同），0.6 時錯從 91 降到 73；凍結前的驗證（聽者重現性、第三聽者、人耳盲聽抽樣）通過標準已先寫好，還沒跑〔實測〕
- 特徵蒐集（2026-10-20，`docs/nightly/2026-10-20_特徵蒐集/report.md`）〔實測〕：tray 開始存解碼摘要與低成本音訊特徵（重開後生效）；
  解碼摘要的邏輯迴歸前 91 抓到 60（avg_logprob 單一 56），再加音節估計強錯 AUC 0.905→0.953，其他音訊特徵沒幫助。
  聽者重現性 20／20、第三聽者強錯 20／20 乾淨 0／20，兩條都過；人耳盲聽 2026-10-22 改由音訊裁判做〔實測〕：強錯 FW 錯 37/39、乾淨 627 段整段錯 1 段，9.3 通過；剩答案未定 27 段的改層級與層級門檻（比例 0.5 或絕對 ≥2 字，待決定）。
  評測加寬鬆 CER（同日再加步驟式 CER 欄，用 9.8 的正規化，乾淨段跟寬鬆只差 0–1.5 點）〔實測〕，tray 加 6 個台灣標準字形（D27）。待決定：`word_timestamps` 開不開（字詞機率有用，但會改輸出）
- 〔建議〕下一步：
  - tray 把 avg_logprob、temperature 存進 history.sqlite3：2026-10-20 已做（上一條）；跟 kNN 距離合起來〔實測 2026-10-20〕：AUC 0.917／0.878 → 排名平均 0.929，但前 45 抓到的沒有變多（兩者重疊 19 段）；kNN 拿掉轉錄耗時後 AUC 只剩 0.734，主要靠的是 D14 已在看的延遲，見 `docs/nightly/2026-10-20_正規化/report.md`「補 6」
  - 這 90 段＋620 段可以當凍結錯誤集，之後改 D14 門檻或加 kNN 檢查時拿來比；要不要凍結、放哪裡，等 Harrison 決定
  - 兩聽者彼此也不同的段（9.2 定稿是 27 段）：2026-10-20 送了第三聽者並做文字診斷（[`error-labels-plan.md`](error-labels-plan.md) 9.6，`experiments/three_way_diagnosis.py`）〔實測〕：19 段可升強錯、6 段跨文字要靠耳朵、2 段未定；邊界（錯）18 段裡 14 段三家同答案。同日再加 AI 判語意（9.7）〔實測〕：對照題 50／50 答對；強錯 45 段裡 25 段意思不同、乾淨 631 段沒有意思不同、62 段差一點。改不改層級待 Harrison 看網頁後決定；「只差寫法」（原「無傷差」）2026-10-22 定名「等價」，程式已改
  - 多來源逐字比對的正規化（[`error-labels-plan.md`](error-labels-plan.md) 9.8）〔實測 2026-10-20〕：`eval/normalize.py` 七步各自可開關、`eval/consensus.py` 吃任意 N 個來源；E1／E2／E3 誤合併都是 0，真實只差寫法 187 對收回 150。新正規化加 F3 重算層級改變 35 段（只統計，凍結不改），但 F3 跟 QW 原文一致率高、不像獨立聽者，N 來源規則要先處理同族來源〔建議〕；`consensus.tier` 已加「同族一票」「聽者全空另標」兩個預設關的參數，族由 `consensus.families` 用資料算（9.8）。不到 1 秒的段：音訊特徵只能安全排除 ≤ 0.32 秒的 8 段；但這類段被 D15 捨棄前每段先花 6–8 秒，〔建議〕在辨識端直接捨棄或跳過 RMS 重試（9.8，待 Harrison 決定）。輸出端語助詞開關只有呃、嗯有根據〔建議〕，已做成預設關的 `processing.drop_hesitations`（補 9），要不要打開待 Harrison 決定
  - 短段併段與語助詞（2026-10-21，`docs/nightly/2026-10-21_短段併段與語助詞/report.md`）〔實測〕：<1 秒段跟相鄰段一起辨識（CPU 85 例），只有 FW 吐字的大量幻覺 3 例消失、一致內容 46／47 保留，1–3 秒段（340 例）一致內容 319／321 保留、重複迴圈 2 例併段後消失（其餘一致內容換字 20%、好壞各半）；弄壞相鄰段幾乎都是鄰段也短的情況（併進 ≥3 秒鄰段的 330 例只有 1 例）；只在短段前後多切停頓、不併段沒有這個效果，還多出重複迴圈（<1 秒 85 例，4 例；改 0.2 秒則換成另 2 段冒迴圈），1–3 秒段（340 例）加留白不掉內容，但 15% 換一兩個字、好壞各半，留白改 0.2 秒仍換 45 例（邊界一動就換，比較 VAD 參數不能用「字變了」當證據）；照 production 計時估，併段讓約一成錄音按停止後多等約 0.3 秒、GPU 總量減少；2026-09-01 後最嚴重的單次幻覺都是 <3 秒、不偏慢的重複迴圈，D15／D16 放行，候選規則（迴圈多 ≥10 字）在 <3 秒層級擋到強錯 5、乾淨 0；FW 的語助詞 97.5% 在 Qwen 同位置也有字（同字 73.8%），但嗎／嘛約 171 處是問句判斷不同；Qwen 同位置沒字的 63 個字機率低、字長短，能量與基頻分不出差別，不像幻覺；Qwen 多寫的呃落在 FW 把右邊字拉長的位置（74%，對照 9%），是呃還是停頓分不出；<1 秒段拿掉 hotwords 熱詞回吐消失、但改吐字幕套話，1–3 秒段拿掉熱詞迴圈消失，但熱詞真的被說到的 1–3 秒片段約三成寫不出熱詞（8／29，多半是同音別字）（從長段切出 31 段）；<3 秒段「FW 比所有聽者都長」的強錯 31 段，現行離線訊號已標到 19（多半是轉錄偏慢），`cps-high` 拿掉 2 秒下限只多 1 段，沒標到的多是字數相近的聽錯。〔建議〕tray 短段重複檢查、VAD 併段規則、比對保留「嗎」，待 Harrison 決定（`TODO.md` 階段 3 第 12 項）。收工後重審（同資料夾 `followup.md`，以它為準）〔實測〕：<1 秒段超過 6 字的輸出在 2026-09-01（D15／D16）後 0 段，併段要解決的問題已不再出現，改〔建議〕不做併段；字數上限（超過 6 字不輸出）在同一批資料上的多吐字合計跟併段一樣；09-01 後 <3 秒的迴圈 4 段，壓縮比 >1.5 能抓到全部歷史的迴圈 9／9、其他 762 段只誤標 3；短段不給 hotwords 撤回（09-01 後短段沒有熱詞回吐）；層級指標（0.5 比例、正規化摺疊重複）另開主題改進（`TODO.md` 階段 3 第 12–16 項）
  - 逐字加逗號與熱詞回吐（2026-10-23，`TODO.md` 階段 3 第 17 項）〔實測〕：密集段的逗號改寫法（D28）；`prompt-echo` 改看熱詞佔比，全部 4729 段報 9 段、全是回吐，其中 09-01 後 2 段、轉錄都 <1.5 秒——上一條「09-01 後短段沒有熱詞回吐」是用舊規則（≥2 種不同熱詞）查的，漏掉單一熱詞重複；tray 改成捨棄這種段（D29）。短段的後續（VAD 避免過短、沒語意的段捨棄或不送辨識）在 `TODO.md` 階段 3 第 18 項

延後點子：Profile、應用程式感知、選取文字語音修改、信心詞高亮、OpenCC 差異標示、浮動
狀態／波形、多語言切換與輸出前預覽編輯。競品研究在具體 UI 決策前按題目進行，不另立泛用
研究專案。

#### D/E/F 後續交接清單

以下項目已刻意延後或切到其他路線；後續任務應直接以本清單與上文規格為準，不從舊對話重新
猜測需求：

- **留在 D 線本輪收尾**：實作 `manual`／`autostart` 啟動模式；終端與桌面捷徑一般啟動預載
  Whisper，lazy 只由未來 Windows autostart 明確指定；~~記錄每次模型載入精確耗時~~（2026-09-01
  完成：啟動橫幅時間戳、`import torch`／VAD／可錄音就緒／Whisper 載入各自計時）；完成接近
  15×15 的滿版主圓、同色系麥克風動態、大型中央符號、queue 點、白圈／警告／錯誤獨立疊加與
  所有狀態組合測試；
  再做多 job FIFO、麥克風靜音／拔除與異常關閉復原的受控 Windows 驗收。
- **E 線資料／實驗後續**：先用真實大量 log 建立高 recall 錯誤候選與少量正常對照，再進行
  AI 主裁與人耳抽樣，升格並凍結 engine-specific、cross-model 與 capture/VAD corpus。不得只靠
  AI 想像錯誤類型，也不得把 >1.5 秒高相關 heuristic 誤寫成錯誤的完整定義。
- **E 線 codec／容量後續**：2026-10-13 已切換為 FLAC（D26；容量比 0.522，同一個 2 GiB 護欄約
  18.6 小時提高到約 35.7 小時）。Opus／MP3 必須通過固定解碼設定下的真實錯誤案例逐字交叉測試。queue 容量上限、
  接近上限警告與更細 retention 淘汰順序，待 codec 與實際容量資料一起決定；不得靜默刪除工作。
- **E 線修正／介面後續**：從已確認案例提出替換字或完整詞組，使用者確認後才寫規則並做整句
  回歸；不從修正紀錄自動修改 hotwords。待審超過三段時建立批次審核介面；完整歷史 viewer、
  任意紀錄複製、播放、raw／processed／final 與修正功能最後才做，Tray 近期結果維持輕量安全網。
- **F 線發布後續**：~~真正建立 Windows 開機自動啟動項目並傳入 `autostart` lazy 模式~~
  （2026-09-01 完成：`create_desktop_shortcut.ps1 -Autostart` 於「啟動」資料夾建立捷徑，
  經 `start_tray.vbs /autostart` 傳入 lazy 模式；桌面捷徑不帶參數仍為 `manual` 預載）；處理乾淨
  Windows 安裝、打包、模型下載／快取、升級保留設定、公開版 logging 預設與發布／開發設定。
  使用者主動開啟的桌面捷徑仍屬 `manual` 預載，不得因它同樣是無視窗啟動而誤判為 autostart。

### F — 發布工程

狀態：規格 `needs-decision`／執行 `deferred`，確定公開或給其他人使用時啟動。

範圍：LICENSE、版本統一、CI、乾淨 Windows 安裝 smoke test、Windows/NVIDIA/CUDA 相容性
檢查、首次模型下載與失敗重試、portable onedir、升級時保留使用者設定、發布/開發設定分離。

對外介紹只由 `README.md` 負責。原本的 `docs/index.html`（停在 2026-06-18，預設引擎仍寫 Qwen）與落差清單
`docs/index-html-gaps.md` 已於 2026-12-12 刪除：沒開 GitHub Pages、README 沒連到它〔實測 2026-12-12〕，
助手建議刪除、改由 README 介紹，Harrison 回「刪」〔Harrison 2026-12-12〕。要找原檔用 `git log -- docs/index.html`。

公開版仍以 faster-whisper 為預設；Qwen 與預設停用的 OpenRouter adapter 是否納入正式安裝，
發布前依實際 import/打包稽核決定，或以額外 dependency group 隔離。模型快取、
設定與 log 必須使用穩定的使用者資料目錄，不依賴目前工作目錄；發布版預設關閉音訊 log，
診斷模式與開發版才保留完整資料。是否移除其他依賴，以實際 import/打包稽核結果決定。

### G — macOS 支援

狀態：規格 `spec-ready`／執行 `in-progress`。Phase 0 已完成（2026-09-03），
Phase 1 起待取得機器。

Phase 0 已落地：`pyproject.toml` 的 torch／torchaudio CUDA index 加上
`sys_platform != 'darwin'` marker（A1）；新增 `src/asr_input/platform/`，內含剪貼簿後端
（A3，macOS 走 `pbcopy` 並以 stdin 餵入）與 device／compute_type 解析（A2，config 明確
指定優先，未指定才偵測）；另新增 `src/asr_input/paths.py`，把 history／session log 的
相對路徑改以套件位置解析——這是為 LaunchAgent 不保證 cwd 做的**預防性**修正，Windows 兩條
啟動路徑本來就有設好 cwd。未碰 `tray.py`（A4／A5 屬 Phase 3）。

規格正本：[`docs/macos-port-plan.md`](macos-port-plan.md)——障礙清單、解法路線、分階段
順序與待實測的未知數都在該文件，此處不複製。

決策：採單一 repo + 平台抽象層，不拆成 Windows／macOS 兩個 repo。理由是平台相依只有
少數幾處，而共用的 pipeline 才是持續在改的部分。

跨線依賴：
- G-Phase 2（幻覺門檻的裝置校準）與 B 線的解碼決定性實驗都會動
  `streaming.py` 的品質判斷路徑，兩者需協調先後。
  該階段做的是「在該裝置上重量基準、把絕對秒門檻移進 device profile」，
  **不是改用 transcribe/audio ratio**——後者為本線上方明文禁止的做法。
- G-Phase 4（打包）與 F 線範圍重疊，啟動前先確認邊界。
- G-Phase 3 會動 `tray.py`，與 D 線衝突，不可同時進行。

### H — 來源家族

狀態：規格 `exploration`／執行 `in-progress`。2026-10-22 開線，Harrison 的原話與開線起因見規格檔開頭。

要做的是：用錯誤的相關性判斷哪些來源（ASR 聽者、音訊裁判、文字裁判）不是獨立的一票，產出兩兩距離、分群樹與族對照表。
輸入只要「每個項目、每個來源的輸出」，不依賴 ASR，所以做成獨立模組。現行的 `consensus.families()` 是用原文完全相同率加一條門檻，
〔推測〕會把「都準」誤當成「同族」，依據與方法草案見規格檔。

規格正本：[`docs/source-families-plan.md`](source-families-plan.md)。近期要討論的事集中在 `TODO.md`「H 來源家族」。

進度：2026-12-05 完成第 1 項〔實測〕：新增 `src/asr_input/eval/families.py`（排除兩方皆正確的段、支援留一法與外部參考、UPGMA 分群樹與 bootstrap CI）與 `experiments/source_families_trial.py`。在現有 ASR 五來源（`fw, fr, qw, aa, f3`）以外部音訊裁判 `om_cloud` 為參考時，`fw–fr` 距離 0.218（CI [0.166, 0.276]）、`qw–f3` 距離 0.413（CI [0.277, 0.574], `kappa=0.894`），顯著小於異廠錨點 `aa–fw`（0.940）與 `aa–qw`（0.786），穩定分出 `fw+fr | qw+f3 | aa` 三族；詳細統計與音訊裁判跨來源覆蓋限制見 `docs/source-families-plan.md` 第 8 節。新的獨立來源方面，〔實測 2026-10-22〕本機 llama.cpp 的 llama-server 跑 Gemma 4 E4B 可以吃音訊（LM Studio 的 API 不收），
下一步是用 2026-10-22 的音訊裁判開發集比它跟雲端模型，Harrison 在場時做、不排自動任務（`TODO.md`「H 來源家族」第 5、7 項）

跨線依賴：
- E 線層級（`TODO.md` 階段 3 第 15 項）的投票規則要用族對照表；層級指標本身怎麼改，仍在第 15 項討論
- A 線 gold 走多來源 AI 主裁，同樣要知道哪些來源同族
- 本線的參考答案目前只能用共識（有循環，規格檔第 4 節用留一法處理）；A 線有 gold 後可改用 gold 驗證

## 平行開發邊界

建議本任務負責 A → B/C；另一個獨立 worktree 可負責 D/E 的規格與限界實作。

為避免衝突：

- 路線圖核准後先凍結；平行任務不各自改 `docs/roadmap.md`、`TODO.md`、
  `CHANGELOG.md`，由整合方最後統一更新。
- A 僅修改 `src/asr_input/eval/`、`scripts/run_benchmark.py`、benchmark 規格與結果
  （提案原寫 `experiments/benchmark/`，實作改放 `src/` 以便納入 pytest）。
- B 主要修改 `src/asr_input/asr/` 與 ASR config；C 主要修改 `src/asr_input/audio/`。
- D 可修改 `tray.py`、啟動腳本與 lifecycle tests。
- E 第一階段只修改 log schema、viewer 與獨立 UI，不改 tray 選單；需要 tray 入口時留到
  整合階段。
- `config.yaml`、`pyproject.toml`、`tray.py`、`TODO.md`、`CHANGELOG.md` 是共享熱點，
  平行分支先不共同修改，或事先指定唯一 owner。

建議各線使用獨立 branch/worktree、小型 commit 與行為測試；先整合 A 的 schema，再整合
C/B，D/E 可獨立審查後合併。
