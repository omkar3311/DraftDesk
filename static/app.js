const generateBtn = document.getElementById("generate-btn");
const btnLabel = generateBtn.querySelector(".btn-label");
const scheduleBtn = document.getElementById("schedule-btn");
const scheduleBadge = document.getElementById("schedule-badge");
const scheduleModal = document.getElementById("schedule-modal");
const scheduleCloseBtn = document.getElementById("schedule-close-btn");
const scheduleForm = document.getElementById("schedule-form");
const scheduleTimeInput = document.getElementById("schedule-time-input");
const addScheduleBtn = document.getElementById("add-schedule-btn");
const scheduleFeedback = document.getElementById("schedule-feedback");
const scheduleLimitText = document.getElementById("schedule-limit-text");
const scheduleList = document.getElementById("schedule-list");
const initialSchedulesEl = document.getElementById("initial-schedules");
const initialFiltersEl = document.getElementById("initial-filters");
const presetChipsEl = document.getElementById("preset-chips");
const customChipsEl = document.getElementById("custom-chips");
const filterForm = document.getElementById("filter-form");
const filterInput = document.getElementById("filter-input");
const filterStatusEl = document.getElementById("filter-status");
const publishModal = document.getElementById("publish-modal");
const publishCloseBtn = document.getElementById("publish-close-btn");
const publishCancelBtn = document.getElementById("publish-cancel-btn");
const publishConfirmBtn = document.getElementById("publish-confirm-btn");
const publishHeadline = document.getElementById("publish-headline");
const publishMediaNote = document.getElementById("publish-media-note");
const postScheduleModal = document.getElementById("post-schedule-modal");
const postScheduleCloseBtn = document.getElementById("post-schedule-close-btn");
const postScheduleHeadline = document.getElementById("post-schedule-headline");
const postScheduleForm = document.getElementById("post-schedule-form");
const postScheduleDate = document.getElementById("post-schedule-date");
const postScheduleTime = document.getElementById("post-schedule-time");
const postScheduleFeedback = document.getElementById("post-schedule-feedback");
const postScheduleRemoveBtn = document.getElementById("post-schedule-remove-btn");
const postScheduleSaveBtn = document.getElementById("post-schedule-save-btn");
const generationPanel = document.getElementById("generation-panel");
const genStepText = document.getElementById("gen-step-text");
const genTimer = document.getElementById("gen-timer");
const genSteps = Array.from(document.querySelectorAll(".gen-step"));
const statusBar = document.getElementById("status-bar");
const postsGrid = document.getElementById("posts-grid");
const postCount = document.getElementById("post-count");

const MAX_SCHEDULES = 5;
let schedules = [];
try {
  schedules = JSON.parse(initialSchedulesEl?.textContent || "[]");
} catch {
  schedules = [];
}
let filterState = { filters: [], presets: [] };
try {
  filterState = JSON.parse(initialFiltersEl?.textContent || '{"filters":[],"presets":[]}');
} catch {
  filterState = { filters: [], presets: [] };
}
let isManualGenerating = false;
let isRemoteGenerating = false;
let statusInitialized = false;
let lastSeenRunId = 0;
let pendingPublish = null;
let pendingPostSchedule = null;
let renderedPostCount = postsGrid.querySelectorAll(".post-card").length;

let timerInterval = null;
let stageIndex = 0;
let startTime = 0;
let stagePrefix = "";

function setGenerateButtonBusy(busy) {
  generateBtn.disabled = busy;
  generateBtn.classList.toggle("loading", busy);
  btnLabel.textContent = busy ? "Generating..." : "Generate Post";
}

function hideStatus() {
  statusBar.className = "status-bar hidden";
  statusBar.textContent = "";
}

function formatElapsed(ms) {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = String(totalSeconds % 60).padStart(2, "0");
  return `${minutes}:${seconds}`;
}

