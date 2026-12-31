(() => {
  const BACKGROUND = "@background";
  const OTHER = "@other";
  const FPS = 12;

  const CASE = {
    frames: 144,
    segments: [
      { start: 12, end: 36, label: "approach" },
      { start: 43, end: 78, label: "lift" },
      { start: 84, end: 104, label: "transfer" },
      { start: 112, end: 124, label: "lower" }
    ],
    offsets: [-8, -5, -2, 0, 2, 5, 8],
    rates_bp: [9000, 9500, 10000, 10500, 11000]
  };

  const REFERENCE = [
    { start: 18, end: 45, label: "approach" },
    { start: 52, end: 91, label: "lift" },
    { start: 97, end: 119, label: "transfer" },
    { start: 128, end: 141, label: "lower" }
  ];

  // Exact integer math matching framesift/core.py:project()
  function project(kase, offset, rateBp) {
    const boundary = (f) => {
      const val = Math.floor((f * rateBp + 5000) / 10000) + offset;
      return Math.min(kase.frames, Math.max(0, val));
    };
    const result = [];
    for (const row of kase.segments) {
      let start = boundary(row.start);
      const end = boundary(row.end);
      if (start === end) continue;
      if (result.length && result[result.length - 1].end === start && result[result.length - 1].label === row.label) {
        start = result.pop().start;
      }
      result.push({ start, end, label: row.label });
    }
    return result;
  }

  function labelAt(spans, frame) {
    for (const s of spans) {
      if (frame >= s.start && frame < s.end) return s.label;
    }
    return BACKGROUND;
  }

  function spansKey(spans) {
    return spans.map((s) => `${s.start}:${s.end}:${s.label}`).join("|");
  }

  // Exact JS port of framesift/core.py:Agent
  class FrameSiftAgent {
    constructor(kase, budget = 12) {
      this.case = kase;
      this.budget = budget;
      const groups = new Map();
      for (const offset of kase.offsets) {
        for (const rate_bp of kase.rates_bp) {
          const spans = project(kase, offset, rate_bp);
          const key = spansKey(spans);
          if (!groups.has(key)) groups.set(key, { spans, explanations: [] });
          groups.get(key).explanations.push({ offset, rate_bp });
        }
      }
      this.live = Array.from(groups.values());
      this.initial = this.live.length;
      const set = new Set(kase.segments.map((s) => s.label));
      set.add(BACKGROUND);
      set.add(OTHER);
      this.labels = Array.from(set).sort();
      this.history = [];
      this._plan();
    }

    _intervals() {
      const events = new Map();
      const addEvent = (pos, label, delta) => {
        if (!events.has(pos)) events.set(pos, new Map());
        const m = events.get(pos);
        m.set(label, (m.get(label) || 0) + delta);
      };
      const cuts = new Set([0, this.case.frames]);
      for (const h of this.live) {
        for (const s of h.spans) {
          addEvent(s.start, BACKGROUND, -1);
          addEvent(s.start, s.label, 1);
          addEvent(s.end, s.label, -1);
          addEvent(s.end, BACKGROUND, 1);
          cuts.add(s.start);
          cuts.add(s.end);
        }
      }
      const used = new Set(this.history.map((e) => e.frame));
      for (const f of used) {
        cuts.add(f);
        cuts.add(f + 1);
      }
      const sortedCuts = Array.from(cuts).sort((a, b) => a - b);
      const counts = new Map([[BACKGROUND, this.live.length]]);
      const out = [];
      for (let i = 0; i < sortedCuts.length - 1; i += 1) {
        const start = sortedCuts[i];
        const end = sortedCuts[i + 1];
        const ev = events.get(start);
        if (ev) {
          for (const [k, d] of ev.entries()) {
            const next = (counts.get(k) || 0) + d;
            if (next === 0) counts.delete(k);
            else counts.set(k, next);
          }
        }
        if (!used.has(start)) {
          const obj = {};
          for (const [k, v] of counts.entries()) {
            if (v > 0) obj[k] = v;
          }
          out.push({ start, end, counts: obj });
        }
      }
      return out;
    }

    _scoreLess(a, b) {
      for (let i = 0; i < a.length; i += 1) {
        if (a[i] !== b[i]) return a[i] < b[i];
      }
      return false;
    }

    _plan() {
      this.pending = null;
      const checked = new Set(
        this.history.filter((e) => e.kind === "verify" && e.answer !== null).map((e) => e.answer)
      );
      const checks = this.history.filter((e) => e.kind === "verify" && e.answer !== null).length;

      if (this.live.length === 0) {
        this.status = "inconsistent";
        return;
      }
      if (checks >= 2 && this.live.length === 1) {
        this.status = "confirmed";
        return;
      }
      if (this.history.length >= this.budget) {
        this.status = "budget_exhausted";
        return;
      }

      let best = null;
      const verifying = this.live.length === 1;
      for (const { start, end, counts } of this._intervals()) {
        const width = end - start;
        const vals = Object.values(counts);
        let score;
        if (verifying) {
          const lbl = Object.keys(counts)[0];
          score = [checked.has(lbl) ? 1 : 0, lbl === BACKGROUND ? 1 : 0, -width, start];
        } else if (vals.length > 1) {
          const worst = Math.max(...vals);
          const sqSum = vals.reduce((acc, n) => acc + n * n, 0);
          score = [worst, sqSum, -width, start];
        } else {
          continue;
        }
        if (best === null || this._scoreLess(score, best)) {
          best = score;
          this.pending = {
            kind: verifying ? "verify" : "diagnose",
            frame: Math.floor((start + end - 1) / 2),
            predictions: counts
          };
        }
      }
      this.status = this.pending ? "reviewing" : "insufficient_evidence";
    }

    observe(answer) {
      if (!this.pending) return;
      const step = { ...this.pending, predictions: { ...this.pending.predictions } };
      const before = this.live.length;
      if (answer !== null) {
        this.live = this.live.filter((h) => labelAt(h.spans, step.frame) === answer);
      }
      this.history.push({ ...step, answer, before, after: this.live.length });
      this._plan();
    }

    report() {
      const result = {
        status: this.status,
        budget: this.budget,
        initial_timelines: this.initial,
        remaining_timelines: this.live.length,
        history: this.history
      };
      if (this.status === "confirmed") {
        const cand = this.live[0];
        result.proposed_segments = cand.spans;
        result.explanations = cand.explanations;
        result.changed = spansKey(cand.spans) !== spansKey(project(this.case, 0, 10000));
      }
      return result;
    }
  }

  // DOM refs
  const video = document.querySelector("video");
  const slider = document.querySelector("#frame");
  const playBtn = document.querySelector("#play");
  const speedSelect = document.querySelector("#speed");
  const tracksEl = document.querySelector("#tracks");
  const countEl = document.querySelector("#count");
  const timecodeEl = document.querySelector("#timecode");
  const agreementPill = document.querySelector("#agreementPill");

  const offsetSlider = document.querySelector("#offsetSlider");
  const rateSlider = document.querySelector("#rateSlider");
  const offsetVal = document.querySelector("#offsetVal");
  const rateVal = document.querySelector("#rateVal");
  const matchPct = document.querySelector("#matchPct");
  const matchDetail = document.querySelector("#matchDetail");
  const segmentTableBody = document.querySelector("#segmentTableBody");

  let currentFrame = 52;
  let previewOffset = 0;
  let previewRate = 10000;
  let previewSpans = project(CASE, previewOffset, previewRate);

  function renderTrackRow(title, spans, f) {
    const active = spans.find((s) => f >= s.start && f < s.end);
    const activeLabel = active ? active.label : "idle";
    const bars = spans
      .map((s) => {
        const left = (s.start / CASE.frames) * 100;
        const width = ((s.end - s.start) / CASE.frames) * 100;
        const cls = active === s ? "active" : "";
        return `<i class="${cls}" data-label="${s.label}" data-jump="${s.start}" title="${s.label}: [${s.start}, ${s.end})" style="left:${left}%;width:${width}%"></i>`;
      })
      .join("");
    const headLeft = (f / CASE.frames) * 100;
    return `<div><div class="track-head"><span>${title}</span><strong>${activeLabel}</strong></div><div class="rail">${bars}<b style="left:${headLeft}%"></b></div></div>`;
  }

  function display(f) {
    currentFrame = Math.min(CASE.frames - 1, Math.max(0, Number(f)));
    slider.value = currentFrame;
    countEl.textContent = currentFrame;
    timecodeEl.textContent = (currentFrame / FPS).toFixed(2) + "s";

    const origLbl = labelAt(CASE.segments, currentFrame);
    const prevLbl = labelAt(previewSpans, currentFrame);
    const refLbl = labelAt(REFERENCE, currentFrame);

    if (origLbl === refLbl) {
      agreementPill.textContent = `Agree · ${refLbl === BACKGROUND ? "idle" : refLbl}`;
      agreementPill.className = "pill";
    } else {
      agreementPill.textContent = `Drift · ${origLbl === BACKGROUND ? "idle" : origLbl} vs ${refLbl === BACKGROUND ? "idle" : refLbl}`;
      agreementPill.className = "pill pill-warn";
    }

    tracksEl.innerHTML = [
      renderTrackRow("Original annotation", CASE.segments, currentFrame),
      renderTrackRow(`Preview (${(previewRate / 10000).toFixed(2)}×, ${previewOffset >= 0 ? "+" : ""}${previewOffset}f)`, previewSpans, currentFrame),
      renderTrackRow("Reference key", REFERENCE, currentFrame)
    ].join("");

    tracksEl.querySelectorAll("[data-jump]").forEach((el) => {
      el.addEventListener("click", () => seek(el.dataset.jump));
    });
  }

  function seek(f) {
    const target = Math.min(CASE.frames - 1, Math.max(0, Number(f)));
    if (!video.paused) video.pause();
    if (video.readyState >= 1) {
      video.currentTime = (target + 0.25) / FPS;
    }
    display(target);
  }

  function updateTransform() {
    previewOffset = Number(offsetSlider.value);
    previewRate = Number(rateSlider.value);
    offsetVal.textContent = `${previewOffset >= 0 ? "+" : ""}${previewOffset} frames`;
    rateVal.textContent = `${previewRate} bp (${(previewRate / 10000).toFixed(2)}×)`;
    previewSpans = project(CASE, previewOffset, previewRate);

    let matches = 0;
    for (let f = 0; f < CASE.frames; f += 1) {
      if (labelAt(previewSpans, f) === labelAt(REFERENCE, f)) matches += 1;
    }
    const pct = Math.round((matches / CASE.frames) * 100);
    matchPct.textContent = `${pct}%`;
    matchDetail.textContent = `${matches} / ${CASE.frames} frames match reference`;

    segmentTableBody.innerHTML = CASE.segments
      .map((s, i) => {
        const p = previewSpans[i];
        const r = REFERENCE[i];
        const pStr = p ? `[${p.start}, ${p.end})` : "—";
        const rStr = r ? `[${r.start}, ${r.end})` : "—";
        const exact = p && r && p.start === r.start && p.end === r.end;
        return `<tr><td><code>${s.label}</code></td><td>[${s.start}, ${s.end})</td><td style="color:${exact ? "var(--accent)" : "var(--fg)"}">${pStr}${exact ? " ✓" : ""}</td><td>${rStr}</td></tr>`;
      })
      .join("");

    display(currentFrame);
  }

  // Video setup
  slider.addEventListener("input", () => seek(slider.value));
  document.querySelectorAll("[data-frame]").forEach((b) => {
    b.addEventListener("click", () => seek(b.dataset.frame));
  });
  document.querySelectorAll("[data-step]").forEach((b) => {
    b.addEventListener("click", () => seek(currentFrame + Number(b.dataset.step)));
  });
  speedSelect.addEventListener("change", () => {
    video.playbackRate = Number(speedSelect.value);
  });
  playBtn.addEventListener("click", () => {
    video.playbackRate = Number(speedSelect.value);
    if (video.paused) video.play();
    else video.pause();
  });
  video.addEventListener("play", () => {
    playBtn.textContent = "Pause";
    const tick = () => {
      if (!video.paused) {
        display(Math.min(CASE.frames - 1, Math.floor(video.currentTime * FPS)));
        requestAnimationFrame(tick);
      }
    };
    tick();
  });
  video.addEventListener("pause", () => { playBtn.textContent = "Play clip"; });
  video.addEventListener("ended", () => { display(CASE.frames - 1); });
  video.addEventListener("loadedmetadata", () => {
    playBtn.disabled = false;
    seek(currentFrame);
  });
  video.addEventListener("error", () => {
    playBtn.disabled = true;
    playBtn.textContent = "Clip unavailable";
  });

  fetch("pick_place.mp4")
    .then((res) => {
      if (!res.ok) throw new Error("Clip unavailable");
      return res.blob();
    })
    .then((blob) => {
      video.src = URL.createObjectURL(blob);
    })
    .catch(() => {
      playBtn.disabled = true;
      playBtn.textContent = "Clip unavailable";
    });

  // Keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    const tag = document.activeElement?.tagName;
    if (["INPUT", "SELECT", "TEXTAREA", "BUTTON"].includes(tag)) return;
    if (e.key === "ArrowLeft") { e.preventDefault(); seek(currentFrame - 1); }
    else if (e.key === "ArrowRight") { e.preventDefault(); seek(currentFrame + 1); }
    else if (e.key === " ") { e.preventDefault(); if (!playBtn.disabled) playBtn.click(); }
  });

  offsetSlider.addEventListener("input", updateTransform);
  rateSlider.addEventListener("input", updateTransform);
  document.querySelector("#applyBest").addEventListener("click", () => {
    offsetSlider.value = 5;
    rateSlider.value = 11000;
    updateTransform();
  });
  document.querySelector("#resetTransform").addEventListener("click", () => {
    offsetSlider.value = 0;
    rateSlider.value = 10000;
    updateTransform();
  });

  // Adaptive Review Agent UI
  const budgetSelect = document.querySelector("#budgetSelect");
  const agentPhaseLabel = document.querySelector("#agentPhaseLabel");
  const survivorText = document.querySelector("#survivorText");
  const survivorFill = document.querySelector("#survivorFill");
  const agentStatusBox = document.querySelector("#agentStatusBox");
  const agentControls = document.querySelector("#agentControls");
  const answerButtons = document.querySelector("#answerButtons");
  const agentHistoryBody = document.querySelector("#agentHistoryBody");
  const jumpRequestedBtn = document.querySelector("#jumpRequested");
  const downloadReportBtn = document.querySelector("#downloadReport");

  let agent = new FrameSiftAgent(CASE, Number(budgetSelect.value));

  function renderAgent(autoSeek = false) {
    const pct = Math.round((agent.live.length / agent.initial) * 100);
    survivorText.textContent = `${agent.live.length} / ${agent.initial}`;
    survivorFill.style.width = `${Math.max(agent.live.length > 0 ? 4 : 0, pct)}%`;
    downloadReportBtn.disabled = agent.history.length === 0;

    if (agent.status === "reviewing" && agent.pending) {
      const p = agent.pending;
      agentPhaseLabel.textContent = `${p.kind === "verify" ? "Verification check" : "Diagnostic query"} · Step ${agent.history.length + 1} of ${agent.budget}`;
      const chips = Object.entries(p.predictions)
        .sort((a, b) => b[1] - a[1])
        .map(([lbl, n]) => `<div class="pred-chip"><span>${lbl}</span><b>${n} timeline${n === 1 ? "" : "s"}</b></div>`)
        .join("");
      agentStatusBox.innerHTML = `<span class="pill ${p.kind === "verify" ? "pill-blue" : ""}">${p.kind.toUpperCase()}</span><strong>Inspect frame ${p.frame} (${(p.frame / FPS).toFixed(2)}s)</strong><p style="font-size:14px">Select the action actually visible at frame ${p.frame}. Predictions across surviving timelines:</p><div class="prediction-grid">${chips}</div>`;
      agentControls.hidden = false;
      jumpRequestedBtn.disabled = false;
      if (autoSeek) seek(p.frame);

      const options = [...agent.labels, "@skip"];
      answerButtons.innerHTML = options
        .map((lbl) => `<button type="button" class="btn btn-sm" data-answer="${lbl}">${lbl}</button>`)
        .join("");
      answerButtons.querySelectorAll("[data-answer]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const val = btn.dataset.answer === "@skip" ? null : btn.dataset.answer;
          agent.observe(val);
          renderAgent(true);
        });
      });
    } else if (agent.status === "confirmed") {
      const rep = agent.report();
      const ex = rep.explanations.map((e) => `rate=${(e.rate_bp / 10000).toFixed(2)}×, offset=${e.offset >= 0 ? "+" : ""}${e.offset}`).join(" · ");
      agentPhaseLabel.textContent = `Confirmed in ${agent.history.length} reviews`;
      agentStatusBox.innerHTML = `<span class="pill">CONFIRMED</span><strong>Proposed timeline verified</strong><p style="font-size:14px">Matched transform: <code>${ex}</code>. Two independent verification checks agreed.</p>`;
      agentControls.hidden = true;
      jumpRequestedBtn.disabled = true;
      if (rep.explanations.length) {
        offsetSlider.value = rep.explanations[0].offset;
        rateSlider.value = rep.explanations[0].rate_bp;
        updateTransform();
      }
    } else {
      agentPhaseLabel.textContent = `Ended · ${agent.status}`;
      agentStatusBox.innerHTML = `<span class="pill pill-danger">${agent.status.toUpperCase()}</span><strong>Review did not confirm a timeline</strong><p style="font-size:14px">Answers either conflicted with every transform in the search grid or reached the configured budget limit.</p>`;
      agentControls.hidden = true;
      jumpRequestedBtn.disabled = true;
    }

    if (agent.history.length === 0) {
      agentHistoryBody.innerHTML = `<tr><td colspan="6" style="color:var(--muted);text-align:center">No answers recorded yet. Answer the prompt above or click “Auto-run with reference key”.</td></tr>`;
    } else {
      agentHistoryBody.innerHTML = agent.history
        .map((h, idx) => {
          const preds = Object.entries(h.predictions).map(([k, v]) => `${k}:${v}`).join(", ");
          return `<tr><td>${idx + 1}</td><td><span class="pill ${h.kind === "verify" ? "pill-blue" : ""}">${h.kind}</span></td><td><code>${h.frame}</code></td><td><code>${h.answer === null ? "@skip" : h.answer}</code></td><td>${h.before} → ${h.after}</td><td style="font-size:12px;color:var(--muted)">${preds}</td></tr>`;
        })
        .join("");
    }
  }

  function resetAgent() {
    agent = new FrameSiftAgent(CASE, Number(budgetSelect.value));
    renderAgent(false);
  }

  budgetSelect.addEventListener("change", resetAgent);
  document.querySelector("#agentReset").addEventListener("click", resetAgent);
  jumpRequestedBtn.addEventListener("click", () => {
    if (agent.pending) seek(agent.pending.frame);
  });
  document.querySelector("#agentAuto").addEventListener("click", () => {
    agent = new FrameSiftAgent(CASE, Number(budgetSelect.value));
    let guard = 0;
    while (agent.status === "reviewing" && agent.pending && guard < 30) {
      agent.observe(labelAt(REFERENCE, agent.pending.frame));
      guard += 1;
    }
    renderAgent(false);
  });
  downloadReportBtn.addEventListener("click", () => {
    const blob = new Blob([JSON.stringify(agent.report(), null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "framesift-review-report.json";
    a.click();
    URL.revokeObjectURL(url);
  });

  // Copy buttons
  document.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.copy);
      if (!target) return;
      navigator.clipboard?.writeText(target.textContent.trim()).then(() => {
        const old = btn.textContent;
        btn.textContent = "Copied ✓";
        setTimeout(() => { btn.textContent = old; }, 1400);
      });
    });
  });

  updateTransform();
  renderAgent(false);
})();
