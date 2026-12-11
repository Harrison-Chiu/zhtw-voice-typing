(() => {
  const TOKEN = window.__ASR_TOKEN__ || "";

  const PHASE_MAP = {
    starting: ["啟動中", "#607D8B"],
    loading: ["載入模型中", "#607D8B"],
    unloaded: ["模型未載入", "#455A64"],
    idle: ["待機中", "#43A047"],
    recording: ["錄音中", "#E53935"],
    transcribing: ["辨識中", "#FB8C00"],
    stopping: ["尾段收斂中", "#FB8C00"],
    copied: ["已複製", "#43A047"],
    preview: ["待預覽確認", "#5C6BC0"],
    empty: ["無可用文字", "#607D8B"],
    error: ["異常", "#C62828"],
  };

  const state = {
    snapshot: null,
    histPage: 1,
    histTag: "all",
    selectedJobId: null,
    pendingPromote: null,
    settingsDirty: {},
  };

  const $ = (id) => document.getElementById(id);

  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => el.classList.add("hidden"), 2600);
  }

  async function apiGet(url) {
    const res = await fetch(url, {
      headers: { "X-ASR-Token": TOKEN },
      credentials: "same-origin",
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  async function apiPost(url, body) {
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-ASR-Token": TOKEN,
      },
      credentials: "same-origin",
      body: JSON.stringify(body || {}),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function escapeHtml(text) {
    return String(text || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderDiffOps(ops) {
    return (ops || [])
      .map((op) => {
        const safe = escapeHtml(op.text);
        if (op.op === "delete") return `<span class="diff-del">${safe}</span>`;
        if (op.op === "insert") return `<span class="diff-ins">${safe}</span>`;
        return safe;
      })
      .join("");
  }

  async function dispatchAction(action, args = [], kwargs = {}) {
    try {
      return await apiPost("/api/action", { action, args, kwargs });
    } catch (err) {
      showToast(`操作失敗：${err.message}`);
      return null;
    }
  }

  // --- Tabs ---
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  function switchTab(tab) {
    document.querySelectorAll(".nav-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tab);
    });
    document.querySelectorAll(".tab-panel").forEach((p) => {
      p.classList.toggle("active", p.id === `tab-${tab}`);
    });
    if (tab === "history") loadHistory();
    if (tab === "corrections") {
      loadCorrections();
      loadTwDict();
    }
    if (tab === "settings") {
      loadSettings();
      loadArchitecture();
    }
  }

  // --- Wave bars init ---
  const waveEl = $("live-wave");
  for (let i = 0; i < 16; i++) {
    const b = document.createElement("div");
    b.className = "wave-bar";
    waveEl.appendChild(b);
  }

  function renderLiveSnapshot(snap) {
    state.snapshot = snap;
    const [label, color] = PHASE_MAP[snap.phase] || [snap.phase, "#607D8B"];
    $("brand-dot").style.background = color;
    $("brand-status").textContent = `${label} · 模型 ${snap.model_state}`;
    $("side-hotkey").textContent = snap.hotkey_label || "—";
    $("side-cancel-hotkey").textContent = snap.cancel_hotkey_label || "—";

    const badge = $("live-phase-badge");
    badge.textContent = label;
    badge.style.background = color;
    badge.style.color = "#fff";

    const elapsed = Math.floor(snap.capture_elapsed_sec || 0);
    const mm = Math.floor(elapsed / 60);
    const ss = String(elapsed % 60).padStart(2, "0");
    $("live-meta").textContent =
      `${mm}:${ss} · ${snap.vad_segment_count || 0} 段 · 佇列 ${snap.queued_jobs || 0}`;

    $("btn-cancel-rec").classList.toggle("hidden", !snap.recording);
    $("btn-toggle-overlay").textContent = `浮動字幕條：${snap.overlay_visible ? "開" : "關"}`;
    $("btn-toggle-preview").textContent = `送出前預覽：${snap.preview_before_copy ? "開" : "關"}`;

    const bars = snap.level_bars || [];
    const barNodes = waveEl.children;
    for (let i = 0; i < barNodes.length; i++) {
      const val = bars[i] || 0.08;
      barNodes[i].style.height = `${Math.max(4, Math.round(val * 22))}px`;
      barNodes[i].style.background = color;
    }

    const alertEl = $("live-alert");
    if (snap.error || snap.warning) {
      alertEl.textContent = `⚠ ${snap.error || snap.warning}`;
      alertEl.classList.remove("hidden");
    } else {
      alertEl.classList.add("hidden");
    }

    $("live-transcript").textContent =
      snap.accumulated_text ||
      (snap.recording ? "正在聆聽語音，停頓切句後會即時浮出字幕…" : "尚無進行中的即時字幕。");

    const previewBox = $("live-preview-box");
    if (snap.phase === "preview" && snap.pending_preview) {
      if (previewBox.classList.contains("hidden")) {
        $("live-preview-input").value = snap.pending_preview.text || snap.accumulated_text || "";
      }
      previewBox.classList.remove("hidden");
    } else {
      previewBox.classList.add("hidden");
    }
  }

  function connectSSE() {
    const es = new EventSource(`/api/events?token=${encodeURIComponent(TOKEN)}`);
    es.onopen = () => {
      $("sse-pill").textContent = "SSE 即時同步中";
    };
    es.onmessage = (ev) => {
      try {
        renderLiveSnapshot(JSON.parse(ev.data));
      } catch (_e) {}
    };
    es.onerror = () => {
      $("sse-pill").textContent = "SSE 重連中…";
    };
  }

  // --- Live controls ---
  $("btn-toggle-rec").addEventListener("click", () => dispatchAction("toggle_recording"));
  $("btn-cancel-rec").addEventListener("click", () => dispatchAction("cancel_recording"));
  $("btn-toggle-model").addEventListener("click", () => dispatchAction("toggle_model"));
  $("btn-toggle-overlay").addEventListener("click", () => {
    const cur = state.snapshot ? state.snapshot.overlay_visible : true;
    dispatchAction("toggle_overlay", [!cur]);
  });
  $("btn-toggle-preview").addEventListener("click", () => {
    const cur = state.snapshot ? state.snapshot.preview_before_copy : false;
    dispatchAction("set_preview_mode", [!cur]);
  });
  $("btn-preview-confirm").addEventListener("click", () => {
    const txt = $("live-preview-input").value;
    const jid = state.snapshot?.pending_preview?.job_id || null;
    dispatchAction("confirm_preview", [txt, jid]);
    showToast("已確認並複製到剪貼簿");
  });
  $("btn-preview-dismiss").addEventListener("click", () => {
    const jid = state.snapshot?.pending_preview?.job_id || null;
    dispatchAction("dismiss_preview", [jid]);
  });

  // --- Overview stats & recent ---
  async function loadOverview() {
    try {
      const [stats, recent] = await Promise.all([
        apiGet("/api/stats"),
        apiGet("/api/jobs?page=1&page_size=8"),
      ]);
      const kpis = [
        ["總錄音次數", stats.total_jobs],
        ["今日次數", stats.today_jobs],
        ["活躍天數", stats.active_days],
        ["總音訊時長", `${Math.round((stats.total_audio_sec || 0) / 60)} 分`],
        ["Fallback / 捨棄", `${stats.fallback_count} / ${stats.rejected_count}`],
        ["已修正 / 候選", `${stats.edited_count} / ${stats.candidate_corrections}`],
      ];
      $("kpi-grid").innerHTML = kpis
        .map(
          ([k, v]) =>
            `<div class="kpi-card"><div class="muted">${k}</div><div class="kpi-val">${v}</div></div>`
        )
        .join("");

      const trend = stats.daily_trend || [];
      const maxC = Math.max(1, ...trend.map((d) => d.count));
      $("trend-summary").textContent = trend.length ? `近 ${trend.length} 日` : "無紀錄";
      $("trend-chart").innerHTML = trend
        .map((d) => {
          const pct = Math.max(4, Math.round((d.count / maxC) * 100));
          return `<div class="trend-col" title="${d.date}: ${d.count} 次">
            <span class="trend-lbl">${d.count}</span>
            <div class="trend-bar" style="height:${pct}%"></div>
            <span class="trend-lbl">${d.date.slice(5)}</span>
          </div>`;
        })
        .join("");

      const jobs = recent.jobs || [];
      $("overview-recent").innerHTML = jobs.length
        ? jobs
            .map(
              (j) => `<div class="recent-item" data-jid="${escapeHtml(j.id)}">
                <div class="job-row-head">
                  <span>${escapeHtml(j.local_time)} · ${j.duration_sec}s</span>
                  <button class="btn small copy-quick" data-jid="${escapeHtml(j.id)}">複製</button>
                </div>
                <div class="job-row-text">${escapeHtml(j.final_text || "（空白）")}</div>
              </div>`
            )
            .join("")
        : `<div class="muted">尚無完成紀錄</div>`;

      $("overview-recent").querySelectorAll(".copy-quick").forEach((b) => {
        b.addEventListener("click", async (ev) => {
          ev.stopPropagation();
          await apiPost(`/api/jobs/${encodeURIComponent(b.dataset.jid)}/copy`, {});
          showToast("已複製到剪貼簿");
        });
      });
      $("overview-recent").querySelectorAll(".recent-item").forEach((item) => {
        item.addEventListener("click", () => {
          state.selectedJobId = item.dataset.jid;
          switchTab("history");
        });
      });
    } catch (err) {
      showToast(`載入總覽失敗：${err.message}`);
    }
  }
  $("btn-refresh-overview").addEventListener("click", loadOverview);

  // --- History ---
  async function loadHistory() {
    const q = $("hist-search").value.trim();
    const df = $("hist-from").value;
    const dt = $("hist-to").value;
    const url = `/api/jobs?q=${encodeURIComponent(q)}&date_from=${encodeURIComponent(df)}&date_to=${encodeURIComponent(dt)}&tag=${encodeURIComponent(state.histTag)}&page=${state.histPage}&page_size=25`;
    const data = await apiGet(url);
    $("hist-count-lbl").textContent = `共 ${data.total} 筆`;
    $("hist-page-lbl").textContent = `${data.page} / ${data.total_pages}`;
    $("hist-prev").disabled = data.page <= 1;
    $("hist-next").disabled = data.page >= data.total_pages;

    const listEl = $("hist-list");
    listEl.innerHTML = (data.jobs || [])
      .map((j) => {
        const active = j.id === state.selectedJobId ? "active" : "";
        const badges = [
          j.edited ? `<span class="badge ok">已修正</span>` : "",
          j.labels.includes("fallback") ? `<span class="badge warn">Fallback</span>` : "",
          j.labels.includes("hallucination-rejected")
            ? `<span class="badge err">已捨棄段</span>`
            : "",
          j.candidate_segments ? `<span class="badge warn">候選字 ${j.candidate_segments} 段</span>` : "",
        ].join("");
        return `<div class="job-row ${active}" data-jid="${escapeHtml(j.id)}">
          <div class="job-row-head"><span>${escapeHtml(j.local_time)}</span><span>${j.duration_sec}s · ${j.segment_count}段</span></div>
          <div>${badges}</div>
          <div class="job-row-text">${escapeHtml(j.final_text || "（無文字）")}</div>
        </div>`;
      })
      .join("");

    listEl.querySelectorAll(".job-row").forEach((row) => {
      row.addEventListener("click", () => loadJobDetail(row.dataset.jid));
    });

    if (state.selectedJobId) {
      loadJobDetail(state.selectedJobId);
    } else if (data.jobs && data.jobs.length > 0) {
      loadJobDetail(data.jobs[0].id);
    }
  }

  async function loadJobDetail(jobId) {
    state.selectedJobId = jobId;
    document.querySelectorAll("#hist-list .job-row").forEach((r) => {
      r.classList.toggle("active", r.dataset.jid === jobId);
    });
    const d = await apiGet(`/api/jobs/${encodeURIComponent(jobId)}`);
    const fullAudio = d.audio_url
      ? `<audio controls preload="none" src="${escapeHtml(d.audio_url)}&token=${encodeURIComponent(TOKEN)}"></audio>`
      : `<div class="muted">本筆無完整音訊檔</div>`;

    const segsHtml = (d.segments || [])
      .map((s) => {
        const tags = [
          s.rejected ? `<span class="badge err">捨棄 (${escapeHtml(s.rejected_reason || "")})</span>` : "",
          s.fallback ? `<span class="badge warn">Fallback</span>` : "",
          s.fallback_exhausted ? `<span class="badge err">已用盡</span>` : "",
          s.decode?.avg_logprob != null ? `<span class="badge">logprob ${s.decode.avg_logprob.toFixed(2)}</span>` : "",
          s.decode?.temperature != null ? `<span class="badge">temp ${s.decode.temperature}</span>` : "",
        ].join("");
        const player = s.clip_url
          ? `<audio controls preload="none" src="${escapeHtml(s.clip_url)}&token=${encodeURIComponent(TOKEN)}"></audio>`
          : "";
        return `<div class="seg-card">
          <div class="job-row-head"><span>段 #${s.segment_index + 1} · 音訊 ${s.audio_sec ?? "—"}s / 轉錄 ${s.transcribe_sec ?? "—"}s</span><div>${tags}</div></div>
          <div><span class="muted">Raw：</span>${escapeHtml(s.raw_text || "（空）")}</div>
          <div><span class="muted">Processed：</span>${escapeHtml(s.processed_text || (s.rejected ? "（已依規則捨棄）" : "（空）"))}</div>
          ${player}
        </div>`;
      })
      .join("");

    $("hist-detail").innerHTML = `
      <div class="card-head">
        <div>
          <h2>${escapeHtml(d.local_time)}</h2>
          <span class="muted">ID: ${escapeHtml(d.id)} · 時長 ${d.duration_sec}s</span>
        </div>
        <div class="toolbar">
          <button class="btn small" id="detail-send-lab">送至實驗室</button>
          <button class="btn small" id="detail-copy">複製結果</button>
        </div>
      </div>
      ${fullAudio}
      <div class="seg-card">
        <div class="muted">Raw（各段原輸出合併）</div>
        <div>${escapeHtml(d.raw_joined || "（無）")}</div>
        <div class="muted" style="margin-top:8px">Processed vs Final 差異</div>
        <div>${renderDiffOps(d.diff_processed_final)}</div>
      </div>
      <div class="seg-card">
        <div class="muted">線上修正 Final（原 ASR 紀錄仍完整保留）</div>
        <textarea id="detail-final-edit" rows="3">${escapeHtml(d.final_text)}</textarea>
        <div id="detail-candidates"></div>
        <div class="toolbar right">
          <button class="btn" id="detail-save">儲存修正（提取詞表候選）</button>
          <button class="btn primary" id="detail-save-copy">儲存並複製</button>
        </div>
      </div>
      <div style="margin-top:10px"><h3>分段明細（${(d.segments || []).length} 段）</h3>${segsHtml || "<div class='muted'>無分段紀錄</div>"}</div>
    `;

    renderFinalCandidates(d.final_candidates || []);

    $("detail-copy").addEventListener("click", async () => {
      await apiPost(`/api/jobs/${encodeURIComponent(d.id)}/copy`, {});
      showToast("已複製到剪貼簿");
    });
    $("detail-send-lab").addEventListener("click", () => {
      $("lab-input").value = (d.segments || []).map((s) => s.raw_text).filter(Boolean).join("\n") || d.raw_joined || d.text;
      switchTab("corrections");
      runLab();
    });
    const doSave = async (copy) => {
      const txt = $("detail-final-edit").value;
      const res = await apiPost(`/api/jobs/${encodeURIComponent(d.id)}/edit`, { final_text: txt, copy });
      showToast(`已儲存修正（新增 ${res.spans_created} 筆修正候選）`);
      loadHistory();
    };
    $("detail-save").addEventListener("click", () => doSave(false));
    $("detail-save-copy").addEventListener("click", () => doSave(true));
  }

  // B9: other beam hypotheses kept per segment, placed in the final text by the server.
  // Picking an option rewrites that range in the edit box; saving stays a separate step.
  function renderFinalCandidates(spans) {
    const box = $("detail-candidates");
    if (!spans.length) {
      box.innerHTML = "";
      return;
    }
    const live = spans.map((sp) => ({ ...sp, done: false }));
    const ta = $("detail-final-edit");
    const context = (sp) => {
      const v = ta.value;
      const before = v.slice(Math.max(0, sp.start - 6), sp.start);
      const after = v.slice(sp.end, sp.end + 6);
      return `<span class="muted">${escapeHtml(before)}</span><mark>${escapeHtml(v.slice(sp.start, sp.end))}</mark><span class="muted">${escapeHtml(after)}</span>`;
    };
    const draw = () => {
      const open = live.filter((sp) => !sp.done);
      box.innerHTML = `<div class="muted" style="margin-top:8px">可能聽錯的地方（${open.length} 處；點選項會改上面的文字，記得儲存）</div>` +
        live
          .map((sp, i) => sp.done ? "" : `<div class="cand-row" data-i="${i}">${context(sp)} →
            ${sp.options.map((o, k) => `<button class="btn small cand-opt" data-i="${i}" data-k="${k}">${o ? escapeHtml(o) : "（刪除）"}</button>`).join(" ")}
            <button class="btn small cand-keep" data-i="${i}">保留</button></div>`)
          .join("");
      box.querySelectorAll(".cand-opt").forEach((b) =>
        b.addEventListener("click", () => pick(+b.dataset.i, live[+b.dataset.i].options[+b.dataset.k])));
      box.querySelectorAll(".cand-keep").forEach((b) =>
        b.addEventListener("click", () => {
          live[+b.dataset.i].done = true;
          draw();
        }));
    };
    const pick = (i, opt) => {
      const sp = live[i];
      if (ta.value.slice(sp.start, sp.end) !== sp.text) {
        showToast("這段文字已手動改過，找不到原本的位置");
        sp.done = true;
        draw();
        return;
      }
      ta.value = ta.value.slice(0, sp.start) + opt + ta.value.slice(sp.end);
      const delta = opt.length - (sp.end - sp.start);
      live.forEach((o) => {
        if (o !== sp && o.start >= sp.end) {
          o.start += delta;
          o.end += delta;
        }
      });
      sp.done = true;
      draw();
    };
    draw();
  }

  $("hist-search-btn").addEventListener("click", () => {
    state.histPage = 1;
    loadHistory();
  });
  $("hist-prev").addEventListener("click", () => {
    if (state.histPage > 1) {
      state.histPage--;
      loadHistory();
    }
  });
  $("hist-next").addEventListener("click", () => {
    state.histPage++;
    loadHistory();
  });
  $("hist-tags").querySelectorAll(".chip").forEach((c) => {
    c.addEventListener("click", () => {
      $("hist-tags").querySelectorAll(".chip").forEach((x) => x.classList.remove("active"));
      c.classList.add("active");
      state.histTag = c.dataset.tag;
      state.histPage = 1;
      loadHistory();
    });
  });

  // --- Corrections & Post-processing Lab ---
  async function loadCorrections() {
    const data = await apiGet("/api/corrections");
    const groups = data.groups || [];
    $("corr-groups").innerHTML = groups.length
      ? groups
          .map(
            (g, i) => `<div class="seg-card">
              <div class="job-row-head">
                <span><strong>${escapeHtml(g.original_text || "∅")}</strong> → <strong>${escapeHtml(g.replacement_text || "∅")}</strong>（${g.count} 次）</span>
                <span class="badge ${g.risk?.level === "high" ? "err" : g.risk?.level === "medium" ? "warn" : "ok"}">${g.risk?.level || "low"} 風險</span>
              </div>
              <div class="muted">${(g.contexts || []).map((c) => `「${escapeHtml(c)}」`).join(" / ")}</div>
              <div class="toolbar right">
                <button class="btn small corr-reject" data-idx="${i}">駁回</button>
                <button class="btn small primary corr-preview" data-idx="${i}">影響預覽後加入詞表</button>
              </div>
            </div>`
          )
          .join("")
      : `<div class="muted">目前尚無待審核修正候選；在歷史紀錄編修文字後會自動提取。</div>`;

    $("corr-groups").querySelectorAll(".corr-preview").forEach((b) => {
      b.addEventListener("click", () => {
        const g = groups[Number(b.dataset.idx)];
        openRulePreview(g.original_text, g.replacement_text, g.ids);
      });
    });
    $("corr-groups").querySelectorAll(".corr-reject").forEach((b) => {
      b.addEventListener("click", async () => {
        const g = groups[Number(b.dataset.idx)];
        for (const id of g.ids) {
          await apiPost(`/api/corrections/${id}/decide`, { status: "rejected" });
        }
        showToast("已標記為駁回");
        loadCorrections();
      });
    });
  }

  async function openRulePreview(source, target, ids = []) {
    const res = await apiPost("/api/corrections/preview-rule", { source, target });
    state.pendingPromote = { source, target, ids };
    $("rule-preview-title").textContent = `詞表影響預覽：「${source}」→「${target}」（命中 ${res.match_count} / ${res.scanned_jobs} 筆）`;
    $("rule-preview-risk").textContent = res.risk?.reason || "";
    $("rule-preview-samples").innerHTML = (res.samples || [])
      .slice(0, 12)
      .map(
        (s) => `<div class="seg-card">
          <div class="muted">${escapeHtml(s.local_time)}</div>
          <div>${escapeHtml(s.before)}</div>
          <div class="diff-ins">${escapeHtml(s.after)}</div>
        </div>`
      )
      .join("");
    $("rule-preview-box").classList.remove("hidden");
  }

  $("btn-close-preview").addEventListener("click", () => $("rule-preview-box").classList.add("hidden"));
  $("btn-confirm-promote").addEventListener("click", async () => {
    if (!state.pendingPromote) return;
    await apiPost("/api/corrections/promote", state.pendingPromote);
    $("rule-preview-box").classList.add("hidden");
    showToast("已寫入 tw_dict.yaml 並即時重新載入管線");
    loadCorrections();
    loadTwDict();
  });
  $("btn-refresh-corr").addEventListener("click", loadCorrections);

  async function loadTwDict() {
    const data = await apiGet("/api/tw-dict");
    $("tw-dict-list").innerHTML = (data.rules || [])
      .map(
        (r) => `<div class="seg-card" style="display:flex;justify-content:space-between;align-items:center">
          <div><code>${escapeHtml(r.source)}</code> → <code>${escapeHtml(r.target)}</code> <span class="muted">${escapeHtml(r.note || "")}</span></div>
          <button class="btn small dict-del" data-src="${escapeHtml(r.source)}">移除</button>
        </div>`
      )
      .join("");
    $("tw-dict-list").querySelectorAll(".dict-del").forEach((b) => {
      b.addEventListener("click", async () => {
        await apiPost("/api/tw-dict", { op: "remove", source: b.dataset.src });
        showToast("已移除詞表規則");
        loadTwDict();
      });
    });
  }

  $("btn-dict-preview").addEventListener("click", () => {
    openRulePreview($("dict-src").value.trim(), $("dict-tgt").value.trim(), []);
  });
  $("btn-dict-add").addEventListener("click", async () => {
    const src = $("dict-src").value.trim();
    const tgt = $("dict-tgt").value.trim();
    if (!src || !tgt) return showToast("請填寫來源詞與替換詞");
    await apiPost("/api/tw-dict", { op: "add", source: src, target: tgt });
    $("dict-src").value = "";
    $("dict-tgt").value = "";
    showToast("已新增詞表規則");
    loadTwDict();
  });

  async function runLab() {
    const res = await apiPost("/api/postprocess/preview", {
      raw: $("lab-input").value,
      options: {
        punct_norm: $("lab-punct").checked,
        opencc_config: $("lab-opencc").value,
        tw_glyphs: $("lab-glyphs").checked,
        drop_hesitations: $("lab-hesit").checked,
        fix_misrecognitions: $("lab-terms").checked,
        junction_ellipsis_to_comma: $("lab-join").checked,
      },
    });
    $("lab-steps").innerHTML = (res.steps || [])
      .map(
        (s) => `<div class="lab-step ${s.changed ? "changed" : ""}">
          <div class="job-row-head"><strong>${escapeHtml(s.label)}</strong><span>${s.enabled ? (s.changed ? "有變動" : "無變動") : "停用"}</span></div>
          <div>${renderDiffOps(s.diff_ops)}</div>
        </div>`
      )
      .join("");
  }
  $("btn-run-lab").addEventListener("click", runLab);

  // --- Settings & Architecture ---
  async function loadSettings() {
    const data = await apiGet("/api/settings");
    state.settingsDirty = {};
    const groups = {};
    for (const item of data.items || []) {
      (groups[item.group] ||= []).push(item);
    }
    const modeLabel = {
      live: "即時生效",
      next_capture: "下次錄音生效",
      reload_model: "需重載模型",
    };
    $("settings-form").innerHTML = Object.entries(groups)
      .map(
        ([groupName, items]) => `<div class="card">
          <h2>${escapeHtml(groupName)}</h2>
          ${items
            .map((it) => {
              let inputHtml = "";
              if (it.type === "bool") {
                inputHtml = `<input type="checkbox" class="cfg-input" data-key="${escapeHtml(it.key)}" data-type="bool" ${it.value ? "checked" : ""} />`;
              } else if (it.type === "choice") {
                inputHtml = `<select class="cfg-input" data-key="${escapeHtml(it.key)}" data-type="choice">${it.choices
                  .map((c) => `<option value="${escapeHtml(c)}" ${c === it.value ? "selected" : ""}>${escapeHtml(c)}</option>`)
                  .join("")}</select>`;
              } else if (it.type === "int" || it.type === "float") {
                inputHtml = `<input type="number" class="cfg-input" data-key="${escapeHtml(it.key)}" data-type="${it.type}" step="${it.type === "float" ? "0.05" : "1"}" min="${it.min ?? ""}" max="${it.max ?? ""}" value="${escapeHtml(it.value)}" />`;
              } else {
                inputHtml = `<input type="text" class="cfg-input" data-key="${escapeHtml(it.key)}" data-type="str" value="${escapeHtml(it.value)}" />`;
              }
              return `<div class="setting-row">
                <div class="setting-head">
                  <strong>${escapeHtml(it.label)}</strong>
                  <span class="badge">${modeLabel[it.apply_mode] || it.apply_mode}</span>
                </div>
                <div class="muted">${escapeHtml(it.description)}</div>
                <div>${inputHtml}</div>
              </div>`;
            })
            .join("")}
        </div>`
      )
      .join("");

    $("settings-form").querySelectorAll(".cfg-input").forEach((el) => {
      el.addEventListener("change", () => {
        const key = el.dataset.key;
        const type = el.dataset.type;
        state.settingsDirty[key] =
          type === "bool" ? el.checked : type === "int" ? Number(el.value) : type === "float" ? Number(el.value) : el.value;
      });
    });
  }

  $("btn-reload-settings").addEventListener("click", loadSettings);
  $("btn-save-settings").addEventListener("click", async () => {
    if (!Object.keys(state.settingsDirty).length) return showToast("目前沒有變更");
    const res = await apiPost("/api/settings", { updates: state.settingsDirty });
    state.settingsDirty = {};
    showToast(`已安全儲存 ${res.updated_keys.length} 項設定（並備份 .bak）`);
    loadSettings();
    loadArchitecture();
  });

  async function loadArchitecture() {
    const data = await apiGet("/api/architecture");
    $("arch-diagram").innerHTML = (data.stages || [])
      .map(
        (st, idx) => `<div class="card">
          <div class="job-row-head"><strong>${idx + 1}. ${escapeHtml(st.name)}</strong><span class="badge ok">${escapeHtml(st.decision)}</span></div>
          <div class="muted">${escapeHtml(st.module)}</div>
          <p style="margin:6px 0">${escapeHtml(st.summary)}</p>
          <div class="muted">${Object.entries(st.active_params || {})
            .map(([k, v]) => `<code>${escapeHtml(k)}=${escapeHtml(v)}</code>`)
            .join(" ")}</div>
        </div>`
      )
      .join("");
  }

  // Keyboard "/" focuses history search when in history tab
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "/" && document.activeElement.tagName !== "INPUT" && document.activeElement.tagName !== "TEXTAREA") {
      if ($("tab-history").classList.contains("active")) {
        ev.preventDefault();
        $("hist-search").focus();
      }
    }
  });

  // Boot
  connectSSE();
  loadOverview();
})();
