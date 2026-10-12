# ASR Input — 執行入口

專案主路線、狀態、依賴與待決策的單一事實來源是
[`docs/roadmap.md`](docs/roadmap.md)。本檔不另存一份完整 backlog，避免計畫分叉。

## 下一個執行批次

1. **A 評測基礎**：manifest/schema、指標與 runner 已於 2026-09-03 落地
   （`src/asr_input/eval/` + `scripts/run_benchmark.py`，Smoke 層已跑通）。
   剩下的是 **gold transcript**——需要人聽音訊，與下方 E 線的人工審核是同一個瓶頸；
   dashboard 與 P95／VRAM 收集尚未做。規格見
   [`docs/asr-benchmark-proposal.md`](docs/asr-benchmark-proposal.md)。
2. **B ASR／CT2**：A baseline 凍結後，先跑解碼參數與 fallback 決定性，再評估
   compute type、dynamic batching 與 diagnostics。
3. **C VAD／音訊**：與 A 共用 fixture/schema，依
   [`docs/vad-experiment-plan.md`](docs/vad-experiment-plan.md) 執行 E0–E6、Silero
   JIT/ONNX 與 codec 決定性實驗。
4. ~~**G-Phase 0 macOS 前置**~~：2026-09-03 完成（torch 平台 marker、
   `device`／`compute_type` 解析、剪貼簿平台層、`paths.py`）。Phase 1 起需要實體 mac。
   規格見 [`docs/macos-port-plan.md`](docs/macos-port-plan.md)。
5. **人工審核（A／E 共同瓶頸）**：`scripts/build_review_queue.py` 產出的審核佇列
   （87 段候選 + 22 段對照）一旦有人聽過，同時解開 E 線訊號的 precision／recall
   與 A 線的 gold。這是目前擋住最多下游工作的單一項目。
   佇列已有排序訊號可用（`experiments/preannotate_review_queue.py`，三來源分歧排序，
   只決定聽的順序、不代替裁決），分歧最高的 9 段建議先聽。

D/E 可在獨立 worktree 平行準備，但需遵守 roadmap 的共享檔案與整合邊界；F 暫緩。
G-Phase 3 會動 `tray.py`，與 D 線衝突，不可同時進行。

> 上面第 5 項「人工審核是瓶頸」的定調已過時，方向改見下一節（2026-10-12）。
> 這份清單本身會在下一節的「階段 2」整理時一併改寫。

## 2026-10-12 討論定案的工作

來源標示：**【使用者】** 使用者在對話中的決定或意思；**【推論】** 助手的判斷，尚未驗證；
**【查證】** 當天從 repo／log 實際查到的事實。

### 階段 2：紀錄原則整理（下一階段先做）

- 依全域 CLAUDE.md「讓讀者能自己判斷的紀錄方式」整理 `docs/roadmap.md`、`TODO.md`、
  `CLAUDE.md` 決策段與各規格文件：把使用者原話／裁決、實測結果、模型自行推論分開，標出把握度
  與成立前提，順便修掉過時敘述。先列清單給使用者確認再改。【使用者】
  - 背景：既有紀錄有一部分是全域紀錄規則實行前寫的，沒標來源與把握度；roadmap E 線雖有
    `observed`／`derived`／`hypothesis` 標法，但只局部使用。【查證】
- 已知要改的一條：roadmap「已確立共識」的「只由人工裁決高價值分歧」→ 改為多來源綜合的
  AI 裁決為主，人耳只作抽樣校驗，不當必經關卡。使用者的理由：模型聽過並思考的結果不會比
  人耳差；模型完全處理不了的段，人耳也不一定聽得出來。【使用者】

### 階段 3 以後：執行

1. **掃描 9/3 之後新增的 log 並回報異常**：上次掃描是 1425 段，資料庫現有 2113 段，
   約 688 段未掃【查證】。使用者近期覺得準確率有時偏低，原因不明，想看能不能從中找到
   可監控的線索或模式。【使用者】
