"use strict";

const ui = {
  grid: document.getElementById("grid"),
  count: document.getElementById("count"),
  empty: document.getElementById("empty"),
  error: document.getElementById("error"),
  generated: document.getElementById("generated"),
  dialog: document.getElementById("detail"),
  close: document.getElementById("close-detail"),
  title: document.getElementById("detail-title"),
  description: document.getElementById("detail-description"),
  meta: document.getElementById("detail-meta"),
  media: document.getElementById("detail-media"),
};

let lastFocused = null;

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function asList(value) {
  return Array.isArray(value) ? value : [];
}

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function formatNumber(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "";
  return value.toLocaleString();
}

function formatBytes(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(0)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDuration(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "";
  return `${value.toFixed(value >= 10 ? 0 : 1)}s`;
}

function fileName(url) {
  const part = String(url).split("/").pop() || "download";
  try {
    return decodeURIComponent(part);
  } catch (error) {
    return part;
  }
}

function downloadLink(url, label) {
  const link = make("a", "download-link", label);
  link.href = url;
  link.download = fileName(url);
  return link;
}

function posterFor(job) {
  const stills = asList(job.stills);
  if (stills.length && stills[0].url) return stills[0];
  const videos = asList(job.videos);
  if (videos.length && videos[0].poster) {
    return {
      url: videos[0].poster,
      width: videos[0].width,
      height: videos[0].height,
    };
  }
  return null;
}

function createCard(job) {
  const card = make("button", "card");
  card.type = "button";
  card.setAttribute("aria-haspopup", "dialog");

  const poster = posterFor(job);
  const thumb = make("span", "thumb");
  if (poster && poster.url) {
    const image = document.createElement("img");
    image.src = poster.url;
    image.alt = "";
    image.loading = "lazy";
    image.decoding = "async";
    if (typeof poster.width === "number") image.width = poster.width;
    if (typeof poster.height === "number") image.height = poster.height;
    thumb.append(image);
  } else {
    thumb.classList.add("thumb-placeholder");
    thumb.textContent = "3D model";
  }

  const body = make("span", "card-body");
  body.append(make("span", "card-title", job.title || job.id || "Render"));

  const meta = make("span", "card-meta");
  const stills = asList(job.stills);
  const videos = asList(job.videos);
  const models = asList(job.models);
  if (stills.length) {
    meta.append(
      make("span", "badge", `${stills.length} still${stills.length === 1 ? "" : "s"}`)
    );
  }
  if (videos.length) meta.append(make("span", "badge", "motion"));
  if (models.length) meta.append(make("span", "badge", "3D"));
  const date = formatDate(job.rendered_at);
  if (date) meta.append(make("span", "", date));
  body.append(meta);

  card.append(thumb, body);
  card.addEventListener("click", () => openDetail(job));
  return card;
}

function renderGallery(data) {
  const jobs = asList(data.jobs);
  ui.grid.replaceChildren();
  ui.error.hidden = true;
  ui.generated.textContent = data.generated_at
    ? `updated ${formatDate(data.generated_at)}`
    : "";

  if (!jobs.length) {
    ui.count.textContent = "";
    ui.empty.hidden = false;
    return;
  }

  ui.empty.hidden = true;
  ui.count.textContent = `${jobs.length} render${jobs.length === 1 ? "" : "s"}`;
  const fragment = document.createDocumentFragment();
  for (const job of jobs) fragment.append(createCard(job));
  ui.grid.append(fragment);
}

function addStill(job, still) {
  const figure = make("figure", "media-figure");
  const image = document.createElement("img");
  image.src = still.url;
  image.alt = `Still from ${job.title || job.id || "render"}`;
  image.loading = "lazy";
  image.decoding = "async";
  figure.append(image);

  const caption = make("figcaption", "media-caption");
  const label =
    typeof still.frame === "number" ? `Still / frame ${still.frame}` : "Still";
  caption.append(make("span", "", label), downloadLink(still.url, "Download PNG"));
  figure.append(caption);
  return figure;
}

function addVideo(job, video) {
  const figure = make("figure", "media-figure");
  const player = document.createElement("video");
  player.controls = true;
  player.playsInline = true;
  player.preload = "metadata";
  player.setAttribute("playsinline", "");
  player.setAttribute("aria-label", `Animation from ${job.title || job.id || "render"}`);
  if (video.poster) player.poster = video.poster;
  player.src = video.url;
  figure.append(player);

  const parts = ["Motion"];
  if (typeof video.fps === "number") parts.push(`${video.fps} fps`);
  if (typeof video.duration === "number") parts.push(formatDuration(video.duration));
  if (typeof video.frameCount === "number") parts.push(`${video.frameCount} frames`);

  const caption = make("figcaption", "media-caption");
  caption.append(make("span", "", parts.join(" / ")), downloadLink(video.url, "Download MP4"));
  figure.append(caption);
  return figure;
}

async function loadModelPreview(stage, model, title, button) {
  button.disabled = true;
  button.textContent = "Loading 3D preview...";
  try {
    await import("./vendor/model-viewer.min.js");
    if (!stage.isConnected) return;

    const viewer = document.createElement("model-viewer");
    viewer.setAttribute("src", model.url);
    viewer.setAttribute("alt", `3D model from ${title || "render"}`);
    viewer.setAttribute("camera-controls", "");
    viewer.setAttribute("touch-action", "pan-y");
    viewer.setAttribute("interaction-prompt", "none");
    viewer.setAttribute("shadow-intensity", "0.7");
    viewer.setAttribute("exposure", "1");
    viewer.addEventListener("error", () => {
      stage.replaceChildren(
        make(
          "p",
          "model-stage-error",
          "The 3D preview could not be loaded. Use the GLB download instead."
        )
      );
    });
    stage.replaceChildren(viewer);
  } catch (error) {
    if (!stage.isConnected) return;
    stage.replaceChildren(
      make(
        "p",
        "model-stage-error",
        "The 3D viewer could not be loaded. Use the GLB download instead."
      )
    );
  }
}

function addModel(job, model) {
  const block = make("section", "model-block");

  const head = make("div", "model-head");
  head.append(make("h3", "model-title", "3D model"));
  const details = [];
  const triangles = formatNumber(model.triangles);
  if (triangles) details.push(`${triangles} triangles`);
  const bytes = formatBytes(model.bytes);
  if (bytes) details.push(bytes);
  head.append(make("p", "model-detail", details.join(" / ")));
  block.append(head);

  const stage = make("div", "model-stage");
  const button = make("button", "load-button", "Load 3D preview");
  button.type = "button";
  stage.append(button);
  block.append(stage);

  block.append(
    make(
      "p",
      "model-hint",
      "Loads the viewer only when tapped. Drag to orbit; pinch to zoom."
    )
  );

  const actions = make("div", "media-caption");
  actions.append(
    make("span", "", "GLB export"),
    downloadLink(model.url, "Download GLB")
  );
  block.append(actions);

  button.addEventListener("click", () => {
    loadModelPreview(stage, model, job.title || job.id, button);
  });
  return block;
}

function openDetail(job) {
  lastFocused = document.activeElement;
  const stills = asList(job.stills);
  const videos = asList(job.videos);
  const models = asList(job.models);

  ui.title.textContent = job.title || job.id || "Render";
  const description = (job.description || "").trim();
  ui.description.textContent = description;
  ui.description.hidden = !description;

  const metaParts = [];
  const date = formatDate(job.rendered_at);
  if (date) metaParts.push(date);
  if (job.blender_version) metaParts.push(`Blender ${job.blender_version}`);
  ui.meta.textContent = metaParts.join(" / ");

  ui.media.replaceChildren();
  for (const still of stills) ui.media.append(addStill(job, still));
  for (const video of videos) ui.media.append(addVideo(job, video));
  for (const model of models) ui.media.append(addModel(job, model));

  const warnings = asList(job.warnings);
  if (warnings.length) {
    const box = make("div", "warning-list");
    for (const warning of warnings) box.append(make("p", "", warning));
    ui.media.append(box);
  }

  document.body.classList.add("dialog-open");
  if (typeof ui.dialog.showModal === "function") {
    ui.dialog.showModal();
  } else {
    ui.dialog.setAttribute("open", "");
  }
}

function cleanupDialog() {
  document.body.classList.remove("dialog-open");
  ui.media.replaceChildren();
  if (lastFocused && typeof lastFocused.focus === "function") {
    lastFocused.focus();
  }
  lastFocused = null;
}

function closeDetail() {
  if (!ui.dialog.hasAttribute("open")) return;
  if (typeof ui.dialog.close === "function") {
    ui.dialog.close();
  } else {
    ui.dialog.removeAttribute("open");
    cleanupDialog();
  }
}

function showError(message) {
  ui.grid.replaceChildren();
  ui.empty.hidden = true;
  ui.count.textContent = "";
  ui.generated.textContent = "";
  ui.error.hidden = false;
  ui.error.replaceChildren(
    make("p", "empty-title", "Gallery unavailable"),
    make("p", "", message)
  );
}

async function init() {
  ui.close.addEventListener("click", closeDetail);
  ui.dialog.addEventListener("close", cleanupDialog);
  ui.dialog.addEventListener("click", (event) => {
    if (event.target === ui.dialog) closeDetail();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && ui.dialog.hasAttribute("open")) closeDetail();
  });

  try {
    const response = await fetch("./gallery.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    renderGallery(data);
  } catch (error) {
    showError("Could not load gallery.json. Check the latest workflow run.");
  }
}

init();
