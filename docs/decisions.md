# 設計決策

本專案已做過的設計決策正本。CLAUDE.md 只列日常會碰到的與專案核心的幾條，並指向這裡。
標籤與引用原文的規則見 CLAUDE.md「來源追溯」；工作規則（流程、分支、文件分工）的來源不在這裡，見 `docs/rule-sources.md`。

每條的寫法：
- **決定**：現在的做法
- **依據**：每一點標出怎麼知道的。`〔實測〕` 附腳本或結果檔；`experiments/results/` 與 `data/logs/` 在 gitignore 內
  （含 Harrison 的語音與逐字稿），clone 下來看不到，腳本在 repo 內可以重跑
- **前提與重議條件**：只有在特定條件下成立、或已知拿出什麼證據就該重新討論的才寫
- **來源**：commit、相關文件。Harrison 的原話寫在 `〔Harrison 日期〕` 標記旁

2026-10-13 從 CLAUDE.md「已確立的設計決策」整段改寫而來：補上每條的來源與 Harrison 原話，
拿掉「不要重做」「勿重提」這類命令式寫法，改成寫出理由與重議條件，讓讀者依理由與日期自己判斷還成不成立。
原本條目的來源由兩個子代理掃 Claude 與 Codex 對話紀錄、主代理逐處重讀原句查出（2026-10-12〜13，
過程見 `docs/worklog-2026-10-record-principles.md`「段 2a」）。編號沿用該次追溯的 D1–D25，D26 起是之後新增的。

## ASR 引擎與模型評測

### D1 預設引擎是 faster-whisper large-v3-turbo

- **決定**：預設 faster-whisper large-v3-turbo（下稱 FW）。Qwen3-ASR 1.7B 保留為可選的研究引擎，0.6B 不採用
- **依據**：
  - 最早選 FW 當預設的理由〔原則實行前來源遺失〕
  - 2026-08-18 重新比較三者是 Harrison 要求的〔Harrison 2026-08-18〕：
    「然後 qwen 模型的，我有點忘記當時為什麼不用這模型了，除了簡體字以外有其他原因嗎？」……
    「嗯，也可以放 0.6 的試試看，啊要算資源比較，時間延遲和顯存之類的，然後三者競爭一下，交叉比較看相關數據的分析，以及文本輸出的比較等等」
  - 〔實測〕2026-08-18 同五段音訊、warm cache：FW／Qwen 0.6B／Qwen 1.7B 平均 RTF 約 0.031／0.139／0.145，
    GPU 增量約 2.4／2.3／4.6 GiB。1.7B 在部分中文實詞上明顯較好，但中英混合專名仍輸 FW，且較慢、較吃顯存、
    保留較多贅詞。原始輸出 `experiments/results/qwen_size_benchmark_20260818_003516.json`
  - 「0.6B 不採用、1.7B 保留」是助手依上面數字下的結論，Harrison 沒有另外表態
- **前提與重議條件**：只比了五段。A 線 benchmark（`docs/asr-benchmark-proposal.md`）有凍結的 gold 後，以那份結果為準
- **來源**：`a0068d5`（2026-08-18）

### D2 OpenRouter 雲端 adapter 建好、預設停用

- **決定**：adapter 已建好但預設停用。key 只讀 `OPENROUTER_API_KEY` 或 Windows Credential Manager，不接受 config 明文；
  預設要求 ZDR（零資料保留），保留最近一次 usage／cost。用途是快速篩選雲端 STT，結果不代表同名本地模型的品質
- **依據**：
  - 建好先不啟用是 Harrison 說的〔Harrison 2026-08-18〕：
    「你幫我將 openrouter 的建設建好，我可能晚點再啟用這功能，暫時你先做好可能先放著」
  - key 的讀法與預設 ZDR 是助手的設計〔推測〕依據：repo 公開，key 寫進 config 容易被 commit；音訊是 Harrison 本人的語音
- **前提與重議條件**：要送音訊到雲端，先問 Harrison（`TODO.md` 階段 3 第 7 項「第三方來源」）
- **來源**：`a0068d5`（2026-08-18）、`src/asr_input/asr/openrouter.py`

### D3 不採用 whisper-turbo zh-TW 微調模型

- **決定**：不採用 `JacobLinCool/whisper-large-v3-turbo-common_voice_19_0-zh-TW`
- **依據**：
  - 〔實測〕走 transformers pipeline（`chunk_length_s=30`）。輸出原生繁體與全形標點，raw 輸出贏 baseline；
    但有大量單字重複、專有名詞錯更多、句界漏併
  - 〔實測〕2026-06-29 用切好的短段重測：約 10–16 秒的短句品質與 baseline 相當，明顯弱點只有易掉句末標點；
    但單段 27.7 秒（短於 30 秒，不觸發分塊）也會塌成同一字重複數百次，所以重複退化不只是分塊造成，
    先前「與分塊有關」的假設只對一半
  - 淘汰理由是「相對 baseline 沒有增益，又有崩潰風險」，不是模型本身品質差。baseline（FW＋VAD＋短 prompt＋後處理）較穩，
    因此不為它做 CT2 轉檔或另建 VAD 路徑
  - 結論由助手下；Harrison 2026-06-29 結束那輪評測的原話見 D12
- **前提與重議條件**：只要不出現同一字重複這類崩潰，短句品質與 baseline 相當；有新版本或新的微調模型時可以用同一套腳本重測
- **來源**：`experiments/test_hf_whisper_zhtw.py`、`experiments/run_4a_segments.py`，輸出 `experiments/results/whisper_zhtw_segments_2026-06-29.json`

### D7 不採用 Fun-ASR-Nano

- **決定**：可以跑，但相對 baseline 沒有增益，不採用
- **依據**：
  - 〔實測〕2026-06-25 以為是 funasr 版本卡關，2026-06-29 查明是誤判：Fun-ASR-Nano 是 LLM-ASR（SenseVoice encoder＋
    Qwen3-0.6B），HF 模型快照沒有 `model.py`，通用 `pip install funasr`（1.3.14，符合官方要求的 `>=1.3.0`）的 AutoModel
    找不到 `FunASRNano` 類別，退回 CTC 路徑硬載 `model.pt`，輸出單字重複的垃圾。過程中印的 `miss key ctc_decoder.*`
    警告與問題無關（正常能跑的版本也會印，LLM-ASR 不用 CTC head）
  - 〔實測〕修法：clone `github.com/FunAudioLLM/Fun-ASR`，在 `.venv-funasr` 用 `AutoModel(..., remote_code="<repo>/model.py")`。
    修好後輸出乾淨，短句辨識最準，RTF 約 0.23；限制是原生簡體、需要 OpenCC，`language`／`hotword` 引導繁體不穩定（見 D11）
  - 不採用的結論由助手下，Harrison 2026-06-29 的原話見 D12
