/* CineFlow Studio — Guided 5-Step Workflow Application Logic */

const state = {
  rules: null,
  flowGuide: null,
  assets: [],
  projects: [],
  currentProject: null,
  currentStep: "step-1",
  currentShotIndex: 0, // 0-based index for Focus Mode in Step 4
  focusMode: true,     // true = 1 shot at a time (recommended), false = all shots
  selectedGlobalAssetIds: new Set(),
  selectedFile: null,
};

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 2500);
}

async function copyText(text, label = "Copié !") {
  await navigator.clipboard.writeText(text);
  showToast(label);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, options);
  if (!res.ok) {
    let detail = `Erreur HTTP ${res.status}`;
    try {
      const err = await res.json();
      if (err.detail) detail = err.detail;
    } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

/* Local per-project progress helpers (Master Asset checkboxes, 4A/4B sub-steps, Step 5 EDL trim checkboxes) */
function getLocalProgress(slug) {
  try {
    return JSON.parse(localStorage.getItem(`cineflow_prog_${slug}`) || "{}");
  } catch {
    return {};
  }
}

function saveLocalProgress(slug, patch) {
  const cur = getLocalProgress(slug);
  const next = { ...cur, ...patch };
  localStorage.setItem(`cineflow_prog_${slug}`, JSON.stringify(next));
  return next;
}

/* ---------------- STEP NAVIGATION ---------------- */

function goToStep(stepId) {
  state.currentStep = stepId;
  document.querySelectorAll(".step-panel").forEach((p) => p.classList.remove("active"));
  document.getElementById(stepId)?.classList.add("active");

  document.querySelectorAll(".step-pill").forEach((pill) => {
    pill.classList.toggle("active", pill.dataset.step === stepId);
  });

  if (stepId === "step-3" && state.currentProject) renderStep3Masters();
  if (stepId === "step-4" && state.currentProject) renderStep4Shots();
  if (stepId === "step-5" && state.currentProject) renderStep5Edl();

  window.scrollTo({ top: 0, behavior: "smooth" });
}

function updateStepperProgressBadges() {
  const p = state.currentProject;
  const pills = {
    s1: document.querySelector('.step-pill[data-step="step-1"]'),
    s2: document.querySelector('.step-pill[data-step="step-2"]'),
    s3: document.querySelector('.step-pill[data-step="step-3"]'),
    s4: document.querySelector('.step-pill[data-step="step-4"]'),
    s5: document.querySelector('.step-pill[data-step="step-5"]'),
  };
  Object.values(pills).forEach((el) => el?.classList.remove("completed"));

  if (!p) return;

  pills.s1?.classList.add("completed");

  const globalIds = p.casting?.global_asset_ids || [];
  if (globalIds.length > 0) pills.s2?.classList.add("completed");

  const prog = getLocalProgress(p.slug);
  const masters = p.nano_banana_master_ingredients || [];
  const checkedMasters = prog.masters || {};
  if (masters.length > 0 && masters.every((_, idx) => checkedMasters[idx])) {
    pills.s3?.classList.add("completed");
  }

  const shots = p.shots || [];
  const doneShots = shots.filter((s) => s.completed_in_flow).length;
  document.getElementById("stepper-shot-progress").textContent = `${doneShots}/${shots.length} validés`;
  if (shots.length > 0 && doneShots === shots.length) {
    pills.s4?.classList.add("completed");
  }

  const trimmed = prog.edl || {};
  if (shots.length > 0 && shots.every((s) => trimmed[s.shot_number])) {
    pills.s5?.classList.add("completed");
  }
}

/* ---------------- INITIALIZATION ---------------- */

async function initApp() {
  bindNavigation();
  bindImportForms();
  bindAssetForm();
  bindStudioControls();

  state.rules = await apiFetch("/api/rules");
  try {
    state.flowGuide = await apiFetch("/api/flow-guide");
    renderFlowGuide(state.flowGuide);
  } catch (_) {}

  populateStyleLockSelect();
  await refreshAssets();
  await refreshProjectsList();

  if (state.projects.length > 0) {
    // Open directly on the user's current active workflow step (Step 3 if masters not done, else Step 4)
    await loadProject(state.projects[0].slug, true);
  } else {
    goToStep("step-1");
  }
}

function bindNavigation() {
  document.querySelectorAll(".step-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      if (!state.currentProject && pill.dataset.step !== "step-1" && pill.dataset.step !== "step-2") {
        showToast("Importe ou sélectionne d'abord une vidéo à l'Étape 1.");
        return;
      }
      goToStep(pill.dataset.step);
    });
  });

  document.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.addEventListener("click", () => goToStep(btn.dataset.goto));
  });

  document.getElementById("new-project-btn").addEventListener("click", () => goToStep("step-1"));
  document.getElementById("open-guide-btn").addEventListener("click", () => goToStep("step-guide"));
  document.getElementById("refresh-projects-btn").addEventListener("click", refreshProjectsList);

  document.getElementById("copy-agy-global-btn").addEventListener("click", () => {
    const slug = state.currentProject?.slug || "<nom-du-projet>";
    const cmd = `Analyse visuellement chaque plan du projet "${slug}" avec le skill cineflow-director et adapte les prompts Google Flow à mes assets.`;
    copyText(cmd, "Commande copiée ! Colle-la dans le chat Antigravity (100 % gratuit).");
  });

  document.getElementById("step2-next-btn").addEventListener("click", async () => {
    if (state.currentProject) {
      await applyGlobalCasting(false);
      goToStep("step-3");
    } else {
      goToStep("step-1");
    }
  });

  document.getElementById("finish-celebrate-btn").addEventListener("click", () => {
    showToast("Bravo ! Ton film est prêt à être exporté en 1080p/4K dans Google Flow !");
  });
}

function populateStyleLockSelect() {
  const sel = document.getElementById("style-lock-select");
  sel.innerHTML = "";
  const locks = state.rules?.default_style_locks || {};
  Object.entries(locks).forEach(([key, info]) => {
    const opt = document.createElement("option");
    opt.value = key;
    opt.textContent = info.name;
    sel.appendChild(opt);
  });
}

