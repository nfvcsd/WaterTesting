// Page logic: pick datalogs, hand them to the converter worker, download the results.
// The heavy lifting (Python via Pyodide) happens in worker.js so the page stays responsive.

const MAX_FILES = 25;
const MAX_FILE_BYTES = 50 * 1024 * 1024;
const DOWNLOAD_GAP_MS = 400; // browsers drop downloads started too close together
const XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

const form = document.getElementById("report-form");
const fileInput = document.getElementById("datalog");
const dropzone = document.getElementById("dropzone");
const fileList = document.getElementById("file-list");
const mergeOption = document.getElementById("merge-option");
const mergeCheckbox = document.getElementById("merge");
const minChlorineInput = document.getElementById("min-chlorine");
const convertButton = document.getElementById("convert");
const statusLine = document.getElementById("status");
const resultPanel = document.getElementById("result");
const resultHeading = document.getElementById("result-heading");
const downloadHint = document.getElementById("download-hint");
const reportList = document.getElementById("report-list");
const errorList = document.getElementById("error-list");

const worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });

let converterReady = false;
let busy = false;
let selectedFiles = [];
let reportUrls = [];

worker.addEventListener("message", ({ data }) => {
  if (data.type === "ready") {
    converterReady = true;
    setStatus(selectedFiles.length ? "" : "Ready. Choose one or more datalogs to begin.");
    refreshForm();
  } else if (data.type === "startup-failed") {
    setStatus(
      "The converter couldn't start. Try reloading the page, or use a current version of Chrome, Edge, Safari or Firefox.",
      "error",
    );
    console.error(data.error);
  } else if (data.type === "result") {
    busy = false;
    refreshForm();
    showResults(data);
  }
});

loadDefaults();
setStatus("Getting the converter ready… The first visit takes a few seconds.", "busy");

fileInput.addEventListener("change", () => {
  addFiles(fileInput.files);
  fileInput.value = ""; // so choosing the same file again still fires "change"
});

for (const eventName of ["dragenter", "dragover"]) {
  dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropzone.classList.add("is-dragging");
  });
}
for (const eventName of ["dragleave", "drop"]) {
  dropzone.addEventListener(eventName, () => dropzone.classList.remove("is-dragging"));
}
dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  addFiles(event.dataTransfer.files);
});

mergeCheckbox.addEventListener("change", refreshForm);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!selectedFiles.length || !converterReady || busy) return;

  const minChlorine = readMinChlorine();
  if (minChlorine === false) {
    setStatus("Enter the minimum as a number like 0.3, or leave it blank.", "error");
    minChlorineInput.focus();
    return;
  }

  busy = true;
  refreshForm();
  resultPanel.hidden = true;
  setStatus(selectedFiles.length > 1 ? "Making the reports…" : "Making the report…", "busy");

  const files = await Promise.all(
    selectedFiles.map(async (file) => ({ name: file.name, xml: await file.arrayBuffer() })),
  );
  worker.postMessage(
    { files, merge: shouldMerge(), minChlorine },
    files.map((file) => file.xml),
  );
});

/** Add files to the list, skipping repeats and anything that isn't a reasonable .xml file. */
function addFiles(fileListLike) {
  resultPanel.hidden = true;
  const problems = [];

  for (const file of fileListLike) {
    if (selectedFiles.some((chosen) => sameFile(chosen, file))) continue;
    if (!file.name.toLowerCase().endsWith(".xml")) {
      problems.push(`"${file.name}" isn't an .xml file.`);
    } else if (file.size > MAX_FILE_BYTES) {
      problems.push(`"${file.name}" is larger than 50 MB, which is too big for a datalog.`);
    } else if (selectedFiles.length >= MAX_FILES) {
      problems.push(`Only ${MAX_FILES} files can be converted at once; "${file.name}" was left out.`);
    } else {
      selectedFiles.push(file);
    }
  }

  if (problems.length) {
    setStatus(`${problems.join(" ")} Choose the datalogs exported from the analyzer.`, "error");
  } else {
    setStatus(converterReady ? "" : "Getting the converter ready…", converterReady ? "" : "busy");
  }
  renderFileList();
  refreshForm();
}

function removeFile(index) {
  selectedFiles.splice(index, 1);
  resultPanel.hidden = true;
  setStatus("");
  renderFileList();
  refreshForm();
}

