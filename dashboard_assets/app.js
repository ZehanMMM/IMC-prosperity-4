const COLORS = {
  bid: "#1f3bff",
  ask: "#ff2020",
  quoteBuy: "#1f3bff",
  quoteSell: "#ff2020",
  makeFill: "#ff6b1a",
  takeFill: "#35d45a",
  longFill: "#f1e60d",
  shortFill: "#8a3ffc",
  rawTrade: "#b8b8b8",
  residualTrade: "#555555",
  informed: "#f1e60d",
  mid: "#555555",
  wallMid: "#555555",
  pnl: "#111111",
  position: "#111111",
  grid: "#d7d2c9",
  axis: "#111111",
};

const CHART_MARGINS = { left: 50, right: 12, top: 12, bottom: 24 };
const COMBINATION_PRODUCT = "COMBINATION";

const state = {
  catalog: [],
  currentFile: "",
  model: null,
  product: "",
  comboLegs: [],
  comboData: null,
  enabledLayers: {
    mid: false,
    wallMid: false,
    quotes: true,
    makeFills: true,
    takeFills: true,
    longFills: true,
    shortFills: true,
    rawTrades: false,
    residualTrades: false,
    informedTrades: false,
  },
  enabledLevels: new Set([0, 1, 2]),
  minQty: 0,
  maxQty: 999999,
  bookBudget: 2000,
  tradeBudget: 2000,
  normalization: "none",
  viewport: null,
  hoverTs: null,
  pinnedTs: null,
  hoverPoint: null,
  dragging: null,
  mainMarkers: [],
  timestampCache: new Map(),
  detailTimer: null,
};

const elements = {};

window.addEventListener("DOMContentLoaded", bootstrap);

async function bootstrap() {
  cacheElements();
  attachGlobalEvents();
  await loadCatalog();
}

function cacheElements() {
  elements.fileSelect = document.getElementById("file-select");
  elements.productSelect = document.getElementById("product-select");
  elements.combinationRow = document.getElementById("combination-row");
  elements.combinationToolbar = document.getElementById("combination-toolbar");
  elements.finalPnlRow = document.getElementById("final-pnl-row");
  elements.finalPnlSummary = document.getElementById("final-pnl-summary");
  elements.normalizationSelect = document.getElementById("normalization-select");
  elements.statusLine = document.getElementById("status-line");
  elements.controlsStack = document.querySelector(".controls-stack");
  elements.pnlLabel = document.getElementById("pnl-label");
  elements.positionLabel = document.getElementById("position-label");
  elements.mainCanvas = document.getElementById("main-canvas");
  elements.pnlCanvas = document.getElementById("pnl-canvas");
  elements.positionCanvas = document.getElementById("position-canvas");
  elements.inspector = document.getElementById("inspector");
  elements.logViewer = document.getElementById("log-viewer");
  elements.tooltip = document.getElementById("tooltip");
  elements.minQty = document.getElementById("min-qty");
  elements.maxQty = document.getElementById("max-qty");
  elements.bookBudget = document.getElementById("book-budget");
  elements.tradeBudget = document.getElementById("trade-budget");
  elements.bookBudgetValue = document.getElementById("book-budget-value");
  elements.tradeBudgetValue = document.getElementById("trade-budget-value");
  elements.combinationLegs = document.getElementById("combination-legs");
  elements.addComboLeg = document.getElementById("add-combo-leg");
  elements.marketTradesDisplay = document.getElementById("market-trades-display");
  elements.submissionControls = document.getElementById("submission-controls");
  elements.combinationActivityControls = document.getElementById("combination-activity-controls");
  elements.levelLabels = [
    document.getElementById("level-l1-label"),
    document.getElementById("level-l2-label"),
    document.getElementById("level-l3-label"),
  ];
  elements.midControlLabel = document.getElementById("mid-control-label");
  elements.wallMidControlLabel = document.getElementById("wallmid-control-label");
  elements.counts = {
    quotes: document.getElementById("count-quotes"),
    makeFills: document.getElementById("count-makeFills"),
    takeFills: document.getElementById("count-takeFills"),
    longFills: document.getElementById("count-longFills"),
    shortFills: document.getElementById("count-shortFills"),
    rawTrades: document.getElementById("count-rawTrades"),
    residualTrades: document.getElementById("count-residualTrades"),
    informedTrades: document.getElementById("count-informedTrades"),
  };
}

function attachGlobalEvents() {
  elements.fileSelect.addEventListener("change", async () => {
    await loadModel(elements.fileSelect.value);
  });

  elements.productSelect.addEventListener("change", () => {
    state.product = elements.productSelect.value;
    ensureCombinationDefaults();
    resetViewport();
    populateNormalizationOptions();
    applyModeUi();
    updateCombinationToolbar();
    setStatus();
    updateDisplayCounts();
    render();
  });

  elements.normalizationSelect.addEventListener("change", () => {
    state.normalization = elements.normalizationSelect.value;
    render();
  });

  document.querySelectorAll("input[type=checkbox][data-layer]").forEach((input) => {
    input.addEventListener("change", () => {
      state.enabledLayers[input.dataset.layer] = input.checked;
      render();
    });
  });

  document.querySelectorAll("input[type=checkbox][data-level]").forEach((input) => {
    input.addEventListener("change", () => {
      const level = Number(input.dataset.level);
      if (input.checked) {
        state.enabledLevels.add(level);
      } else {
        state.enabledLevels.delete(level);
      }
      render();
    });
  });

  [
    [elements.minQty, "minQty"],
    [elements.maxQty, "maxQty"],
  ].forEach(([element, key]) => {
    element.addEventListener("change", () => {
      state[key] = Number(element.value || 0);
      render();
    });
  });

  [
    [elements.bookBudget, "bookBudget", elements.bookBudgetValue],
    [elements.tradeBudget, "tradeBudget", elements.tradeBudgetValue],
  ].forEach(([element, key, label]) => {
    element.addEventListener("input", () => {
      state[key] = Number(element.value);
      label.textContent = element.value;
      render();
    });
    label.textContent = element.value;
  });

  elements.addComboLeg.addEventListener("click", () => {
    state.comboLegs.push({ product: firstAvailableProduct(), coefficient: 1 });
    rebuildCombinationData();
    renderCombinationEditor();
    updateCombinationToolbar();
    updateDisplayCounts();
    render();
  });

  attachCanvasInteractions(elements.mainCanvas, "main");
  attachCanvasInteractions(elements.pnlCanvas, "pnl");
  attachCanvasInteractions(elements.positionCanvas, "position");

  window.addEventListener("resize", render);
}

function attachCanvasInteractions(canvas, kind) {
  canvas.addEventListener("mousemove", (event) => handleCanvasMove(event, kind));
  canvas.addEventListener("mouseleave", () => {
    if (!state.dragging) {
      state.hoverPoint = null;
      if (state.pinnedTs === null) {
        state.hoverTs = null;
      }
      hideTooltip();
      render();
    }
  });
  canvas.addEventListener("mousedown", (event) => {
    if (kind !== "main" || !state.viewport) {
      return;
    }
    state.dragging = {
      x: event.offsetX,
      minTs: state.viewport.minTs,
      maxTs: state.viewport.maxTs,
    };
  });
  canvas.addEventListener("mouseup", () => {
    state.dragging = null;
  });
  canvas.addEventListener("click", (event) => {
    const ts = timestampFromEvent(event, canvas);
    if (ts === null) {
      return;
    }
    state.pinnedTs = state.pinnedTs === ts ? null : ts;
    state.hoverTs = ts;
    render();
  });
  canvas.addEventListener("dblclick", () => {
    state.pinnedTs = null;
    resetViewport();
    render();
  });
  canvas.addEventListener(
    "wheel",
    (event) => {
      if (kind !== "main" || !state.viewport) {
        return;
      }
      event.preventDefault();
      const ts = timestampFromEvent(event, canvas);
      if (ts === null) {
        return;
      }
      const span = state.viewport.maxTs - state.viewport.minTs;
      const factor = event.deltaY < 0 ? 0.8 : 1.25;
      const newSpan = Math.max(300, span * factor);
      const ratio = (ts - state.viewport.minTs) / span;
      state.viewport = {
        minTs: ts - newSpan * ratio,
        maxTs: ts + newSpan * (1 - ratio),
      };
      clampViewport();
      render();
    },
    { passive: false }
  );
}