/* ---------------- PROJECTS SIDEBAR ---------------- */

async function refreshProjectsList() {
  const data = await apiFetch("/api/projects");
  state.projects = data.projects || [];
  const list = document.getElementById("projects-list");
  if (!state.projects.length) {
    list.innerHTML = `<div class="empty-hint">Aucune vidéo analysée.</div>`;
    return;
  }

  list.innerHTML = "";
  state.projects.forEach((p) => {
    const item = document.createElement("div");
    item.className = `project-item ${state.currentProject?.slug === p.slug ? "active" : ""}`;
    const thumbHtml = p.thumbnail
      ? `<img class="project-thumb" src="${p.thumbnail}" alt="" />`
      : `<div class="project-thumb"></div>`;
    item.innerHTML = `
      ${thumbHtml}
      <div class="project-item-info">
        <div class="project-item-title">${escapeHtml(p.title)}</div>
        <div class="project-item-meta">${p.completed_shots}/${p.shot_count} plans &bull; ${p.duration_sec}s</div>
      </div>
    `;
    item.addEventListener("click", () => loadProject(p.slug, true));
    list.appendChild(item);
  });
}

async function loadProject(slug, autoPickStep = true) {
  const project = await apiFetch(`/api/projects/${slug}`);
  state.currentProject = project;
  state.selectedGlobalAssetIds = new Set(project.casting?.global_asset_ids || []);

  // Pick first unfinished shot for Focus Mode
  const firstPendingIdx = (project.shots || []).findIndex((s) => !s.completed_in_flow);
  state.currentShotIndex = firstPendingIdx >= 0 ? firstPendingIdx : 0;

  if (project.casting?.style_lock_key) {
    document.getElementById("style-lock-select").value = project.casting.style_lock_key;
  }

  // Show Step 1 quick-continue banner
  document.getElementById("step1-continue-box").classList.remove("hidden");
  document.getElementById("step1-active-summary").textContent =
    `Projet actif : ${project.title} (${project.shots.length} plans • ${project.metadata.duration_sec}s)`;

  renderCastingPills();
  renderStep3Masters();
  renderStep4Shots();
  renderStep5Edl();
  updateStepperProgressBadges();
  await refreshProjectsList();

  if (autoPickStep) {
    const prog = getLocalProgress(project.slug);
    const masters = project.nano_banana_master_ingredients || [];
    const mastersDone = masters.length > 0 && masters.every((_, idx) => (prog.masters || {})[idx]);
    const allShotsDone = project.shots.length > 0 && project.shots.every((s) => s.completed_in_flow);

    if (allShotsDone) goToStep("step-5");
    else if (mastersDone || masters.length === 0) goToStep("step-4");
    else goToStep("step-3");
  }
}

/* ---------------- STEP 1: IMPORT & ANALYZE ---------------- */

function bindImportForms() {
  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("video-file-input");
  const label = document.getElementById("dropzone-label");

  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer.files?.length) {
      state.selectedFile = e.dataTransfer.files[0];
      label.textContent = `Fichier prêt : ${state.selectedFile.name}`;
    }
  });
  fileInput.addEventListener("change", () => {
    if (fileInput.files?.length) {
      state.selectedFile = fileInput.files[0];
      label.textContent = `Fichier prêt : ${state.selectedFile.name}`;
    }
  });

  document.getElementById("upload-analyze-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.selectedFile) {
      alert("Sélectionne ou glisse d'abord un fichier vidéo.");
      return;
    }
    const fd = new FormData();
    fd.append("video", state.selectedFile);
    fd.append("project_name", document.getElementById("upload-project-name").value.trim());
    await runAnalysisRequest("/api/analyze/upload", { method: "POST", body: fd });
  });

  document.getElementById("url-analyze-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const url = document.getElementById("video-url-input").value.trim();
    const project_name = document.getElementById("url-project-name").value.trim() || null;
    await runAnalysisRequest("/api/analyze/url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, project_name }),
    });
  });
}

async function runAnalysisRequest(endpoint, fetchOptions) {
  const banner = document.getElementById("analysis-progress");
  banner.classList.remove("hidden");
  try {
    const project = await apiFetch(endpoint, fetchOptions);
    await loadProject(project.slug, false);
    goToStep("step-2");
    showToast(`Vidéo découpée en ${project.shots.length} plans ! Passons à l'Étape 2.`);
  } catch (err) {
    alert(err.message);
  } finally {
    banner.classList.add("hidden");
  }
}

/* ---------------- STEP 2: ASSETS & CASTING ---------------- */

async function refreshAssets() {
  const data = await apiFetch("/api/assets");
  state.assets = data.assets || [];
  renderAssetsGallery();
  renderCastingPills();
}

function bindAssetForm() {
  document.getElementById("asset-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData();
    fd.append("asset_id", document.getElementById("asset-id").value);
    fd.append("name", document.getElementById("asset-name").value);
    fd.append("category", document.getElementById("asset-category").value);
    fd.append("flow_tag", document.getElementById("asset-tag").value);
    fd.append("visual_dna", document.getElementById("asset-dna").value);
    fd.append("notes_fr", document.getElementById("asset-notes").value);
    const imgFile = document.getElementById("asset-image").files[0];
    if (imgFile) fd.append("image", imgFile);

    await apiFetch("/api/assets", { method: "POST", body: fd });
    resetAssetForm();
    await refreshAssets();
    showToast("Asset enregistré dans ta bibliothèque !");
  });

  document.getElementById("asset-reset-btn").addEventListener("click", resetAssetForm);
}

function resetAssetForm() {
  document.getElementById("asset-form").reset();
  document.getElementById("asset-id").value = "";
  document.getElementById("asset-form-title").textContent = "+ Créer / Modifier un Asset";
}