function renderFileList() {
  fileList.replaceChildren(
    ...selectedFiles.map((file, index) => {
      const item = document.createElement("li");

      const name = document.createElement("span");
      name.className = "file-name";
      name.textContent = file.name;

      const size = document.createElement("span");
      size.className = "file-size";
      size.textContent = formatSize(file.size);

      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "remove-file";
      remove.textContent = "Remove";
      remove.setAttribute("aria-label", `Remove ${file.name}`);
      remove.addEventListener("click", () => removeFile(index));

      item.append(name, size, remove);
      return item;
    }),
  );
  fileList.hidden = selectedFiles.length === 0;
  dropzone.classList.toggle("has-file", selectedFiles.length > 0);
  mergeOption.hidden = selectedFiles.length < 2;
}

function showResults({ reports, errors }) {
  for (const url of reportUrls) URL.revokeObjectURL(url);
  reportUrls = [];

  reportList.replaceChildren(...reports.map(reportItem));
  errorList.replaceChildren(...errors.map(errorItem));
  errorList.hidden = errors.length === 0;
  downloadHint.hidden = reports.length < 2;

  if (reports.length === 0) {
    resultHeading.textContent = "No report was made";
  } else if (reports.length === 1) {
    resultHeading.textContent = "Report ready";
  } else {
    resultHeading.textContent = `${reports.length} reports ready`;
  }

  resultPanel.hidden = false;
  setStatus("");
  downloadAll(reportList.querySelectorAll("a.report-link"));
}

function reportItem(report) {
  const url = URL.createObjectURL(new Blob([report.bytes], { type: XLSX_TYPE }));
  reportUrls.push(url);

  const item = document.createElement("li");

  const link = document.createElement("a");
  link.className = "report-link";
  link.href = url;
  link.download = report.filename;
  link.textContent = report.filename;

  const summary = document.createElement("p");
  summary.textContent = describeReport(report);

  item.append(link, summary);

  if (report.low_days.length) {
    const warning = document.createElement("p");
    warning.className = "warning";
    warning.textContent =
      `Free chlorine dropped below the minimum on ${plural(report.low_days.length, "day")}: ` +
      `${report.low_days.join(", ")}. These days are shaded in the report.`;
    item.append(warning);
  }
  return item;
}

function describeReport(report) {
  const parts = [
    `${plural(report.days, "day")} from ${plural(report.readings, "reading")}`,
    report.sources.length > 1
      ? `combined from ${plural(report.sources.length, "file")}`
      : `from ${report.sources[0]}`,
  ];
  if (report.duplicates) {
    parts.push(`${plural(report.duplicates, "overlapping reading")} counted once`);
  }
  if (report.days_without_readings) {
    parts.push(`${plural(report.days_without_readings, "day")} in the range had no readings`);
  }
  if (report.skipped) {
    parts.push(`${plural(report.skipped, "entry", "entries")} couldn't be read and were skipped`);
  }
  return `${parts.join("; ")}.`;
}

function errorItem({ source, message }) {
  const item = document.createElement("li");
  if (source) {
    const name = document.createElement("strong");
    name.textContent = `${source}: `;
    item.append(name);
  }
  item.append(message);
  return item;
}

/** Click each download link in turn, spaced out so the browser keeps them all. */
async function downloadAll(links) {
  for (const [index, link] of [...links].entries()) {
    if (index > 0) await new Promise((resolve) => setTimeout(resolve, DOWNLOAD_GAP_MS));
    link.click();
  }
}

/** The minimum as a number, null when blank, or false when invalid. */
function readMinChlorine() {
  const text = minChlorineInput.value.trim();
  if (text === "") return null;
  const value = Number(text);
  return Number.isFinite(value) && value >= 0 ? value : false;
}

function shouldMerge() {
  return selectedFiles.length > 1 && mergeCheckbox.checked;
}

function refreshForm() {
  convertButton.disabled = !(selectedFiles.length && converterReady && !busy);
  if (selectedFiles.length > 1 && !shouldMerge()) {
    convertButton.textContent = `Create ${selectedFiles.length} reports`;
  } else if (shouldMerge()) {
    convertButton.textContent = "Create combined report";
  } else {
    convertButton.textContent = "Create report";
  }
}

async function loadDefaults() {
  try {
    const response = await fetch("config.json");
    const config = await response.json();
    if (typeof config.default_min_chlorine === "number") {
      minChlorineInput.value = config.default_min_chlorine;
    }
  } catch (error) {
    console.warn("No config.json defaults loaded", error);
  }
}

function sameFile(a, b) {
  return a.name === b.name && a.size === b.size && a.lastModified === b.lastModified;
}

function plural(count, word, pluralWord = `${word}s`) {
  return `${count.toLocaleString()} ${count === 1 ? word : pluralWord}`;
}

function formatSize(bytes) {
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function setStatus(message, kind = "") {
  statusLine.textContent = message;
  statusLine.classList.toggle("is-busy", kind === "busy");
  statusLine.classList.toggle("is-error", kind === "error");
}