- **來源**：`5a3f741`（2026-06-25，誤判版）、`6deef38`（2026-06-29）；腳本 `experiments/test_funasr_nano_v2.py`、`experiments/probe_funasr_scaffold.py`

### D12 2026-06-29 那輪四引擎評測：FW 維持預設

- **決定**：2026-06-29 那輪比較 FW、whisper-zh-TW（D3）、Qwen3-ASR、Fun-ASR-Nano（D7），FW 維持預設，那輪告一段落。
  之後 2026-08-18 Harrison 又要求重比 Qwen 兩種大小（D1），所以這條不代表模型比較從此不再做
- **依據**：
  - 告一段落是 Harrison 定的〔Harrison 2026-06-29〕：
    「如果說以目前的結果來看，好像是 FW 的效果是最好的，所以我們測試的部分就到這邊到一個段落，然後你把需要知道跟之後有可能會拿出來做的東西都稍微有記錄，讓之後可以查得到，作為之後需要時可用的上下文資訊。」
  - 〔實測〕助手讀各引擎原始輸出的判讀（只限那幾段）：FW 原生繁體、會自動清掉講者的贅字與重複、英文詞最準、從沒崩潰。
    其他候選只有小贏：Qwen 與 Fun-ASR 人名列舉較常用頓號、逐字忠實（保留語助詞與單位）；但語音輸入要的是乾淨可用的文字，
    逐字忠實在這裡反而是缺點。whisper-zh-TW 因崩潰風險出局
- **前提與重議條件**：判讀只看了那幾段原文，沒有字準確度指標。A 線 benchmark 有 gold 後，以那份結果為準
- **來源**：`6deef38`（2026-06-29）；原始輸出 `experiments/results/*2026-06-29*`

## 繁體與標點的引導

### D4 Whisper initial_prompt 能引導繁體與標點

- **決定**：FW 用短的繁體句加全形標點當 `initial_prompt`（`繁體中文，台灣用語。`）
- **依據**：
  - 〔實測〕這個 prompt 讓輸出原生 0% 簡體、帶標點。prompt 的字體決定輸出字體、prompt 的標點決定輸出標點，兩者獨立。
    腳本 `experiments/experiment_whisper_prompt.py`。這跟 Qwen 的 `context` 行為相反（見 D10）
  - 用短句風格是 Harrison 定的〔Harrison 2026-06-16〕：「那就先定短句風格的提示好了。」「那就整合進去」
- **管不到的部分**〔實測〕：`initial_prompt` 只影響字體與標點，不影響英文詞是否保留，也修不了聲學辨識錯誤
  （例：「時好時壞」辨識成「死好死壞」，換 prompt 也一樣）；要修特定詞改用 `hotwords`（D8）。
  `language` 設 `zh` 與 `auto` 對中英夾雜的輸出幾乎沒差，維持 `zh`。腳本 `experiments/experiment_mixed_lang.py`。
  這段結論原本只記在 repo 外的記憶檔，2026-10-20 搬進來時沒有重跑
- **來源**：`experiments/experiment_whisper_prompt.py`、`experiments/experiment_mixed_lang.py`

### D5 標點全形化靠後處理，不靠 prompt

- **決定**：短 prompt＋`PunctuationNormalizer` 後處理（看前後字元判斷中英文語境）
- **依據**：
  - 〔實測〕三輪實驗（v1–v3）試了 15 種以上的 prompt、hotwords、suppress_tokens：長 prompt 能提高全形率，但引入亂碼與幻覺；
    hotwords 對多 token 的標點無效；suppress 半形逗號後會被句號取代。結果 `experiments/results/experiment_punct_v2.json`、
    `experiment_punct_v3.json`、`experiment_viewer.html`
  - 做後處理轉換器是 Harrison 同意的〔Harrison 2026-06-17〕：
    「好了解，所以目前其實我們的實驗結果可以歸納成應該要使用基本的「繁體中文，台灣用語。」或是可能「繁體中文，台灣用語，使用全形標點符號。」這樣的之類的效果是最好的嗎？ hotwords 跟 suppress 效果不顯著所以先不加？」
    「好的，那就幫我做這個標點辨識的轉換器喔，你說跟OpenCC還有臺灣詞表同層級,它有運作的先後順序嗎?還是說它其實是一起執行的?」
- **前提與重議條件**：結論限於 prompt、hotwords、suppress 這三類輸入端控制；逗號遺漏的研究見 D24
- **來源**：`6a6924b`、`5f4e1ac`（2026-06-17）；腳本 `experiments/experiment_punctuation.py`、`experiment_punctuation_v2.py`、`experiment_punctuation_v3.py`

### D6 繁中轉換只轉字形，台灣詞彙本地化另設選項、預設關閉

- **決定**：
  - 模型輸出簡體時，預設只經 OpenCC `s2t` 做字形轉換，保留實際說出的地區詞彙
  - `接口→介面`、`支持→支援`、`設備→裝置` 這類語體本地化與 `data/tw_dict.yaml`，改成 `processing.localize_tw_terms` 選項，預設關閉
  - OpenCC 智慧偵測保留：白名單排除「台」等台灣常用異體，其他情況有簡體字才觸發轉換
  - 模型層的繁體 prompt（D4）只是輔助