function renderCastingPills() {
  const wrap = document.getElementById("casting-assets-pills");
  if (!wrap) return;
  wrap.innerHTML = "";
  state.assets.forEach((a) => {
    const pill = document.createElement("span");
    const selected = state.selectedGlobalAssetIds.has(a.id);
    pill.className = `cast-pill ${selected ? "selected" : ""}`;
    pill.textContent = `${selected ? "✓ " : ""}${a.name}`;
    pill.addEventListener("click", () => {
      if (state.selectedGlobalAssetIds.has(a.id)) {
        state.selectedGlobalAssetIds.delete(a.id);
      } else {
        if (state.selectedGlobalAssetIds.size >= 3) {
          showToast("Google Flow accepte jusqu'à 3 Ingredients simultanés par plan.");
          return;
        }
        state.selectedGlobalAssetIds.add(a.id);
      }
      renderCastingPills();
    });
    wrap.appendChild(pill);
  });
}

async function applyGlobalCasting(notify = true) {
  if (!state.currentProject) return;
  const styleKey = document.getElementById("style-lock-select").value;
  const updated = await apiFetch(`/api/projects/${state.currentProject.slug}/casting`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      global_asset_ids: Array.from(state.selectedGlobalAssetIds),
      style_lock_key: styleKey,
    }),
  });
  state.currentProject = updated;
  renderStep4Shots();
  updateStepperProgressBadges();
  if (notify) showToast("Casting & Style Lock appliqués à tous les plans !");
}

function renderAssetsGallery() {
  const grid = document.getElementById("assets-grid");
  grid.innerHTML = "";
  const catLabels = { character: "Personnage", location: "Décor", prop: "Accessoire" };

  state.assets.forEach((asset) => {
    const card = document.createElement("div");
    card.className = "asset-card";
    const imgHtml = asset.image_url
      ? `<img src="${asset.image_url}" alt="${escapeHtml(asset.name)}" />`
      : `<span class="empty-hint">Aucune image uploadée</span>`;

    const extra360Btns =
      asset.category === "character"
        ? `
          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">
            <button class="btn btn-ghost btn-sm copy-360-portrait-btn" title="Dans Nano Banana 2.1, tape @ pour appeler ce Personnage puis colle ce prompt">
              + Portrait 360°
            </button>
            <button class="btn btn-ghost btn-sm copy-360-back-btn" title="Dans Nano Banana 2.1, tape @ pour appeler ce Personnage puis colle ce prompt">
              + Vue de Dos 360°
            </button>
          </div>
        `
        : "";

    card.innerHTML = `
      <div class="asset-img-box">
        <span class="asset-cat-badge">${catLabels[asset.category] || asset.category}</span>
        ${imgHtml}
      </div>
      <div class="asset-body">
        <div class="asset-title-row">
          <strong>${escapeHtml(asset.name)}</strong>
          <span class="asset-tag">${escapeHtml(asset.flow_tag)}</span>
        </div>
        <div class="asset-dna">${escapeHtml(asset.visual_dna)}</div>
        ${extra360Btns}
        <div class="asset-actions">
          <button class="btn btn-secondary btn-sm edit-asset-btn">Modifier</button>
          <button class="btn btn-ghost btn-sm del-asset-btn">Suppr.</button>
        </div>
      </div>
    `;

    card.querySelector(".copy-360-portrait-btn")?.addEventListener("click", () => {
      copyText(
        "Close-up head-and-shoulders studio portrait of the character from the attached reference looking straight ahead with a calm neutral expression, plain soft neutral grey background, flat even studio lighting, matching exact visual style.",
        "Prompt Portrait 360° copié ! Tape @ dans Flow puis colle."
      );
    });

    card.querySelector(".copy-360-back-btn")?.addEventListener("click", () => {
      copyText(
        "Full-body straight back view of the character from the attached reference standing naturally showing the back of their hair, outfit, and accessories clearly, plain soft neutral grey background, flat even studio lighting, matching exact visual style.",
        "Prompt Vue de Dos 360° copié ! Tape @ dans Flow puis colle."
      );
    });

    card.querySelector(".edit-asset-btn").addEventListener("click", () => {
      document.getElementById("asset-id").value = asset.id;
      document.getElementById("asset-name").value = asset.name;
      document.getElementById("asset-category").value = asset.category;
      document.getElementById("asset-tag").value = asset.flow_tag;
      document.getElementById("asset-dna").value = asset.visual_dna;
      document.getElementById("asset-notes").value = asset.notes_fr || "";
      document.getElementById("asset-form-title").textContent = `Modifier : ${asset.name}`;
    });

    card.querySelector(".del-asset-btn").addEventListener("click", async () => {
      if (!confirm(`Supprimer l'asset ${asset.name} ?`)) return;
      await apiFetch(`/api/assets/${asset.id}`, { method: "DELETE" });
      await refreshAssets();
    });

    grid.appendChild(card);
  });
}

/* ---------------- STEP 3: MASTER ASSETS IN GOOGLE FLOW ---------------- */