async function loadCatalog() {
  const payload = await fetchJSON("/api/files");
  state.catalog = payload.files || [];
  elements.fileSelect.innerHTML = "";
  state.catalog.forEach((entry) => {
    const option = document.createElement("option");
    option.value = entry.preferred;
    option.textContent = `${entry.stem}${entry.hasJson && entry.hasLog ? " (.json + .log)" : ""}`;
    elements.fileSelect.appendChild(option);
  });
  state.currentFile = payload.defaultFile;
  elements.fileSelect.value = state.currentFile;
  await loadModel(state.currentFile);
}

async function loadModel(fileName) {
  const payload = await fetchJSON(`/api/model?file=${encodeURIComponent(fileName)}`);
  if (payload.error) {
    throw new Error(payload.error);
  }
  state.currentFile = fileName;
  state.model = prepareModel(payload);
  initializeCombinationState();
  state.product = state.model.meta.defaultProduct;
  state.timestampCache = new Map();
  state.hoverTs = null;
  state.pinnedTs = null;
  resetViewport();
  populateProductSelect();
  populateNormalizationOptions();
  setStatus();
  applyModeUi();
  updateCombinationToolbar();
  updateFinalPnlSummary();
  updateDisplayCounts();
  render();
}

function prepareModel(model) {
  Object.values(model.perProduct || {}).forEach((productData) => {
    productData._bookMap = new Map(productData.book.map((row) => [row.ts, row]));
    productData._pnlMap = new Map(productData.pnl.map((row) => [row.ts, row.value]));
    productData._positionMap = new Map(productData.position.map((row) => [row.ts, row.value]));
    productData._ordersByTs = groupByTs(productData.submittedOrders);
    productData._ownByTs = groupByTs(productData.ownFills);
    productData._rawByTs = groupByTs(productData.marketEvents);
    productData._residualByTs = groupByTs(productData.residualEvents);
    productData._derivedMap = {};
    Object.entries(productData.derived || {}).forEach(([key, series]) => {
      productData._derivedMap[key] = new Map(series.map((row) => [row.ts, row.value]));
    });
    productData._displayCounts = computeDisplayCounts(productData);
  });
  return model;
}

function initializeCombinationState() {
  state.comboLegs = defaultCombinationLegs(state.model?.meta?.products || []);
  rebuildCombinationData();
}

function defaultCombinationLegs(products) {
  if (!products.length) {
    return [];
  }
  if (products.length === 1) {
    return [{ product: products[0], coefficient: 1 }];
  }
  return [
    { product: products[0], coefficient: 1 },
    { product: products[1], coefficient: -1 },
  ];
}

function ensureCombinationDefaults() {
  if (!isCombinationMode() || state.comboLegs.length) {
    return;
  }
  state.comboLegs = defaultCombinationLegs(state.model?.meta?.products || []);
  rebuildCombinationData();
}

function firstAvailableProduct() {
  return state.model?.meta?.products?.[0] || "";
}

function isCombinationMode() {
  return state.product === COMBINATION_PRODUCT;
}

function validCombinationLegs() {
  const merged = new Map();
  state.comboLegs.forEach((leg) => {
    const coefficient = Number(leg.coefficient);
    if (!leg.product || !Number.isFinite(coefficient) || coefficient === 0) {
      return;
    }
    if (!state.model?.perProduct?.[leg.product]) {
      return;
    }
    merged.set(leg.product, (merged.get(leg.product) || 0) + coefficient);
  });
  return [...merged.entries()]
    .map(([product, coefficient]) => ({ product, coefficient }))
    .filter((leg) => leg.coefficient !== 0);
}

function rebuildCombinationData() {
  if (!state.model) {
    state.comboData = null;
    return;
  }
  state.comboData = buildCombinationData(state.model, validCombinationLegs());
}

function buildCombinationData(model, legs) {
  if (!legs.length) {
    return emptyCombinationData();
  }

  const timestamps = model.meta.timestamps || [];
  const anchorProduct = model.meta.products?.[0];
  const anchorBook = anchorProduct ? model.perProduct[anchorProduct]?.book || [] : [];
  const anchorDayByTs = new Map(anchorBook.map((row) => [row.ts, row.day]));
  const denominator = legs.reduce((sum, leg) => sum + leg.coefficient * leg.coefficient, 0) || 1;

  const book = [];
  const pnl = [];
  const position = [];
  const derived = { mid: [], wallMid: [] };
  const legBreakdownByTs = new Map();
  const longFills = [];
  const shortFills = [];

  timestamps.forEach((ts) => {
    let comboMid = 0;
    let comboWallMid = 0;
    let combinedPnl = 0;
    let combinedExposureNumerator = 0;
    let hasMid = true;
    let hasWallMid = true;
    const breakdown = [];

    legs.forEach((leg) => {
      const productData = model.perProduct[leg.product];
      const bookRow = productData?._bookMap?.get(ts);
      const mid = bookRow?.midPrice;
      const wallMid = productData?._derivedMap?.wallMid?.get(ts);
      const productPnl = productData?._pnlMap?.get(ts);
      const productPosition = productData?._positionMap?.get(ts);

      if (!Number.isFinite(mid)) {
        hasMid = false;
      } else {
        comboMid += leg.coefficient * Number(mid);
      }

      if (!Number.isFinite(wallMid)) {
        hasWallMid = false;
      } else {
        comboWallMid += leg.coefficient * Number(wallMid);
      }

      combinedPnl += Number(productPnl || 0);
      combinedExposureNumerator += Number(productPosition || 0) * leg.coefficient;

      breakdown.push({
        product: leg.product,
        coefficient: leg.coefficient,
        mid: Number.isFinite(mid) ? Number(mid) : null,
        wallMid: Number.isFinite(wallMid) ? Number(wallMid) : null,
        pnl: Number(productPnl || 0),
        position: Number(productPosition || 0),
        midContribution: Number.isFinite(mid) ? leg.coefficient * Number(mid) : null,
        wallMidContribution: Number.isFinite(wallMid) ? leg.coefficient * Number(wallMid) : null,
      });
    });

    const day = anchorDayByTs.get(ts) ?? 0;
    const midValue = hasMid ? comboMid : null;
    const wallMidValue = hasWallMid ? comboWallMid : null;

    book.push({
      ts,
      day,
      bidPrices: [],
      bidVolumes: [],
      askPrices: [],
      askVolumes: [],
      midPrice: midValue,
      wallMid: wallMidValue,
    });
    if (midValue !== null) {
      derived.mid.push({ ts, value: midValue });
    }
    if (wallMidValue !== null) {
      derived.wallMid.push({ ts, value: wallMidValue });
    }
    pnl.push({ ts, value: combinedPnl });
    position.push({ ts, value: combinedExposureNumerator / denominator });
    legBreakdownByTs.set(ts, breakdown);
  });

  const wallByTs = new Map(derived.wallMid.map((row) => [row.ts, row.value]));
  const midByTs = new Map(derived.mid.map((row) => [row.ts, row.value]));

  legs.forEach((leg) => {
    const productData = model.perProduct[leg.product];
    (productData?.ownFills || []).forEach((fill) => {
      const signedQty = fill.side === "buy" ? Number(fill.quantity) : -Number(fill.quantity);
      const deltaExposure = (signedQty * leg.coefficient) / denominator;
      if (!deltaExposure) {
        return;
      }
      const referenceValue = wallByTs.get(fill.ts) ?? midByTs.get(fill.ts) ?? null;
      const event = {
        ts: fill.ts,
        symbol: leg.product,
        legProduct: leg.product,
        coefficient: leg.coefficient,
        side: fill.side,
        quantity: fill.quantity,
        price: fill.price,
        fillType: fill.fillType,
        fillSource: fill.fillSource,
        comboDirection: deltaExposure > 0 ? "long" : "short",
        deltaExposure,
        referenceValue,
      };
      if (deltaExposure > 0) {
        longFills.push(event);
      } else {
        shortFills.push(event);
      }
    });
  });

  const comboData = {
    mode: "combination",
    legs,
    book,
    pnl,
    position,
    submittedOrders: [],
    ownFills: [],
    marketEvents: [],
    residualEvents: [],
    longFills,
    shortFills,
    derived,
    legBreakdownByTs,
  };

  comboData._bookMap = new Map(book.map((row) => [row.ts, row]));
  comboData._pnlMap = new Map(pnl.map((row) => [row.ts, row.value]));
  comboData._positionMap = new Map(position.map((row) => [row.ts, row.value]));
  comboData._derivedMap = {
    mid: new Map(derived.mid.map((row) => [row.ts, row.value])),
    wallMid: new Map(derived.wallMid.map((row) => [row.ts, row.value])),
  };
  comboData._longByTs = groupByTs(longFills);
  comboData._shortByTs = groupByTs(shortFills);
  comboData._displayCounts = {
    mid: derived.mid.length,
    wallMid: derived.wallMid.length,
    longFills: longFills.length,
    shortFills: shortFills.length,
  };
  return comboData;
}