- **依據**：
  - 只轉字形的方向是 Harrison 提的，理由是他講的就是台灣用語〔Harrison 2026-08-17〕；隔天補充詞換了讀音也不同：
    「但是因為我講的是臺灣的用語，只不過有可能模型會輸出簡體字，沒有必要轉詞，所以應該嘗試只轉文字看看之類的」「是可以跑起來再看」
    隔天〔Harrison 2026-08-18〕：「因為前面 nemotron 測試好像是將 utf 字元簡換繁之類的，而不是用詞轉換的好像更合理一點之類的，畢竟是語音辨識，應該是對文字的轉換在這種情境上比較合理。畢竟詞換了它的讀音應該是不同的，所以好像那個方向是次要的？」
  - 智慧偵測用白名單、不用簡體字比例門檻〔Harrison 2026-06-17〕：當時先提了「簡體字超過一定比例才轉」，
    看到門檻設 5% 的效果後改成白名單。理由是有比例門檻就會放過少量簡體字：
    「因為目前5%其實說實在有點高，就是它並不算是一個有效的，就是二十分之一是表示它有可能會偷藏一些簡體字在裡面。那這絕對不是我想要的，那還是說把它降低嗎？但是有白名單之類的。」
    誤判字加進 `opencc_conv.py` 的 `_TRAD_ALLOWLIST`
  - `localize_tw_terms` 預設關閉是助手的設計〔推測〕依據：語音輸入的預設責任是忠實轉錄，模型沒有聲學證據時不該改寫措辭
  - `tw_dict.yaml` 的用途不是同義詞替換表：語音辨識只會產生同音異字，不會把一個詞換成意思相同的另一個詞；
    遇到實際問題再加〔Harrison 2026-06-17〕。目前詞表的項目多是修 OpenCC 的過度轉換（例：`"平臺": "平台"`，見 `data/tw_dict.yaml`）：
    「然後還有一個關鍵的地方是，因為它是語音辨識，所以它理論上也只有替換掉一些同音的詞，但是字不同之類的，而不會去把一個詞替換成另外一個同樣意思但不同的詞，所以它的目的可能會有更改。」……
    「這個詞表理論上應該不會到很大，應該主要是遇到問題的時候在〔補註：應為「再」〕形成而不是靠想像的。」
- **來源**：`748ffd7`（2026-06-17，智慧 OpenCC）、`a0068d5`（2026-08-18，改純字形與 `localize_tw_terms`）

### D8 hotwords 只放短詞

- **決定**：hotwords 只放單詞與短詞（例：`"詞表 待辦 清單"`），不放長句；也不靠擴充 initial_prompt 加詞
- **依據**：
  - 〔實測〕短詞 hotwords 不影響品質；長句 hotwords 讓標點全變句號、出現重複句與幻覺；擴充 initial_prompt 也有副作用
    （例：「開發平台」變成「開發平臺」）。結果 `experiments/results/experiment_hotwords.json`
  - 只塞短詞是 Harrison 定的〔Harrison 2026-06-17〕：
    「沒有關係，因為看起來應該是效果還蠻顯著的，那我們就直接塞單詞跟短詞就可以了。」
  - 〔實測〕hotwords 也是短段幻覺的常見內容：極短音訊會把這串詞整串回吐（D15、D22）
  - 〔原則實行前來源遺失〕數量不超過 10 個。依據當時記的是：hotwords 跟 previous tokens 共用 prompt 空間（最多佔一半），
    放太多會擠掉前文；10 這個數字沒有實驗記錄
- **來源**：`c8af12c`、`4c75a05`（2026-06-17）

### D9 Qwen3-ASR API 的用法

API 事實，不是決策：引導文字用 `context` 參數（不是 `prompt`），音訊可以傳 `(np.ndarray, sample_rate)` tuple。
〔原則實行前來源遺失〕，可以從 `src/asr_input/asr/qwen.py` 核對

### D10 Qwen context 對繁簡的引導有限，簡轉繁仍以 OpenCC 為主

- **決定**：不靠 Qwen `context` 讓輸出變繁體，簡轉繁仍走 OpenCC（D6）
- **依據**：〔實測〕全部是助手的實驗，2026-06-29
  - 舊結論「零效果」（`experiment_context.py` 11 組探針輸出 byte 相同、簡體 23.7%）只對一半：那 11 組剛好都是無效的措辭
  - `context="請以繁體中文輸出"` 能把簡體率從約 0.24–0.37 壓到約 0（兩個短檔一致、結果確定）；
    但非常依賴確切措辭，語意等價的「請輸出繁體中文」、只放關鍵詞、「正體」、英文指令都無效，「以繁體中文輸出」「請用繁體中文」只有一半效果
  - 也依內容而異：部分音訊段頑固維持簡體
  - `context` 不是 prefix 槽（塞半句前文不會被覆誦），不做台灣用語本地化，領域熱詞偏置只有邊際效果；
    `language` 參數只有固定 30 種，只有 `Chinese`，沒有繁體
- **來源**：`experiments/steer_qwen_traditional.py`、`steer_qwen_variants.py`、`probe_context_purpose.py`

### D11 各引擎「原生輸出繁體」的能力排名

- **決定**：就讓模型原生輸出繁體這一軸：FW initial_prompt（最穩，跨段全 0% 簡體）遠勝 Qwen context（依措辭與內容而定）
  勝過 Fun-ASR `language`（依內容而定，最好的設定也只對部分檔有效）
- **依據**：〔實測〕助手的跨模型實驗，2026-06-29
  - 兩個 LLM-ASR 都有依內容與聲學而定的字體先驗，prompt 只能部分扭轉；但頑固的段因模型而異，不能把某段當成所有模型的難段
  - 引導指令要用繁體字寫「繁體」才可能有效，「正體」「繁体」、英文都弱或無效
  - 〔實測〕Fun-ASR 內部提示的字體有影響（單變因 A/B）：把 `model.py` `get_prompt` 的簡體提示詞換成繁體，
    某個頑固段簡體率 0.296→0.074，但另一段仍完全不變
- **前提與重議條件**：每個實驗只有 2–3 段、只用 OpenCC `s2t` 簡體率一個指標、沒量字準確度，不能外推到任意音訊
- **來源**：`6deef38`（2026-06-29）；腳本 `experiments/steer_qwen_traditional.py`、`steer_qwen_variants.py`、`steer_funasr_traditional.py`、`probe_funasr_scaffold.py`

## 錄音路徑與啟動

### D13 VAD 走 ONNX Runtime，錄音路徑不 import torch

