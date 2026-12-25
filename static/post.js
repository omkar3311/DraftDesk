const initialPost = JSON.parse(document.getElementById("initial-post").textContent);
const initialChat = JSON.parse(document.getElementById("initial-chat")?.textContent || "[]");
const articleNumber = initialPost.article_number;

const statusBar = document.getElementById("status-bar");
const detailMeta = document.getElementById("detail-meta");
const detailMedia = document.getElementById("detail-media");
const postTextEl = document.getElementById("post-text");
const imageNameEl = document.querySelector(".image-name");
const savedIndicator = document.getElementById("saved-indicator");
const copyPostBtn = document.getElementById("copy-post-btn");
const detailScheduleBtn = document.getElementById("detail-schedule-btn");
const detailPostBtn = document.getElementById("detail-post-btn");

const chatMessages = document.getElementById("chat-messages");
const clearChatBtn = document.getElementById("clear-chat-btn");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const chatSendBtn = document.getElementById("chat-send-btn");

const publishModal = document.getElementById("publish-modal");
const publishCloseBtn = document.getElementById("publish-close-btn");
const publishCancelBtn = document.getElementById("publish-cancel-btn");
const publishConfirmBtn = document.getElementById("publish-confirm-btn");
const publishHeadline = document.getElementById("publish-headline");
const publishMediaNote = document.getElementById("publish-media-note");

const postScheduleModal = document.getElementById("post-schedule-modal");
const postScheduleCloseBtn = document.getElementById("post-schedule-close-btn");
const postScheduleForm = document.getElementById("post-schedule-form");
const postScheduleDate = document.getElementById("post-schedule-date");
const postScheduleTime = document.getElementById("post-schedule-time");
const postScheduleFeedback = document.getElementById("post-schedule-feedback");
const postScheduleRemoveBtn = document.getElementById("post-schedule-remove-btn");
const postScheduleSaveBtn = document.getElementById("post-schedule-save-btn");

let currentScheduledAt = initialPost.scheduled_at || "";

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
  if (Number.isNaN(date.getTime())) return value.slice(0, 10);
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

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

function updateScheduledBadge(scheduledAt) {
  currentScheduledAt = scheduledAt || "";
  if (detailScheduleBtn) {
    detailScheduleBtn.dataset.scheduledAt = currentScheduledAt;
    detailScheduleBtn.classList.toggle("is-scheduled", Boolean(currentScheduledAt));
    detailScheduleBtn.textContent = currentScheduledAt ? "Edit Schedule" : "Schedule Post";
  }

  const existing = document.getElementById("scheduled-badge");
  if (!currentScheduledAt) {
    if (existing) existing.remove();
    return;
  }
  if (document.getElementById("posted-badge")) return;
  if (existing) {
    existing.dataset.scheduledAt = currentScheduledAt;
    existing.textContent = `Scheduled · ${formatDateTime(currentScheduledAt)}`;
    return;
  }
  const badge = document.createElement("span");
  badge.id = "scheduled-badge";
  badge.className = "badge badge-scheduled";
  badge.dataset.scheduledAt = currentScheduledAt;
  badge.textContent = `Scheduled · ${formatDateTime(currentScheduledAt)}`;
  detailMeta.insertBefore(badge, detailMeta.children[1] || null);
}