function emptyCombinationData() {
  return {
    mode: "combination",
    legs: [],
    book: [],
    pnl: [],
    position: [],
    submittedOrders: [],
    ownFills: [],
    marketEvents: [],
    residualEvents: [],
    longFills: [],
    shortFills: [],
    derived: { mid: [], wallMid: [] },
    legBreakdownByTs: new Map(),
    _bookMap: new Map(),
    _pnlMap: new Map(),
    _positionMap: new Map(),
    _derivedMap: { mid: new Map(), wallMid: new Map() },
    _longByTs: new Map(),
    _shortByTs: new Map(),
    _displayCounts: { mid: 0, wallMid: 0, longFills: 0, shortFills: 0 },
  };
}

function groupByTs(rows) {
  const grouped = new Map();
  (rows || []).forEach((row) => {
    if (!grouped.has(row.ts)) {
      grouped.set(row.ts, []);
    }
    grouped.get(row.ts).push(row);
  });
  return grouped;
}

function computeDisplayCounts(productData) {
  const book = productData.book || [];
  const ownFills = productData.ownFills || [];
  const rawTrades = productData.marketEvents || [];
  const residualTrades = productData.residualEvents || [];
  return {
    l1: book.filter((row) => row.bidPrices[0] !== undefined || row.askPrices[0] !== undefined).length,
    l2: book.filter((row) => row.bidPrices[1] !== undefined || row.askPrices[1] !== undefined).length,
    l3: book.filter((row) => row.bidPrices[2] !== undefined || row.askPrices[2] !== undefined).length,
    mid: (productData.derived?.mid || []).length,
    wallMid: (productData.derived?.wallMid || []).length,
    quotes: (productData.submittedOrders || []).length,
    makeFills: ownFills.filter((event) => event.fillType === "make").length,
    takeFills: ownFills.filter((event) => event.fillType === "take").length,
    rawTrades: rawTrades.length,
    residualTrades: residualTrades.length,
    informedTrades: rawTrades.filter((event) => event.informed).length + residualTrades.filter((event) => event.informed).length,
  };
}

function updateDisplayCounts() {
  const counts = currentProductData()?._displayCounts || {};
  Object.entries(elements.counts || {}).forEach(([key, element]) => {
    if (!element) {
      return;
    }
    const value = counts[key];
    element.textContent = Number.isFinite(value) ? String(value) : "0";
  });
}

function renderCombinationEditor() {
  if (!elements.combinationLegs) {
    return;
  }
  elements.combinationLegs.innerHTML = "";
  const products = state.model?.meta?.products || [];
  state.comboLegs.forEach((leg, index) => {
    const row = document.createElement("div");
    row.className = "combo-chip";

    const productSelect = document.createElement("select");
    products.forEach((product) => {
      const option = document.createElement("option");
      option.value = product;
      option.textContent = product;
      productSelect.appendChild(option);
    });
    productSelect.value = leg.product || products[0] || "";
    productSelect.addEventListener("change", () => {
      state.comboLegs[index].product = productSelect.value;
      rebuildCombinationData();
      renderCombinationEditor();
      updateCombinationToolbar();
      updateDisplayCounts();
      render();
    });

    const coeffInput = document.createElement("input");
    coeffInput.type = "number";
    coeffInput.step = "any";
    coeffInput.value = String(leg.coefficient);
    coeffInput.placeholder = "";
    coeffInput.addEventListener("change", () => {
      const parsed = Number(coeffInput.value);
      if (!Number.isFinite(parsed)) {
        coeffInput.value = String(state.comboLegs[index].coefficient);
        return;
      }
      state.comboLegs[index].coefficient = parsed;
      rebuildCombinationData();
      renderCombinationEditor();
      updateCombinationToolbar();
      updateDisplayCounts();
      render();
    });

    const removeButton = document.createElement("button");
    removeButton.type = "button";
    removeButton.textContent = "×";
    removeButton.title = "Remove leg";
    removeButton.addEventListener("click", () => {
      state.comboLegs.splice(index, 1);
      if (!state.comboLegs.length) {
        state.comboLegs = defaultCombinationLegs(state.model?.meta?.products || []);
      }
      rebuildCombinationData();
      renderCombinationEditor();
      updateCombinationToolbar();
      updateDisplayCounts();
      render();
    });

    row.appendChild(productSelect);
    row.appendChild(coeffInput);
    row.appendChild(removeButton);
    elements.combinationLegs.appendChild(row);
  });
}

function updateCombinationToolbar() {
  if (!elements.combinationToolbar) {
    return;
  }
  const legs = validCombinationLegs();
  if (!legs.length) {
    elements.combinationToolbar.textContent = "Set at least one active leg.";
    return;
  }
  elements.combinationToolbar.textContent = legs
    .map((leg) => `${leg.coefficient >= 0 ? "+" : ""}${formatCoefficient(leg.coefficient)} ${leg.product}`)
    .join("  ");
}

function applyModeUi() {
  const comboMode = isCombinationMode();

  elements.combinationRow.classList.toggle("hidden", !comboMode);
  elements.marketTradesDisplay.classList.toggle("hidden", comboMode);
  elements.submissionControls.classList.toggle("hidden", comboMode);
  elements.combinationActivityControls.classList.toggle("hidden", !comboMode);

  elements.levelLabels.forEach((label) => label.classList.toggle("hidden", comboMode));

  if (comboMode) {
    state.enabledLayers.mid = true;
    state.enabledLayers.wallMid = true;
    const midInput = elements.midControlLabel?.querySelector("input");
    const wallMidInput = elements.wallMidControlLabel?.querySelector("input");
    if (midInput) {
      midInput.checked = true;
    }
    if (wallMidInput) {
      wallMidInput.checked = true;
    }
    elements.pnlLabel.textContent = "COMBINED PNL";
    elements.positionLabel.textContent = "Projected Exposure";
    renderCombinationEditor();
  } else {
    elements.pnlLabel.textContent = "PnL";
    elements.positionLabel.textContent = "Position";
  }
}

function resetViewport() {
  const book = currentProductData()?.book || [];
  if (!book.length) {
    state.viewport = null;
    return;
  }
  state.viewport = {
    minTs: book[0].ts,
    maxTs: book[book.length - 1].ts,
  };
}

function clampViewport() {
  const book = currentProductData()?.book || [];
  if (!book.length || !state.viewport) {
    return;
  }
  const min = book[0].ts;
  const max = book[book.length - 1].ts;
  const span = Math.max(300, state.viewport.maxTs - state.viewport.minTs);
  if (state.viewport.minTs < min) {
    state.viewport.minTs = min;
    state.viewport.maxTs = min + span;
  }
  if (state.viewport.maxTs > max) {
    state.viewport.maxTs = max;
    state.viewport.minTs = max - span;
  }
  state.viewport.minTs = Math.max(min, state.viewport.minTs);
  state.viewport.maxTs = Math.min(max, state.viewport.maxTs);
  if (state.viewport.maxTs - state.viewport.minTs < 300) {
    state.viewport.maxTs = Math.min(max, state.viewport.minTs + 300);
  }
}

function populateProductSelect() {
  elements.productSelect.innerHTML = "";
  (state.model.meta.products || []).forEach((product) => {
    const option = document.createElement("option");
    option.value = product;
    option.textContent = product;
    elements.productSelect.appendChild(option);
  });
  const comboOption = document.createElement("option");
  comboOption.value = COMBINATION_PRODUCT;
  comboOption.textContent = `<${COMBINATION_PRODUCT}>`;
  elements.productSelect.appendChild(comboOption);
  elements.productSelect.value = state.product;
}

