(() => {
  const PERSONA_LABELS = {
    sports_fan: "Sports Fan",
    entertainment_fan: "Entertainment Fan",
    current_affairs_fan: "Current Affairs Fan",
  };
  const PERSONA_LIMITS = {
    sports_fan: 3,
    entertainment_fan: 4,
    current_affairs_fan: 6,
  };

  let state = {
    puzzles: [],
    activeKey: null,
    mode: "play", // "play" | "inspect" | "persona"
    activePersona: "sports_fan",
    selectedWordId: null,
    activeDirection: "across",
    userGrid: {}, // "r,c" -> single uppercase letter
    checkedResults: null, // wordId -> boolean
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
    personaSummary: document.getElementById("persona-summary"),
    cluesAcross: document.getElementById("clues-across"),
    cluesDown: document.getElementById("clues-down"),
    selectedDetail: document.getElementById("selected-detail"),
    personaCards: document.getElementById("persona-cards"),
    loopTbody: document.getElementById("loop-tbody"),
    btnRunLoop: document.getElementById("btn-run-loop"),
    loopNotice: document.getElementById("loop-notice"),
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

  function computeNumberMap(puzzle) {
    const map = {};
    for (const w of puzzle.words) {
      const k = `${w.row - 1},${w.col - 1}`;
      map[k] = w.id.replace(/[AD]$/, "");
    }
    return map;
  }

  function wordCells(word) {
    const dr = word.direction === "down" ? 1 : 0;
    const dc = word.direction === "across" ? 1 : 0;
    const cells = [];
    for (let i = 0; i < word.answer.length; i++) {
      cells.push(`${word.row - 1 + i * dr},${word.col - 1 + i * dc}`);
    }
    return cells;
  }

  function showNotice(el, msg, isError = false) {
    el.textContent = msg;
    el.classList.remove("hidden", "error");
    if (isError) el.classList.add("error");
  }

  function hideNotice(el) {
    el.classList.add("hidden");
  }

  function renderPuzzleDropdown() {
    els.puzzleSelect.innerHTML = "";
    for (const entry of state.puzzles) {
      const opt = document.createElement("option");
      opt.value = entry.key;
      const prefix = entry.group === "live" ? "Live" : entry.group === "final" ? "Final" : "Train";
      opt.textContent = `${prefix} · ${entry.puzzle.puzzle_id} (${entry.puzzle.news_date})`;
      if (entry.key === state.activeKey) opt.selected = true;
      els.puzzleSelect.appendChild(opt);
    }
  }

  function renderGrid() {
    const entry = getActiveEntry();
    if (!entry) return;
    const puzzle = entry.puzzle;
    const numMap = computeNumberMap(puzzle);
    const activeWord = puzzle.words.find((w) => w.id === state.selectedWordId) || puzzle.words[0];
    const activeCells = new Set(activeWord ? wordCells(activeWord) : []);

    // Persona attempt lookup if in persona mode
    const personaPlay = puzzle.plays.find((p) => p.persona === state.activePersona);
    const personaWordState = {};
    if (state.mode === "persona" && personaPlay) {
      const truth = Object.fromEntries(puzzle.words.map((w) => [w.id, w.answer]));
      for (const att of personaPlay.attempts) {
        personaWordState[att.word] = att.guess === truth[att.word] ? "solved" : "missed";
      }
    }

    const cellHighlight = {};
    if (state.mode === "persona") {
      for (const w of puzzle.words) {
        const st = personaWordState[w.id];
        if (!st) continue;
        for (const cKey of wordCells(w)) {
          if (cellHighlight[cKey] !== "solved") cellHighlight[cKey] = st;
        }
      }
    } else if (state.mode === "play" && state.checkedResults) {
      for (const w of puzzle.words) {
        const ok = state.checkedResults[w.id];
        for (const cKey of wordCells(w)) {
          if (cellHighlight[cKey] !== "wrong") cellHighlight[cKey] = ok ? "solved" : "wrong";
        }
      }
    }

    els.grid.innerHTML = "";
    for (let r = 0; r < 9; r++) {
      for (let c = 0; c < 9; c++) {
        const ch = puzzle.grid[r][c];
        const cellKey = `${r},${c}`;
        const cellEl = document.createElement("div");
        cellEl.className = "cell";

        if (ch === "#") {
          cellEl.classList.add("block");
          els.grid.appendChild(cellEl);
          continue;
        }

        if (activeCells.has(cellKey)) cellEl.classList.add("in-word");
        if (cellHighlight[cellKey] === "solved") cellEl.classList.add("correct-cell");
        if (cellHighlight[cellKey] === "missed" || cellHighlight[cellKey] === "wrong") {
          cellEl.classList.add("wrong-cell");
        }

        if (numMap[cellKey]) {
          const numSpan = document.createElement("span");
          numSpan.className = "cell-num";
          numSpan.textContent = numMap[cellKey];
          cellEl.appendChild(numSpan);
        }

        if (state.mode === "play") {
          const inp = document.createElement("input");
          inp.type = "text";
          inp.maxLength = 1;
          inp.className = "cell-input";
          inp.value = state.userGrid[cellKey] || "";
          inp.setAttribute("aria-label", `Row ${r + 1} Column ${c + 1}`);
          inp.addEventListener("focus", () => selectWordAtCell(r, c));
          inp.addEventListener("input", (e) => {
            const val = e.target.value.replace(/[^a-zA-Z]/g, "").toUpperCase();
            e.target.value = val;
            if (val) state.userGrid[cellKey] = val;
            else delete state.userGrid[cellKey];
            state.checkedResults = null;
            if (val) advanceFocus(r, c);
          });
          inp.addEventListener("keydown", (e) => {
            if (e.key === "Backspace" && !inp.value) {
              stepFocus(r, c, -1);
            }
          });
          cellEl.appendChild(inp);
        } else {
          const letterSpan = document.createElement("span");
          letterSpan.className = "cell-letter";
          if (state.mode === "inspect") {
            letterSpan.textContent = ch;
          } else {
            // Persona mode: only show letters from words the persona solved!
            letterSpan.textContent = cellHighlight[cellKey] === "solved" ? ch : "";
          }
          cellEl.appendChild(letterSpan);
          cellEl.addEventListener("click", () => selectWordAtCell(r, c));
        }
        els.grid.appendChild(cellEl);
      }
    }
  }

  function selectWordAtCell(r, c) {
    const entry = getActiveEntry();
    if (!entry) return;
    const matches = entry.puzzle.words.filter((w) => wordCells(w).includes(`${r},${c}`));
    if (!matches.length) return;
    const preferred = matches.find((w) => w.direction === state.activeDirection) || matches[0];
    state.selectedWordId = preferred.id;
    state.activeDirection = preferred.direction;
    renderAllStudio();
  }

  function advanceFocus(r, c) {
    stepFocus(r, c, 1);
  }

  function stepFocus(r, c, delta) {
    const entry = getActiveEntry();
    if (!entry) return;
    const word = entry.puzzle.words.find((w) => w.id === state.selectedWordId);
    if (!word) return;
    const cells = wordCells(word);
    const idx = cells.indexOf(`${r},${c}`);
    const nextIdx = idx + delta;
    if (nextIdx >= 0 && nextIdx < cells.length) {
      const [nr, nc] = cells[nextIdx].split(",").map(Number);
      const gridIndex = nr * 9 + nc;
      const cellEl = els.grid.children[gridIndex];
      const inp = cellEl && cellEl.querySelector("input");
      if (inp) inp.focus();
    }
  }

  function renderCluesAndDetails() {
    const entry = getActiveEntry();
    if (!entry) return;
    const puzzle = entry.puzzle;

    els.puzzleTitle.textContent = `${puzzle.puzzle_id} · ${puzzle.news_date}`;
    const topics = puzzle.words.reduce((acc, w) => {
      acc[w.topic] = (acc[w.topic] || 0) + 1;
      return acc;
    }, {});
    els.puzzleMeta.textContent = Object.entries(topics)
      .map(([k, v]) => `${k.replace("_", " ")} (${v})`)
      .join(" · ");

    els.validatorBadge.textContent = entry.valid ? "PASS" : "FAIL";
    els.validatorBadge.classList.toggle("fail", !entry.valid);

    const personaPlay = puzzle.plays.find((p) => p.persona === state.activePersona);
    const personaStatus = {};
    if (state.mode === "persona" && personaPlay) {
      const truth = Object.fromEntries(puzzle.words.map((w) => [w.id, w.answer]));
      personaPlay.attempts.forEach((att, idx) => {
        personaStatus[att.word] = {
          ok: att.guess === truth[att.word],
          guess: att.guess,
          step: idx + 1,
        };
      });
    }

    const renderList = (ul, list) => {
      ul.innerHTML = "";
      for (const w of list) {
        const li = document.createElement("li");
        li.className = "clue-item" + (w.id === state.selectedWordId ? " active" : "");
        let tagHtml = "";
        if (state.mode === "inspect") {
          tagHtml = `<span class="clue-tag">${escapeHtml(w.answer)}</span>`;
        } else if (state.mode === "persona") {
          const st = personaStatus[w.id];
          if (st) {
            tagHtml = st.ok
              ? `<span class="clue-tag solved">#${st.step} solved</span>`
              : `<span class="clue-tag missed">#${st.step} miss</span>`;
          } else {
            tagHtml = `<span class="clue-tag">skipped</span>`;
          }
        }
        li.innerHTML = `<span class="clue-id">${escapeHtml(w.id)}</span><span class="clue-text">${escapeHtml(w.clue)}</span> <span class="muted-meta">(${w.answer.length})</span>${tagHtml}`;
        li.addEventListener("click", () => {
          state.selectedWordId = w.id;
          state.activeDirection = w.direction;
          renderAllStudio();
        });
        ul.appendChild(li);
      }
    };

    renderList(els.cluesAcross, puzzle.words.filter((w) => w.direction === "across"));
    renderList(els.cluesDown, puzzle.words.filter((w) => w.direction === "down"));

    const selected = puzzle.words.find((w) => w.id === state.selectedWordId) || puzzle.words[0];
    if (selected) {
      const answerInfo = state.mode === "inspect"
        ? ` · Answer: <strong>${escapeHtml(selected.answer)}</strong>`
        : "";
      els.selectedDetail.innerHTML = `
        <div><strong>${escapeHtml(selected.id)}</strong> · Topic: <code>${escapeHtml(selected.topic)}</code>${answerInfo}</div>
        <div style="margin-top:4px;">Source (${escapeHtml(selected.source.published_date)}):
          <a href="${escapeHtml(selected.source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(selected.source.title)}</a>
        </div>
      `;
    }

    // Persona overview cards
    els.personaCards.innerHTML = "";
    for (const p of puzzle.plays) {
      const inTarget = p.words_solved >= 5 && p.words_solved <= 6;
      const div = document.createElement("div");
      div.className = "p-card";
      div.innerHTML = `
        <div class="p-name">${escapeHtml(PERSONA_LABELS[p.persona] || p.persona)}</div>
        <div class="p-score ${inTarget ? "in-target" : "off-target"}">${p.words_solved}/8</div>
        <div class="p-sub">limit ${PERSONA_LIMITS[p.persona]} · ${p.gave_up ? "gave up" : "finished"}</div>
      `;
      div.addEventListener("click", () => {
        state.mode = "persona";
        state.activePersona = p.persona;
        syncModeButtons();
        renderAllStudio();
      });
      div.style.cursor = "pointer";
      els.personaCards.appendChild(div);
    }

    // Persona bar pills
    els.personaPills.innerHTML = "";
    for (const p of puzzle.plays) {
      const btn = document.createElement("button");
      btn.className = "pill-btn" + (p.persona === state.activePersona ? " active" : "");
      btn.textContent = `${PERSONA_LABELS[p.persona]} (${p.words_solved}/8)`;
      btn.addEventListener("click", () => {
        state.activePersona = p.persona;
        renderAllStudio();
      });
      els.personaPills.appendChild(btn);
    }

    if (personaPlay) {
      els.personaSummary.textContent =
        `Attempted ${personaPlay.attempts.length}/8 clues · Solved ${personaPlay.words_solved} · ` +
        (personaPlay.gave_up
          ? `Gave up upon reaching ${PERSONA_LIMITS[personaPlay.persona]} consecutive misses.`
          : `Completed without hitting miss limit (${PERSONA_LIMITS[personaPlay.persona]}).`);
    }
  }

  function syncModeButtons() {
    els.modeButtons.forEach((b) => b.classList.toggle("active", b.dataset.mode === state.mode));
    els.playControls.classList.toggle("hidden", state.mode !== "play");
    els.personaControls.classList.toggle("hidden", state.mode !== "persona");
  }

  function renderAllStudio() {
    syncModeButtons();
    renderGrid();
    renderCluesAndDetails();
  }

  function renderLoopTab(roundsOverride = null, stateOverride = null, logOverride = null) {
    const trainingPuzzles = state.puzzles
      .filter((e) => e.group === "training")
      .sort((a, b) => a.puzzle.puzzle_id.localeCompare(b.puzzle.puzzle_id));

    const rows = roundsOverride || trainingPuzzles.map((e, i) => ({
      round: i + 1,
      news_date: e.puzzle.news_date,
      plays: e.puzzle.plays,
      valid: e.valid,
    }));

    els.loopTbody.innerHTML = "";
    for (const r of rows) {
      const byP = Object.fromEntries(r.plays.map((p) => [p.persona, p]));
      const chip = (p) => {
        const ok = p.words_solved >= 5 && p.words_solved <= 6;
        const cls = ok ? "target" : (p.gave_up ? "miss" : "");
        return `<span class="metric-chip ${cls}">${p.words_solved}/8${p.gave_up ? " · gave up" : ""}</span>`;
      };
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>Round ${r.round}</td>
        <td><code>${escapeHtml(r.news_date)}</code></td>
        <td>${chip(byP.sports_fan)}</td>
        <td>${chip(byP.entertainment_fan)}</td>
        <td>${chip(byP.current_affairs_fan)}</td>
        <td><span class="status-badge ${r.valid ? "" : "fail"}">${r.valid ? "PASS" : "FAIL"}</span></td>
      `;
      els.loopTbody.appendChild(tr);
    }

    els.policyJson.textContent = JSON.stringify(stateOverride || state.creatorState, null, 2);
    els.improvementLogView.innerHTML = renderSimpleMarkdown(logOverride || state.improvementLog);
  }

  async function loadInitialState() {
    const res = await fetch("/api/state");
    const data = await res.json();
    state.puzzles = data.puzzles || [];
    state.creatorState = data.creator_state || {};
    state.improvementLog = data.improvement_log || "";
    state.summary = data.summary || "";
    if (state.puzzles.length && !state.activeKey) {
      state.activeKey = state.puzzles[0].key;
      state.selectedWordId = state.puzzles[0].puzzle.words[0]?.id || null;
    }
    renderPuzzleDropdown();
    renderAllStudio();
    renderLoopTab();
    els.summaryView.innerHTML = renderSimpleMarkdown(state.summary);
    const active = getActiveEntry();
    if (active) {
      els.validatorInput.value = JSON.stringify(active.puzzle, null, 2);
    }
  }

  // Event wiring
  els.tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.tab;
      els.tabs.forEach((t) => {
        t.classList.toggle("active", t === tab);
        t.setAttribute("aria-selected", t === tab ? "true" : "false");
      });
      els.panels.forEach((p) => p.classList.toggle("active", p.id === `panel-${target}`));
    });
  });

  els.puzzleSelect.addEventListener("change", () => {
    state.activeKey = els.puzzleSelect.value;
    state.userGrid = {};
    state.checkedResults = null;
    els.playFeedback.textContent = "";
    const active = getActiveEntry();
    state.selectedWordId = active?.puzzle.words[0]?.id || null;
    renderAllStudio();
  });

  els.modeButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      state.mode = btn.dataset.mode;
      renderAllStudio();
    });
  });

  els.btnCheckGrid.addEventListener("click", () => {
    const entry = getActiveEntry();
    if (!entry) return;
    const results = {};
    let solved = 0;
    for (const w of entry.puzzle.words) {
      const cells = wordCells(w);
      const guess = cells.map((k) => state.userGrid[k] || "").join("");
      const ok = guess === w.answer;
      results[w.id] = ok;
      if (ok) solved++;
    }
    state.checkedResults = results;
    els.playFeedback.textContent = `${solved} of ${entry.puzzle.words.length} words correct`;
    renderGrid();
  });

  els.btnRevealWord.addEventListener("click", () => {
    const entry = getActiveEntry();
    if (!entry) return;
    const w = entry.puzzle.words.find((item) => item.id === state.selectedWordId);
    if (!w) return;
    wordCells(w).forEach((k, idx) => {
      state.userGrid[k] = w.answer[idx];
    });
    state.checkedResults = null;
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
    hideNotice(els.studioNotice);
    els.btnGenerate.disabled = true;
    els.btnGenerate.textContent = "Generating…";
    try {
      const res = await fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ date: dateVal, refresh: els.refreshNews.checked }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Generation failed");
      state.puzzles = state.puzzles.filter((p) => p.key !== data.key);
      state.puzzles.unshift(data);
      state.activeKey = data.key;
      state.userGrid = {};
      state.checkedResults = null;
      state.selectedWordId = data.puzzle.words[0]?.id || null;
      renderPuzzleDropdown();
      renderAllStudio();
      showNotice(els.studioNotice, `Generated puzzle for ${dateVal} (${data.valid ? "PASS check_puzzle.py" : "FAIL"}).`);
    } catch (err) {
      showNotice(els.studioNotice, `Could not generate puzzle: ${err.message}`, true);
    } finally {
      els.btnGenerate.disabled = false;
      els.btnGenerate.textContent = "Generate";
    }
  });

  els.btnRunLoop.addEventListener("click", async () => {
    hideNotice(els.loopNotice);
    els.btnRunLoop.disabled = true;
    els.btnRunLoop.textContent = "Running 5 rounds…";
    try {
      const res = await fetch("/api/run-loop", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Loop failed");
      renderLoopTab(data.rounds, data.creator_state, data.improvement_log);
      showNotice(els.loopNotice, "Completed 5-round code-driven self-improvement loop.");
    } catch (err) {
      showNotice(els.loopNotice, `Error: ${err.message}`, true);
    } finally {
      els.btnRunLoop.disabled = false;
      els.btnRunLoop.textContent = "Re-run 5 Rounds Live";
    }
  });

  els.btnLoadCurrent.addEventListener("click", () => {
    const active = getActiveEntry();
    if (active) {
      els.validatorInput.value = JSON.stringify(active.puzzle, null, 2);
      els.validatorOutput.innerHTML = "";
    }
  });

  els.btnValidateJson.addEventListener("click", async () => {
    let parsed;
    try {
      parsed = JSON.parse(els.validatorInput.value);
    } catch (err) {
      els.validatorOutput.innerHTML = `<span class="status-badge fail">INVALID JSON</span> ${escapeHtml(err.message)}`;
      return;
    }
    try {
      const res = await fetch("/api/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ puzzle: parsed }),
      });
      if (!res.ok) {
        const txt = await res.text();
        throw new Error(`HTTP ${res.status}: ${txt.slice(0, 120)}`);
      }
      const data = await res.json();
      if (data.valid) {
        els.validatorOutput.innerHTML = `<span class="status-badge">PASS</span> Every <code>check_puzzle.py</code> invariant satisfied.`;
      } else {
        els.validatorOutput.innerHTML = `<span class="status-badge fail">FAIL</span><ul>${data.errors.map((e) => `<li>${escapeHtml(e)}</li>`).join("")}</ul>`;
      }
    } catch (err) {
      els.validatorOutput.innerHTML = `<span class="status-badge fail">ERROR</span> ${escapeHtml(err.message)}`;
    }
  });

  loadInitialState();
})();
