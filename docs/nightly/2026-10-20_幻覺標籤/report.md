# 2026-10-20 夜間任務「幻覺標籤」收工報告

計畫見同資料夾 `plan.md`，逐項紀錄與數字見 `progress.md`。本檔只放結論、待 Harrison 決定的事、這場的問題。
以下沒有人耳確認；「錯」的意思是兩個不同家的雲端轉錄模型都跟 faster-whisper（FW）的輸出差很多。

## 結論

1. **第二聽者可以不靠人工產生錯誤標籤**〔實測〕。44 段已知標籤上，Qwen3-ASR 和 AssemblyAI 的判定逐段一致
   （已知幻覺 17/18 被標出、正常短段 1/19）。之後的掃描用 Qwen 先篩、AssemblyAI 確認
2. **歷史裡被採用的 < 3 秒段，約 12% 被兩個聽者否定**〔實測〕。747 段有 722 段拿到結果，102 段被 Qwen 標出，
   90 段 AssemblyAI 也確認（逾時重送後 742 段、91 段，數字見 progress.md）；沒標出的 40 段對照兩邊都乾淨。這 90 段都是 1.5 秒門檻沒擋到的
   - 類型：1 秒左右輸出英文短句或感嘆詞、config.yaml 的 hotwords 重複輸出、同字重複、極短段出長句、同音錯字〔推測〕
3. **kNN 距離找這些錯比只看音訊長短好**〔實測〕：取前 90 段，kNN 平均距離抓到 58 段、isolation forest 45、
   最短音訊 41。AUC 0.871。用這些標籤做監督式 kNN 沒有更好（0.79）。200 段時 AUC 0.956，擴大後降下來，
   所以小樣本的數字偏高
4. **AI 評審（gemini-3.8-flash）不能單獨當確認**〔實測〕：跟 Harrison 的 8 段標記一致 5 段，
   5 個評語提到不存在的「時間戳」；每段約 US$0.003，比預估貴 5 倍（大多是推理 token）
5. **FW 自己的 avg_logprob 跟 kNN 距離差不多好**〔實測〕：同一組 730 段，取前 91 段時 avg_logprob 最低的抓到 56 段
   （kNN 距離 58），AUC 0.876。有退回取樣（temperature > 0）的 97 段裡 59 段是錯的。no_speech_prob 全部是 0，沒用。
   這些值 tray 辨識時本來就會算，只是沒存；兩種訊號合起來能不能更好，這次沒算

OpenRouter 這場合計約 US$0.05（評審 US$0.03、雲端轉錄約 US$0.022），在每週 US$1 內。
26 個轉錄模型逐一的結果與沒測／沒選的理由見 `progress.md` 的模型表。

結論已補進 `docs/roadmap.md` E 線離群偵測段（第二聽者那幾條），CHANGELOG 也加了。decisions.md 沒動：
這場是實驗結果，還沒有定下要改的做法。

## 待 Harrison 決定

- **push 前**：commit b3fa7f5 的 `progress.md` 有兩小段逐字稿片段（一個四字片語、一個字），c30ec9a 已改成描述，
  但 b3fa7f5 的歷史裡還在。要不要在 push 前改寫歷史，請你決定
- 那 90＋620 段要不要凍結成錯誤集（之後改 D14 門檻或加 kNN 檢查時拿來比），放哪裡
- `tests/data/short_segment_cases.json` 有 1 段 label=normal，兩個聽者都聽出跟 FW 不同的同一個詞，
  可能其實是 FW 錯。〔建議〕確認後改標籤，這次沒改
- 沒有 ZDR 的 7 個模型（含 grok-stt、muse-voice、OpenAI 與 Gemini 的轉錄）要不要放寬送測（plan 定只送 ZDR，這次沒送）
- `PunctuationNormalizer` 的「空格→逗號」對雲端引擎誤套（roadmap 已記），要不要修
- production 要不要把 Whisper 的 avg_logprob、temperature 存進 history.sqlite3（階段 3 顯示它們分得開，見結論 5）
- 評審編出時間戳的原因要不要查；評審要不要只轉主講者

## 這場的問題

- progress.md 寫進了兩小段逐字稿片段，違反「只寫統計與結論」，發現後已改（見上）。原因：描述「哪一段」時
  直接引了文字。之後描述段落用類型或長度，不引內容
- 雲端 Qwen 讀回應逾時會丟 `TimeoutError`，沒被 `urllib.error.URLError` 接住，掃描腳本整支停掉。
  已在 adapter 改成 RuntimeError 並加測試（b493977）。747 段那輪仍有 25 段逾時沒結果，背景重送
- Python 補丁腳本放在 heredoc 裡、替換字串寫 `"\\n"`，結果變成實際換行，SyntaxError 兩次
- AI 評審先送了 10 段才發現不可靠；先用 2–3 段看評語會更省
- 階段 3 到 06:16 才拿到 GPU。isaac-lab 那邊連續排了十幾輪訓練，沒有共用的排隊機制，只能看它的 log 判斷
- 停掉舊的排隊迴圈時沒停乾淨，它跟新的同時跑了一次 `--limit 200`，GPU 多佔一份；結果檔讀取時同 key 取最後一筆，數字不受影響
- 收工步驟 8（本階段改到的來源標籤，派子代理查證）為了省用量沒跑，下次階段收尾時一起查