- **決定**：`vad.backend` 預設 `onnx`，torch JIT 保留為退路
- **依據**：
  - 〔實測〕動機是啟動延遲：tray 的快捷鍵要等 VAD 就緒才註冊，而啟動時 torch 只為了 VAD 載入（FW 走 CTranslate2、Silero 跑 CPU）。
    `import torch` 是冷啟動最大單項成本（長時間閒置後首次 18.1 s、OS 檔案快取熱時 1.7 s）；換 onnx 後 tray 到可錄音約 0.4 s，
    `torch` 完全不在 `sys.modules`。這組啟動時間沒有留下量測腳本（2026-10-13 查 `cfa08ca` 的檔案清單）
  - 〔實測〕兩個後端是同一份權重的不同 runtime，不是換模型：`experiments/compare_vad_backends.py` 在 498 秒實際音檔上
    逐窗機率最大差 4.7e-06、門檻決策零翻轉、切段邊界相同（8 分鐘檔 32/32 段），推論快約 2.2 倍
  - ONNX 方案是助手查啟動慢的原因時提的；Harrison 同意開分支做、符合預期再併回〔Harrison 2026-09-01〕：
    「這四個應該滿重要的，你先做 1 4 然後幫我評估 3 跟 2 會動到的東西，以及影響的評估預期，然後開分支做，如果符合預期的話這兩個功能就可以併回主分支這樣。」
- **容易出錯的地方**：v5 ONNX 圖不是「512 樣本進、機率出」，必須把前一窗尾端 64 樣本（16 kHz）接在前面，否則輸出看似合理但沒有意義
  （〔實測〕mean abs diff 0.81、完全切不出段）。上游在 `silero_vad/utils_vad.py:OnnxWrapper.__call__` 做這件事
- **來源**：`cfa08ca`、`6d0b979`（2026-09-01）

### D17 CUDA 暖機已移除

- **決定**：tray 啟動不做 CUDA 暖機，`startup` config 區塊與 `self._cuda_warmup` 已刪
- **依據**：
  - 〔實測〕原本的 `torch.zeros(1).to(cuda)` 是想提前初始化 CUDA context，但 FW 走 CTranslate2（自己初始化 CUDA，不共用 PyTorch context）、
    Silero 跑 CPU，進程內沒有 PyTorch GPU 工作會用到這個 context，暖機純空轉（約 0.1 s）
  - 改成可選、預設關是 Harrison 的要求〔Harrison 2026-06-28〕：
    「可以選用關掉嗎？就是說給之後預留但目前預設關掉？然後你紀錄清楚目前的狀況」
  - 2026-09-01 刪掉設定是助手做的：暖機呼叫在之前的重構已被拿掉，設定只剩一個沒人用的屬性；VAD 改走 ONNX（D13）後，
    錄音路徑不再 import torch，這個開關連可預期的用途都沒有了
- **前提與重議條件**：改用 PyTorch 為基礎的 ASR 引擎、或讓 VAD 上 GPU 時，再依當時情況重新實作（一行而已）
- **來源**：`917aed7`（2026-06-28）、`0a80935`（2026-09-01）

### D18 tray 首次載入約 27 秒的原因

- **決定**：這是事實紀錄，不是待修的問題：瓶頸幾乎全在第一次讀磁碟
- **依據**：〔實測〕助手 2026-06-28 量的。啟動計時顯示時間幾乎都在載 Whisper（暖機 0.1 s、載 VAD 約 1.2 s）。大宗是首次冷讀磁碟：
  CTranslate2／cuDNN 等原生 DLL（隨 `import faster_whisper` 載入）加約 2 GB 權重檔（`WhisperModel()` 建構時讀進 GPU）。
  卸載再重載快很多，因為 DLL 已在進程內、權重已在 OS 檔案快取、CT2 已初始化。熱快取下各階段總和約 9.5 s，冷啟是 27.7 s
- **前提與重議條件**：要量真正的冷啟動，得重開機後第一件事就跑
- **來源**：`917aed7`（2026-06-28）；`experiments/profile_cold_start.py`

### D19 無頭啟動時關閉 Win11 EcoQoS

- **決定**：`tray.py:main()` 開頭呼叫 `_optout_ecoqos()`，用 `SetProcessInformation(ProcessPowerThrottling, EXECUTION_SPEED 控制＋StateMask=0)` 關閉節流
- **依據**：
  - 問題是 Harrison 回報的〔Harrison 2026-07-06〕：
    「但是我在無頭模式下真的在解碼的階段會明顯看到它會停比較久耶。」「這樣的話有解決方法嗎？」
  - 〔實測〕`start_tray.vbs` 以 `WindowStyle 0`（隱藏、沒有前景視窗）啟動，Win11 把行程判為背景並套 EcoQoS，
    把驅動 CUDA 的多執行緒趕到 E-core、降頻。同段音訊重複解碼：隱藏啟動中位數約 1.1 s（0.7–1.4 s 浮動），
    `start_tray.bat`（前景終端）不受影響；關閉節流後隱藏啟動約 0.46 s，變異幾乎歸零，前景啟動不受影響
  - 〔實測〕只關 EcoQoS 就夠，`timeBeginPeriod(1)` 單獨測完全無效
- **容易出錯的地方**：單執行緒 tight-loop 的 CPU 探針量不出來（頻率不變、仍在 P-core），節流打的是多執行緒、驅動 GPU 的那批，要用真實解碼量
- **來源**：`7d512f7`（2026-07-07）。上面兩條〔實測〕沒有留下量測腳本（該 commit 只改 `tray.py` 與文件，2026-10-13 查）

### D23 麥克風可用性看「有沒有資料流」，不看音量

- **決定**：
  - 判定擷取故障的訊號是 callback 是否持續送進 frame（`recording.py` 的 `callback_count`），不是振幅。
    門檻以秒計：`microphone.no_data_warning_sec`（1.0）提醒、`no_data_error_sec`（3.0）停止並保留，與輪詢頻率脫鉤
  - 警示音的標準是「這次錄音是不是白費、使用者還來不來得及補救」，涵蓋兩種情況：① 資料流中斷；
    ② 裝置正常，但整段錄音從頭到尾音量都近零（最常見是麥克風被關掉或靜音）。②的條件是「這次錄音從沒高於門檻」，
    所以講到一半停頓不會響；每次錄音最多響一次，可用 `microphone.alert_on_no_speech` 關閉