function populateNormalizationOptions() {
  const options = [
    ["none", "None"],
    ["mid", "Mid"],
    ["wallMid", "Wall Mid"],
  ];
  elements.normalizationSelect.innerHTML = "";
  options.forEach(([value, label]) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    elements.normalizationSelect.appendChild(option);
  });
  if (![...elements.normalizationSelect.options].some((option) => option.value === state.normalization)) {
    state.normalization = "none";
  }
  elements.normalizationSelect.value = state.normalization;
}

function setStatus() {
  const src = state.model.artifactSources;
  const warnings = [];
  if (!src.hasRawMarketTrades) {
    warnings.push("log-only mode: no rawMarketTrades");
  }
  if (!src.hasStructuredLogger) {
    warnings.push("no structured logger detected");
  }
  const msg = [
    `${state.currentFile}`,
    src.hasJson ? "json" : "log",
    isCombinationMode() ? "combination mode" : "single-product mode",
    warnings.length ? `warnings: ${warnings.join(", ")}` : "full local dashboard mode",
  ].join(" | ");
  elements.statusLine.textContent = msg;
}

function updateFinalPnlSummary() {
  if (!elements.finalPnlRow || !elements.finalPnlSummary) {
    return;
  }
  if (!state.model) {
    elements.finalPnlRow.classList.add("hidden");
    elements.finalPnlSummary.innerHTML = "";
    return;
  }

  const products = state.model.meta.products || [];
  const entries = products.map((product) => {
    const series = state.model.perProduct?.[product]?.pnl || [];
    const finalValue = series.length ? Number(series[series.length - 1].value || 0) : 0;
    return { product, value: finalValue };
  });
  const total = entries.reduce((sum, entry) => sum + entry.value, 0);

  const parts = [];
  parts.push(
    `<div class="pnl-pill-total"><span class="pnl-pill-key">Total</span><span class="${pnlSignClass(total)}">${formatNumber(total)}</span></div>`
  );
  entries.forEach((entry) => {
    parts.push(
      `<div class="pnl-pill"><span class="pnl-pill-key">${entry.product}</span><span class="${pnlSignClass(entry.value)}">${formatNumber(entry.value)}</span></div>`
    );
  });

  elements.finalPnlSummary.innerHTML = parts.join("");
  elements.finalPnlRow.classList.remove("hidden");
}

function currentProductData() {
  if (!state.model) {
    return null;
  }
  if (isCombinationMode()) {
    return state.comboData;
  }
  return state.model.perProduct[state.product];
}

function render() {
  if (!state.model || !state.product) {
    return;
  }
  syncLayoutHeights();
  resizeCanvas(elements.mainCanvas);
  resizeCanvas(elements.pnlCanvas);
  resizeCanvas(elements.positionCanvas);
  drawMainChart();
  drawSmallChart(elements.pnlCanvas, currentProductData().pnl, "pnl");
  drawSmallChart(elements.positionCanvas, currentProductData().position, "position");
  updateInspector();
  updateLogViewer();
}

function syncLayoutHeights() {
  const stack = elements.controlsStack;
  if (!stack) {
    return;
  }
  const height = Math.ceil(stack.getBoundingClientRect().height);
  if (height > 0) {
    document.documentElement.style.setProperty("--main-block-height", `${height}px`);
  }
}

function resizeCanvas(canvas) {
  const rect = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.floor(rect.width * ratio));
  canvas.height = Math.max(1, Math.floor(rect.height * ratio));
  const ctx = canvas.getContext("2d");
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
}

function drawMainChart() {
  const canvas = elements.mainCanvas;
  const ctx = canvas.getContext("2d");
  const rect = canvas.getBoundingClientRect();
  ctx.clearRect(0, 0, rect.width, rect.height);
  drawChartFrame(ctx, rect.width, rect.height);

  const productData = currentProductData();
  const visibleBook = visibleRows(productData.book);
  if (!visibleBook.length) {
    return;
  }

  const yRange = computeMainYRange(productData, visibleBook);
  const chart = createChartBox(rect.width, rect.height, CHART_MARGINS);
  drawMainGrid(ctx, chart, visibleBook, yRange);
  drawDayMarkers(ctx, chart, visibleBook);

  state.mainMarkers = [];

  if (!isCombinationMode() && state.enabledLevels.size > 0) {
    drawBookSeries(ctx, chart, visibleBook, yRange, "bidPrices", "bidVolumes", COLORS.bid);
    drawBookSeries(ctx, chart, visibleBook, yRange, "askPrices", "askVolumes", COLORS.ask);
  }
  if (state.enabledLayers.mid) {
    drawDerivedSeries(ctx, chart, visibleRows(productData.derived?.mid || []), yRange, COLORS.mid, [2, 4]);
  }
  if (state.enabledLayers.wallMid) {
    drawDerivedSeries(ctx, chart, visibleRows(productData.derived?.wallMid || []), yRange, COLORS.wallMid, [6, 4]);
  }

  if (!isCombinationMode() && state.enabledLayers.quotes) {
    drawQuoteMarkers(ctx, chart, yRange, productData.submittedOrders);
  }

  if (!isCombinationMode() && state.enabledLayers.rawTrades) {
    drawAnonymousTradeMarkers(ctx, chart, yRange, filteredAnonymousTrades(productData.marketEvents, "raw"));
  }
  if (!isCombinationMode() && state.enabledLayers.residualTrades) {
    drawAnonymousTradeMarkers(ctx, chart, yRange, filteredAnonymousTrades(productData.residualEvents, "residual"));
  }
  if (!isCombinationMode() && state.enabledLayers.informedTrades) {
    drawInformedTradeMarkers(
      ctx,
      chart,
      yRange,
      filteredInformedTrades([...(productData.marketEvents || []), ...(productData.residualEvents || [])])
    );
  }
  if (!isCombinationMode() && (state.enabledLayers.makeFills || state.enabledLayers.takeFills)) {
    drawSubmissionFillMarkers(ctx, chart, yRange, filteredSubmissionFills(productData.ownFills));
  }
  if (isCombinationMode() && (state.enabledLayers.longFills || state.enabledLayers.shortFills)) {
    drawCombinationFillMarkers(ctx, chart, yRange, filteredCombinationFills(productData));
  }

  drawAxes(ctx, chart, visibleBook, yRange);
  drawHoverLine(ctx, chart);
}