2. **審核改為 AI 主裁、人耳抽樣**（人工抽查也併入這一系列）。細節待討論：【使用者】
   - Claude 系列依 API 文件（2026-10-06 版）的能力欄位沒有音訊輸入，Haiku 子代理只能讀
     本機 ASR 產出的文字與訊號，不能直接聽。【推論，未實際呼叫 API 驗證】
   - 候選做法：三來源（FW production、FW `temperature=0`、Qwen3-ASR 1.7B）比對，再加上
     信心、延遲、fallback 等訊號綜合判斷。三個來源是使用者挑過效果最好的。【使用者】
   - 獨立性限制：三來源中兩個同為 faster-whisper，共同偏誤可能一致。若要模型家族以外的
     第三方來源，可用既有的 OpenRouter 雲端 adapter（音訊會外送，需使用者同意），或把已評測、
     未採用為預設的本地模型（Fun-ASR-Nano、whisper-zh-TW）當額外投票者。【推論】
3. **C 線 VAD 評估改走不依賴人工標註的方法**：主方法是下游端到端比較（各 VAD 切段後的
   Whisper 輸出，對照整段辨識或多引擎共識）；合成資料（乾淨語音插進真實錄到的背景）有空
   再安排；強制對齊為輔。採用門檻：用不同方法交叉驗證，都顯示顯著有效才採用。【使用者】
   - 目的之一是錯誤歸因：使用者目前分不出錯誤來自 VAD 還是模型本身，需要內部測試釐清，
     可能同時改善延遲或正確率。【使用者】
4. **D 線用腳本補驗收，之後列為不活躍**：補驗情境 3（連續 job）、5（強制中斷後復原）、
   7（退出／單一實例），沒問題就標記通過。之後 D 線列為不活躍任務：目前正常運作，遇到
   問題再拿出來。【使用者】
   - 現有證據：情境 1、2、4 日常使用已覆蓋（多次卸載後自動重載並繼續使用），情境 6 部分
     覆蓋；3 在 795 個 job 中只重疊過 1 次，5、7 沒有紀錄。使用者印象中曾在過去對話驗收過，
     但 repo 內查無紀錄。【查證：`history.sqlite3`、`data/logs/launcher.log`】
5. **清理殘留 worktree 與 stash**：已合併的 5 條分支已刪。剩下的見下方說明，等使用者決定。
   - `codex/abc-benchmark-runtime` 的 worktree（`~/.codex/worktrees/7797`）有約 8/10 未提交、
     `main` 也沒有的 benchmark 原型：`experiments/benchmark/`、
     `docs/faster-whisper-source-map.md`、4 個 `tests/test_benchmark_*.py`。A 線後來在
     2026-09-03 改用 `src/asr_input/eval/` 重做，這個原型很可能已被取代，但
     `faster-whisper-source-map.md` 可能仍有參考價值。【查證＋推論】
   - `codex/de-lifecycle-history-impl` 的 worktree（`~/.codex/worktrees/c2d4`）只有細部差異
     與已搬到 `experiments/` 的舊腳本。【查證】
   - `stash@{0}`（2026-08-05，Codex 的 roadmap 草稿）：143 行新增中有 120 行逐字出現在現行
     roadmap，判斷為已被取代的舊稿【推論】。auto mode 擋下丟棄指令，需使用者自行執行。

## 待辦（非程式碼）

- **remote 已建立並公開**：`https://github.com/Harrison-Chiu/asr-input`（2026-09-01 推送，
  已用匿名 `ls-remote` 驗證為 public，遠端 121 檔無音訊／權重／log）。認證走既有的
  Git Credential Manager（HTTPS），本機未安裝 `gh`、`~/.ssh` 也沒有 GitHub 設定。
- **已完成**：repo 已改名為 `zhtw-voice-typing`，本機 remote URL 也已更新
  （2026-09-19 以 `git remote -v` 確認）。
- **待做（需在 GitHub 網頁操作，本機憑證只夠 push）**：
  1. 設定 About 的 description 與 topics（`speech-to-text` `whisper` `faster-whisper`
     `traditional-chinese` `zh-tw` `taiwan` `voice-input` `voice-typing` `asr` `offline`
     `local-first` `windows` `python`）——repo 搜尋比對名稱／description／topics，
     README 內文預設不在比對範圍

## 維護規則

- 未來方向只改 `docs/roadmap.md`。
- 專題參數與驗收只改其規格文件。
- 完成結果寫入 `CHANGELOG.md` 並從 roadmap 更新狀態。
- 現行架構或已確立決策變更時才更新 `CLAUDE.md`。