function renderStep3Masters() {
  const project = state.currentProject;
  const wrap = document.getElementById("step3-masters-container");
  const counterEl = document.getElementById("step3-check-counter");
  if (!project || !wrap) return;

  let masters = project.nano_banana_master_ingredients || [];
  // Fallback auto-generated masters from selected casting assets if project doesn't have custom masters yet
  if (masters.length === 0) {
    const activeIds = project.casting?.global_asset_ids || [];
    const chosen = state.assets.filter((a) => activeIds.includes(a.id));
    masters = chosen.map((a, i) => ({
      title: `${i + 1}. ${a.name}`,
      flow_tag: a.category === "character" ? "Onglet Personnages" : "Onglet Images",
      usage_fr:
        a.category === "character"
          ? "Génère ce personnage en 1 pose plein-pied sur fond gris neutre dans Nano Banana 2.1, puis enregistre-le dans l'onglet Personnages."
          : "Génère ce décor/objet vide dans Nano Banana 2.1, puis enregistre-le dans l'onglet Images.",
      nano_banana_prompt: `${a.visual_dna}. Clean reference render, plain neutral lighting, ${project.casting?.style_lock_prompt || ""}`,
    }));
  }

  const prog = getLocalProgress(project.slug);
  const checkedMap = prog.masters || {};
  const doneCount = masters.filter((_, idx) => checkedMap[idx]).length;
  counterEl.textContent = `${doneCount} / ${masters.length} créés dans Flow`;

  wrap.innerHTML = "";
  if (masters.length === 0) {
    wrap.innerHTML = `
      <div class="card">
        <p class="empty-hint">Aucun asset maître défini — retourne à l'Étape 2 pour sélectionner tes personnages/décors, ou passe directement à l'Étape 4.</p>
      </div>
    `;
    return;
  }

  masters.forEach((m, idx) => {
    const isChecked = Boolean(checkedMap[idx]);
    const card = document.createElement("article");
    card.className = `master-step-card ${isChecked ? "checked-master" : ""}`;
    card.innerHTML = `
      <div class="master-card-top">
        <div>
          <strong style="font-size:14.5px;">${escapeHtml(m.title)}</strong>
          <div><span class="flow-tab-pill">${escapeHtml(m.flow_tag || "Nano Banana 2.1")}</span></div>
        </div>
        <label class="master-check-label">
          <input type="checkbox" class="master-done-cb" ${isChecked ? "checked" : ""} />
          Créé dans Flow
        </label>
      </div>
      <div class="substep-instruction">${escapeHtml(m.usage_fr || "")}</div>
      <div class="prompt-block">
        <div class="prompt-block-header">
          <span class="prompt-block-title">Prompt Nano Banana 2.1 (Ratio 16:9 &bull; x1 &bull; 0 crédit)</span>
          <button class="btn btn-primary btn-sm copy-master-btn">Copier</button>
        </div>
        <div class="prompt-text">${escapeHtml(m.nano_banana_prompt || "")}</div>
      </div>
    `;

    card.querySelector(".copy-master-btn").addEventListener("click", () => {
      copyText(m.nano_banana_prompt || "", `Prompt "${m.title}" copié !`);
    });

    card.querySelector(".master-done-cb").addEventListener("change", (e) => {
      const latest = getLocalProgress(project.slug);
      const nextMasters = { ...(latest.masters || {}), [idx]: e.target.checked };
      saveLocalProgress(project.slug, { masters: nextMasters });
      renderStep3Masters();
      updateStepperProgressBadges();
    });

    wrap.appendChild(card);
  });
}

/* ---------------- STEP 4: GUIDED SHOT-BY-SHOT PRODUCTION ---------------- */

function bindStudioControls() {
  document.getElementById("apply-casting-btn").addEventListener("click", () => applyGlobalCasting(true));

  document.getElementById("view-contact-sheet-btn").addEventListener("click", () => {
    if (!state.currentProject) return;
    document.getElementById("contact-sheet-img").src =
      `/projects/${state.currentProject.slug}/${state.currentProject.contact_sheet}?t=${Date.now()}`;
    document.getElementById("contact-modal").classList.remove("hidden");
  });

  document.getElementById("close-modal-btn").addEventListener("click", () => {
    document.getElementById("contact-modal").classList.add("hidden");
  });
  document.getElementById("contact-modal-close").addEventListener("click", () => {
    document.getElementById("contact-modal").classList.add("hidden");
  });

  document.getElementById("mode-focus-btn").addEventListener("click", () => {
    state.focusMode = true;
    document.getElementById("mode-focus-btn").classList.add("active");
    document.getElementById("mode-all-btn").classList.remove("active");
    renderStep4Shots();
  });

  document.getElementById("mode-all-btn").addEventListener("click", () => {
    state.focusMode = false;
    document.getElementById("mode-all-btn").classList.add("active");
    document.getElementById("mode-focus-btn").classList.remove("active");
    renderStep4Shots();
  });
}

function renderStep4Shots() {
  const project = state.currentProject;
  if (!project) {
    document.getElementById("studio-empty").classList.remove("hidden");
    document.getElementById("studio-content").classList.add("hidden");
    return;
  }

  document.getElementById("studio-empty").classList.add("hidden");
  document.getElementById("studio-content").classList.remove("hidden");

  const meta = project.metadata || {};
  const pacing = project.pacing || {};
  const shots = project.shots || [];
  const doneCount = shots.filter((s) => s.completed_in_flow).length;

  document.getElementById("proj-meta-line").textContent =
    `${meta.aspect_ratio} • ${meta.fps} FPS • ${shots.length} PLANS • RYTHME MOYEN ${pacing.average_shot_length_sec}s / PLAN`;
  document.getElementById("proj-title").textContent = project.title;
  document.getElementById("proj-director-notes").textContent = project.director_notes_fr || "";
  document.getElementById("step4-done-summary").textContent = `${doneCount} / ${shots.length} plans validés`;

  // Clamp focus shot index
  if (state.currentShotIndex >= shots.length) state.currentShotIndex = Math.max(0, shots.length - 1);

  // Interactive Rhythm Timeline
  const tl = document.getElementById("rhythm-timeline");
  tl.innerHTML = "";
  const totalDur = Math.max(0.1, meta.duration_sec || 1);
  shots.forEach((s, idx) => {
    const seg = document.createElement("div");
    let colorCls = "seg-static";
    if (["push_in", "pull_out"].includes(s.camera_motion)) colorCls = "seg-push";
    else if (["pan_left", "pan_right", "track_lateral", "tilt_up", "tilt_down"].includes(s.camera_motion))
      colorCls = "seg-pan";
    else if (s.camera_motion === "handheld") colorCls = "seg-handheld";

    if (s.completed_in_flow) colorCls += " seg-done";
    if (state.focusMode && idx === state.currentShotIndex) colorCls += " seg-current";

    seg.className = `timeline-seg ${colorCls}`;
    seg.style.flexGrow = Math.max(0.25, s.duration_sec / totalDur);
    seg.title = `Plan #${s.shot_number} (${s.duration_sec.toFixed(2)}s)`;
    seg.textContent = s.completed_in_flow ? `✓${s.shot_number}` : `#${s.shot_number}`;
    seg.addEventListener("click", () => {
      state.currentShotIndex = idx;
      if (state.focusMode) {
        renderStep4Shots();
      } else {
        document.getElementById(`shot-card-${s.shot_number}`)?.scrollIntoView({ behavior: "smooth" });
      }
    });
    tl.appendChild(seg);
  });

  // Render Shot Card(s)
  const container = document.getElementById("shots-container");
  container.innerHTML = "";

  if (state.focusMode && shots.length > 0) {
    const shot = shots[state.currentShotIndex];
    container.appendChild(buildGuidedShotCard(project.slug, shot, state.currentShotIndex, shots.length));
  } else {
    shots.forEach((shot, idx) => {
      container.appendChild(buildGuidedShotCard(project.slug, shot, idx, shots.length));
    });
  }
}

