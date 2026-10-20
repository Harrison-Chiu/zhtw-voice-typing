# 進度：2026-10-20 正規化

計畫見同資料夾 `plan.md`。心跳 cron id：`767751a6`（`7,37 17-23,0-8 * * *`，session-only）。

- 16:56 開跑。plan 定稿 commit
- 16:59 **1. 盤點**完成〔實測〕（`uv run --with pypinyin python experiments/source_styles.py`；747 段、5 個來源兩兩比，輕度正規化＝NFKC、空白、標點、s2t）
  - FW 對重跑（fr）：747 對 699 相同；不同的 48 對多是整段換掉（other 31、script 10）、同音 9。fr 跟 fw 太像，當「同一模型的穩定性」，不當獨立聽者
  - FW 對 QW（742 對、相同 447）出現在幾對：語助詞 43（QW 多 32、FW 多 1）、語尾助詞 23、字形 19、同音 32、近音 4、
    大小寫 6、代名詞 6、的得地 4、數字 3、口吃 3、跨文字 22、其他 158
  - 每 100 字語助詞：FW 1.20、fr 1.20、QW 2.69、AA 1.76、F3 3.87。阿拉伯數字只有 FW 會寫（0.35／100 字），三家聽者都寫中文數字。
    拉丁字母 AA 19.86／100 字最多（它常把中文段寫成英文）。AA、F3 只送了有分歧的段（143、130 段），差異比例偏高是抽樣造成的，不是習性
  - 讀乾淨段 FW 對聽者的 other／script 片段 91 個（存 `data/logs/review/normalize/other_pieces.txt`，gitignore）：
    - 多數是真的聽法不同：拼音相近但不在近音表裡的詞（例如兩字詞韻母不同）、多一個或少一個虛詞（的、一、這樣、我們、要）
    - 還能規則化的少數：字形表缺「着」；一個片段同時含兩類（字形＋語助詞、同音＋語助詞），逐片段分類會判成其他；
      語尾助詞的異體（咧／嘞）；英文感嘆詞對中文語助詞
  - 對計畫的影響：寫法差異本身不多，「先刪語助詞再折字形」這種轉文字的做法可以處理複合片段，逐片段分類做不到 → 第 3 項 M3 要比的重點。
    剩下的差異多是真的聽法不同，正規化不該消掉；「幾乎消除誤判」要量的是寫法部分
- 17:06 第 2 項：E1 合成 696 對（寫法 13 類、內容 7 類，種子 20261020）；修了 repeat 會把 2000 收成 20 的問題（改成只收漢字）。E3 強錯段 FW 對聽者 135 對。E2 裁判提示 scripts/prompts/normalize-judge.md，試答 10 題合理（留在 data/logs/review/normalize/try1/），全量 729 題（實際 675、陽性 27、陰性 27）8 批送 Sonnet
- 晚間碰到每週用量上限，8 個裁判子代理都停在 429；Harrison 重置後接回，8 批全部答完
- 17:15 **2. E2 裁判結果**〔實測〕（`normalize_eval.py judge-score`，答案存 `data/logs/review/normalize/e2_answers.json`）
  - 對照：陽性 27/27 判只差寫法；陰性 25 判聽法不同、2 判同音異字（換成同音字的那類，算合理）→ 裁判可用
  - 真實 675 對：聽法不同 327、只差寫法 187、同音異字 114、判斷不了 47。符合預期（寫法以外的差異是主體，寫法差異約 28%）
- 17:15 **3. 方法競爭**〔實測〕（`normalize_eval.py compare`）
  - E1（合成）：M3（s2t）寫法對 100% 判同、內容對 0% 誤合併；M2（diagnose 分類）寫法 80%、內容誤合併 9%（數字改值 50%）；
    M5＝M3＋diagnose 繼承數字改值 22% 誤合併；M4（加拼音）同音字對 92% 被合併
  - E3（強錯 135 對）：M3 合併 0、M4 合併 6
  - E2 只差寫法 187 對判相同：M0 30、M1 94、M2 151、M3 s2t 150、M3 s2tw 150、M3 轉簡 135、M5 151、M4 157；
    誤合併（同音異字或聽法不同卻判相同）：M4 47（同音 45、聽法不同 2），其他方法都是 0
  - 消融（拿掉一步後 E2 只差寫法判相同數，全開 150）：filler 72、glyph 124、particle 123、pronoun 144、repeat 144、de 146、numeral 148。
    語助詞那步貢獻最大
  - **勝出：M3 s2t**。理由：E1／E2／E3 誤合併都是 0，寫法召回 150/187 跟 M2 的 151 差 1 對，而 M2 在合成數字上會誤合併；
    s2tw 跟 s2t 一樣，取 s2t（不換詞，跟 D6 一致）；轉簡差 15 對
  - M3 沒收的 37 對讀過（片段存 `data/logs/review/normalize/e2_missed.txt`）：外文字（印地文、日文假名對漢字）、裁判寬鬆判成寫法的同音字（分份、界介、幾機、記紀）、
    多一個的／這樣／這個、英文對中文的 why、英文拼法、數字對不上、句中的哈。多數不是寫法層能收的或不該收。
    想過補「阿」當語助詞、「唄／嘅」當語尾助詞，全資料只出現 3 次，不改
- 17:17 **4. 進 src** 完成〔實測〕：`src/asr_input/eval/normalize.py`（七步、各自開關）、`consensus.py`（N 來源距離、一致群、層級），
  `tests/test_normalize.py` 30 個測試含假的第 4 家；全部 pytest 綠。commit d887489
  - 回歸：`consensus.tier` 用 9.2 的 norm／loose、只 QW＋AA，747/747 段跟凍結層級一致
  - 新正規化、QW＋AA＋F3 重算 747 段（只統計，凍結不改）：改變 39 段——split→strong 18、boundary_error→clean 7、split→one 2、
    boundary_other→clean 2，其餘各 1（boundary_other→boundary_error、clean→boundary_error、spelling→clean、boundary_other→one、strong→boundary_error、one→clean）。
    split→strong 多是 F3 跟另一家聽者一致，補上了「別的答案」；新層級沒有 spelling 那步（新正規化已經含寫法）
  - 網頁 `three_way_diagnosis.py` 加「新：層級」、每家「／新 距離」與新層級篩選，重新產生（gitignore），頁內 JS 語法檢查通過，沒在瀏覽器開過
