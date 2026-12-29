const TOKEN_KEY = "scrapling-token";
// Same as the default of MAX_CONCURRENCY: the time waiting for a free browser counts in the request timeout
const PARALLEL_CAPTURES = 2;

const element = id => document.getElementById(id);
const captures = new Map();
const cards = new Map();

class UnauthorizedError extends Error {}

/* Captures are kept in the browser, the server has only the files */

const asPromise = request =>
  new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });

const openDatabase = () => {
  const request = indexedDB.open("scrapling", 1);
  request.onupgradeneeded = () => request.result.createObjectStore("captures", { keyPath: "id" });
  return asPromise(request);
};

const database = openDatabase();
const openStore = async mode => (await database).transaction("captures", mode).objectStore("captures");

const setStatus = (message, isError = false) => {
  element("status").textContent = message;
  element("status").classList.toggle("error", isError);
};

const toAddress = text => {
  const value = text.trim();
  const url = URL.parse(/^[a-z][a-z0-9+.-]*:\/\//i.test(value) ? value : `https://${value}`);
  if (!url || !["http:", "https:"].includes(url.protocol)) {
    throw new Error(`Not a web address: ${value}`);
  }
  return url.href;
};

const parseSelectors = text => {
  const lines = text.split("\n").map(line => line.trim()).filter(Boolean);
  return Object.fromEntries(
    lines.map(line => {
      const [, name, selector] = line.match(/^([^=]+?)\s*=\s*(.+)$/) ?? [];
      if (!selector) {
        throw new Error(`Write the selector as name = selector: ${line}`);
      }
      return [name, selector];
    })
  );
};

const formatSelectors = selectors =>
  Object.entries(selectors ?? {}).map(([name, selector]) => `${name} = ${selector}`).join("\n");

/* Cards. Captured pages are untrusted: their text is only ever set with textContent */

const getNote = ({ status, mode, error, result }) => {
  if (status === "pending") {
    return "Not captured yet";
  }
  if (status === "loading") {
    return "Capturing, this takes 5 to 30 seconds...";
  }
  if (status === "error") {
    return error;
  }
  return mode === "scrape" ? result.message : "";
};

const renderCard = capture => {
  const { id, url, mode, status, result } = capture;
  const card = cards.get(id);
  const find = selector => card.querySelector(selector);
  const done = status === "complete";
  // The page may be open on another hostname of the app than the one in the link
  const file = done && result.screenshotUrl && new URL(result.screenshotUrl, location.href).pathname;
  const image = find("img");
  const link = find(".image-link");
  const note = find(".note");

  link.hidden = !file || mode === "pdf";
  note.textContent = getNote(capture);
  note.classList.toggle("error", status === "error");
  if (file && mode === "pdf") {
    const open = Object.assign(document.createElement("a"), { href: file, target: "_blank", rel: "noopener" });
    open.textContent = "Open PDF";
    note.replaceChildren(open);
  }
  note.hidden = !link.hidden;
  if (!link.hidden) {
    link.href = file;
    image.alt = `Screenshot of ${url}`;
    image.onerror = () => {
      link.hidden = true;
      note.hidden = false;
      note.textContent = "The file has expired, capture the page again";
    };
    image.src = file;
  }

  find(".address").textContent = url.replace(/^https?:\/\/(www\.)?/, "");
  find(".address").href = url;
  find(".address").title = url;
  find(".title").textContent = (done && result.title) || "";
  find(".excerpt").textContent = (done && result.article?.excerpt) || "";
  find('[data-action="run"]').textContent = status === "pending" ? "Capture" : "Retry";
  find('[data-action="article"]').hidden = !done || !result.article?.markdown;
  find('[data-action="data"]').hidden = !done || !result.data;
  find('[data-action="json"]').hidden = !result;
  for (const button of card.querySelectorAll("button")) {
    button.disabled = status === "loading";
    button.setAttribute("aria-label", `${button.textContent}: ${url}`);
  }
};

const addCard = capture => {
  const card = element("card").content.cloneNode(true).firstElementChild;
  card.addEventListener("click", event => handleAction(event, capture.id));
  cards.set(capture.id, card);
  element("captures").prepend(card);
};

const renderToolbar = () => {
  const pending = [...captures.values()].filter(capture => capture.status === "pending").length;
  element("run-all").hidden = pending === 0;
  element("run-all").textContent = `Capture all pending (${pending})`;
};

const save = async capture => {
  captures.set(capture.id, capture);
  if (!cards.has(capture.id)) {
    addCard(capture);
  }
  renderCard(capture);
  renderToolbar();
  await asPromise((await openStore("readwrite")).put(capture));
};

const remove = async id => {
  captures.delete(id);
  cards.get(id).remove();
  cards.delete(id);
  renderToolbar();
  await asPromise((await openStore("readwrite")).delete(id));
};

const createCapture = ({ url, mode = "screenshot", options = {} }) => ({
  id: crypto.randomUUID(),
  added: Date.now(),
  status: "pending",
  url: toAddress(url),
  mode,
  options
});

/* Requests */

const requestCapture = async ({ url, mode, options }, token) => {
  const response = await fetch(mode === "scrape" ? "/scrape" : "/screenshot", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Auth-Token": token },
    body: JSON.stringify({ ...options, url, pdf: mode === "pdf" })
  });
  if (response.status === 401) {
    throw new UnauthorizedError("Wrong API token");
  }
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    throw new Error(result?.message ?? `Request failed with status ${response.status}`);
  }
  return result;
};