function drawSmallChart(canvas, series, kind) {
  const ctx = canvas.getContext("2d");
  const rect = canvas.getBoundingClientRect();
  ctx.clearRect(0, 0, rect.width, rect.height);
  drawChartFrame(ctx, rect.width, rect.height);

  const visible = visibleRows(series || []);
  if (!visible.length) {
    return;
  }
  const extent = createExtent();
  visible.forEach((row) => updateExtent(extent, row.value));
  const { min: yMin, max: yMax } = finalizeExtent(extent, 0, 1);
  const chart = createChartBox(rect.width, rect.height, CHART_MARGINS);

  drawMainGrid(ctx, chart, visible, { min: yMin, max: yMax });
  if (yMin <= 0 && yMax >= 0) {
    const zeroY = yForValue(0, { min: yMin, max: yMax }, chart);
    ctx.strokeStyle = "#555555";
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(chart.left, zeroY);
    ctx.lineTo(chart.right, zeroY);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  ctx.strokeStyle = kind === "pnl" ? COLORS.pnl : COLORS.position;
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  visible.forEach((row, index) => {
    const x = xForTs(row.ts, chart);
    const y = yForValue(row.value, { min: yMin, max: yMax }, chart);
    if (index === 0) {
      ctx.moveTo(x, y);
    } else {
      ctx.lineTo(x, y);
    }
  });
  ctx.stroke();
  drawAxes(ctx, chart, visible, { min: yMin, max: yMax });
  drawHoverLine(ctx, chart);
}

function visibleRows(rows) {
  if (!state.viewport) {
    return rows || [];
  }
  return (rows || []).filter((row) => row.ts >= state.viewport.minTs && row.ts <= state.viewport.maxTs);
}

function computeMainYRange(productData, visibleBook) {
  const extent = createExtent();
  if (!isCombinationMode()) {
    visibleBook.forEach((row) => {
      if (state.enabledLevels.size > 0) {
        row.bidPrices.forEach((price, idx) => {
          if (state.enabledLevels.has(idx)) {
            updateExtent(extent, normalizedValue(price, row.ts));
          }
        });
        row.askPrices.forEach((price, idx) => {
          if (state.enabledLevels.has(idx)) {
            updateExtent(extent, normalizedValue(price, row.ts));
          }
        });
      }
    });
  }

  if (state.enabledLayers.mid) {
    visibleRows(productData.derived?.mid || []).forEach((row) => {
      updateExtent(extent, normalizedValue(row.value, row.ts));
    });
  }

  if (state.enabledLayers.wallMid) {
    visibleRows(productData.derived?.wallMid || []).forEach((row) => {
      updateExtent(extent, normalizedValue(row.value, row.ts));
    });
  }

  if (!isCombinationMode() && state.enabledLayers.rawTrades) {
    filteredAnonymousTrades(productData.marketEvents, "raw")
      .filter((event) => event.ts >= state.viewport.minTs && event.ts <= state.viewport.maxTs)
      .forEach((event) => updateExtent(extent, normalizedValue(event.price, event.ts)));
  }

  if (!isCombinationMode() && state.enabledLayers.residualTrades) {
    filteredAnonymousTrades(productData.residualEvents, "residual")
      .filter((event) => event.ts >= state.viewport.minTs && event.ts <= state.viewport.maxTs)
      .forEach((event) => updateExtent(extent, normalizedValue(event.price, event.ts)));
  }

  if (!isCombinationMode() && state.enabledLayers.informedTrades) {
    filteredInformedTrades([...(productData.marketEvents || []), ...(productData.residualEvents || [])])
      .filter((event) => event.ts >= state.viewport.minTs && event.ts <= state.viewport.maxTs)
      .forEach((event) => updateExtent(extent, normalizedValue(event.price, event.ts)));
  }

  if (!isCombinationMode() && (state.enabledLayers.makeFills || state.enabledLayers.takeFills)) {
    filteredSubmissionFills(productData.ownFills)
      .filter((event) => event.ts >= state.viewport.minTs && event.ts <= state.viewport.maxTs)
      .forEach((event) => updateExtent(extent, normalizedValue(event.price, event.ts)));
  }

  if (!isCombinationMode() && state.enabledLayers.quotes) {
    productData.submittedOrders.forEach((order) => {
      if (order.ts >= state.viewport.minTs && order.ts <= state.viewport.maxTs && withinQty(order.quantity)) {
        updateExtent(extent, normalizedValue(order.price, order.ts));
      }
    });
  }

  if (isCombinationMode()) {
    filteredCombinationFills(productData)
      .filter((event) => event.ts >= state.viewport.minTs && event.ts <= state.viewport.maxTs)
      .forEach((event) => updateExtent(extent, normalizedValue(event.referenceValue, event.ts)));
    if (!Number.isFinite(extent.min) || !Number.isFinite(extent.max)) {
      visibleRows(productData.derived?.mid || []).forEach((row) => {
        updateExtent(extent, normalizedValue(row.value, row.ts));
      });
      visibleRows(productData.derived?.wallMid || []).forEach((row) => {
        updateExtent(extent, normalizedValue(row.value, row.ts));
      });
    }
  }

  const { min, max } = finalizeExtent(extent, 0, 1);
  const pad = Math.max(0.5, (max - min) * 0.08);
  return { min: min - pad, max: max + pad };
}

function createExtent() {
  return { min: Infinity, max: -Infinity };
}

function updateExtent(extent, value) {
  if (!Number.isFinite(value)) {
    return;
  }
  if (value < extent.min) {
    extent.min = value;
  }
  if (value > extent.max) {
    extent.max = value;
  }
}

function finalizeExtent(extent, fallbackMin, fallbackMax) {
  if (!Number.isFinite(extent.min) || !Number.isFinite(extent.max)) {
    return { min: fallbackMin, max: fallbackMax };
  }
  if (extent.min === extent.max) {
    return { min: extent.min - 0.5, max: extent.max + 0.5 };
  }
  return extent;
}

function drawChartFrame(ctx, width, height) {
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, width, height);
}

function createChartBox(width, height, margins) {
  return {
    left: margins.left,
    top: margins.top,
    width: width - margins.left - margins.right,
    height: height - margins.top - margins.bottom,
    right: width - margins.right,
    bottom: height - margins.bottom,
  };
}

function drawMainGrid(ctx, chart, rows, yRange) {
  ctx.strokeStyle = COLORS.grid;
  ctx.lineWidth = 1;

  const xTicks = 8;
  for (let idx = 0; idx <= xTicks; idx += 1) {
    const x = chart.left + (chart.width * idx) / xTicks;
    ctx.beginPath();
    ctx.moveTo(x, chart.top);
    ctx.lineTo(x, chart.bottom);
    ctx.stroke();
  }

  const yTicks = 8;
  for (let idx = 0; idx <= yTicks; idx += 1) {
    const y = chart.top + (chart.height * idx) / yTicks;
    ctx.beginPath();
    ctx.moveTo(chart.left, y);
    ctx.lineTo(chart.right, y);
    ctx.stroke();
  }
}

function drawDayMarkers(ctx, chart, rows) {
  let previousDay = null;
  rows.forEach((row) => {
    if (previousDay === null) {
      previousDay = row.day;
      return;
    }
    if (row.day !== previousDay) {
      const x = xForTs(row.ts, chart);
      ctx.strokeStyle = "#888";
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(x, chart.top);
      ctx.lineTo(x, chart.bottom);
      ctx.stroke();
      ctx.setLineDash([]);
      previousDay = row.day;
    }
  });
}

function drawBookSeries(ctx, chart, rows, yRange, priceKey, volumeKey, color) {
  for (let level = 0; level < 3; level += 1) {
    if (!state.enabledLevels.has(level)) {
      continue;
    }
    const segments = [];
    let previousPoint = null;

    rows.forEach((row) => {
      const point = bookPointForRow(row, level, priceKey, volumeKey);
      if (point && previousPoint) {
        segments.push([previousPoint, point]);
      }
      previousPoint = point;
    });

    const sampledSegments = downsampleSegments(segments, state.bookBudget);
    if (!sampledSegments.length) {
      continue;
    }

    ctx.strokeStyle = color;
    ctx.lineWidth = level === 0 ? 2.2 : 1.4;
    sampledSegments.forEach(([from, to]) => {
      ctx.beginPath();
      ctx.moveTo(xForTs(from.ts, chart), yForValue(from.value, yRange, chart));
      ctx.lineTo(xForTs(to.ts, chart), yForValue(to.value, yRange, chart));
      ctx.stroke();
    });
  }
}

function drawDerivedSeries(ctx, chart, rows, yRange, color, dash = []) {
  const points = downsample(
    rows
      .filter((row) => row.value !== null && row.value !== undefined)
      .map((row) => ({
        ts: row.ts,
        value: normalizedValue(row.value, row.ts),
      })),
    state.bookBudget
  );
  if (!points.length) {
    return;
  }

  ctx.strokeStyle = color;
  ctx.lineWidth = 1.5;
  ctx.setLineDash(dash);
  ctx.beginPath();
  points.forEach((point, index) => {
    const x = xForTs(point.ts, chart);
    const y = yForValue(point.value, yRange, chart);
    if (index === 0) {
      ctx.moveTo(x, y);
    } else {
      ctx.lineTo(x, y);
    }
  });
  ctx.stroke();
  ctx.setLineDash([]);
}

function bookPointForRow(row, level, priceKey, volumeKey) {
  if (row[priceKey][level] === undefined) {
    return null;
  }
  return {
    ts: row.ts,
    value: normalizedValue(row[priceKey][level], row.ts),
  };
}