function setActiveStage(index, message = "") {
  const safeIndex = Math.max(0, Math.min(index, genSteps.length - 1));
  stageIndex = safeIndex;
  const fallbackText = genSteps[safeIndex]?.textContent || "Working...";
  genStepText.textContent = `${stagePrefix}${message || fallbackText}`;
  genSteps.forEach((el, i) => {
    el.classList.toggle("done", i < safeIndex);
    el.classList.toggle("active", i === safeIndex);
  });
}

function createSkeletonCard() {
  const card = document.createElement("article");
  card.className = "post-card skeleton-card";
  card.id = "skeleton-card";
  card.setAttribute("aria-hidden", "true");
  card.innerHTML = `
    <div class="card-media">
      <div class="skeleton-media shimmer"></div>
    </div>
    <div class="card-body">
      <div class="skeleton-meta">
        <div class="skeleton-pill short shimmer"></div>
        <div class="skeleton-pill date shimmer"></div>
      </div>
      <div class="skeleton-line title shimmer"></div>
      <div class="skeleton-line title-short shimmer"></div>
      <div class="skeleton-btn shimmer"></div>
    </div>
  `;
  return card;
}

function startGenerationAnimation(options = {}) {
  const source = options.source || "manual";
  const startedAtMs = options.startedAtMs || Date.now();
  const initialIndex = typeof options.stageIndex === "number" ? options.stageIndex : 0;
  const initialMessage = options.stageMessage || "Fetching AI news from MCP, Web Search, and Google News...";
  stagePrefix = source === "schedule" ? "Scheduled run · " : "";

  clearInterval(timerInterval);

  hideStatus();
  startTime = startedAtMs;
  const elapsed = Math.max(0, Date.now() - startTime);

  genTimer.textContent = formatElapsed(elapsed);
  setActiveStage(initialIndex, initialMessage);
  generationPanel.classList.remove("hidden");
  generationPanel.setAttribute("aria-busy", "true");

  const existingEmpty = postsGrid.querySelector(".empty-state");
  if (existingEmpty) {
    existingEmpty.classList.add("hidden-during-gen");
    existingEmpty.style.display = "none";
  }

  const existingSkeleton = document.getElementById("skeleton-card");
  if (existingSkeleton) {
    existingSkeleton.remove();
  }
  postsGrid.prepend(createSkeletonCard());

  timerInterval = setInterval(() => {
    genTimer.textContent = formatElapsed(Date.now() - startTime);
  }, 500);
}

function stopGenerationAnimation() {
  clearInterval(timerInterval);
  timerInterval = null;

  generationPanel.classList.add("hidden");
  generationPanel.setAttribute("aria-busy", "false");

  const existingSkeleton = document.getElementById("skeleton-card");
  if (existingSkeleton) {
    existingSkeleton.remove();
  }

  const hiddenEmpty = postsGrid.querySelector(".empty-state.hidden-during-gen");
  if (hiddenEmpty) {
    hiddenEmpty.classList.remove("hidden-during-gen");
    hiddenEmpty.style.display = "";
  }
}

function showStatus(message, type, linkHref = "", linkLabel = "") {
  statusBar.textContent = message;
  if (linkHref && linkLabel) {
    const link = document.createElement("a");
    link.href = linkHref;
    link.className = "status-link";
    link.textContent = linkLabel;
    statusBar.appendChild(link);
  }
  statusBar.className = `status-bar ${type}`;
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text || "";
  return div.innerHTML;
}