/** Returns false when the token is wrong, the capture stays as it was */
const run = async capture => {
  const token = element("token").value.trim();
  const { result: _result, error: _error, ...request } = capture;
  await save({ ...request, status: "loading" });
  try {
    const result = await requestCapture(capture, token);
    sessionStorage.setItem(TOKEN_KEY, token);
    // A page which does not open is a successful request with the status of the page
    const failed = result.statusCode > 399;
    await save({
      ...request,
      result,
      ...(failed ? { status: "error", error: result.message } : { status: "complete" })
    });
  } catch (error) {
    if (error instanceof UnauthorizedError) {
      sessionStorage.removeItem(TOKEN_KEY);
      await save(capture);
      setStatus(error.message, true);
      element("token").focus();
      return false;
    }
    await save({ ...request, status: "error", error: error.message });
  }
  return true;
};

const runAll = async queue => {
  let authorized = true;
  const worker = async () => {
    while (authorized && queue.length) {
      const capture = captures.get(queue.shift().id);
      // Deleted or started by hand meanwhile
      if (capture?.status === "pending") {
        authorized = (await run(capture)) && authorized;
      }
    }
  };
  await Promise.all(Array.from({ length: PARALLEL_CAPTURES }, worker));
  return authorized;
};

/* Dialogs */

const view = (title, text) => {
  element("viewer-title").textContent = title;
  element("viewer-text").textContent = text;
  element("viewer").showModal();
};

const openSettings = ({ id = "", url = "", mode = "screenshot", options = {} }) => {
  const form = element("settings-form");
  form.reset();
  form.dataset.id = id;
  form.url.value = url;
  form.mode.value = mode;
  form.selectors.value = formatSelectors(options.selectors);
  form.device.value = options.device ?? "";
  form.pageWait.value = options.pageWait ?? "";
  form.click.value = options.clickAndWaitForRequest ?? options.click ?? "";
  form.clickWait.checked = Boolean(options.clickAndWaitForRequest);
  form.proxy.value = options.proxy ?? "";
  form.solveCloudflare.checked = Boolean(options.solveCloudflare);
  element("settings-error").textContent = "";
  element("settings").showModal();
};