- **依據**：
  - 方向是 Harrison 提的：不針對特定設備；先從通用的做，例如更快通知（這半句他是用「我在想說可能」提的）〔Harrison 2026-09-19〕：
    「方向有點錯了，你需要知道他的經驗就好，理解問題去應對，不是接手他的工作。因為這有可能會是這電腦或特定設備才會出的問題，我覺得不要過於針對且沒有考量其他狀況或後果。」
    「目前我在想說可能縮短偵測延遲的可以做，但要不要修復可能先從通用的去做，類似說更快通知，然後看要不要加音效之類的？反正就是避免沒錄到浪費時間之類的？」
  - 情況②是 Harrison 回報後補上的〔Harrison 2026-09-19〕：「沒注意，且我把麥克風關了，他有跳符號，但沒有聲音」。
    〔實測〕關掉麥克風錄了 9.4 秒與 14.7 秒，log 顯示 0 個語音片段、watchdog 沒觸發，原本只有工作列符號
  - 看資料流而不看音量是助手的判斷〔推測〕依據：安靜的房間會持續有 callback、內容是靜音，這是正常情形，只能提示「可能靜音」
    （`microphone.near_zero_rms`）；擷取管線停止供應資料時，講再大聲也不會有 frame。把音量為零當故障會把沒講話誤判成壞掉；
    只看裝置狀態又會漏掉「裝置查詢都正常但沒有任何資料」的故障，這類故障確實存在（USB isochronous 傳輸設計上沒有重傳與錯誤回報，
    卡住時作業系統各層都不會察覺）
  - 不依廠牌、VID／PID 判斷，也不內建作業系統層級的裝置重置：這是助手把上面 Harrison 的方向延伸到實作的寫法
- **來源**：`64e523a`、`b83a61e`（2026-09-19）

## 幻覺偵測與 fallback

### D14 幻覺門檻用絕對轉錄秒數，不用轉錄時間÷音訊長度

- **決定**：`streaming.hallucination_threshold_sec: 1.5` 的單位是絕對秒數，不是 RTF（轉錄時間÷音訊長度）
- **依據**：
  - 判準是 Harrison 提的：只看轉錄時長，不管音訊多長〔Harrison 2026-06-17〕：
    「幻覺不一定只出現在20秒以上的長段，但是確定超過1.5秒的大部分都有幻覺。誒 就是講說時常要超過的那個有可能是前面的判斷錯誤，就是另外一個模型在判斷的時候他拿壓縮比例嘛，就是渲染的壓縮比例，所以它才會有一個比較莫名的結果，但是我那時候是講說，以轉錄的總時長，不管它輸入的語音長度是怎麼樣，都是以Whisper 的運行時間超過 1.5 秒。所以這可能要矯正一下，我的判斷沒有提及幻覺的原音訊片段長度，只有管轉錄時長來判斷。」
  - 這個判準一再被各對話以「慢不等於幻覺」「應該改成比例」質疑，Harrison 要求明確記錄它的根據〔Harrison 2026-08-05〕：
    「你說"「慢」不一定等於「幻覺」"但我需要說明一下就是當時這一個說法被所有的模型看到木劍〔補註：應為「目前」〕的解決方法都有重複說一次但是我必須要講它是一個非常相關性很高的判斷方式就是……出現問題跟轉錄時間耗時偏長有關，而且是耗時的具體時間，而不是它的倍數啊什麼東西，所以這東西需要明確的記錄一下，因為每一個模型通通，應該說每一串對話，看到這個東西都會重複講一次，跟你有同樣一樣的疑問，所以…必須要把他的碰燈的補給〔補註：原字如此，所指不明〕講一下，就是，對，他的相關性很高，我不知道為什麼，但依照經驗觀察下來，他只要轉錄時間超過，我忘記是幾秒鐘，你可以看一下是1.5秒還是設定的秒數，他就會有非常高的相關性出現。這一種，故障。所以…不知道耶，就是等下你記錄的時候可能也要寫一下。就是怎麼去說服其他開啟的對話，說不要再去假設一些沒有驗證過的東西了，雖然說它可能符合直覺嘛，但是目前的狀況依照觀察的推理，它是一個很有效的判斷方式。」
  - 2026-09-03 夜間任務的提問清單又列出「改成 RTF 相對比」，Harrison 的回答〔Harrison 2026-09-03〕：
    「RTF 相對比是什麼？錄音長度和轉錄時間比例嗎？如果是的話我有說過很多次絕對時間比他準喔，你應該要有相關記憶的。還是說你指的是別的？」
  - 〔實測〕早期實測：正常段轉錄中位數約 0.5 s；21.8 s 的錯誤密集段耗時 2.5 s；25.2 s 的嚴重重複幻覺耗時 3.5 s。
    用同樣的點算比例，兩個方向都比絕對時間差：長段幻覺被大分母稀釋而漏抓（21.8 s／2.5 s → 0.11；25.2 s／3.5 s → 0.14），
    正常短段又因固定開銷被誤殺（0.3 s 音訊花 0.4 s → 1.3）
  - 〔推測〕為什麼絕對時間有效：失敗模式是 beam search 卡進重複迴圈，跑掉的解碼時間由 max token 長度決定，跟輸入音訊長度幾乎無關，
    除以音訊長度等於把訊號本身 normalize 掉。依據：上面的實測點與 Harrison 的觀察一致，但沒有直接量過解碼步數
  - 它是高相關的偵測訊號，不等於所有錯誤型態的完整定義（D15 有一筆延遲正常的漏抓）
- **前提與重議條件**：
  - 要變更，先用凍結錯誤集與正常對照組證明不退化（`docs/roadmap.md` E 線）。只因理論上可能受負載影響，不構成變更的理由
  - 1.5 s 是 RTX 4060＋CUDA 上的值。macOS 的 CPU int8 讓正常段普遍超過 1.5 s，這是真問題。
    〔建議〕把絕對秒數門檻移進 device profile、逐裝置重新量基準，不改用比例。依據：上面的機制與實測點不隨裝置改變，
    變的只是正常段的耗時分布。`docs/macos-port-plan.md` 曾在 B1 與 Phase 2 把「RTF 相對化」列為建議，2026-09-03 已撤回並改名為「門檻的裝置校準」（`1ab671f`）
- **來源**：`9cb053a`（2026-06-18）、`1ab671f`（2026-09-03）、`docs/roadmap.md` E 線