function handleImageError(img) {
  img.style.display = "none";
  const fallback = img.nextElementSibling;
  if (fallback) {
    fallback.classList.remove("hidden");
  }
}

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value.slice(0, 10);
  }
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function createCardHtml(post, isNew = false) {
  const postUrl = `/posts/${encodeURIComponent(String(post.article_number))}`;
  const mediaHtml = post.image_url
    ? `
      <img
        src="${escapeHtml(post.image_url)}"
        alt="${escapeHtml(post.headline || "Generated post visual")}"
        loading="lazy"
        onerror="handleImageError(this)"
      >
      <div class="no-image hidden">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
          <rect x="3" y="4" width="18" height="16" rx="2"></rect>
          <circle cx="8.5" cy="9.5" r="1.5"></circle>
          <path d="M21 16l-5-5-4 4-2.5-2.5L3 19"></path>
        </svg>
        <span>No image available</span>
      </div>
    `
    : `
      <div class="no-image">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
          <rect x="3" y="4" width="18" height="16" rx="2"></rect>
          <circle cx="8.5" cy="9.5" r="1.5"></circle>
          <path d="M21 16l-5-5-4 4-2.5-2.5L3 19"></path>
        </svg>
        <span>No image generated for this post</span>
      </div>
    `;

  const badgeClass = post.approved ? "badge-approved" : "badge-draft";
  const badgeText = post.approved ? "Approved" : "Draft";
  const isPosted = Boolean(post.published);
  const scheduledAt = !isPosted && post.scheduled_at ? post.scheduled_at : "";
  const statusBadge = isPosted
    ? `<span class="badge badge-posted">Posted</span>`
    : scheduledAt
      ? `<span class="badge badge-scheduled">Scheduled · ${escapeHtml(formatDateTime(scheduledAt))}</span>`
      : "";
  const dateText = formatDate(post.published_at);
  const sourceHtml = post.url
    ? `<a class="meta-link" href="${escapeHtml(post.url)}" target="_blank" rel="noopener noreferrer">Source</a>`
    : "";
  const titleHtml = post.headline
    ? `<h3 class="card-title"><a class="card-title-link" href="${postUrl}">${escapeHtml(post.headline)}</a></h3>`
    : "";
  const footerHtml = isPosted
    ? `
      <button
        class="post-btn dashboard-post-btn is-posted"
        type="button"
        disabled
        aria-disabled="true"
        title="Already published to LinkedIn"
      >
        Posted
      </button>
    `
    : `
      <div class="dashboard-action-row">
        <button
          class="post-btn"
          type="button"
          data-publish-post="${escapeHtml(String(post.article_number))}"
          data-headline="${escapeHtml(post.headline || "Untitled post")}"
          data-has-image="${post.image_url ? "true" : "false"}"
        >
          Post
        </button>
        <button
          class="schedule-post-btn${scheduledAt ? " is-scheduled" : ""}"
          type="button"
          data-schedule-post="${escapeHtml(String(post.article_number))}"
          data-headline="${escapeHtml(post.headline || "Untitled post")}"
          data-scheduled-at="${escapeHtml(scheduledAt)}"
        >
          ${scheduledAt ? "Edit Schedule" : "Schedule Post"}
        </button>
      </div>
    `;

  return `
    <article class="post-card dashboard-card${isNew ? " card-enter" : ""}" data-post-url="${postUrl}">
      <a class="card-media card-media-link" href="${postUrl}" aria-label="Open ${escapeHtml(post.headline || "post")}">${mediaHtml}</a>
      <div class="card-body">
        <div class="card-meta">
          <span class="badge ${badgeClass}">${badgeText}</span>
          ${statusBadge}
          ${dateText ? `<span class="meta-date">${escapeHtml(dateText)}</span>` : ""}
          ${sourceHtml}
        </div>
        ${titleHtml}
        <div class="dashboard-card-footer">${footerHtml}</div>
      </div>
    </article>
  `;
}

function renderPosts(posts, newCount = 0) {
  renderedPostCount = posts.length;
  postCount.textContent = `${posts.length} post${posts.length === 1 ? "" : "s"}`;

  if (!posts.length) {
    postsGrid.innerHTML = `
      <div class="empty-state">
        <h3>No posts generated yet</h3>
        <p>Click <strong>Generate Post</strong> to fetch AI news and build your first LinkedIn post.</p>
      </div>
    `;
    return;
  }

  postsGrid.innerHTML = posts
    .map((post, index) => createCardHtml(post, index < newCount))
    .join("");
}

function showScheduleFeedback(message, type) {
  scheduleFeedback.textContent = message;
  scheduleFeedback.className = `schedule-feedback ${type}`;
}