function drawQuoteMarkers(ctx, chart, yRange, orders) {
  const visible = downsample(
    orders
      .filter((order) => order.ts >= state.viewport.minTs && order.ts <= state.viewport.maxTs)
      .filter((order) => withinQty(order.quantity))
      .map((order) => ({
        ts: order.ts,
        value: normalizedValue(order.price, order.ts),
        order,
      })),
    state.tradeBudget
  );
  visible.forEach((point) => {
    const x = xForTs(point.ts, chart);
    const y = yForValue(point.value, yRange, chart);
    const color = point.order.side === "buy" ? COLORS.quoteBuy : COLORS.quoteSell;
    drawCross(ctx, x, y, 8, color);
    state.mainMarkers.push({
      x,
      y,
      ts: point.ts,
      payload: {
        kind: "quote",
        price: point.order.price,
        quantity: point.order.quantity,
        symbol: point.order.symbol,
        side: point.order.side,
      },
    });
  });
}

function drawSubmissionFillMarkers(ctx, chart, yRange, events) {
  const visible = downsample(
    events
      .filter((event) => event.ts >= state.viewport.minTs && event.ts <= state.viewport.maxTs)
      .map((event) => ({
        ...event,
        value: normalizedValue(event.price, event.ts),
      })),
    state.tradeBudget
  );
  visible.forEach((event) => {
    const x = xForTs(event.ts, chart);
    const y = yForValue(event.value, yRange, chart);
    const color = event.fillType === "take" ? COLORS.takeFill : COLORS.makeFill;
    drawTriangle(ctx, x, y, 9, color, event.side === "sell");
    state.mainMarkers.push({
      x,
      y,
      ts: event.ts,
      payload: {
        kind: "fill",
        price: event.price,
        quantity: event.quantity,
        side: event.side,
        symbol: event.symbol,
        counterparty: event.counterparty,
        fillType: event.fillType,
        fillSource: event.fillSource,
      },
    });
  });
}

function drawCombinationFillMarkers(ctx, chart, yRange, events) {
  const visible = downsample(
    events
      .filter((event) => event.ts >= state.viewport.minTs && event.ts <= state.viewport.maxTs)
      .map((event) => ({
        ...event,
        value: normalizedValue(event.referenceValue, event.ts),
      })),
    state.tradeBudget
  );
  visible.forEach((event) => {
    const x = xForTs(event.ts, chart);
    const y = yForValue(event.value, yRange, chart);
    const color = event.comboDirection === "long" ? COLORS.longFill : COLORS.shortFill;
    drawTriangle(ctx, x, y, 9, color, event.comboDirection === "short");
    state.mainMarkers.push({
      x,
      y,
      ts: event.ts,
      payload: {
        kind: "comboFill",
        comboDirection: event.comboDirection,
        fillType: event.fillType,
        symbol: event.symbol,
        price: event.price,
        quantity: event.quantity,
        side: event.side,
        deltaExposure: event.deltaExposure,
        referenceValue: event.referenceValue,
      },
    });
  });
}

function drawAnonymousTradeMarkers(ctx, chart, yRange, events) {
  const visible = downsample(
    events
      .filter((event) => event.ts >= state.viewport.minTs && event.ts <= state.viewport.maxTs)
      .map((event) => ({
        ...event,
        value: normalizedValue(event.price, event.ts),
      })),
    state.tradeBudget
  );
  visible.forEach((event) => {
    const x = xForTs(event.ts, chart);
    const y = yForValue(event.value, yRange, chart);
    const isResidual = event.layer === "residual";
    if (isResidual) {
      drawCircle(ctx, x, y, 5.5, COLORS.residualTrade, false, 1.5);
    } else {
      drawCircle(ctx, x, y, 4, COLORS.rawTrade, true);
    }
    state.mainMarkers.push({
      x,
      y,
      ts: event.ts,
      payload: {
        kind: "anonymousTrade",
        price: event.price,
        quantity: event.quantity,
        symbol: event.symbol,
        layer: event.layer,
        aggressor: event.aggressor,
        informed: event.informed,
      },
    });
  });
}

function drawInformedTradeMarkers(ctx, chart, yRange, events) {
  const visible = downsample(
    events
      .filter((event) => event.ts >= state.viewport.minTs && event.ts <= state.viewport.maxTs)
      .map((event) => ({
        ...event,
        value: normalizedValue(event.price, event.ts),
      })),
    state.tradeBudget
  );
  visible.forEach((event) => {
    const x = xForTs(event.ts, chart);
    const y = yForValue(event.value, yRange, chart);
    drawSquare(ctx, x, y, 8, COLORS.informed);
    state.mainMarkers.push({
      x,
      y,
      ts: event.ts,
      payload: {
        kind: "anonymousTrade",
        price: event.price,
        quantity: event.quantity,
        symbol: event.symbol,
        layer: event.layer,
        aggressor: event.aggressor,
        informed: true,
      },
    });
  });
}

function drawAxes(ctx, chart, rows, yRange) {
  ctx.fillStyle = COLORS.axis;
  ctx.font = "11px Helvetica Neue, Arial, sans-serif";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let idx = 0; idx <= 4; idx += 1) {
    const value = yRange.max - ((yRange.max - yRange.min) * idx) / 4;
    const y = chart.top + (chart.height * idx) / 4;
    ctx.fillText(formatNumber(value), chart.left - 6, y);
  }

  ctx.textBaseline = "top";
  for (let idx = 0; idx <= 5; idx += 1) {
    const ts = state.viewport.minTs + ((state.viewport.maxTs - state.viewport.minTs) * idx) / 5;
    const x = chart.left + (chart.width * idx) / 5;
    if (idx === 0) {
      ctx.textAlign = "left";
    } else if (idx === 5) {
      ctx.textAlign = "right";
    } else {
      ctx.textAlign = "center";
    }
    ctx.fillText(String(Math.round(ts)), x, chart.bottom + 4);
  }
}

function drawHoverLine(ctx, chart) {
  const hoverTs = activeHoverTs();
  if (hoverTs === null) {
    return;
  }
  const x = xForTs(hoverTs, chart);
  ctx.strokeStyle = "#111";
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 4]);
  ctx.beginPath();
  ctx.moveTo(x, chart.top);
  ctx.lineTo(x, chart.bottom);
  ctx.stroke();
  ctx.setLineDash([]);
}

function filteredSubmissionFills(events) {
  return (events || [])
    .filter((event) => withinQty(event.quantity))
    .filter((event) => (event.fillType === "take" ? state.enabledLayers.takeFills : state.enabledLayers.makeFills));
}

function filteredCombinationFills(productData) {
  const events = [
    ...(state.enabledLayers.longFills ? productData.longFills || [] : []),
    ...(state.enabledLayers.shortFills ? productData.shortFills || [] : []),
  ];
  return events.filter((event) => withinQty(event.quantity) && Number.isFinite(event.referenceValue));
}

function filteredAnonymousTrades(events, layer) {
  return (events || []).filter((event) => event.layer === layer).filter((event) => withinQty(event.quantity));
}

function filteredInformedTrades(events) {
  return (events || []).filter((event) => event.informed).filter((event) => withinQty(event.quantity));
}

function withinQty(quantity) {
  const absQty = Math.abs(quantity);
  return absQty >= state.minQty && absQty <= state.maxQty;
}

function normalizedValue(value, ts) {
  return Number(value) - normalizationValue(ts);
}

function normalizationValue(ts) {
  if (!state.model) {
    return 0;
  }
  if (state.normalization === "none") {
    return 0;
  }
  const productData = currentProductData();
  if (!productData) {
    return 0;
  }
  if (state.normalization === "mid") {
    return productData._derivedMap.mid?.get(ts) || 0;
  }
  if (state.normalization === "wallMid") {
    return productData._derivedMap.wallMid?.get(ts) || 0;
  }
  return 0;
}

function xForTs(ts, chart) {
  const span = Math.max(1, state.viewport.maxTs - state.viewport.minTs);
  return chart.left + ((ts - state.viewport.minTs) / span) * chart.width;
}

function yForValue(value, range, chart) {
  const span = Math.max(1e-9, range.max - range.min);
  return chart.bottom - ((value - range.min) / span) * chart.height;
}

function downsample(points, budget) {
  if (points.length <= budget) {
    return points;
  }
  const stride = Math.ceil(points.length / budget);
  return points.filter((_, idx) => idx % stride === 0);
}

function downsampleSegments(segments, budget) {
  if (segments.length <= budget) {
    return segments;
  }
  const stride = Math.ceil(segments.length / budget);
  return segments.filter((_, idx) => idx % stride === 0);
}