### D25 幻覺 fallback：RMS 正規化＋逐步縮短靜音門檻重切

- **決定**：轉錄時間超過門檻（D14）時，依序：
  1. 音量低於 `streaming.fallback_rms_target`（0.05）就正規化後重新辨識
  2. 仍偏慢就用存好的 VAD 機率重切，靜音門檻從 500 ms 每次減 100 ms 到 300 ms（`streaming.fallback_silence_ms`），子段分別辨識
  3. 門檻用盡後接受最後一組結果，但仍偏慢的極短子段不併入輸出（D16）
- **依據**：〔實測〕兩輪實驗用同一個 475 秒音檔，原本有幻覺的兩段為主
  - 2026-06-17 第一輪：500 ms VAD 重切是唯一兩段都穩定通過的方法；單純重試 3 次全是幻覺（同一 session 內幻覺是確定的）；
    靜音平移、音量調整不穩定。結果 `experiments/results/experiment_hallucination_fallback.json`。
    做實驗是 Harrison 要的〔Harrison 2026-06-17〕：
    「我的意思是說你這三個實作就是你有提出好啦其實原本重拋〔補註：可能是「重跑」〕也是原本的計畫那就是三個這三個方案我想要理論上會修改很多程式嗎？如果不會的話我想要三個直接來實驗在剛剛的那個八分鐘測試片段上。看看原本對應會有幻覺的那兩個段落有沒有改善這樣。」
  - 2026-06-18 第二輪：RMS 正規化到 0.05 是唯一穩定有效的音訊補償；0.1 太激進（有段內容被截斷），0.03–0.05 合適；頻率濾波、語速微調不穩定。
    第二次完整測試 32 段全部正常，代表幻覺跨 session 不確定。結果 `experiments/results/experiment_hallucination_v2.json`、
    `hallucination_v2_viewer.html`
  - 第二輪的 temperature 看起來有效，Harrison 指出那可能是被相關性誤導：temperature 直接改變轉錄時間，而評估用的正是轉錄時間〔Harrison 2026-06-18〕：
    「對好，我需要說明一下，就首先temperature會有效的主要原因，只是因為他直接。就是調整這個參數會直接影響到他轉錄的時間，所以有一點被相關性搞到了，他的評估有可能需要額外來處理，像是直接讀文字之類的，這通常最準。」
    同一件事在 2026-09-03 又被獨立量到一次，見 D22
- **前提與重議條件**：兩輪都只用一個音檔。審核有可信的錯誤集後（TODO 階段 3），可以量各步驟實際救回多少
- **來源**：`9cb053a`（2026-06-18）；腳本 `experiments/experiment_hallucination_fallback.py`、`experiment_hallucination_v2.py`；
  實作在 `streaming.py` 的 `_try_rms_normalize()`、`_fallback_transcribe()` 與 `StreamingVAD.resegment()`

### D15 短段幻覺用分級處理，不是不檢查

- **決定**：`streaming.min_hallucination_audio_sec`（3.0 s）不再是偵測開關，而是分出「還救得回來／救不回來」：
  - 不短於門檻：偵測到偏慢就 RMS 正規化＋重切（D25）
  - 短於門檻：仍跑 RMS 正規化；極短音訊沒有第二個靜音間隙，重切產生不了新切分，所以仍偏慢就捨棄該段文字。
    原音訊、各次嘗試、CLI 警告與 `hallucination-rejected` label 都保留
  - 較長的偏慢段仍然採用：丟掉數十秒真實內容的代價高於留下一段可疑文字（助手的取捨）
- **依據**：
  - 前身「3 秒以下完全不檢查」的由來：Harrison 提出短段需要另外處理，但策略當時還沒定〔Harrison 2026-06-18〕：
    「然後這裡直接顯示了一個問題，就是你提到的第一段的幻覺，也就是那個只有2.1秒鐘的他好像實際上不應該被拿來判斷，因為那邊就是一個沒有什麼用的字，然後可能因為他太短了，只是一個狀聲詞而已，所以它在判斷起來也會很一致的持續轉錄時間長，畢竟沒什麼好切的。那所以說目前想到的是，有可能有必要去針對他來做一個時長下限的設計，簡單來說就是如果某一段內容低於一定的秒數，我們會需要針對他來，呃，我不知道，總之我們可能會針對他來定策略，但是需要想一下。」
    助手接著提出「3 秒以下跳過偵測」，Harrison 同意〔Harrison 2026-06-18〕：「好，那就加幻覺偵測的下限好了，應該可以」
  - 2026-08-05 Harrison 已不記得這條規則從哪來〔Harrison 2026-08-05〕：
    「就像是我其實沒有印象說短的音訊為什麼會被排除，說不定是哪一串對話的時候把這一個看似很合理的規則加進去的，所已有可能…對啊，你幫我主持一下。維護一下規矩啦」
  - 〔實測〕2026-09-01 從 `data/logs/history.sqlite3` 追出原規則漏掉最明顯的一類錯誤：0.26 s 音訊轉錄 3.33 s 並把 config 的 hotwords 整串回吐、
    0.42 s→3.61 s 的多語亂碼、1.03 s→1.57 s 的同一字重複
  - 〔實測〕凍結回歸集 `tests/data/short_segment_cases.json`：143 筆真實的 3 秒以下嘗試。可用的輸出最慢 1.24 s，
    7 筆明顯幻覺有 6 筆不短於 1.57 s，既有 1.5 s 門檻在這份資料上零誤殺。
    **標籤是 Claude 在 2026-09-01 夜間任務中判讀的，Harrison 沒有複核**
  - 改成分級是助手在那場夜間任務做的。原規則的理由（2.15 s 的正常語助詞花 2.22 s）只證明短段會有假陽性，不足以支持短段完全不檢查
- **前提與重議條件**：
  - 已知漏抓：0.80 s→1.03 s 的一筆，延遲在正常範圍，靠延遲訊號抓不到
  - 143 筆標籤沒經過人工複核；AI 主裁審核與離群偵測（TODO 階段 3）可以當獨立的交叉檢查
  - 調整幻覺規則前，先用 `experiments/extract_short_segment_cases.py` 重抽候選、跑 `tests/test_short_segment_hallucination.py` 確認不退化