function hideScheduleFeedback() {
  scheduleFeedback.textContent = "";
  scheduleFeedback.className = "schedule-feedback hidden";
}

function formatScheduleTime(value) {
  const [hourStr, minuteStr] = (value || "").split(":");
  const hour = Number(hourStr);
  const minute = Number(minuteStr);
  if (Number.isNaN(hour) || Number.isNaN(minute)) return value || "";
  const date = new Date();
  date.setHours(hour, minute, 0, 0);
  return date.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function renderSchedules(items, maxLimit = MAX_SCHEDULES) {
  schedules = Array.isArray(items) ? items : [];
  scheduleLimitText.textContent = `${schedules.length} / ${maxLimit} used`;

  if (schedules.length > 0) {
    scheduleBadge.textContent = `${schedules.length}/${maxLimit}`;
    scheduleBadge.classList.remove("hidden");
  } else {
    scheduleBadge.classList.add("hidden");
  }

  const atLimit = schedules.length >= maxLimit;
  addScheduleBtn.disabled = atLimit;
  scheduleTimeInput.disabled = atLimit;
  addScheduleBtn.textContent = atLimit ? "Limit Reached" : "Add Schedule";

  if (!schedules.length) {
    scheduleList.innerHTML = `
      <li class="schedule-empty">No schedules yet. Pick a time above to automate post generation.</li>
    `;
    return;
  }

  scheduleList.innerHTML = schedules
    .map((item) => {
      const enabled = item.enabled !== false;
      const lastRun = item.last_run_date
        ? `Last run: ${formatDate(item.last_run_date)}`
        : "Not run yet";
      return `
        <li class="schedule-item${enabled ? "" : " paused"}">
          <div class="schedule-info">
            <span class="schedule-time">${escapeHtml(formatScheduleTime(item.time))}</span>
            <span class="schedule-meta">${enabled ? "Daily" : "Paused"} &middot; ${escapeHtml(lastRun)}</span>
          </div>
          <div class="schedule-item-actions">
            <button class="schedule-toggle${enabled ? "" : " paused"}" type="button" data-toggle-schedule="${escapeHtml(item.id)}" data-enabled="${enabled}">
              ${enabled ? "Pause" : "Resume"}
            </button>
            <button class="schedule-delete" type="button" data-delete-schedule="${escapeHtml(item.id)}">Remove</button>
          </div>
        </li>
      `;
    })
    .join("");
}

function openScheduleModal() {
  hideScheduleFeedback();
  scheduleModal.classList.remove("hidden");
  loadSchedules();
  if (!scheduleTimeInput.disabled) {
    scheduleTimeInput.focus();
  }
}

function closeScheduleModal() {
  scheduleModal.classList.add("hidden");
}

async function loadSchedules() {
  try {
    const response = await fetch("/api/schedules");
    if (!response.ok) return;
    const data = await response.json();
    renderSchedules(data.schedules, data.max_schedules || MAX_SCHEDULES);
  } catch {
    showScheduleFeedback("Could not load saved schedules.", "error");
  }
}

scheduleBtn.addEventListener("click", openScheduleModal);
scheduleCloseBtn.addEventListener("click", closeScheduleModal);

scheduleModal.addEventListener("click", (event) => {
  if (event.target === scheduleModal) {
    closeScheduleModal();
  }
});

function openPublishModal(articleNumber, headline, hasImage) {
  pendingPublish = { articleNumber, headline, hasImage };
  publishHeadline.textContent = headline;
  publishMediaNote.textContent = hasImage
    ? "Text and generated image will be uploaded to LinkedIn."
    : "Text only (no image is attached to this post).";
  publishConfirmBtn.disabled = false;
  publishConfirmBtn.textContent = "Publish Now";
  publishCancelBtn.disabled = false;
  publishModal.classList.remove("hidden");
}

function closePublishModal() {
  pendingPublish = null;
  publishModal.classList.add("hidden");
}

publishCloseBtn.addEventListener("click", closePublishModal);
publishCancelBtn.addEventListener("click", closePublishModal);
publishModal.addEventListener("click", (event) => {
  if (event.target === publishModal && !publishConfirmBtn.disabled) {
    closePublishModal();
  }
});

publishConfirmBtn.addEventListener("click", async () => {
  if (!pendingPublish) return;
  const { articleNumber } = pendingPublish;

  publishConfirmBtn.disabled = true;
  publishCancelBtn.disabled = true;
  publishConfirmBtn.textContent = "Posting...";

  try {
    const response = await fetch(`/api/posts/${encodeURIComponent(articleNumber)}/publish`, {
      method: "POST",
    });
    const data = await response.json();

    if (!response.ok) {
      closePublishModal();
      if (data.needs_auth) {
        showStatus(data.error || "LinkedIn token expired.", "error", "/auth/linkedin", "Reconnect LinkedIn");
      } else {
        showStatus(`Publish failed: ${data.error || "Unknown error"}`, "error");
      }
      return;
    }

    closePublishModal();
    renderPosts(data.posts || []);
    showStatus("Post published to LinkedIn successfully.", "success");
  } catch (error) {
    closePublishModal();
    showStatus(`Publish failed: ${error.message}`, "error");
  }
});

function showPostScheduleFeedback(message, type) {
  postScheduleFeedback.textContent = message;
  postScheduleFeedback.className = `schedule-feedback ${type}`;
}

function hidePostScheduleFeedback() {
  postScheduleFeedback.textContent = "";
  postScheduleFeedback.className = "schedule-feedback hidden";
}

function openPostScheduleModal(articleNumber, headline, scheduledAt) {
  pendingPostSchedule = { articleNumber, headline, scheduledAt };
  postScheduleHeadline.textContent = headline || "Choose when this post should be published.";
  hidePostScheduleFeedback();

  const today = new Date();
  const yyyy = today.getFullYear();
  const mm = String(today.getMonth() + 1).padStart(2, "0");
  const dd = String(today.getDate()).padStart(2, "0");
  const todayStr = `${yyyy}-${mm}-${dd}`;
  postScheduleDate.min = todayStr;

  if (scheduledAt && scheduledAt.includes("T")) {
    const [d, t] = scheduledAt.split("T");
    postScheduleDate.value = d;
    postScheduleTime.value = t.slice(0, 5);
    postScheduleRemoveBtn.classList.remove("hidden");
  } else {
    postScheduleDate.value = todayStr;
    postScheduleTime.value = "";
    postScheduleRemoveBtn.classList.add("hidden");
  }

  postScheduleSaveBtn.disabled = false;
  postScheduleSaveBtn.textContent = "Save Schedule";
  postScheduleRemoveBtn.disabled = false;
  postScheduleModal.classList.remove("hidden");
  postScheduleTime.focus();
}

function closePostScheduleModal() {
  pendingPostSchedule = null;
  postScheduleModal.classList.add("hidden");
}

postScheduleCloseBtn.addEventListener("click", closePostScheduleModal);
postScheduleModal.addEventListener("click", (event) => {
  if (event.target === postScheduleModal && !postScheduleSaveBtn.disabled) {
    closePostScheduleModal();
  }
});

postScheduleForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!pendingPostSchedule) return;

  const dateVal = postScheduleDate.value;
  const timeVal = postScheduleTime.value;
  if (!dateVal || !timeVal) return;

  hidePostScheduleFeedback();
  postScheduleSaveBtn.disabled = true;
  postScheduleSaveBtn.textContent = "Saving...";

  try {
    const response = await fetch(
      `/api/posts/${encodeURIComponent(pendingPostSchedule.articleNumber)}/schedule`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ date: dateVal, time: timeVal }),
      },
    );
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Could not schedule post.");
    }

    closePostScheduleModal();
    renderPosts(data.posts || []);
    showStatus(`Scheduled post for ${formatDateTime(`${dateVal}T${timeVal}`)}.`, "success");
  } catch (error) {
    showPostScheduleFeedback(error.message, "error");
    postScheduleSaveBtn.disabled = false;
    postScheduleSaveBtn.textContent = "Save Schedule";
  }
});

