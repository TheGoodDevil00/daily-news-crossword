(() => {
  const PERSONA_LABELS = {
    sports_fan: "Sports fan",
    entertainment_fan: "Entertainment fan",
    current_affairs_fan: "Current affairs fan",
  };
  const PERSONA_LIMITS = {
    sports_fan: 3,
    entertainment_fan: 4,
    current_affairs_fan: 6,
  };
  const PERSONA_COLORS = {
    sports_fan: "#1f5c43",
    entertainment_fan: "#7a4287",
    current_affairs_fan: "#24517a",
  };

  const state = {
    puzzles: [],
    activeKey: null,
    mode: "play", // "play" | "inspect" | "persona"
    activePersona: "sports_fan",
    replayStep: 8,
    selectedWordId: null,
    userGrid: {},
    checkedResults: null,
    creatorState: {},
    improvementLog: "",
    summary: "",
  };

  const els = {
    tabs: document.querySelectorAll(".tab"),
    panels: document.querySelectorAll(".panel"),
    puzzleSelect: document.getElementById("puzzle-select"),
    validatorBadge: document.getElementById("validator-badge"),
    generateDate: document.getElementById("generate-date"),
    refreshNews: document.getElementById("refresh-news"),
    btnGenerate: document.getElementById("btn-generate"),
    studioNotice: document.getElementById("studio-notice"),
    puzzleTitle: document.getElementById("puzzle-title"),
    puzzleMeta: document.getElementById("puzzle-meta"),
    modeButtons: document.querySelectorAll(".seg-btn"),
    grid: document.getElementById("crossword-grid"),
    playControls: document.getElementById("play-controls"),
    btnCheckGrid: document.getElementById("btn-check-grid"),
    btnRevealWord: document.getElementById("btn-reveal-word"),
    btnClearGrid: document.getElementById("btn-clear-grid"),
    playFeedback: document.getElementById("play-feedback"),
    personaControls: document.getElementById("persona-controls"),
    personaPills: document.getElementById("persona-pills"),
    replaySlider: document.getElementById("replay-slider"),
    replayStepLabel: document.getElementById("replay-step-label"),
    btnStepPrev: document.getElementById("btn-step-prev"),
    btnStepNext: document.getElementById("btn-step-next"),
    personaSummary: document.getElementById("persona-summary"),
    cluesAcross: document.getElementById("clues-across"),
    cluesDown: document.getElementById("clues-down"),
    selectedDetail: document.getElementById("selected-detail"),
    personaCards: document.getElementById("persona-cards"),
    trajectoryChart: document.getElementById("trajectory-chart"),
    loopTbody: document.getElementById("loop-tbody"),
    btnRunLoop: document.getElementById("btn-run-loop"),
    loopNotice: document.getElementById("loop-notice"),
    guidelinesList: document.getElementById("guidelines-list"),
    policyJson: document.getElementById("policy-json"),
    improvementLogView: document.getElementById("improvement-log-view"),
    btnLoadCurrent: document.getElementById("btn-load-current"),
    btnValidateJson: document.getElementById("btn-validate-json"),
    validatorInput: document.getElementById("validator-input"),
    validatorOutput: document.getElementById("validator-output"),
    summaryView: document.getElementById("summary-view"),
  };

  function getActiveEntry() {
    return state.puzzles.find((p) => p.key === state.activeKey) || state.puzzles[0] || null;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderSimpleMarkdown(md) {
    const lines = String(md || "").split("\n");
    let html = "";
    let inList = false;
    const inline = (txt) =>
      escapeHtml(txt)
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");

    for (const line of lines) {
      if (line.startsWith("# ")) {
        if (inList) { html += "</ul>"; inList = false; }
        html += `<h1>${inline(line.slice(2))}</h1>`;
      } else if (line.startsWith("## ")) {
        if (inList) { html += "</ul>"; inList = false; }
        html += `<h2>${inline(line.slice(3))}</h2>`;
      } else if (line.startsWith("### ")) {
        if (inList) { html += "</ul>"; inList = false; }
        html += `<h3>${inline(line.slice(4))}</h3>`;
      } else if (line.trim().startsWith("- ")) {
        if (!inList) { html += "<ul>"; inList = true; }
        html += `<li>${inline(line.trim().slice(2))}</li>`;
      } else if (!line.trim()) {
        if (inList) { html += "</ul>"; inList = false; }
      } else {
        if (inList) { html += "</ul>"; inList = false; }
        html += `<p>${inline(line)}</p>`;
      }
    }
    if (inList) html += "</ul>";
    return html;
  }

  function wordCells(word) {
    const dr = word.direction === "down" ? 1 : 0;
    const dc = word.direction === "across" ? 1 : 0;
    const cells = [];
    for (let i = 0; i < word.answer.length; i++) {
      cells.push([word.row - 1 + i * dr, word.col - 1 + i * dc]);
    }
    return cells;
  }

  function computeNumberMap(puzzle) {
    const map = {};
    for (const w of puzzle.words) {
      map[`${w.row - 1},${w.col - 1}`] = w.id.replace(/[AD]$/, "");
    }
    return map;
  }

  function showNotice(el, msg, isError = false) {
    if (!msg) {
      el.classList.add("hidden");
      return;
    }
    el.textContent = msg;
    el.classList.toggle("error", isError);
    el.classList.remove("hidden");
  }

  function renderPuzzleSelector() {
    els.puzzleSelect.innerHTML = "";
    for (const item of state.puzzles) {
      const opt = document.createElement("option");
      opt.value = item.key;
      opt.textContent = `${item.puzzle.puzzle_id} — ${item.puzzle.news_date}`;
      if (item.key === state.activeKey) opt.selected = true;
      els.puzzleSelect.appendChild(opt);
    }
  }

  function getPersonaReplayState(puzzle, personaName, stepCount) {
    const play = (puzzle.plays || []).find((p) => p.persona === personaName);
    if (!play) return { solvedLetters: {}, solvedWords: new Set(), missedWords: new Set(), attempts: [], play: null };
    const wordsById = Object.fromEntries(puzzle.words.map((w) => [w.id, w]));
    const solvedLetters = {};
    const solvedWords = new Set();
    const missedWords = new Set();
    const slice = play.attempts.slice(0, stepCount);
    for (const att of slice) {
      const w = wordsById[att.word];
      if (!w) continue;
      if (att.guess === w.answer) {
        solvedWords.add(w.id);
        wordCells(w).forEach(([r, c], idx) => {
          solvedLetters[`${r},${c}`] = w.answer[idx];
        });
      } else {
        missedWords.add(w.id);
      }
    }
    return { solvedLetters, solvedWords, missedWords, attempts: slice, play };
  }

  function renderGrid() {
    const entry = getActiveEntry();
    if (!entry) return;
    const puzzle = entry.puzzle;
    const numMap = computeNumberMap(puzzle);
    const wordsById = Object.fromEntries(puzzle.words.map((w) => [w.id, w]));
    const selectedWord = wordsById[state.selectedWordId] || puzzle.words[0];
    const selectedCells = new Set(selectedWord ? wordCells(selectedWord).map(([r, c]) => `${r},${c}`) : []);

    let replay = null;
    if (state.mode === "persona") {
      replay = getPersonaReplayState(puzzle, state.activePersona, state.replayStep);
    }

    els.grid.innerHTML = "";
    for (let r = 0; r < 9; r++) {
      for (let c = 0; c < 9; c++) {
        const ch = puzzle.grid[r][c];
        const key = `${r},${c}`;
        const cell = document.createElement("div");
        cell.className = "cell";
        cell.dataset.r = String(r);
        cell.dataset.c = String(c);

        if (ch === "#") {
          cell.classList.add("block");
          els.grid.appendChild(cell);
          continue;
        }

        if (numMap[key]) {
          const num = document.createElement("span");
          num.className = "cell-num";
          num.textContent = numMap[key];
          cell.appendChild(num);
        }

        if (selectedCells.has(key)) cell.classList.add("in-word");

        if (state.mode === "inspect") {
          const span = document.createElement("span");
          span.className = "cell-letter";
          span.textContent = ch;
          cell.appendChild(span);
        } else if (state.mode === "persona" && replay) {
          const span = document.createElement("span");
          span.className = "cell-letter";
          if (replay.solvedLetters[key]) {
            span.textContent = replay.solvedLetters[key];
            cell.classList.add("persona-solved");
          } else {
            span.textContent = "";
          }
          cell.appendChild(span);
        } else {
          const input = document.createElement("input");
          input.type = "text";
          input.maxLength = 1;
          input.className = "cell-input";
          input.value = state.userGrid[key] || "";
          input.setAttribute("aria-label", `Row ${r + 1} Column ${c + 1}`);
          if (state.checkedResults) {
            const val = (state.userGrid[key] || "").toUpperCase();
            if (val === ch) cell.classList.add("correct");
            else if (val) cell.classList.add("wrong");
          }
          input.addEventListener("focus", () => selectCellWord(r, c));
          input.addEventListener("input", (e) => {
            const v = e.target.value.replace(/[^a-zA-Z]/g, "").toUpperCase().slice(-1);
            e.target.value = v;
            state.userGrid[key] = v;
            state.checkedResults = null;
            if (v) advanceFocus(r, c, 1);
          });
          input.addEventListener("keydown", (e) => {
            if (e.key === "Backspace" && !input.value) {
              advanceFocus(r, c, -1);
            }
          });
          cell.appendChild(input);
        }

        cell.addEventListener("click", () => selectCellWord(r, c));
        els.grid.appendChild(cell);
      }
    }
  }

  function selectCellWord(r, c) {
    const entry = getActiveEntry();
    if (!entry) return;
    const matching = entry.puzzle.words.filter((w) =>
      wordCells(w).some(([wr, wc]) => wr === r && wc === c)
    );
    if (!matching.length) return;
    const currentIdx = matching.findIndex((w) => w.id === state.selectedWordId);
    const next = currentIdx >= 0 && matching.length > 1 ? matching[(currentIdx + 1) % matching.length] : matching[0];
    state.selectedWordId = next.id;
    renderClues();
    renderSelectedDetail();
    highlightWordCells();
  }

  function highlightWordCells() {
    const entry = getActiveEntry();
    if (!entry) return;
    const w = entry.puzzle.words.find((x) => x.id === state.selectedWordId);
    const set = new Set(w ? wordCells(w).map(([r, c]) => `${r},${c}`) : []);
    els.grid.querySelectorAll(".cell").forEach((el) => {
      const k = `${el.dataset.r},${el.dataset.c}`;
      el.classList.toggle("in-word", set.has(k));
    });
  }

  function advanceFocus(r, c, step) {
    const entry = getActiveEntry();
    if (!entry) return;
    const w = entry.puzzle.words.find((x) => x.id === state.selectedWordId);
    if (!w) return;
    const cells = wordCells(w);
    const idx = cells.findIndex(([wr, wc]) => wr === r && wc === c);
    if (idx < 0) return;
    const target = cells[idx + step];
    if (!target) return;
    const nextInput = els.grid.querySelector(`.cell[data-r="${target[0]}"][data-c="${target[1]}"] input`);
    if (nextInput) nextInput.focus();
  }

  function renderClues() {
    const entry = getActiveEntry();
    if (!entry) return;
    const puzzle = entry.puzzle;
    els.cluesAcross.innerHTML = "";
    els.cluesDown.innerHTML = "";

    for (const w of puzzle.words) {
      const li = document.createElement("li");
      li.className = "clue-item" + (w.id === state.selectedWordId ? " active" : "");
      li.innerHTML = `<span class="clue-id">${escapeHtml(w.id)}</span><span class="clue-text">${escapeHtml(w.clue)}<span class="clue-len">(${w.answer.length})</span></span>`;
      li.addEventListener("click", () => {
        state.selectedWordId = w.id;
        renderClues();
        renderSelectedDetail();
        renderGrid();
      });
      (w.direction === "across" ? els.cluesAcross : els.cluesDown).appendChild(li);
    }
  }

  function renderSelectedDetail() {
    const entry = getActiveEntry();
    if (!entry) return;
    const w = entry.puzzle.words.find((x) => x.id === state.selectedWordId);
    if (!w) {
      els.selectedDetail.innerHTML = `<p class="muted-meta">Select any clue or square to inspect its topic and published news source.</p>`;
      return;
    }
    const answerHtml = state.mode === "play" ? `${w.answer.length} letters` : `${escapeHtml(w.answer)} (${w.answer.length})`;
    els.selectedDetail.innerHTML = `
      <h4>${escapeHtml(w.id)} · ${escapeHtml(w.topic.replace("_", " "))} · ${answerHtml}</h4>
      <p style="margin: 0 0 6px;">${escapeHtml(w.clue)}</p>
      <p class="muted-meta" style="margin: 0;">
        Source (${escapeHtml(w.source.published_date)}):
        <a href="${escapeHtml(w.source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(w.source.title)}</a>
      </p>
    `;
  }

  function renderPersonaControls() {
    const entry = getActiveEntry();
    if (!entry) return;
    const plays = entry.puzzle.plays || [];
    els.personaPills.innerHTML = "";
    for (const play of plays) {
      const btn = document.createElement("button");
      btn.className = "persona-pill" + (play.persona === state.activePersona ? " active" : "");
      btn.textContent = `${PERSONA_LABELS[play.persona] || play.persona} (${play.words_solved}/8)`;
      btn.addEventListener("click", () => {
        state.activePersona = play.persona;
        state.replayStep = play.attempts.length;
        renderPersonaControls();
        renderGrid();
      });
      els.personaPills.appendChild(btn);
    }

    const activePlay = plays.find((p) => p.persona === state.activePersona) || plays[0];
    if (!activePlay) return;
    const maxSteps = activePlay.attempts.length;
    if (state.replayStep > maxSteps) state.replayStep = maxSteps;
    els.replaySlider.max = String(maxSteps);
    els.replaySlider.value = String(state.replayStep);
    els.replayStepLabel.textContent = `Turn ${state.replayStep} / ${maxSteps}`;

    const wordsById = Object.fromEntries(entry.puzzle.words.map((w) => [w.id, w]));
    const lastAtt = state.replayStep > 0 ? activePlay.attempts[state.replayStep - 1] : null;
    if (!lastAtt) {
      els.personaSummary.textContent = `Start of game — miss limit ${PERSONA_LIMITS[activePlay.persona]}.`;
    } else {
      const w = wordsById[lastAtt.word];
      const ok = w && lastAtt.guess === w.answer;
      const gText = lastAtt.guess ? lastAtt.guess : "(pass)";
      els.personaSummary.innerHTML = `Turn ${state.replayStep}: tried <strong>${escapeHtml(lastAtt.word)}</strong> with <code>${escapeHtml(gText)}</code> — ${ok ? "solved" : "missed"}. Final score: <strong>${activePlay.words_solved}/8</strong>${activePlay.gave_up ? " (gave up)" : ""}.`;
    }
  }

  function renderPersonaCards() {
    const entry = getActiveEntry();
    if (!entry) return;
    const puzzle = entry.puzzle;
    const wordsById = Object.fromEntries(puzzle.words.map((w) => [w.id, w]));
    els.personaCards.innerHTML = "";
    for (const play of puzzle.plays || []) {
      const inBand = play.words_solved >= 5 && play.words_solved <= 6;
      const chips = play.attempts
        .map((a) => {
          const ok = wordsById[a.word] && a.guess === wordsById[a.word].answer;
          return `<span class="attempt-chip ${ok ? "hit" : "miss"}" title="${escapeHtml(a.guess || "pass")}">${escapeHtml(a.word)}</span>`;
        })
        .join("");
      const div = document.createElement("div");
      div.className = "p-card";
      div.innerHTML = `
        <div class="p-card-head">
          <span class="p-card-name">${escapeHtml(PERSONA_LABELS[play.persona] || play.persona)}</span>
          <span class="p-card-score ${inBand ? "in-band" : "out-band"}">${play.words_solved}/8</span>
        </div>
        <div class="muted-meta" style="margin:0;">Limit ${PERSONA_LIMITS[play.persona]} · ${play.gave_up ? "Gave up" : "Finished"}</div>
        <div class="attempt-chips">${chips}</div>
      `;
      els.personaCards.appendChild(div);
    }
  }

  function renderStudio() {
    const entry = getActiveEntry();
    if (!entry) return;
    const p = entry.puzzle;
    els.puzzleTitle.textContent = `${p.puzzle_id} — ${p.news_date}`;
    const topics = {};
    for (const w of p.words) topics[w.topic] = (topics[w.topic] || 0) + 1;
    els.puzzleMeta.textContent = Object.entries(topics)
      .map(([k, v]) => `${k.replace("_", " ")}: ${v}`)
      .join(" · ");
    els.validatorBadge.textContent = entry.valid ? "Pass" : "Fail";
    els.validatorBadge.classList.toggle("fail", !entry.valid);

    els.playControls.classList.toggle("hidden", state.mode !== "play");
    els.personaControls.classList.toggle("hidden", state.mode !== "persona");

    renderClues();
    renderSelectedDetail();
    renderPersonaCards();
    if (state.mode === "persona") renderPersonaControls();
    renderGrid();
  }

  function renderTrajectoryChart(orderedEntries) {
    if (!orderedEntries.length) {
      els.trajectoryChart.innerHTML = `<p class="muted-meta">No round data available yet.</p>`;
      return;
    }
    const W = 820;
    const H = 220;
    const padL = 40;
    const padR = 24;
    const padT = 16;
    const padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const n = orderedEntries.length;
    const xAt = (i) => padL + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW);
    const yAt = (v) => padT + plotH - (v / 8) * plotH;

    let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Persona scores across rounds">`;
    // Target band 5..6
    const y6 = yAt(6);
    const y5 = yAt(5);
    svg += `<rect x="${padL}" y="${y6}" width="${plotW}" height="${y5 - y6}" fill="rgba(31,92,67,0.12)" />`;

    // Horizontal grid lines
    for (let v = 0; v <= 8; v += 2) {
      const y = yAt(v);
      svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="rgba(25,24,22,0.10)" stroke-width="1" />`;
      svg += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-family="JetBrains Mono, monospace" font-size="11" fill="#7d786e">${v}</text>`;
    }

    // Divider between training and final
    const firstFinalIdx = orderedEntries.findIndex((e) => e.group === "final");
    if (firstFinalIdx > 0) {
      const xDiv = (xAt(firstFinalIdx - 1) + xAt(firstFinalIdx)) / 2;
      svg += `<line x1="${xDiv}" y1="${padT}" x2="${xDiv}" y2="${H - padB}" stroke="rgba(25,24,22,0.25)" stroke-dasharray="4 4" />`;
      svg += `<text x="${xDiv + 6}" y="${padT + 12}" font-family="Inter, sans-serif" font-size="11" fill="#7d786e">Unseen final days</text>`;
    }

    // Series lines
    for (const persona of ["sports_fan", "entertainment_fan", "current_affairs_fan"]) {
      const pts = orderedEntries.map((e, i) => {
        const pl = (e.puzzle.plays || []).find((p) => p.persona === persona);
        return [xAt(i), yAt(pl ? pl.words_solved : 0), pl ? pl.words_solved : 0];
      });
      const d = pts.map((pt, i) => `${i === 0 ? "M" : "L"}${pt[0].toFixed(1)},${pt[1].toFixed(1)}`).join(" ");
      svg += `<path d="${d}" fill="none" stroke="${PERSONA_COLORS[persona]}" stroke-width="2.2" />`;
      for (const [x, y, val] of pts) {
        svg += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4" fill="${PERSONA_COLORS[persona]}" stroke="#ffffff" stroke-width="1.5"><title>${PERSONA_LABELS[persona]}: ${val}/8</title></circle>`;
      }
    }

    // X-axis labels
    orderedEntries.forEach((e, i) => {
      svg += `<text x="${xAt(i).toFixed(1)}" y="${H - 10}" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="11" fill="#534f48">${escapeHtml(e.puzzle.puzzle_id)}</text>`;
    });

    svg += "</svg>";
    els.trajectoryChart.innerHTML = svg;
  }

  function renderLoopTab() {
    const training = state.puzzles.filter((p) => p.group === "training").sort((a, b) => a.puzzle.puzzle_id.localeCompare(b.puzzle.puzzle_id));
    const finals = state.puzzles.filter((p) => p.group === "final").sort((a, b) => a.puzzle.puzzle_id.localeCompare(b.puzzle.puzzle_id));
    const ordered = [...training, ...finals];

    renderTrajectoryChart(ordered);

    els.loopTbody.innerHTML = "";
    for (const item of ordered) {
      const p = item.puzzle;
      const byP = Object.fromEntries((p.plays || []).map((x) => [x.persona, x]));
      const fmt = (k) => {
        const pl = byP[k];
        if (!pl) return "—";
        return `${pl.words_solved}/8${pl.gave_up ? " (gave up)" : ""}`;
      };
      const inTarget = ["sports_fan", "entertainment_fan", "current_affairs_fan"].filter(
        (k) => byP[k] && byP[k].words_solved >= 5 && byP[k].words_solved <= 6
      ).length;

      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>${escapeHtml(p.puzzle_id)}</strong></td>
        <td>${escapeHtml(p.news_date)}</td>
        <td class="num">${fmt("sports_fan")}</td>
        <td class="num">${fmt("entertainment_fan")}</td>
        <td class="num">${fmt("current_affairs_fan")}</td>
        <td class="num">${inTarget}/3</td>
        <td><span class="status-tag ${item.valid ? "" : "fail"}">${item.valid ? "Pass" : "Fail"}</span></td>
      `;
      els.loopTbody.appendChild(tr);
    }

    const guidelines = (state.creatorState && state.creatorState.editorial_guidelines) || [];
    if (guidelines.length) {
      els.guidelinesList.innerHTML = `<ol>${guidelines.map((g) => `<li>${escapeHtml(g)}</li>`).join("")}</ol>`;
    } else {
      els.guidelinesList.innerHTML = `<p class="muted-meta" style="margin:0;">No learned guidelines yet.</p>`;
    }

    const compactPolicy = { ...state.creatorState };
    delete compactPolicy.history;
    els.policyJson.textContent = JSON.stringify(compactPolicy, null, 2);
    els.improvementLogView.innerHTML = renderSimpleMarkdown(state.improvementLog);
    els.summaryView.innerHTML = renderSimpleMarkdown(state.summary);
  }

  async function loadState() {
    const res = await fetch("/api/state");
    const data = await res.json();
    state.puzzles = data.puzzles || [];
    state.creatorState = data.creator_state || {};
    state.improvementLog = data.improvement_log || "";
    state.summary = data.summary || "";
    if (!state.activeKey && state.puzzles.length) {
      state.activeKey = state.puzzles[0].key;
      state.selectedWordId = state.puzzles[0].puzzle.words[0]?.id || null;
    }
    renderPuzzleSelector();
    renderStudio();
    renderLoopTab();
  }

  // Event wiring
  els.tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.tab;
      els.tabs.forEach((t) => {
        const active = t.dataset.tab === target;
        t.classList.toggle("active", active);
        t.setAttribute("aria-selected", String(active));
      });
      els.panels.forEach((p) => p.classList.toggle("active", p.id === `panel-${target}`));
    });
  });

  els.puzzleSelect.addEventListener("change", () => {
    state.activeKey = els.puzzleSelect.value;
    state.userGrid = {};
    state.checkedResults = null;
    els.playFeedback.textContent = "";
    const entry = getActiveEntry();
    state.selectedWordId = entry?.puzzle.words[0]?.id || null;
    state.replayStep = 8;
    renderStudio();
  });

  els.modeButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      state.mode = btn.dataset.mode;
      els.modeButtons.forEach((b) => b.classList.toggle("active", b.dataset.mode === state.mode));
      state.replayStep = 8;
      renderStudio();
    });
  });

  els.replaySlider.addEventListener("input", () => {
    state.replayStep = Number(els.replaySlider.value);
    renderPersonaControls();
    renderGrid();
  });

  els.btnStepPrev.addEventListener("click", () => {
    state.replayStep = Math.max(0, state.replayStep - 1);
    renderPersonaControls();
    renderGrid();
  });

  els.btnStepNext.addEventListener("click", () => {
    state.replayStep = Math.min(Number(els.replaySlider.max), state.replayStep + 1);
    renderPersonaControls();
    renderGrid();
  });

  els.btnCheckGrid.addEventListener("click", () => {
    const entry = getActiveEntry();
    if (!entry) return;
    let total = 0;
    let correct = 0;
    for (let r = 0; r < 9; r++) {
      for (let c = 0; c < 9; c++) {
        const ch = entry.puzzle.grid[r][c];
        if (ch === "#") continue;
        total++;
        if ((state.userGrid[`${r},${c}`] || "").toUpperCase() === ch) correct++;
      }
    }
    state.checkedResults = true;
    els.playFeedback.textContent = `${correct} / ${total} letters correct`;
    renderGrid();
  });

  els.btnRevealWord.addEventListener("click", () => {
    const entry = getActiveEntry();
    if (!entry) return;
    const w = entry.puzzle.words.find((x) => x.id === state.selectedWordId);
    if (!w) return;
    wordCells(w).forEach(([r, c], idx) => {
      state.userGrid[`${r},${c}`] = w.answer[idx];
    });
    renderGrid();
  });

  els.btnClearGrid.addEventListener("click", () => {
    state.userGrid = {};
    state.checkedResults = null;
    els.playFeedback.textContent = "";
    renderGrid();
  });

  els.btnGenerate.addEventListener("click", async () => {
    const dateVal = els.generateDate.value;
    if (!dateVal) return;
    els.btnGenerate.disabled = true;
    showNotice(els.studioNotice, `Generating 9x9 puzzle and simulating 3 personas for ${dateVal}...`);
    try {
      const res = await fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ date: dateVal, refresh: els.refreshNews.checked }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Generation failed");
      state.puzzles = [data, ...state.puzzles.filter((p) => p.key !== data.key)];
      state.activeKey = data.key;
      state.selectedWordId = data.puzzle.words[0]?.id || null;
      state.userGrid = {};
      renderPuzzleSelector();
      renderStudio();
      showNotice(els.studioNotice, `Generated ${data.puzzle.puzzle_id} (${data.valid ? "PASS" : "FAIL"}).`);
    } catch (err) {
      showNotice(els.studioNotice, err.message, true);
    } finally {
      els.btnGenerate.disabled = false;
    }
  });

  els.btnRunLoop.addEventListener("click", async () => {
    els.btnRunLoop.disabled = true;
    showNotice(els.loopNotice, "Running 5 autonomous training rounds with live LLM agents...");
    try {
      const res = await fetch("/api/run-loop", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Loop failed");
      state.creatorState = data.creator_state;
      state.improvementLog = data.improvement_log;
      showNotice(els.loopNotice, "Completed 5 live training rounds.");
      renderLoopTab();
    } catch (err) {
      showNotice(els.loopNotice, err.message, true);
    } finally {
      els.btnRunLoop.disabled = false;
    }
  });

  els.btnLoadCurrent.addEventListener("click", () => {
    const entry = getActiveEntry();
    if (!entry) return;
    els.validatorInput.value = JSON.stringify(entry.puzzle, null, 2);
  });

  els.btnValidateJson.addEventListener("click", async () => {
    try {
      const parsed = JSON.parse(els.validatorInput.value);
      const res = await fetch("/api/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ puzzle: parsed }),
      });
      const data = await res.json();
      if (data.valid) {
        els.validatorOutput.innerHTML = `<span class="status-tag">Pass — all checks succeeded</span>`;
      } else {
        els.validatorOutput.innerHTML = `<span class="status-tag fail">Fail</span><ul>${data.errors.map((e) => `<li>${escapeHtml(e)}</li>`).join("")}</ul>`;
      }
    } catch (err) {
      els.validatorOutput.innerHTML = `<span class="status-tag fail">Invalid JSON: ${escapeHtml(err.message)}</span>`;
    }
  });

  loadState().catch((err) => showNotice(els.studioNotice, `Failed to load studio state: ${err.message}`, true));
})();