function buildGuidedShotCard(slug, shot, idx, totalShots) {
  const card = document.createElement("article");
  card.className = `shot-card ${shot.completed_in_flow ? "done-in-flow" : ""}`;
  card.id = `shot-card-${shot.shot_number}`;

  const sum = shot.cinematography_summary_fr || {};
  const flow = shot.flow_execution || {};
  const trim = flow.trim || {};
  const media = shot.media || {};

  const prog = getLocalProgress(slug);
  const subState = (prog.shotSub || {})[shot.shot_number] || {};
  const imgDone = Boolean(subState.imgDone || shot.completed_in_flow);
  const vidDone = Boolean(subState.vidDone || shot.completed_in_flow);

  const ingList = flow.ingredients_to_attach || [];
  const ingChipsHtml = ingList.length
    ? ingList.map((i) => `<span class="ing-chip">${escapeHtml(i.name)}</span>`).join(" ")
    : `<span class="empty-hint">Aucun asset requis sur ce plan</span>`;

  const hasEnd = Boolean(flow.end_frame_image_prompt);
  const endFrameBlock = hasEnd
    ? `
      <div class="prompt-block" style="margin-top:4px;">
        <div class="prompt-block-header">
          <span class="prompt-block-title">Prompt END FRAME (Image de fin du plan)</span>
          <button class="btn btn-secondary btn-sm copy-end-btn">Copier End Frame</button>
        </div>
        <div class="prompt-text">${escapeHtml(flow.end_frame_image_prompt)}</div>
      </div>
    `
    : "";

  const comparatorHtml = shot.rendered_flow_clip
    ? `
      <div class="comparator-box">
        <div class="prompt-block-header">
          <strong>Comparateur Synchronisé : Original vs Ton Rendu Flow</strong>
          <button class="btn btn-secondary btn-sm sync-play-btn">&#9654; Lecture Sync</button>
        </div>
        <div class="comparator-videos">
          <div>
            <small class="empty-hint">Original (${shot.duration_sec.toFixed(2)}s)</small>
            <video class="cmp-orig" src="/projects/${slug}/${media.clip}" muted loop playsinline controls></video>
          </div>
          <div>
            <small class="empty-hint">Ton Rendu Flow</small>
            <video class="cmp-flow" src="/projects/${slug}/${shot.rendered_flow_clip}?t=${Date.now()}" muted loop playsinline controls></video>
          </div>
        </div>
      </div>
    `
    : "";

  const nextShot = state.currentProject.shots[idx + 1];
  const nextButtonHtml = nextShot
    ? `<button class="btn btn-success next-shot-btn">✓ Plan #${shot.shot_number} terminé &rarr; Passer au Plan #${nextShot.shot_number} (${nextShot.duration_sec.toFixed(2)}s)</button>`
    : `<button class="btn btn-success next-shot-btn">✓ Dernier plan terminé &rarr; Passer à l'Étape 5 : Montage Scènes &amp; 4K</button>`;

  const prevButtonHtml =
    idx > 0 && state.focusMode
      ? `<button class="btn btn-ghost prev-shot-btn">&larr; Plan #${shot.shot_number - 1}</button>`
      : `<span></span>`;

  card.innerHTML = `
    <div class="shot-topbar">
      <div class="shot-num-group">
        <span class="shot-badge">PLAN #${String(shot.shot_number).padStart(2, "0")} / ${totalShots}</span>
        <span class="shot-timecode">${shot.start_sec.toFixed(2)}s &rarr; ${shot.end_sec.toFixed(2)}s</span>
        <span class="shot-dur-pill">Durée cible : ${shot.duration_sec.toFixed(2)}s</span>
      </div>
      <div class="shot-num-group">
        <button class="btn btn-ghost btn-sm toggle-edit-btn">Modifier ce plan</button>
      </div>
    </div>

    <div class="shot-split">
      <!-- LEFT COLUMN: Reference Shot + Easy Cinema Explanation -->
      <div class="shot-source-col">
        <div class="shot-video-wrap">
          <video src="/projects/${slug}/${media.clip}" muted loop playsinline controls></video>
        </div>
        <div class="keyframes-strip">
          <a class="kf-item" href="/projects/${slug}/${media.start_frame}" target="_blank" title="Voir Start Frame HD">
            <img src="/projects/${slug}/${media.start_frame}" alt="Start" />
            <span>DÉBUT (T=0)</span>
          </a>
          <a class="kf-item" href="/projects/${slug}/${media.mid_frame}" target="_blank" title="Voir Mid Frame HD">
            <img src="/projects/${slug}/${media.mid_frame}" alt="Mid" />
            <span>MILIEU</span>
          </a>
          <a class="kf-item" href="/projects/${slug}/${media.end_frame}" target="_blank" title="Voir End Frame HD">
            <img src="/projects/${slug}/${media.end_frame}" alt="End" />
            <span>FIN</span>
          </a>
        </div>

        <div class="cinema-decode-box">
          <div class="decode-row"><strong>Cadrage :</strong> ${escapeHtml(sum.cadrage || shot.shot_size)}</div>
          <div class="decode-row"><strong>Angle :</strong> ${escapeHtml(sum.angle || shot.camera_angle)}</div>
          <div class="decode-row"><strong>Caméra réelle :</strong> ${escapeHtml(sum.mouvement_camera || shot.camera_motion)}</div>
          <div class="decode-row"><strong>Pourquoi ça marche :</strong> ${escapeHtml(sum.role_narratif || "")}</div>
        </div>
      </div>

      <!-- RIGHT COLUMN: Sequential Guided Sub-Steps (4A -> 4B -> Next Shot) -->
      <div class="shot-flow-col">
        <!-- SUBSTEP 4A: IMAGES (NANO BANANA 2.1) -->
        <div class="substep-card ${imgDone ? "substep-done" : "substep-active"}">
          <div class="substep-header">
            <div class="substep-title">
              <span class="substep-badge">4A &bull; ONGLET IMAGES</span>
              <span>Générer ${hasEnd ? "Start Frame + End Frame" : "la Start Frame"} dans Nano Banana 2.1</span>
            </div>
            <label class="master-check-label">
              <input type="checkbox" class="sub-img-cb" ${imgDone ? "checked" : ""} />
              Images faites
            </label>
          </div>

          <div class="substep-instruction">
            1. Dans Flow, ouvre <strong>Image &rarr; <code>Nano Banana 2.1</code></strong> (<code>16:9</code>, <strong><code>x1</code> = 0 crédit</strong>).<br/>
            2. Tape <strong><code>@</code></strong> dans le champ et sélectionne : ${ingChipsHtml}, puis colle ci-dessous.<br/>
            3. <strong>Vérifie visuellement l'image</strong> (cadrage, zéro tête sur les gros plans bottes, dos strict si vue arrière) avant de passer en vidéo ! *(Retouche au <strong>Lasso</strong> si besoin).*
          </div>

          <div class="prompt-block">
            <div class="prompt-block-header">
              <span class="prompt-block-title">Prompt START FRAME (Image de départ)</span>
              <button class="btn btn-primary btn-sm copy-start-btn">Copier Start Frame</button>
            </div>
            <div class="prompt-text">${escapeHtml(flow.start_frame_image_prompt || "")}</div>
          </div>

          ${endFrameBlock}
        </div>

        <!-- SUBSTEP 4B: VIDEO (OMNI 1.2 FLASH — 4 CRÉDITS) -->
        <div class="substep-card ${vidDone ? "substep-done" : imgDone ? "substep-active" : ""}">
          <div class="substep-header">
            <div class="substep-title">
              <span class="substep-badge">4B &bull; ONGLET VIDÉOS</span>
              <span>${hasEnd ? "Animer en Vidéo &rarr; Images (Start + End Frame)" : "Animer en Vidéo &rarr; Ingrédients (Start Frame + @Perso)"}</span>
            </div>
            <label class="master-check-label">
              <input type="checkbox" class="sub-vid-cb" ${vidDone ? "checked" : ""} />
              Vidéo validée (360p)
            </label>
          </div>

          <div class="substep-instruction">
            ${
              hasEnd
                ? `
                  1. Passe en <strong>Vidéo &rarr; <code>Images</code> (Start + End)</strong> : règle <strong><code>Omni 1.2 Flash</code> &bull; <code>360p</code> &bull; <code>4 s</code> &bull; <code>16:9</code> &bull; <code>x1</code> (= 4 crédits)</strong>.<br/>
                  2. Attache ta <strong>Start Frame</strong> et ta <strong>End Frame</strong> générées en 4A *(en mode Images, inutile de rajouter <code>@Perso</code> : Flow l'ignore et ton perso est déjà sur les 2 frames)*.<br/>
                  3. Colle le prompt ci-dessous, lance <strong>1 seule fois</strong>, puis vérifie la fluidité de la transition (<code>0s &rarr; 4s</code>). Passe en <code>720p</code> seulement une fois toute la séquence validée !
                `
                : `
                  1. Passe en <strong>Vidéo &rarr; <code>Ingrédients</code></strong> <em>(PAS le mode Images, sinon Flow ignore ton personnage <code>@</code> !)</em>.<br/>
                  2. Règle <strong><code>Omni 1.2 Flash</code> &bull; <code>360p</code> &bull; <code>4 s</code> &bull; <code>16:9</code> &bull; <code>x1</code> (= 4 crédits)</strong> <em>(évite Veo 3.1 Fast à 20 crédits qui zoome sur 8 s)</em>.<br/>
                  3. Clique sur <strong><code>+</code></strong> pour attacher <strong>ta Start Frame (4A)</strong> + ${ingChipsHtml} <em>(vérifie que les vignettes apparaissent bien en bas avant de lancer !)</em>.<br/>
                  4. Colle le prompt ci-dessous en remplaçant les éventuels <code>[TAPE @ &rarr; ...]</code> par la vraie puce <code>@</code>, puis contrôle 5 points (<code>0s &rarr; 4s</code>) : <strong>Perso fidèle dans l'Historique &bull; Caméra fixe &bull; Échelle &bull; Mécanique physique &bull; Figurants</strong>.
                `
            }
          </div>

          <div class="prompt-block">
            <div class="prompt-block-header">
              <span class="prompt-block-title">Prompt Vidéo Omni 1.2 Flash (4 s &bull; 360p = 4 crédits)</span>
              <button class="btn btn-primary btn-sm copy-veo-btn">Copier Prompt Vidéo</button>
            </div>
            <div class="prompt-text">${escapeHtml(flow.veo_omni_video_prompt || "")}</div>
          </div>

          <div class="trim-instruction-box">
            &#9986; À retenir pour l'Étape 5 (Scènes) : ${escapeHtml(trim.instruction_fr || "")}
          </div>

          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
            <small class="empty-hint">Optionnel : vérifie ton rendu face à l'original</small>
            <label class="btn btn-ghost btn-sm" style="cursor:pointer;">
              Déposer mon clip Flow (.mp4)
              <input type="file" class="flow-render-input" accept="video/*" hidden />
            </label>
          </div>

          ${comparatorHtml}
        </div>

        <!-- Optional Quick Edit Drawer -->
        <div class="shot-edit-drawer hidden">
          <div class="edit-grid-3">
            <div>
              <label class="field-label">Cadrage</label>
              <select class="select-input edit-size">${buildOptionsHtml(state.rules?.shot_sizes, shot.shot_size)}</select>
            </div>
            <div>
              <label class="field-label">Angle</label>
              <select class="select-input edit-angle">${buildOptionsHtml(state.rules?.camera_angles, shot.camera_angle)}</select>
            </div>
            <div>
              <label class="field-label">Mouvement caméra</label>
              <select class="select-input edit-motion">${buildOptionsHtml(state.rules?.camera_motions, shot.camera_motion)}</select>
            </div>
          </div>
          <label class="field-label">Action / Mouvement</label>
          <input type="text" class="text-input edit-action" value="${escapeAttr(shot.action_blocking || "")}" />
          <div class="btn-row">
            <button class="btn btn-primary btn-sm save-shot-edit-btn">Enregistrer les modifications</button>
          </div>
        </div>

        <!-- SUBSTEP 4C: DIRECT NEXT-SHOT ACTION BAR -->
        <div class="shot-next-action-bar">
          ${prevButtonHtml}
          ${nextButtonHtml}
        </div>
      </div>
    </div>
  `;

  // Copy handlers
  card.querySelector(".copy-start-btn").addEventListener("click", () =>
    copyText(flow.start_frame_image_prompt || "", "Start Frame copiée ! Tape @ dans Flow puis colle.")
  );
  card.querySelector(".copy-end-btn")?.addEventListener("click", () =>
    copyText(flow.end_frame_image_prompt || "", "End Frame copiée ! Tape @ dans Flow puis colle.")
  );
  card.querySelector(".copy-veo-btn").addEventListener("click", () =>
    copyText(flow.veo_omni_video_prompt || "", "Prompt Vidéo copié ! Attache tes frames via + puis colle.")
  );

  // Interactive 4A / 4B checkboxes (immediately highlights the next sub-step!)
  card.querySelector(".sub-img-cb").addEventListener("change", (e) => {
    const latest = getLocalProgress(slug);
    const shotSub = { ...(latest.shotSub || {}) };
    shotSub[shot.shot_number] = { ...(shotSub[shot.shot_number] || {}), imgDone: e.target.checked };
    saveLocalProgress(slug, { shotSub });
    renderStep4Shots();
    if (e.target.checked) showToast("Étape 4A faite ! Passe à 4B : Animation Vidéo juste en dessous.");
  });

  card.querySelector(".sub-vid-cb").addEventListener("change", async (e) => {
    const latest = getLocalProgress(slug);
    const shotSub = { ...(latest.shotSub || {}) };
    shotSub[shot.shot_number] = {
      ...(shotSub[shot.shot_number] || {}),
      imgDone: true,
      vidDone: e.target.checked,
    };
    saveLocalProgress(slug, { shotSub });
    const updated = await apiFetch(`/api/projects/${slug}/shots/${shot.shot_number}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ completed_in_flow: e.target.checked }),
    });
    state.currentProject = updated;
    renderStep4Shots();
    updateStepperProgressBadges();
  });

  // Navigation buttons (Prev / Validate & Next Shot)
  card.querySelector(".prev-shot-btn")?.addEventListener("click", () => {
    state.currentShotIndex = Math.max(0, idx - 1);
    renderStep4Shots();
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  card.querySelector(".next-shot-btn").addEventListener("click", async () => {
    const latest = getLocalProgress(slug);
    const shotSub = { ...(latest.shotSub || {}) };
    shotSub[shot.shot_number] = { imgDone: true, vidDone: true };
    saveLocalProgress(slug, { shotSub });

    if (!shot.completed_in_flow) {
      const updated = await apiFetch(`/api/projects/${slug}/shots/${shot.shot_number}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ completed_in_flow: true }),
      });
      state.currentProject = updated;
    }

    updateStepperProgressBadges();
    await refreshProjectsList();

    if (idx + 1 < totalShots) {
      state.currentShotIndex = idx + 1;
      renderStep4Shots();
      window.scrollTo({ top: 0, behavior: "smooth" });
      showToast(`Plan #${shot.shot_number} validé ! Voici le Plan #${shot.shot_number + 1}.`);
    } else {
      goToStep("step-5");
      showToast("Tous les plans sont tournés ! Passons au montage final dans Scènes.");
    }
  });

  // Edit drawer
  const drawer = card.querySelector(".shot-edit-drawer");
  card.querySelector(".toggle-edit-btn").addEventListener("click", () => drawer.classList.toggle("hidden"));
  card.querySelector(".save-shot-edit-btn").addEventListener("click", async () => {
    const payload = {
      shot_size: card.querySelector(".edit-size").value,
      camera_angle: card.querySelector(".edit-angle").value,
      camera_motion: card.querySelector(".edit-motion").value,
      action_blocking: card.querySelector(".edit-action").value,
    };
    const updated = await apiFetch(`/api/projects/${slug}/shots/${shot.shot_number}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.currentProject = updated;
    renderStep4Shots();
    showToast(`Plan #${shot.shot_number} mis à jour.`);
  });

  // Upload Flow render clip for side-by-side sync comparison
  card.querySelector(".flow-render-input").addEventListener("change", async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const fd = new FormData();
    fd.append("clip", f);
    const updated = await apiFetch(`/api/projects/${slug}/shots/${shot.shot_number}/flow-render`, {
      method: "POST",
      body: fd,
    });
    state.currentProject = updated;
    renderStep4Shots();
    updateStepperProgressBadges();
    showToast("Clip Flow chargé dans le comparateur synchronisé !");
  });

  card.querySelector(".sync-play-btn")?.addEventListener("click", () => {
    const vOrig = card.querySelector(".cmp-orig");
    const vFlow = card.querySelector(".cmp-flow");
    if (vOrig && vFlow) {
      vOrig.currentTime = 0;
      vFlow.currentTime = trim.recommended_in_sec || 0;
      vOrig.play();
      vFlow.play();
    }
  });

  return card;
}