postScheduleRemoveBtn.addEventListener("click", async () => {
  if (!pendingPostSchedule) return;
  postScheduleRemoveBtn.disabled = true;
  postScheduleSaveBtn.disabled = true;

  try {
    const response = await fetch(
      `/api/posts/${encodeURIComponent(pendingPostSchedule.articleNumber)}/schedule`,
      { method: "DELETE" },
    );
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Could not remove schedule.");
    }

    closePostScheduleModal();
    renderPosts(data.posts || []);
    showStatus("Scheduled LinkedIn publish removed.", "info");
  } catch (error) {
    showPostScheduleFeedback(error.message, "error");
    postScheduleRemoveBtn.disabled = false;
    postScheduleSaveBtn.disabled = false;
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !scheduleModal.classList.contains("hidden")) {
    closeScheduleModal();
  }
  if (event.key === "Escape" && !publishModal.classList.contains("hidden") && !publishConfirmBtn.disabled) {
    closePublishModal();
  }
  if (event.key === "Escape" && !postScheduleModal.classList.contains("hidden") && !postScheduleSaveBtn.disabled) {
    closePostScheduleModal();
  }
});

scheduleForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const timeValue = scheduleTimeInput.value;
  if (!timeValue) return;

  hideScheduleFeedback();
  addScheduleBtn.disabled = true;

  try {
    const response = await fetch("/api/schedules", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ time: timeValue }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Could not save schedule.");
    }

    scheduleTimeInput.value = "";
    renderSchedules(data.schedules, data.max_schedules || MAX_SCHEDULES);
    showScheduleFeedback(`Scheduled daily run at ${formatScheduleTime(timeValue)}.`, "success");
  } catch (error) {
    showScheduleFeedback(error.message, "error");
    renderSchedules(schedules, MAX_SCHEDULES);
  }
});