- **來源**：`780a35d`、`f65e456`（2026-09-01）；重現腳本 `experiments/replay_short_segment_hallucination.py`，
  結果 `experiments/results/short_segment_hallucination_2026-09-01.md`

### D16 fallback 用盡後，仍偏慢的極短子段不併入輸出

- **決定**：`_fallback_transcribe()` 用盡所有切分門檻時，仍偏慢且短於 `min_hallucination_audio_sec` 的子段標 `adopted=False`＋`rejected=True`，不併入輸出（同 D15 的分級規則）
- **依據**：〔實測〕原本用盡後回傳最後一組結果、仍偏慢的子段一律採用，job `364bdc50` 的剪貼簿因此出現一句與語音無關的文字，
  來源是兩個子段（0.29 s→3.21 s、0.52 s→3.45 s）。真實音訊重跑時兩段都仍超過 3.3 s、輸出與語音無關，且幻覺文字跨 session 不同，
  延遲訊號則穩定重現。修正與檢查是助手在 2026-09-01 夜間任務做的
- 同一個 commit 也補上 fallback 段 stat 的 `raw`／`processed`，修正 `segments` 表 `processed_text` 為 NULL、檢視器顯示成「30 秒音訊、文字空白」的問題
- **來源**：`780a35d`（2026-09-01）

### D22 不為了決定性把 `temperature` 固定成 0

- **決定**：production 保留 fallback 階梯 `(0.0, 0.2, …, 1.0)`。固定 `temperature=(0.0,)` 只能當 codec／回歸實驗的受控條件
- **依據**：
  - 要決定性的理由是 Harrison 給的：log 留音訊是為了能重跑重現錯誤〔Harrison 2026-07-31〕：
    「實驗c的交叉測試主要要看的是 wisper 的辨識的影響，要一個字都沒有變的，因為理論上 log 紀錄聲音是要讓容易辨識錯誤的片段可以拿來後續測試，如果切得一樣就沒有問題，如果有差異的就沒有這麼有用了，所以滿嚴格的。」
    「理論上同一段跑多次應該沒有差異，但你可以簡單測試看看」
  - 〔實測〕2026-09-03，100 段依種子分層隨機抽樣（五個時長帶各 20 段，選取不看標籤）：production 階梯 97/100 逐字一致，
    不一致的 3 段都在 1 秒以下；固定後 100/100 一致。但那 3 段全是幻覺（config hotwords 整串回吐），固定只是把它們變成穩定的幻覺
  - 〔實測〕固定 temperature 會讓幻覺偵測在部分短段失效：時間主要花在 fallback 的重試，固定後 29 段中 12 段的轉錄時間從 1.5 s 以上掉到門檻以下，
    其中 2 段正是 production 靠 `hallucination-rejected` 擋掉的。這與 D25 Harrison 2026-06-18 指出的現象（temperature 改變轉錄時間）是同一個機制
- **前提與重議條件**：先找到不靠轉錄時間的短段幻覺偵測訊號，才能把固定 temperature 當 production 改善來提
- **來源**：`c0dca3f`（2026-08-02，探針）；腳本 `experiments/measure_determinism.py`，結果 JSON（含逐字稿）在 `experiments/results/`

## 標點研究

### D24 長段無逗號：純 prompt、解碼參數、搜索策略都解決不了

- **決定**：要改善長段無逗號，只考慮引入模型以外的訊號：① 外部標點修復模型（後處理）② activation steering ③ LoRA 微調。
  再試 prompt、解碼參數、或 MCTS／best-of-N 這類搜索與採樣策略，預期不會有效
- **依據**：
  - 研究是 Harrison 要求的〔Harrison 2026-07-01〕：
    「這部分我講一下好了，就是雖然說目前後處理是有讓半型的逗號變成全形，或者是說其他的部分也是稍微可以解決的，但是我有一點想要考慮說有沒有什麼方法是可以讓模型本身的輸出就是有辦法解決的，就是在模型的推論階段去解決這個問題嗎？他不一定會有很明確有辦法執行，所以可能需要你幫我進行比較完整的評估。當然，後處理有辦法解決的問題是沒什麼問題啦，但是我不知道欸，就是感覺怪怪的，不知道是有點潔癖還是說強迫症，就是……有點想要研究一下這個部分啦。」
    「欸，有辦法設計實驗來找到逗號問題的問題點嗎？用更底層的輸出來找到問題點？有辦法嗎？」
  - 以下全部是助手 2026-07-01 的實驗〔實測〕：
    - 137 段 log 掃描：半形逗號 69%（後處理已解決）、空格代替逗號 8%（加了後處理規則）、長段完全無逗號。
      用嚴格篩選（CJK 超過 40 字且沒有任何標點）是 9/149＝6%，原本的寬鬆篩選（23.5%）高估
    - prompt／解碼參數 5 組 × 7 段：問題段逗號密度全部 1.8%、正常段全部 5.9%，零差異；FW 內建的 compression_ratio 與 log_prob 門檻從未觸發
    - logit probe（153 段，transformers backend、greedy）：問題段裡逗號從未排第 1，排第 2 佔 9.1%、前 10 佔 42.4%，差距很小；beam=10 也零逗號
    - logit boost 網格（20 組）：改善超過 50% 時副作用必超過 20%，副作用低於 10% 時改善只有 40–48%。加語言特徵的 Bayesian 組合提高效率（45.2% 改善、16.8% 副作用），天花板不變
    - MCTS-lite：9 個問題段 × 5 個近失位置強制插逗號，後續 log-prob 全部（0/45）劣於原路徑。模型的機率分布裡逗號路徑本來就比較差，
      不是 greedy 走不到；外部獎勵能硬加逗號，但本質同 logit boost，還會切在詞中間
  - 〔推測〕根因有兩個：講者真的沒停頓（聲學訊號缺失），以及解碼器猶豫但一致選錯。依據：上面的 logit 分布；沒有對照聲學停頓的量測
- **前提與重議條件**：結論限 FW large-v3-turbo；換模型或微調後要重測
- **來源**：腳本 `experiments/experiment_comma_params.py`、`probe_comma_logits.py`、`experiment_logit_boost.py`、`experiment_bayesian_comma.py`、
  `experiment_mcts_comma.py`；結果在 `experiments/results/` 同名 JSON