/* ---------------- STEP 5: EDIT DECISION LIST (TRIM SHEET) ---------------- */

function renderStep5Edl() {
  const project = state.currentProject;
  const wrap = document.getElementById("edl-table-container");
  const badge = document.getElementById("edl-summary-badge");
  if (!project || !wrap) return;

  const shots = project.shots || [];
  const prog = getLocalProgress(project.slug);
  const edlDone = prog.edl || {};
  const trimmedCount = shots.filter((s) => edlDone[s.shot_number]).length;

  badge.textContent = `${trimmedCount} / ${shots.length} clips coupés dans Scènes • Durée totale ${project.metadata.duration_sec}s`;
  wrap.innerHTML = "";

  shots.forEach((s) => {
    const trim = s.flow_execution?.trim || {};
    const isTrimmed = Boolean(edlDone[s.shot_number]);
    const row = document.createElement("div");
    row.className = `edl-row ${isTrimmed ? "edl-done" : ""}`;
    row.innerHTML = `
      <input type="checkbox" class="edl-cb" ${isTrimmed ? "checked" : ""} style="width:18px;height:18px;cursor:pointer;" />
      <img class="edl-thumb" src="/projects/${project.slug}/${s.media?.mid_frame || ""}" alt="" />
      <div>
        <strong>Plan #${String(s.shot_number).padStart(2, "0")}</strong>
        <div class="empty-hint">${s.duration_sec.toFixed(2)}s</div>
      </div>
      <div style="font-size:12.5px;color:var(--text-muted);">
        <strong style="color:#fff;">${escapeHtml(s.cinematography_summary_fr?.cadrage || s.shot_size)}</strong> &bull;
        ${escapeHtml(s.cinematography_summary_fr?.mouvement_camera || s.camera_motion)}
      </div>
      <div class="edl-trim-pill">
        Trim : ${trim.recommended_in_sec ?? 0.5}s &rarr; ${trim.recommended_out_sec ?? s.duration_sec}s
      </div>
    `;

    row.querySelector(".edl-cb").addEventListener("change", (e) => {
      const latest = getLocalProgress(project.slug);
      const nextEdl = { ...(latest.edl || {}), [s.shot_number]: e.target.checked };
      saveLocalProgress(project.slug, { edl: nextEdl });
      renderStep5Edl();
      updateStepperProgressBadges();
    });

    wrap.appendChild(row);
  });
}