scheduleList.addEventListener("click", async (event) => {
  const toggleBtn = event.target.closest("[data-toggle-schedule]");
  if (toggleBtn) {
    const id = toggleBtn.dataset.toggleSchedule;
    const nextEnabled = toggleBtn.dataset.enabled !== "true";
    try {
      const response = await fetch(`/api/schedules/${encodeURIComponent(id)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: nextEnabled }),
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "Could not update schedule.");
      }
      hideScheduleFeedback();
      renderSchedules(data.schedules, data.max_schedules || MAX_SCHEDULES);
    } catch (error) {
      showScheduleFeedback(error.message, "error");
    }
    return;
  }

  const deleteBtn = event.target.closest("[data-delete-schedule]");
  if (deleteBtn) {
    const id = deleteBtn.dataset.deleteSchedule;
    try {
      const response = await fetch(`/api/schedules/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "Could not remove schedule.");
      }
      hideScheduleFeedback();
      renderSchedules(data.schedules, data.max_schedules || MAX_SCHEDULES);
    } catch (error) {
      showScheduleFeedback(error.message, "error");
    }
  }
});

async function refreshPostsAfterRun(lastResult) {
  try {
    const response = await fetch("/api/posts", { cache: "no-store" });
    if (!response.ok) return;
    const data = await response.json();
    const latest = data.posts || [];
    const newCount =
      typeof lastResult?.new_count === "number"
        ? lastResult.new_count
        : Math.max(0, latest.length - renderedPostCount);

    renderPosts(latest, newCount);

    const label = lastResult?.source === "manual" ? "Generation" : "Scheduled run";
    if (lastResult?.error) {
      showStatus(`${label} error: ${lastResult.error}`, "error");
    } else if (newCount > 0) {
      showStatus(`${label} generated ${newCount} new post${newCount === 1 ? "" : "s"}.`, "success");
    } else {
      showStatus(`${label} finished. No new AI news articles found. Showing existing posts.`, "info");
    }
  } catch {
    return;
  }
  loadSchedules();
}