function drawSquare(ctx, x, y, size, color) {
  ctx.fillStyle = color;
  ctx.fillRect(x - size / 2, y - size / 2, size, size);
}

function drawTriangle(ctx, x, y, size, color, invert = false) {
  ctx.fillStyle = color;
  ctx.beginPath();
  if (invert) {
    ctx.moveTo(x, y + size / 2);
    ctx.lineTo(x + size / 2, y - size / 2);
    ctx.lineTo(x - size / 2, y - size / 2);
  } else {
    ctx.moveTo(x, y - size / 2);
    ctx.lineTo(x + size / 2, y + size / 2);
    ctx.lineTo(x - size / 2, y + size / 2);
  }
  ctx.closePath();
  ctx.fill();
}

function drawCross(ctx, x, y, size, color) {
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(x - size / 2, y - size / 2);
  ctx.lineTo(x + size / 2, y + size / 2);
  ctx.moveTo(x + size / 2, y - size / 2);
  ctx.lineTo(x - size / 2, y + size / 2);
  ctx.stroke();
}

function drawCircle(ctx, x, y, radius, color, filled = true, lineWidth = 1.5) {
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, Math.PI * 2);
  if (filled) {
    ctx.fillStyle = color;
    ctx.fill();
  } else {
    ctx.strokeStyle = color;
    ctx.lineWidth = lineWidth;
    ctx.stroke();
  }
}

function handleCanvasMove(event, kind) {
  if (!state.model) {
    return;
  }
  if (state.dragging && kind === "main") {
    const canvas = elements.mainCanvas;
    const rect = canvas.getBoundingClientRect();
    const deltaPx = event.offsetX - state.dragging.x;
    const span = state.dragging.maxTs - state.dragging.minTs;
    const deltaTs = (-deltaPx / rect.width) * span;
    state.viewport = {
      minTs: state.dragging.minTs + deltaTs,
      maxTs: state.dragging.maxTs + deltaTs,
    };
    clampViewport();
    render();
    return;
  }

  const canvas = kind === "main" ? elements.mainCanvas : kind === "pnl" ? elements.pnlCanvas : elements.positionCanvas;
  const ts = timestampFromEvent(event, canvas);
  if (ts === null) {
    return;
  }
  if (state.pinnedTs === null) {
    state.hoverTs = ts;
  }
  if (kind === "main") {
    state.hoverPoint = nearestMarker(event.offsetX, event.offsetY);
    updateTooltip(event.clientX, event.clientY);
  }
  scheduleTimestampDetail(activeHoverTs());
  render();
}

function timestampFromEvent(event, canvas) {
  if (!state.viewport) {
    return null;
  }
  const rect = canvas.getBoundingClientRect();
  const x = Math.max(0, Math.min(rect.width, event.offsetX));
  const ratio = x / rect.width;
  const target = state.viewport.minTs + ratio * (state.viewport.maxTs - state.viewport.minTs);
  return nearestTimestamp(target);
}

function nearestTimestamp(target) {
  const rows = currentProductData()?.book || [];
  if (!rows.length) {
    return null;
  }
  let best = rows[0].ts;
  let bestDistance = Math.abs(best - target);
  rows.forEach((row) => {
    const distance = Math.abs(row.ts - target);
    if (distance < bestDistance) {
      best = row.ts;
      bestDistance = distance;
    }
  });
  return best;
}

function nearestMarker(x, y) {
  let best = null;
  let bestDistance = 14;
  state.mainMarkers.forEach((marker) => {
    const distance = Math.hypot(marker.x - x, marker.y - y);
    if (distance < bestDistance) {
      best = marker;
      bestDistance = distance;
    }
  });
  return best;
}

function activeHoverTs() {
  return state.pinnedTs !== null ? state.pinnedTs : state.hoverTs;
}

function updateTooltip(clientX, clientY) {
  const ts = activeHoverTs();
  const payload = state.hoverPoint?.payload;
  if (ts === null) {
    hideTooltip();
    return;
  }
  const book = currentProductData()?._bookMap.get(ts);
  const parts = [
    `<div><strong>${state.product}</strong> @ ${ts}</div>`,
  ];
  if (payload) {
    if (payload.kind === "quote") {
      parts.push(`<div>quote: ${payload.side || ""}</div>`);
      parts.push(`<div>px ${formatNumber(payload.price)} qty ${payload.quantity}</div>`);
    } else if (payload.kind === "fill") {
      parts.push(`<div>fill: ${payload.fillType || "-"} ${payload.side || ""}</div>`);
      parts.push(`<div>px ${formatNumber(payload.price)} qty ${payload.quantity}</div>`);
    } else if (payload.kind === "comboFill") {
      parts.push(`<div>${payload.comboDirection} fill: ${payload.fillType || "-"}</div>`);
      parts.push(`<div>leg ${payload.symbol} ${payload.side || ""}</div>`);
      parts.push(`<div>leg px ${formatNumber(payload.price)} qty ${payload.quantity}</div>`);
    } else if (payload.kind === "anonymousTrade") {
      parts.push(`<div>${payload.layer === "residual" ? "residual trade" : "raw trade"}: anonymous</div>`);
      if (payload.aggressor && payload.aggressor !== "unknown") {
        parts.push(`<div>aggressor ${payload.aggressor}</div>`);
      }
      if (payload.informed) {
        parts.push("<div>informed</div>");
      }
      parts.push(`<div>px ${formatNumber(payload.price)} qty ${payload.quantity}</div>`);
    } else {
      parts.push(`<div>px ${formatNumber(payload.price)} qty ${payload.quantity}</div>`);
    }
  } else if (book) {
    parts.push(`<div>mid ${formatNumber(book.midPrice)}</div>`);
    parts.push(`<div>wall mid ${formatNumber(currentProductData()?._derivedMap.wallMid?.get(ts))}</div>`);
  }
  elements.tooltip.innerHTML = parts.join("");
  elements.tooltip.classList.remove("hidden");
  elements.tooltip.style.left = `${clientX + 12}px`;
  elements.tooltip.style.top = `${clientY + 12}px`;
}

function hideTooltip() {
  elements.tooltip.classList.add("hidden");
}

function updateInspector() {
  const ts = activeHoverTs();
  const productData = currentProductData();
  if (ts === null || !productData) {
    elements.inspector.innerHTML = "<div class=\"warning\">Hover or click a timestamp to inspect details.</div>";
    return;
  }

  if (isCombinationMode()) {
    return updateCombinationInspector(ts, productData);
  }

  const detail = getTimestampDetail(ts);
  const book = detail?.book || productData._bookMap.get(ts);
  const reconstruction = detail?.reconstruction || {};
  const orders = detail?.orders || productData._ordersByTs.get(ts) || [];
  const ownFills = detail?.ownFills || productData._ownByTs.get(ts) || [];
  const marketEvents = detail?.rawMarketEvents || productData._rawByTs.get(ts) || [];
  const residual = detail?.residualEvents || productData._residualByTs.get(ts) || [];
  const pnl = detail?.pnl ?? productData._pnlMap.get(ts);
  const position = detail?.position ?? productData._positionMap.get(ts);

  const html = [];
  html.push("<div class=\"kv\">");
  html.push(`<div>Timestamp</div><div class="mono">${ts}</div>`);
  html.push(`<div>Mid</div><div>${book ? formatNumber(book.midPrice) : "-"}</div>`);
  html.push(`<div>PnL</div><div>${pnl !== undefined ? formatNumber(pnl) : "-"}</div>`);
  html.push(`<div>Position</div><div>${position !== undefined ? position : "-"}</div>`);
  if (reconstruction.validation) {
    html.push(`<div>Replay Check</div><div class="${reconstruction.validation === "match" ? "" : "warning"}">${reconstruction.validation}</div>`);
  }
  html.push("</div>");

  if (book) {
    html.push("<hr>");
    html.push('<div class="inspector-section-title">Book</div>');
    html.push(`<div class="mono inspector-book-line">bid ${book.bidPrices.join(", ")}</div>`);
    html.push(`<div class="mono inspector-book-line">ask ${book.askPrices.join(", ")}</div>`);
  }

  if (orders.length) {
    html.push('<hr><div class="inspector-section-title">Orders</div>');
    orders.forEach((order) => {
      const reconstructionOrder = reconstruction.orders?.find((item) => item.ts === order.ts && item.price === order.price && item.quantity === order.quantity) || {};
      html.push(
        `<div class="mono">${order.side.toUpperCase()} ${Math.abs(order.quantity)} @ ${order.price} ` +
          `[${reconstructionOrder.intent || "-"} | ${reconstructionOrder.status || "submitted"}]</div>`
      );
    });
  }

  if (ownFills.length) {
    html.push('<hr><div class="inspector-section-title">Fills</div>');
    ownFills.forEach((fill) => {
      html.push(
        `<div class="mono">${fill.side.toUpperCase()} ${fill.quantity} @ ${formatNumber(fill.price)} ` +
          `[${fill.fillType || "-"}] ${fill.counterparty ? `vs ${fill.counterparty}` : ""}</div>`
      );
    });
  }

  if (marketEvents.length) {
    html.push('<hr><div class="inspector-section-title">Raw</div>');
    marketEvents.slice(0, 8).forEach((event) => {
      html.push(
        `<div class="mono">${event.quantity} @ ${formatNumber(event.price)} ` +
          `[${event.aggressor || "unknown"}${event.informed ? ", informed" : ""}]</div>`
      );
    });
  }

  if (residual.length) {
    html.push('<hr><div class="inspector-section-title">Residual</div>');
    residual.slice(0, 6).forEach((event) => {
      html.push(
        `<div class="mono">${event.quantity} @ ${formatNumber(event.price)} ` +
          `[${event.aggressor || "unknown"}${event.informed ? ", informed" : ""}]</div>`
      );
    });
  }

  if (reconstruction.executionEvents?.length) {
    html.push('<hr><div class="inspector-section-title">Replayed Match Chain</div>');
    reconstruction.executionEvents.forEach((event) => {
      html.push(
        `<div class="mono">${event.source} ${event.side} ${event.quantity} @ ${formatNumber(event.price)}` +
          `${event.referencePrice ? ` (mkt ${formatNumber(event.referencePrice)})` : ""}</div>`
      );
    });
  }

  elements.inspector.innerHTML = html.join("");
}

