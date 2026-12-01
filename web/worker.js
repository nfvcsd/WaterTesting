// Runs the water_report Python package in the browser with Pyodide.
//
// Pyodide and the Python wheels are served from this same site (see
// scripts/build_site.py), so nothing is fetched from a third party and the
// datalogs never leave the user's computer.

import { loadPyodide } from "./pyodide/pyodide.mjs";

const INPUT_DIR = "/tmp/in";
const OUTPUT_DIR = "/tmp/out";

const converter = startConverter();

converter.then(
  () => postMessage({ type: "ready" }),
  (error) => postMessage({ type: "startup-failed", error: String(error) }),
);

async function startConverter() {
  const pyodide = await loadPyodide({ indexURL: new URL("./pyodide/", import.meta.url).href });

  const wheels = await fetchOk("./wheels/manifest.json").then((response) => response.json());
  for (const wheel of wheels) {
    const response = await fetchOk(`./wheels/${wheel}`);
    pyodide.unpackArchive(await response.arrayBuffer(), "wheel");
  }

  return { pyodide, convertFiles: pyodide.pyimport("water_report.web").convert_files };
}

// Message from the page: { files: [{ name, xml: ArrayBuffer }], merge, minChlorine }
self.addEventListener("message", async ({ data }) => {
  let pyodide;
  try {
    const converterReady = await converter;
    pyodide = converterReady.pyodide;
    resetDir(pyodide, INPUT_DIR);
    resetDir(pyodide, OUTPUT_DIR);

    const files = data.files.map((file, index) => {
      const path = `${INPUT_DIR}/${index}.xml`;
      pyodide.FS.writeFile(path, new Uint8Array(file.xml));
      return { path, name: file.name };
    });

    const request = {
      files,
      merge: data.merge,
      min_chlorine: data.minChlorine,
      output_dir: OUTPUT_DIR,
    };
    const { reports, errors } = JSON.parse(converterReady.convertFiles(JSON.stringify(request)));

    const withBytes = reports.map((report) => ({
      ...report,
      bytes: pyodide.FS.readFile(report.path),
    }));
    postMessage(
      { type: "result", reports: withBytes, errors },
      withBytes.map((report) => report.bytes.buffer),
    );
  } catch (error) {
    console.error(error);
    postMessage({
      type: "result",
      reports: [],
      errors: [
        {
          source: null,
          message:
            "Something went wrong making the reports. Please send the datalogs to the Technology Department.",
        },
      ],
    });
  } finally {
    if (pyodide) {
      resetDir(pyodide, INPUT_DIR);
      resetDir(pyodide, OUTPUT_DIR);
    }
  }
});

/** Make ``path`` an empty directory in Pyodide's in-memory filesystem. */
function resetDir(pyodide, path) {
  const { FS } = pyodide;
  if (FS.analyzePath(path).exists) {
    for (const name of FS.readdir(path)) {
      if (name !== "." && name !== "..") FS.unlink(`${path}/${name}`);
    }
  } else {
    FS.mkdirTree(path);
  }
}

async function fetchOk(path) {
  const response = await fetch(new URL(path, import.meta.url));
  if (!response.ok) {
    throw new Error(`Could not load ${path} (${response.status})`);
  }
  return response;
}