const readSettings = form => {
  const text = name => form[name].value.trim() || undefined;
  const selectors = parseSelectors(form.selectors.value);
  return {
    url: toAddress(form.url.value),
    mode: form.mode.value,
    options: {
      selectors: Object.keys(selectors).length ? selectors : undefined,
      device: text("device"),
      pageWait: text("pageWait") && Math.round(Number(text("pageWait"))),
      [form.clickWait.checked ? "clickAndWaitForRequest" : "click"]: text("click"),
      proxy: text("proxy"),
      solveCloudflare: form.solveCloudflare.checked || undefined
    }
  };
};

/* Events */

const hasToken = () => element("token").reportValidity();

const handleAction = (event, id) => {
  const action = event.target.closest("[data-action]")?.dataset.action;
  const capture = captures.get(id);
  const { url, result } = capture;
  if (action === "run" && hasToken()) {
    setStatus("");
    run(capture);
  } else if (action === "edit") {
    openSettings(capture);
  } else if (action === "article") {
    view(result.article.title || url, result.article.markdown);
  } else if (action === "data") {
    view(url, JSON.stringify(result.data, null, 2));
  } else if (action === "json") {
    view(url, JSON.stringify(result, null, 2));
  } else if (action === "delete") {
    remove(id);
  }
};

const handleQuickSubmit = event => {
  event.preventDefault();
  try {
    const capture = createCapture({ url: element("url").value });
    element("url").value = "";
    setStatus("");
    run(capture);
  } catch (error) {
    setStatus(error.message, true);
  }
};

const handleSettingsSubmit = event => {
  event.preventDefault();
  const form = event.target;
  try {
    const settings = readSettings(form);
    const existing = captures.get(form.dataset.id);
    const capture = { ...(existing ?? createCapture(settings)), ...settings };
    element("settings").close();
    setStatus("");
    if (hasToken()) {
      run(capture);
    } else {
      save({ ...capture, status: "pending", result: undefined, error: undefined });
    }
  } catch (error) {
    element("settings-error").textContent = error.message;
  }
};

const handleImport = async () => {
  try {
    const pages = await fetch("/ui/events.json").then(response => response.json());
    const known = new Set([...captures.values()].map(capture => capture.url));
    const added = pages.map(createCapture).filter(capture => !known.has(capture.url));
    // The newest card is the first one, keep the order of the file
    for (const [index, capture] of added.reverse().entries()) {
      await save({ ...capture, added: capture.added + index });
    }
    setStatus(added.length ? `${added.length} test pages added` : "All test pages are in the list already");
  } catch (error) {
    setStatus(`Cannot import the test pages: ${error.message}`, true);
  }
};

const handleRunAll = async () => {
  if (!hasToken()) {
    return;
  }
  element("run-all").disabled = true;
  const queue = [...captures.values()].filter(({ status }) => status === "pending").sort((a, b) => b.added - a.added);
  setStatus(`Capturing ${queue.length} pages...`);
  if (await runAll([...queue])) {
    const failed = queue.filter(({ id }) => captures.get(id)?.status === "error").length;
    setStatus(`${queue.length} pages captured, ${failed} failed`);
  }
  element("run-all").disabled = false;
};

const start = async () => {
  element("token").value = sessionStorage.getItem(TOKEN_KEY) ?? "";
  element("quick").addEventListener("submit", handleQuickSubmit);
  element("customize").addEventListener("click", () => openSettings({ url: element("url").value }));
  element("settings-form").addEventListener("submit", handleSettingsSubmit);
  element("settings-cancel").addEventListener("click", () => element("settings").close());
  element("import").addEventListener("click", handleImport);
  element("run-all").addEventListener("click", handleRunAll);

  const saved = await asPromise((await openStore("readonly")).getAll());
  for (const capture of saved.sort((a, b) => a.added - b.added)) {
    // The page was closed during the capture
    await save(capture.status === "loading" ? { ...capture, status: "pending" } : capture);
  }
};

start().catch(error => setStatus(`Cannot open the saved captures: ${error.message}`, true));