## 評測與資料

### D20 benchmark 評分對象要與 gold 同一階段

- **決定**：`scripts/run_benchmark.py` 的 `--stage` 預設 `processed`，也就是評分使用者實際拿到的文字（含標點正規化與 OpenCC）。
  要比較引擎本身才用 `--stage raw`，gold 也必須是未後處理的。stage 記進結果 JSON 的 engine 欄位
- **依據**：〔實測〕2026-09-03。runner 一開始只評分引擎原始輸出，但 log 裡的既有文字是後處理過的：同一批 5 段短音訊，raw 對 processed gold
  是 Strict CER 7.96%、標點 recall 0.556，補上後處理後是 1.77%、1.0，差額幾乎全是後處理本來就負責的標點與字形
- 另外：`normalized_cer` 可能高於 `strict_cer`（實測 1.92% 對 1.77%），因為正規化移除標點使分母變小，錯誤數較少但比率較高，這是定義使然
- **來源**：`17d5d55`（2026-09-03）

### D21 benchmark 的速度數字不參與品質判斷

- **決定**：`runner.py` 的 `speed.realtime_factor` 只是吞吐量報告；幻覺判斷用絕對轉錄時間（D14）
- **依據**：由 D14 推得。RTF 在 benchmark 裡是合理的吞吐量指標，但不能拿來當幻覺訊號
- **來源**：`17d5d55`（2026-09-03）

### D26 轉錄紀錄的音訊直接寫 FLAC

- **決定**：`data/logs/audio/` 的錄音改直接寫 FLAC（PCM16 無損），不另設背景轉檔；0 frame 的空錄音仍寫 wav（FLAC 不能寫 0 frame）。
  既有 wav 用 `scripts/migrate_audio_to_flac.py` 轉
- **依據**：
  - 切換是 Harrison 定的〔Harrison 2026-10-13〕：「flac 切，你就跟 log 一起弄」
  - 〔實測〕2026-10-13 編碼約每秒音訊 0.3 ms（5.8 s→1.7 ms、23.5 s→7.1 ms、208 s→67 ms，各 5 次中位數），大小約 wav 的 0.47–0.54。
    耗時小到可以在寫檔處同步做，所以不用背景元件。重現：`experiments/measure_flac_encode.py`
    （當時是轉檔前在 shell 直接跑同一段迴圈，事後存成腳本；重跑方法寫在腳本檔頭）
  - 〔實測〕既有 905 個 wav job：888 個轉成 FLAC，每個都經 `storage.flac_archive.convert_to_flac` 逐 sample 比對；17 個 0 frame 保留 wav；
    984 MB→511 MB。原 wav 搬到 `data/logs/wav_backup_2026-10-13/`
  - 〔實測〕2026-08-12 以前的舊版逐段音檔（`data/logs/sessions/*/seg_*.wav`，那批錄音只有這份音訊）1802 個，
    同一支腳本加 `--segments` 轉成 FLAC，670 MB→283 MB；事後所有指向的檔案都存在、抽 60 個與備份 wav 逐 sample 比對 0 不符。
    原 wav 搬到 `data/logs/wav_backup_sessions_2026-10-13/`
  - 兩批轉檔驗證過後，`wav_backup_2026-10-13/` 由 Harrison 決定刪除〔Harrison 2026-10-13〕：「重複的副本跟備份就可以刪掉了」。
    `wav_backup_sessions_2026-10-13/` 是之後才產生的，刪不刪還沒問
  - 選無損：log 留音訊是為了能重跑重現錯誤（D22 Harrison 2026-07-31 的原話），有損 codec 要先證明不影響辨識。
    有損是 Harrison 說要等實驗結果再考慮的〔Harrison 2026-07-31〕：「全部通過我就會考慮用有損的，到時候考慮」
- **前提與重議條件**：要改有損，先完成 C 線的 codec 嚴格逐字交叉測試（`docs/roadmap.md` C 線第 3 項）
- **來源**：`cb838fe`、`53bdeda`（2026-10-13）；舊版逐段音檔見 CHANGELOG 2026-10-13 `migrate_audio_to_flac.py --segments` 那條

### D27 tray 輸出補台灣標準字形（只收同詞同義、只差字形的字）

- **決定**：OpenCC `s2t` 之後接 `processing/tw_glyphs.py`，把 6 個字換成教育部標準字形：纔→才、羣→群、裏→裡、喫→吃、爲→為、污→汙。
  config `processing.tw_glyphs` 控制，預設開。語助詞、他／她／它、阿拉伯數字與中文數字不在 tray 轉，只在評測的寬鬆 CER（`metrics.loose_text`）裡不計
- **依據**：
  - 方向是 Harrison 定的〔Harrison 2026-10-20〕：「轉換三個都想要，但c不用直接啟用，先統計」。
    「三個」是助手提的 a（指標正規化）、b（tray 字形規則）、c（同音詞 → hotwords 候選），本條是 b
  - 收規則的三個條件是助手在計畫裡提的，Harrison 看過計畫後讓它開跑（`docs/nightly/2026-10-20_特徵蒐集/plan.md` 第 5 項）：
    (1) 教育部標準字明確 (2) 在全部歷史段的 FW 文字裡找不到改了會錯的例子 (3) 符合 D6，只換字形、不換詞也不刪字
  - 〔實測 2026-10-20〕用 OpenCC `t2tw` 掃全部 4504 段 FW 文字，42 段有差、共 8 個字；6 個收進來（纔 20 段、羣 6、裏 5、喫 5、爲 4、污 2），
    每段上下文都看過改了不會錯。沒收：祕→秘（教育部標準字是「祕」，`t2tw` 的方向反了）、覈→核（不只是字形差異）
  - 語助詞刪了就不是實際說出的字（D6）；她／它→他會改意思；數字寫法兩種都有人要，方向不明。所以這三類只在評測時不計
- **前提與重議條件**：OpenCC 改版或換詞典時，重掃一次 `t2tw` 的差異，看有沒有新字或已經被 OpenCC 處理掉的字；
  有人指出某條在特定詞裡會錯（例如專有名詞固定用舊字形），就把那條拿掉
- **來源**：`docs/nightly/2026-10-20_特徵蒐集/progress.md` 第 5 項；commit 見 CHANGELOG 2026-10-20