/* ---------------- OFFICIAL FLOW GUIDE VIEW ---------------- */

function renderFlowGuide(guide) {
  if (!guide) return;
  document.getElementById("guide-title").textContent = guide.title_fr || "Manuel Complet Google Flow";
  document.getElementById("guide-subtitle").textContent = guide.subtitle_fr || "";

  const stagesWrap = document.getElementById("guide-stages-container");
  stagesWrap.innerHTML = "";
  (guide.stages || []).forEach((st) => {
    const actionsHtml = (st.actions_fr || []).map((a) => `<li>${escapeHtml(a)}</li>`).join("");
    const pitfallsHtml = (st.pitfalls_fr || [])
      .map((p) => `<div class="guide-pitfall"><strong>À éviter :</strong> ${escapeHtml(p)}</div>`)
      .join("");
    const el = document.createElement("article");
    el.className = "guide-stage-card";
    el.innerHTML = `
      <div class="guide-stage-head">
        <div class="guide-stage-title">
          <span class="guide-num">${st.step_number}</span>
          <h3 style="margin:0;font-size:16px;">${escapeHtml(st.title_fr)}</h3>
        </div>
        <span class="flow-tab-pill">Onglet Flow : ${escapeHtml(st.flow_tab)}</span>
      </div>
      <div class="guide-goal">${escapeHtml(st.goal_fr)}</div>
      <ul class="guide-actions-list">${actionsHtml}</ul>
      ${pitfallsHtml}
    `;
    stagesWrap.appendChild(el);
  });

  const modelsWrap = document.getElementById("guide-models-table");
  modelsWrap.innerHTML = (guide.models_comparison || [])
    .map(
      (m) => `
      <div class="guide-model-row">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
          <strong style="color:#fff;">${escapeHtml(m.model)}</strong>
          <span class="flow-tab-pill">${escapeHtml(m.tab)}</span>
        </div>
        <div style="color:var(--text-muted);margin-bottom:4px;">${escapeHtml(m.best_for)}</div>
        <div style="color:var(--accent-amber);font-size:11.5px;"><strong>Crédits :</strong> ${escapeHtml(m.cost_tip)}</div>
      </div>
    `
    )
    .join("");

  const camsWrap = document.getElementById("guide-cameras-list");
  camsWrap.innerHTML = (guide.camera_controls_reference || [])
    .map(
      (c) => `
      <div class="guide-cam-item">
        <strong style="color:#a7f3d0;">${escapeHtml(c.name)}</strong>
        <div style="color:var(--text-muted);margin-top:2px;">${escapeHtml(c.effect)}</div>
      </div>
    `
    )
    .join("");
}

function buildOptionsHtml(dictObj, selectedKey) {
  if (!dictObj) return "";
  return Object.entries(dictObj)
    .map(
      ([k, val]) =>
        `<option value="${k}" ${k === selectedKey ? "selected" : ""}>${escapeHtml(val.label_fr || k)}</option>`
    )
    .join("");
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function escapeAttr(str) {
  return escapeHtml(str).replace(/'/g, "&#39;");
}

document.addEventListener("DOMContentLoaded", initApp);