async function pollStatus() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    if (!response.ok) return;
    const status = await response.json();
    const lastResult = status.last_result;
    const resultRunId = lastResult?.run_id || 0;

    if (!statusInitialized) {
      statusInitialized = true;
      lastSeenRunId = status.running ? Math.max(0, (status.run_id || 1) - 1) : resultRunId;
      if (status.running) {
        isRemoteGenerating = true;
        setGenerateButtonBusy(true);
        const parsedStart = status.started_at ? Date.parse(status.started_at) : Date.now();
        startGenerationAnimation({
          source: status.source || "schedule",
          startedAtMs: Number.isNaN(parsedStart) ? Date.now() : parsedStart,
          stageIndex: status.stage_index ?? 0,
          stageMessage: status.stage_message || "",
        });
      }
      return;
    }

    if (status.running) {
      if (isManualGenerating) {
        stagePrefix = "";
        setActiveStage(status.stage_index ?? 0, status.stage_message || "");
        return;
      }

      if (!isRemoteGenerating) {
        isRemoteGenerating = true;
        setGenerateButtonBusy(true);
        const parsedStart = status.started_at ? Date.parse(status.started_at) : Date.now();
        startGenerationAnimation({
          source: status.source || "schedule",
          startedAtMs: Number.isNaN(parsedStart) ? Date.now() : parsedStart,
          stageIndex: status.stage_index ?? 0,
          stageMessage: status.stage_message || "",
        });
      } else {
        setActiveStage(status.stage_index ?? 0, status.stage_message || "");
      }
      return;
    }

    if (isManualGenerating) return;

    const finishedNewRun = lastResult && resultRunId > lastSeenRunId;
    if (isRemoteGenerating || finishedNewRun) {
      isRemoteGenerating = false;
      stopGenerationAnimation();
      setGenerateButtonBusy(false);
      if (resultRunId > lastSeenRunId) {
        lastSeenRunId = resultRunId;
      }
      if (lastResult?.source === "schedule" || finishedNewRun) {
        await refreshPostsAfterRun(lastResult);
      }
    }
  } catch {
    return;
  }
}

setInterval(pollStatus, 1000);

function formatDateTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value.replace("T", " ");
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function hydrateDates() {
  document.querySelectorAll(".meta-date[data-date]").forEach((el) => {
    el.textContent = formatDate(el.dataset.date);
  });
  document.querySelectorAll(".badge-scheduled[data-scheduled-at]").forEach((el) => {
    el.textContent = `Scheduled · ${formatDateTime(el.dataset.scheduledAt)}`;
  });
}

postsGrid.addEventListener("click", (event) => {
  const schedulePostBtn = event.target.closest("[data-schedule-post]");
  if (schedulePostBtn) {
    event.stopPropagation();
    openPostScheduleModal(
      schedulePostBtn.dataset.schedulePost,
      schedulePostBtn.dataset.headline || "Untitled post",
      schedulePostBtn.dataset.scheduledAt || "",
    );
    return;
  }

  const publishBtn = event.target.closest("[data-publish-post]");
  if (publishBtn) {
    event.stopPropagation();
    if (!publishBtn.disabled) {
      openPublishModal(
        publishBtn.dataset.publishPost,
        publishBtn.dataset.headline || "Untitled post",
        publishBtn.dataset.hasImage === "true",
      );
    }
    return;
  }

  if (event.target.closest("a")) {
    return;
  }

  const card = event.target.closest(".dashboard-card");
  if (card && card.dataset.postUrl) {
    window.location.href = card.dataset.postUrl;
  }
});