function scrollChatToBottom() {
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function addChatBubble(role, text) {
  const bubble = document.createElement("div");
  bubble.className = `chat-bubble ${role === "user" ? "chat-user" : "chat-assistant"}`;
  bubble.textContent = text;
  chatMessages.appendChild(bubble);
  scrollChatToBottom();
  return bubble;
}

async function saveUpdatedPost(newText, messageId = "") {
  const response = await fetch(`/api/posts/${encodeURIComponent(articleNumber)}/edit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      linkedin_post: newText,
      message_id: messageId,
    }),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "Could not save edited post.");
  }

  postTextEl.textContent = data.post.linkedin_post;
  savedIndicator.textContent = "Saved just now";
  showStatus("Post updated and saved.", "success");
  return data.post;
}

function updateDisplayedImage(imageUrl, imageFilename, headline) {
  if (!detailMedia || !imageUrl) return;
  detailMedia.innerHTML = "";

  const img = document.createElement("img");
  img.src = imageUrl;
  img.alt = headline || "Generated post visual";
  img.onerror = function () {
    handleImageError(this);
  };

  const fallback = document.createElement("div");
  fallback.className = "no-image hidden";
  fallback.innerHTML = `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
      <rect x="3" y="4" width="18" height="16" rx="2"></rect>
      <circle cx="8.5" cy="9.5" r="1.5"></circle>
      <path d="M21 16l-5-5-4 4-2.5-2.5L3 19"></path>
    </svg>
    <span>No image available</span>
  `;

  detailMedia.appendChild(img);
  detailMedia.appendChild(fallback);

  if (imageNameEl && imageFilename) {
    imageNameEl.textContent = imageFilename;
    imageNameEl.title = imageFilename;
  }
  detailPostBtn.dataset.hasImage = "true";
}

function addImageProposalCard(proposedImage, messageId = "", status = "pending") {
  const card = document.createElement("div");
  card.className = "proposal-card";

  const label = document.createElement("div");
  label.className = "proposal-label";
  label.textContent = "Proposed image";
  card.appendChild(label);

  if (status === "pending") {
    const imgWrap = document.createElement("div");
    imgWrap.className = "proposal-image-wrap";

    const img = document.createElement("img");
    img.src = proposedImage.image_url;
    img.alt = "Regenerated image preview";
    img.className = "proposal-image";
    img.onerror = () => {
      imgWrap.remove();
    };
    imgWrap.appendChild(img);
    card.appendChild(imgWrap);
  }

  if (proposedImage.image_prompt) {
    const promptText = document.createElement("div");
    promptText.className = "proposal-prompt";
    promptText.textContent = proposedImage.image_prompt;
    card.appendChild(promptText);
  }

  const addNote = (noteText, noteClass) => {
    const note = document.createElement("div");
    note.className = `proposal-note ${noteClass}`;
    note.textContent = noteText;
    card.appendChild(note);
  };

  if (status === "kept") {
    addNote("Kept — post image updated", "saved");
    chatMessages.appendChild(card);
    scrollChatToBottom();
    return;
  }

  if (status === "discarded") {
    addNote("Discarded — original image kept", "cancelled");
    chatMessages.appendChild(card);
    scrollChatToBottom();
    return;
  }

  const actions = document.createElement("div");
  actions.className = "proposal-actions";

  const keepBtn = document.createElement("button");
  keepBtn.type = "button";
  keepBtn.className = "proposal-btn proposal-save";
  keepBtn.textContent = "Keep Image";

  const discardBtn = document.createElement("button");
  discardBtn.type = "button";
  discardBtn.className = "proposal-btn proposal-cancel";
  discardBtn.textContent = "Discard";

  keepBtn.addEventListener("click", async () => {
    keepBtn.disabled = true;
    discardBtn.disabled = true;
    keepBtn.textContent = "Saving...";

    try {
      const response = await fetch(`/api/posts/${encodeURIComponent(articleNumber)}/image/apply`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preview_filename: proposedImage.preview_filename,
          image_prompt: proposedImage.image_prompt || "",
          message_id: messageId,
        }),
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "Could not keep regenerated image.");
      }

      updateDisplayedImage(
        data.post.image_url,
        data.post.image_filename,
        data.post.headline,
      );
      savedIndicator.textContent = "Image updated";
      showStatus("New image saved to this post.", "success");
      actions.remove();
      addNote("Kept — post image updated", "saved");
      scrollChatToBottom();
    } catch (error) {
      keepBtn.disabled = false;
      discardBtn.disabled = false;
      keepBtn.textContent = "Keep Image";
      showStatus(`Error: ${error.message}`, "error");
    }
  });

  discardBtn.addEventListener("click", async () => {
    keepBtn.disabled = true;
    discardBtn.disabled = true;

    try {
      await fetch(`/api/posts/${encodeURIComponent(articleNumber)}/image/discard`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preview_filename: proposedImage.preview_filename,
          image_prompt: proposedImage.image_prompt || "",
          message_id: messageId,
        }),
      });
    } catch {
      void 0;
    }

    actions.remove();
    addNote("Discarded — original image kept", "cancelled");
    scrollChatToBottom();
  });

  actions.appendChild(keepBtn);
  actions.appendChild(discardBtn);
  card.appendChild(actions);

  chatMessages.appendChild(card);
  scrollChatToBottom();
}

function addProposalCard(proposedText, messageId = "", status = "pending") {
  const card = document.createElement("div");
  card.className = "proposal-card";

  const label = document.createElement("div");
  label.className = "proposal-label";
  label.textContent = "Proposed edit";

  const preview = document.createElement("div");
  preview.className = "proposal-preview";
  preview.textContent = proposedText;

  card.appendChild(label);
  card.appendChild(preview);

  const addNote = (noteText, noteClass) => {
    const note = document.createElement("div");
    note.className = `proposal-note ${noteClass}`;
    note.textContent = noteText;
    card.appendChild(note);
  };

  if (status === "saved") {
    addNote("Saved to post", "saved");
    chatMessages.appendChild(card);
    scrollChatToBottom();
    return;
  }

  if (status === "cancelled") {
    addNote("Cancelled — original post kept", "cancelled");
    chatMessages.appendChild(card);
    scrollChatToBottom();
    return;
  }

  const editor = document.createElement("textarea");
  editor.className = "proposal-textarea hidden";
  editor.value = proposedText;
  editor.rows = 10;

  const actions = document.createElement("div");
  actions.className = "proposal-actions";

  const saveBtn = document.createElement("button");
  saveBtn.type = "button";
  saveBtn.className = "proposal-btn proposal-save";
  saveBtn.textContent = "Save";

  const editBtn = document.createElement("button");
  editBtn.type = "button";
  editBtn.className = "proposal-btn proposal-edit";
  editBtn.textContent = "Edit";

  const cancelBtn = document.createElement("button");
  cancelBtn.type = "button";
  cancelBtn.className = "proposal-btn proposal-cancel";
  cancelBtn.textContent = "Cancel";

  let inEditMode = false;
  let currentDraft = proposedText;

  const finalize = (noteText, noteClass) => {
    editor.classList.add("hidden");
    preview.textContent = currentDraft;
    preview.classList.remove("hidden");
    actions.remove();
    addNote(noteText, noteClass);
    scrollChatToBottom();
  };

  saveBtn.addEventListener("click", async () => {
    const textToSave = inEditMode ? editor.value.trim() : currentDraft.trim();
    if (!textToSave) {
      showStatus("Post text cannot be empty.", "error");
      return;
    }

    saveBtn.disabled = true;
    editBtn.disabled = true;
    cancelBtn.disabled = true;
    saveBtn.textContent = "Saving...";

    try {
      const updated = await saveUpdatedPost(textToSave, messageId);
      currentDraft = updated.linkedin_post;
      finalize("Saved to post", "saved");
    } catch (error) {
      saveBtn.disabled = false;
      editBtn.disabled = false;
      cancelBtn.disabled = false;
      saveBtn.textContent = inEditMode ? "Confirm Save" : "Save";
      showStatus(`Error: ${error.message}`, "error");
    }
  });

  editBtn.addEventListener("click", () => {
    inEditMode = true;
    editor.value = currentDraft;
    preview.classList.add("hidden");
    editor.classList.remove("hidden");
    editBtn.classList.add("hidden");
    saveBtn.textContent = "Confirm Save";
    editor.focus();
    scrollChatToBottom();
  });

  cancelBtn.addEventListener("click", async () => {
    if (inEditMode) {
      inEditMode = false;
      editor.classList.add("hidden");
      preview.classList.remove("hidden");
      editBtn.classList.remove("hidden");
      saveBtn.textContent = "Save";
      return;
    }

    if (messageId) {
      try {
        await fetch(
          `/api/posts/${encodeURIComponent(articleNumber)}/chat/${encodeURIComponent(messageId)}/cancel`,
          { method: "POST" },
        );
      } catch {
        void 0;
      }
    }

    finalize("Cancelled — original post kept", "cancelled");
  });

  actions.appendChild(saveBtn);
  actions.appendChild(editBtn);
  actions.appendChild(cancelBtn);

  card.appendChild(editor);
  card.appendChild(actions);

  chatMessages.appendChild(card);
  scrollChatToBottom();
}

function renderSavedHistory(items) {
  items.forEach((item) => {
    addChatBubble(item.role, item.content || "");
    if (item.proposed_post) {
      addProposalCard(
        item.proposed_post,
        item.id || "",
        item.proposed_post_status || "pending",
      );
    }
    if (item.proposed_image) {
      addImageProposalCard(
        item.proposed_image,
        item.id || "",
        item.proposed_image_status || "pending",
      );
    }
  });
}

async function sendMessage() {
  const message = chatInput.value.trim();
  if (!message) return;

  addChatBubble("user", message);
  chatInput.value = "";
  chatSendBtn.disabled = true;
  chatSendBtn.textContent = "...";

  const thinkingBubble = addChatBubble("assistant", "Thinking...");
  thinkingBubble.classList.add("chat-thinking");

  try {
    const response = await fetch(`/api/posts/${encodeURIComponent(articleNumber)}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
    });
    const data = await response.json();
    thinkingBubble.remove();

    if (!response.ok) {
      throw new Error(data.error || "Could not get reply from AI editor.");
    }

    addChatBubble("assistant", data.content || "Done.");

    if (data.proposed_post) {
      addProposalCard(data.proposed_post, data.id || "", data.proposed_post_status || "pending");
    }

    if (data.proposed_image) {
      addImageProposalCard(data.proposed_image, data.id || "", data.proposed_image_status || "pending");
    }

    if (data.schedule_update) {
      if (data.schedule_update.action === "scheduled") {
        updateScheduledBadge(data.schedule_update.scheduled_at);
        showStatus(`Scheduled for LinkedIn at ${formatDateTime(data.schedule_update.scheduled_at)}.`, "success");
      } else if (data.schedule_update.action === "removed") {
        updateScheduledBadge("");
        showStatus("Scheduled LinkedIn publish removed.", "info");
      }
    }
  } catch (error) {
    thinkingBubble.remove();
    addChatBubble("assistant", `Error: ${error.message}`);
  } finally {
    chatSendBtn.disabled = false;
    chatSendBtn.textContent = "Send";
    chatInput.focus();
  }
}

chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage();
});

chatInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendMessage();
  }
});

copyPostBtn.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(postTextEl.textContent);
    const original = copyPostBtn.textContent;
    copyPostBtn.textContent = "Copied";
    setTimeout(() => {
      copyPostBtn.textContent = original;
    }, 1800);
  } catch {
    showStatus("Could not copy text to clipboard.", "error");
  }
});

function openPublishModal() {
  if (detailPostBtn.disabled) return;
  const hasImage = detailPostBtn.dataset.hasImage === "true";
  publishHeadline.textContent = detailPostBtn.dataset.headline || "Untitled post";
  publishMediaNote.textContent = hasImage
    ? "Text and generated image will be uploaded to LinkedIn."
    : "Text only (no image is attached to this post).";
  publishConfirmBtn.disabled = false;
  publishConfirmBtn.textContent = "Publish Now";
  publishCancelBtn.disabled = false;
  publishModal.classList.remove("hidden");
}

function closePublishModal() {
  publishModal.classList.add("hidden");
}

detailPostBtn.addEventListener("click", openPublishModal);
publishCloseBtn.addEventListener("click", closePublishModal);
publishCancelBtn.addEventListener("click", closePublishModal);

publishModal.addEventListener("click", (event) => {
  if (event.target === publishModal && !publishConfirmBtn.disabled) {
    closePublishModal();
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !publishModal.classList.contains("hidden") && !publishConfirmBtn.disabled) {
    closePublishModal();
  }
  if (event.key === "Escape" && !postScheduleModal.classList.contains("hidden") && !postScheduleSaveBtn.disabled) {
    closePostScheduleModal();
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

function openPostScheduleModal() {
  hidePostScheduleFeedback();
  const today = new Date();
  const yyyy = today.getFullYear();
  const mm = String(today.getMonth() + 1).padStart(2, "0");
  const dd = String(today.getDate()).padStart(2, "0");
  const todayStr = `${yyyy}-${mm}-${dd}`;
  postScheduleDate.min = todayStr;

  if (currentScheduledAt && currentScheduledAt.includes("T")) {
    const [d, t] = currentScheduledAt.split("T");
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
  postScheduleModal.classList.add("hidden");
}

if (detailScheduleBtn) {
  detailScheduleBtn.addEventListener("click", openPostScheduleModal);
}

postScheduleCloseBtn.addEventListener("click", closePostScheduleModal);
postScheduleModal.addEventListener("click", (event) => {
  if (event.target === postScheduleModal && !postScheduleSaveBtn.disabled) {
    closePostScheduleModal();
  }
});

postScheduleForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const dateVal = postScheduleDate.value;
  const timeVal = postScheduleTime.value;
  if (!dateVal || !timeVal) return;

  hidePostScheduleFeedback();
  postScheduleSaveBtn.disabled = true;
  postScheduleSaveBtn.textContent = "Saving...";

  try {
    const response = await fetch(`/api/posts/${encodeURIComponent(articleNumber)}/schedule`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ date: dateVal, time: timeVal }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Could not schedule post.");
    }

    closePostScheduleModal();
    updateScheduledBadge(data.schedule.scheduled_at);
    showStatus(`Scheduled for LinkedIn at ${formatDateTime(data.schedule.scheduled_at)}.`, "success");
  } catch (error) {
    showPostScheduleFeedback(error.message, "error");
    postScheduleSaveBtn.disabled = false;
    postScheduleSaveBtn.textContent = "Save Schedule";
  }
});

postScheduleRemoveBtn.addEventListener("click", async () => {
  postScheduleRemoveBtn.disabled = true;
  postScheduleSaveBtn.disabled = true;

  try {
    const response = await fetch(`/api/posts/${encodeURIComponent(articleNumber)}/schedule`, {
      method: "DELETE",
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Could not remove schedule.");
    }

    closePostScheduleModal();
    updateScheduledBadge("");
    showStatus("Scheduled LinkedIn publish removed.", "info");
  } catch (error) {
    showPostScheduleFeedback(error.message, "error");
    postScheduleRemoveBtn.disabled = false;
    postScheduleSaveBtn.disabled = false;
  }
});

publishConfirmBtn.addEventListener("click", async () => {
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
    detailPostBtn.disabled = true;
    detailPostBtn.setAttribute("aria-disabled", "true");
    detailPostBtn.title = "Already published to LinkedIn";
    detailPostBtn.classList.add("is-posted");
    detailPostBtn.textContent = "Posted";

    const oldScheduleBadge = document.getElementById("scheduled-badge");
    if (oldScheduleBadge) oldScheduleBadge.remove();
    if (detailScheduleBtn) detailScheduleBtn.remove();

    if (!document.getElementById("posted-badge")) {
      const badge = document.createElement("span");
      badge.id = "posted-badge";
      badge.className = "badge badge-posted";
      badge.textContent = "Posted";
      detailMeta.insertBefore(badge, detailMeta.children[1] || null);
    }

    showStatus("Post published to LinkedIn successfully.", "success");
  } catch (error) {
    closePublishModal();
    showStatus(`Publish failed: ${error.message}`, "error");
  }
});

clearChatBtn.addEventListener("click", async () => {
  try {
    const response = await fetch(`/api/posts/${encodeURIComponent(articleNumber)}/chat`, {
      method: "DELETE",
    });
    if (!response.ok) return;
    chatMessages.innerHTML = "";
    addChatBubble(
      "assistant",
      "I can edit this post directly or regenerate its image. Tell me what to change — for example, shorten the post, sharpen the hook, change hashtags, or ask for a new image style.",
    );
    showStatus("Chat history cleared for this post.", "info");
  } catch {
    showStatus("Could not clear chat history.", "error");
  }
});

hydrateDates();
renderSavedHistory(initialChat);