function updateCombinationInspector(ts, productData) {
  const book = productData._bookMap.get(ts);
  const pnl = productData._pnlMap.get(ts);
  const position = productData._positionMap.get(ts);
  const legBreakdown = productData.legBreakdownByTs.get(ts) || [];
  const fills = [
    ...(productData._longByTs.get(ts) || []),
    ...(productData._shortByTs.get(ts) || []),
  ];

  const html = [];
  html.push("<div class=\"kv\">");
  html.push(`<div>Timestamp</div><div class="mono">${ts}</div>`);
  html.push(`<div>Mid</div><div>${book && book.midPrice !== null ? formatNumber(book.midPrice) : "-"}</div>`);
  html.push(`<div>Wall Mid</div><div>${book && book.wallMid !== null ? formatNumber(book.wallMid) : "-"}</div>`);
  html.push(`<div>Combined PnL</div><div>${pnl !== undefined ? formatNumber(pnl) : "-"}</div>`);
  html.push(`<div>Projected Exposure</div><div>${position !== undefined ? formatNumber(position) : "-"}</div>`);
  html.push("</div>");

  if (legBreakdown.length) {
    html.push('<hr><div class="inspector-section-title">Leg Breakdown</div>');
    legBreakdown.forEach((leg) => {
      html.push(
        `<div class="inspector-leg">` +
          `<div class="mono">${leg.product}</div>` +
          `<div class="mono">mid=${formatMaybeNumber(leg.mid)} | wall mid=${formatMaybeNumber(leg.wallMid)}</div>` +
          `<div class="mono">pos=${formatNumber(leg.position)} | pnl=${formatNumber(leg.pnl)}</div>` +
        `</div>`
      );
    });
  }

  if (fills.length) {
    html.push('<hr><div class="inspector-section-title">Strategy Activities</div>');
    fills.forEach((fill) => {
      html.push(
        `<div class="mono">${fill.comboDirection.toUpperCase()} ${String(fill.fillType || "-").toUpperCase()} | ` +
          `${fill.symbol} ${fill.side.toUpperCase()} ${fill.quantity} @ ${formatNumber(fill.price)}</div>`
      );
    });
  }

  elements.inspector.innerHTML = html.join("");
}

function updateLogViewer() {
  const ts = activeHoverTs();
  if (ts === null) {
    elements.logViewer.textContent = "";
    return;
  }
  const detail = getTimestampDetail(ts);
  const payload = detail?.logs;
  if (!payload) {
    elements.logViewer.textContent = detail ? "No logger payload for this timestamp." : "Loading timestamp detail...";
    return;
  }
  const sections = [];
  sections.push(`timestamp: ${ts}`);
  if (payload.submittedOrders?.length) {
    sections.push(`orders: ${JSON.stringify(payload.submittedOrders, null, 2)}`);
  }
  if (Object.keys(payload.positions || {}).length) {
    sections.push(`positions: ${JSON.stringify(payload.positions, null, 2)}`);
  }
  if (payload.traderDataParsed) {
    sections.push(`traderData: ${JSON.stringify(payload.traderDataParsed, null, 2)}`);
  } else if (payload.traderDataRaw) {
    sections.push(`traderDataRaw: ${payload.traderDataRaw}`);
  }
  if (payload.textLog) {
    sections.push(`log:\n${payload.textLog}`);
  }
  if (payload.sandboxLog) {
    sections.push(`sandbox:\n${payload.sandboxLog}`);
  }
  elements.logViewer.textContent = sections.join("\n\n");
}

function scheduleTimestampDetail(ts) {
  if (ts === null) {
    return;
  }
  if (state.detailTimer) {
    window.clearTimeout(state.detailTimer);
  }
  state.detailTimer = window.setTimeout(() => {
    fetchTimestampDetail(ts);
  }, state.pinnedTs === null ? 80 : 0);
}

function getTimestampDetail(ts) {
  if (!isCombinationMode()) {
    return state.timestampCache.get(detailCacheKey(state.product, ts)) || null;
  }
  const referenceProduct = combinationLogProduct();
  const cached = referenceProduct ? state.timestampCache.get(detailCacheKey(referenceProduct, ts)) : null;
  if (!cached) {
    return null;
  }
  const logPayload = cached.logs;
  return {
    timestamp: ts,
    product: COMBINATION_PRODUCT,
    logs: logPayload || null,
  };
}

function fetchTimestampDetail(ts) {
  const product = isCombinationMode() ? combinationLogProduct() : state.product;
  if (!product) {
    return;
  }
  const key = detailCacheKey(product, ts);
  if (state.timestampCache.has(key)) {
    return;
  }
  fetchJSON(
    `/api/timestamp?file=${encodeURIComponent(state.currentFile)}&product=${encodeURIComponent(product)}&ts=${encodeURIComponent(ts)}`
  )
    .then((payload) => {
      state.timestampCache.set(key, payload);
      if (activeHoverTs() === ts) {
        render();
      }
    })
    .catch((error) => {
      state.timestampCache.set(key, { error: String(error) });
      if (activeHoverTs() === ts) {
        render();
      }
    });
}

function combinationLogProduct() {
  return validCombinationLegs()[0]?.product || firstAvailableProduct();
}

function detailCacheKey(product, ts) {
  return `${product}:${ts}`;
}

function fetchJSON(url) {
  return fetch(url).then((response) => {
    if (!response.ok) {
      throw new Error(`Request failed: ${response.status}`);
    }
    return response.json();
  });
}

function formatNumber(value) {
  if (!Number.isFinite(Number(value))) {
    return "-";
  }
  const numeric = Number(value);
  return Math.abs(numeric) >= 1000 ? numeric.toFixed(1) : numeric.toFixed(2);
}

function formatMaybeNumber(value) {
  return Number.isFinite(Number(value)) ? formatNumber(value) : "-";
}

function formatCoefficient(value) {
  if (!Number.isFinite(Number(value))) {
    return "0";
  }
  const numeric = Number(value);
  return Number.isInteger(numeric) ? String(numeric) : numeric.toFixed(2);
}

function pnlSignClass(value) {
  const numeric = Number(value);
  if (numeric > 0) {
    return "pnl-positive";
  }
  if (numeric < 0) {
    return "pnl-negative";
  }
  return "";
}