generateBtn.addEventListener("click", async () => {
  isManualGenerating = true;
  isRemoteGenerating = false;
  setGenerateButtonBusy(true);
  startGenerationAnimation({ source: "manual" });

  try {
    const response = await fetch("/api/generate", { method: "POST" });
    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.error || "Generation failed");
    }

    stopGenerationAnimation();
    renderPosts(data.posts || [], data.new_count || 0);

    if (data.new_count > 0) {
      showStatus(`Generated ${data.new_count} new post${data.new_count === 1 ? "" : "s"}.`, "success");
    } else {
      showStatus("No new AI news articles found. Showing existing posts.", "info");
    }
  } catch (error) {
    stopGenerationAnimation();
    showStatus(`Error: ${error.message}`, "error");
  } finally {
    stopGenerationAnimation();
    isManualGenerating = false;
    setGenerateButtonBusy(false);
    try {
      const statusRes = await fetch("/api/status", { cache: "no-store" });
      if (statusRes.ok) {
        const latestStatus = await statusRes.json();
        lastSeenRunId = latestStatus.last_result?.run_id || lastSeenRunId;
      }
    } catch {
      return;
    }
  }
});

function handleOAuthRedirectNotice() {
  const params = new URLSearchParams(window.location.search);
  if (params.get("linkedin") === "connected") {
    showStatus("LinkedIn connected. You can now publish posts.", "success");
    window.history.replaceState({}, "", window.location.pathname);
  } else if (params.get("linkedin_error")) {
    showStatus(`LinkedIn connection failed: ${params.get("linkedin_error")}`, "error", "/auth/linkedin", "Try again");
    window.history.replaceState({}, "", window.location.pathname);
  }
}

function renderFilters(filters, presets) {
  const active = Array.isArray(filters) ? filters : [];
  const presetList = Array.isArray(presets) ? presets : filterState.presets;
  filterState = { filters: active, presets: presetList };

  if (filterStatusEl) {
    filterStatusEl.textContent = active.length
      ? `AI + (${active.join(" or ")})`
      : "All AI news";
  }

  if (presetChipsEl) {
    presetChipsEl.querySelectorAll("[data-preset-filter]").forEach((btn) => {
      const key = btn.dataset.presetFilter;
      const isActive = active.includes(key);
      btn.classList.toggle("active", isActive);
      btn.setAttribute("aria-pressed", String(isActive));
    });
  }

  if (customChipsEl) {
    const customItems = active.filter((item) => !presetList.includes(item));
    customChipsEl.innerHTML = "";
    customItems.forEach((item) => {
      const chip = document.createElement("span");
      chip.className = "filter-chip custom";
      chip.textContent = item;

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "chip-remove";
      removeBtn.dataset.removeFilter = item;
      removeBtn.setAttribute("aria-label", `Remove ${item} filter`);
      removeBtn.textContent = "×";

      chip.appendChild(removeBtn);
      customChipsEl.appendChild(chip);
    });
  }
}

async function addFilterKeyword(keyword) {
  const response = await fetch("/api/filters", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ keyword }),
  });
  const data = await response.json();
  if (!response.ok) {
    showStatus(data.error || "Could not add filter.", "error");
    return;
  }
  renderFilters(data.filters, data.presets);
}

async function removeFilterKeyword(keyword) {
  const response = await fetch(`/api/filters?keyword=${encodeURIComponent(keyword)}`, {
    method: "DELETE",
  });
  const data = await response.json();
  if (!response.ok) {
    showStatus(data.error || "Could not remove filter.", "error");
    return;
  }
  renderFilters(data.filters, data.presets);
}

if (presetChipsEl) {
  presetChipsEl.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-preset-filter]");
    if (!btn) return;
    const keyword = btn.dataset.presetFilter;
    if (filterState.filters.includes(keyword)) {
      removeFilterKeyword(keyword);
    } else {
      addFilterKeyword(keyword);
    }
  });
}

if (customChipsEl) {
  customChipsEl.addEventListener("click", (event) => {
    const removeBtn = event.target.closest("[data-remove-filter]");
    if (!removeBtn) return;
    removeFilterKeyword(removeBtn.dataset.removeFilter);
  });
}

if (filterForm) {
  filterForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const keyword = filterInput.value.trim();
    if (!keyword) return;
    await addFilterKeyword(keyword);
    filterInput.value = "";
  });
}

hydrateDates();
renderSchedules(schedules, MAX_SCHEDULES);
renderFilters(filterState.filters, filterState.presets);
handleOAuthRedirectNotice();
pollStatus();
