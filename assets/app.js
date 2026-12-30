const APP_VERSION = "1.8.10";
const FKEY = "jp-snow-favs";
const SKIP_KEY = "jp-snow-skip-version";
const CHECK_MS = 15 * 60 * 1000;
const FIELD_KEY = "jp-snow-cards";
const FIELD_DEFS = [
  ["depth", "積雪"],
  ["d24", "24 小時新雪"],
  ["d48", "48 小時新雪"],
  ["temp", "氣溫"],
  ["forecast", "未來 3 日預報"],
  ["size", "雪道規模"],
  ["price", "一日券價格"],
  ["night", "夜滑"],
];
const SORTS = new Set(["depth", "d24", "d48", "fc3", "name", "size", "price_asc", "price_desc"]);
const WEEK = ["日", "一", "二", "三", "四", "五", "六"];

const state = { q: "", region: "all", prefs: [], sort: "size", id: null };
const PREF_ORDER = [
  "北海道", "青森", "岩手", "秋田", "山形", "宮城", "福島",
  "新潟", "群馬", "栃木", "茨城", "埼玉", "千葉", "東京", "神奈川",
  "長野", "富山", "石川", "福井", "山梨", "岐阜", "靜岡", "愛知", "三重",
  "滋賀", "京都", "大阪", "兵庫", "奈良", "和歌山",
  "鳥取", "島根", "岡山", "廣島", "山口",
  "德島", "香川", "愛媛", "高知",
  "福岡", "佐賀", "長崎", "熊本", "大分", "宮崎", "鹿兒島", "沖繩",
];
let resorts = [];
let cond = {};
let updated = "";
let obsTime = "";
let regions = [];
let manifest = null;
let checkTimer = 0;
const favs = loadFavs();
let fields = loadFields();

const qInput = document.querySelector("#q");
const sortSel = document.querySelector("#sort");
const regionBox = document.querySelector("#regions");
const listEl = document.querySelector("#list");
const detailEl = document.querySelector("#detail");
const countEl = document.querySelector("#count");
const seasonEl = document.querySelector("#season");
const colophon = document.querySelector("#colophon");

qInput.addEventListener("input", () => {
  state.q = qInput.value;
  writeHash(true);
});
sortSel.addEventListener("change", () => {
  state.sort = sortSel.value;
  writeHash(false);
});
window.addEventListener("hashchange", applyHash);

function loadFavs() {
  try {
    const raw = JSON.parse(localStorage.getItem(FKEY) || "[]");
    return new Set(Array.isArray(raw) ? raw : []);
  } catch {
    return new Set();
  }
}
function saveFavs() {
  localStorage.setItem(FKEY, JSON.stringify([...favs]));
}
function defaultFields() {
  return Object.fromEntries(FIELD_DEFS.map(([id]) => [id, true]));
}
function loadFields() {
  const base = defaultFields();
  try {
    const raw = JSON.parse(localStorage.getItem(FIELD_KEY) || "null");
    if (!raw || typeof raw !== "object") return base;
    for (const [id] of FIELD_DEFS) {
      if (typeof raw[id] === "boolean") base[id] = raw[id];
    }
  } catch {
    return base;
  }
  return base;
}
function saveFields() {
  localStorage.setItem(FIELD_KEY, JSON.stringify(fields));
}
function showField(id) {
  return fields[id] !== false;
}

function fold(value) {
  return (value || "")
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[\u30a1-\u30f6]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) - 0x60))
    .replace(/[\s\u3000・･·\-.．,，/／_＿]+/g, "");
}

function tokyoParts() {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Tokyo",
    year: "numeric",
    month: "numeric",
    day: "numeric",
  }).formatToParts(new Date());
  const get = (type) => Number(parts.find((part) => part.type === type).value);
  return { y: get("year"), m: get("month"), d: get("day") };
}

function seasonCopy() {
  const { m, d } = tokyoParts();
  if (m >= 5 && m <= 10) {
    return ["非雪季", "目前不是雪季，多數雪場沒有營業。下面多半是模式估計，很多地方會接近 0。"];
  }
  if (m === 11 || (m === 12 && d < 15)) {
    return ["雪季還沒到", "多數雪場要到 12 月中旬才開放，北海道有些 11 月下旬就會開。下面是積雪和降雪預報，不代表已經在營業。"];
  }
  if (m === 4) {
    return ["雪季尾聲", "不少雪場已經結束營業。數字是積雪和預報，不代表還開著。"];
  }
  return null;
}

function cm(value) {
  if (value == null || Number.isNaN(Number(value))) return "—";
  const n = Math.round(Number(value) * 10) / 10;
  if (Object.is(n, -0) || n === 0) return "0";
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
}
function tempText(value) {
  if (value == null || Number.isNaN(Number(value))) return "—";
  const n = Math.round(Number(value) * 10) / 10;
  if (n === 0) return "0°";
  const body = Number.isInteger(n) ? String(n) : n.toFixed(1);
  return body + "°";
}
function kindText(kind) {
  if (kind === "resort") return "雪場實測";
  return kind === "obs" ? "實測" : "估計";
}
function wxText(code) {
  if (code == null) return "";
  if (code === 0) return "晴";
  if (code <= 3) return "多雲";
  if (code <= 49) return "霧";
  if (code <= 67) return "雨";
  if (code <= 77) return "雪";
  if (code <= 82) return "陣雨";
  if (code <= 86) return "陣雪";
  return "雷雨";
}
function dayLabel(iso, today) {
  if (iso === today) return "今天";
  const [y, m, d] = iso.split("-").map(Number);
  const wd = new Date(y, m - 1, d).getDay();
  return `${m}/${d} 週${WEEK[wd]}`;
}
function formatStamp(iso) {
  if (!iso) return "";
  const [date, time] = iso.split("T");
  if (!date) return iso;
  const [y, m, d] = date.split("-");
  const hm = (time || "").slice(0, 5);
  return `${y}/${m}/${d} ${hm}（日本時間）`;
}

function readHash() {
  const raw = (location.hash || "#/").replace(/^#/, "");
  const qIdx = raw.indexOf("?");
  const path = qIdx >= 0 ? raw.slice(0, qIdx) : raw;
  const params = new URLSearchParams(qIdx >= 0 ? raw.slice(qIdx + 1) : "");
  const match = path.match(/^\/r\/([^/]+)$/);
  state.id = match ? decodeURIComponent(match[1]) : null;
  state.q = params.get("q") || "";
  state.region = params.get("region") || "all";
  state.prefs = (params.get("pref") || "").split(",").map((item) => item.trim()).filter(Boolean);
  state.sort = params.get("sort") || "size";
  if (!SORTS.has(state.sort)) state.sort = "size";
}
function writeHash(replace) {
  const params = new URLSearchParams();
  if (state.q) params.set("q", state.q);
  if (state.prefs.length) params.set("pref", state.prefs.join(","));
  else if (state.region && state.region !== "all") params.set("region", state.region);
  if (state.sort && state.sort !== "size") params.set("sort", state.sort);
  const qs = params.toString();
  const path = state.id ? `/r/${encodeURIComponent(state.id)}` : "/";
  const next = "#" + path + (qs ? `?${qs}` : "");
  if (location.hash === next || (next === "#/" && (location.hash === "" || location.hash === "#/"))) {
    render();
    return;
  }
  if (replace) location.replace(next);
  else location.hash = next;
}
function applyHash() {
  readHash();
  syncControls();
  render();
}
function syncControls() {
  if (document.activeElement !== qInput && qInput.value !== state.q) qInput.value = state.q;
  if (sortSel.value !== state.sort) sortSel.value = state.sort;
  for (const button of regionBox.querySelectorAll("button")) {
    const pref = button.dataset.pref || "";
    const on = pref ? state.prefs.includes(pref) : state.prefs.length === 0 && state.region === "all";
    button.setAttribute("aria-pressed", on ? "true" : "false");
  }
}

function regionName(id) {
  return regions.find((item) => item.id === id)?.zh || "";
}
function matches(resort) {
  if (state.prefs.length) {
    if (!state.prefs.includes(resort.pref)) return false;
  } else if (state.region !== "all" && resort.region !== state.region) return false;
  const q = fold(state.q);
  if (!q) return true;
  return resort._q.includes(q);
}
function metric(resort, key) {
  const row = cond[resort.id] || {};
  if (key === "name") return resort.zh;
  const value = row[key];
  return typeof value === "number" ? value : -1;
}
function sizeKm(resort) {
  const km = resort.size && resort.size.piste_km;
  return typeof km === "number" ? km : null;
}
function priceYen(resort) {
  const yen = resort.ticket && resort.ticket.jpy;
  return typeof yen === "number" ? yen : null;
}
function bySort(a, b) {
  const name = a.zh.localeCompare(b.zh, "zh-Hant");
  if (state.sort === "name") return name;
  if (state.sort === "size" || state.sort === "price_asc" || state.sort === "price_desc") {
    const av = state.sort === "size" ? sizeKm(a) : priceYen(a);
    const bv = state.sort === "size" ? sizeKm(b) : priceYen(b);
    if (av == null && bv == null) return name;
    if (av == null) return 1;
    if (bv == null) return -1;
    const sign = state.sort === "price_asc" ? 1 : -1;
    return (av - bv) * sign || name;
  }
  return metric(b, state.sort) - metric(a, state.sort) || name;
}
function yenText(value) {
  return "¥" + Number(value).toLocaleString("zh-Hant");
}
function sizeLine(resort, row) {
  const size = resort.size;
  const lv = row && row.lifts;
  const bits = [];
  if (size && size.piste_km != null) {
    const km = Number.isInteger(size.piste_km) ? String(size.piste_km) : String(size.piste_km);
    bits.push(`${km} km`);
    if (size.courses) bits.push(`${size.courses} 條`);
  }
  if (lv && lv.total) bits.push(`纜車 ${lv.open}/${lv.total} 運行`);
  else if (size && size.lifts) bits.push(`纜車 ${size.lifts}`);
  return bits.length ? bits.join(" · ") : "未知";
}
function priceLine(resort) {
  const ticket = resort.ticket;
  if (!ticket || ticket.jpy == null) return "未知";
  return `${yenText(ticket.jpy)}（${ticket.season}）`;
}

function card(resort) {
  const row = cond[resort.id] || {};
  const article = document.createElement("article");
  article.className = "card" + (resort.id === state.id ? " active" : "");
  article.dataset.id = resort.id;
  const fav = document.createElement("button");
  fav.type = "button";
  fav.className = "fav" + (favs.has(resort.id) ? " on" : "");
  fav.textContent = favs.has(resort.id) ? "★" : "☆";
  fav.setAttribute("aria-pressed", favs.has(resort.id) ? "true" : "false");
  fav.setAttribute("aria-label", (favs.has(resort.id) ? "取消收藏 " : "收藏 ") + resort.zh);
  fav.addEventListener("click", () => {
    if (favs.has(resort.id)) favs.delete(resort.id);
    else favs.add(resort.id);
    saveFavs();
    render();
  });
  const link = document.createElement("a");
  link.className = "main";
  link.href = hrefFor({ ...state, id: resort.id });
  const title = document.createElement("h2");
  title.textContent = resort.zh;
  const sub = document.createElement("p");
  sub.className = "sub";
  const regionLabel = regionName(resort.region);
  const place = regionLabel && regionLabel !== resort.pref ? `${resort.pref}（${regionLabel}）` : resort.pref;
  sub.textContent = [place, resort.ja].filter(Boolean).join(" · ");
  link.append(title, sub);
  const stats = document.createElement("div");
  stats.className = "stats";
  if (showField("depth")) stats.append(stat(cm(row.depth), "cm", `積雪 · ${kindText(row.depth_kind || "est")}`, row.depth));
  if (showField("d24")) stats.append(stat(cm(row.d24), "cm", row.d24_kind === "obs" ? "24 小時 · 實測" : "24 小時", row.d24, true));
  if (showField("temp")) stats.append(stat(tempText(row.temp), "", row.temp_kind === "obs" ? "氣溫 · 實測" : "氣溫", row.temp));
  if (stats.childElementCount) link.append(stats);
  const extraBits = [];
  if (showField("d48")) extraBits.push(`48 小時 ${cm(row.d48)} cm`);
  if (showField("forecast")) extraBits.push(`未來 3 日 ${cm(row.fc3)} cm`);
  if (extraBits.length) {
    const extra = document.createElement("p");
    extra.className = "extra";
    extra.textContent = extraBits.join(" · ");
    link.append(extra);
  }
  if (showField("size")) link.append(metaLine("雪道", sizeLine(resort, row)));
  if (showField("price")) link.append(metaLine("一日券", priceLine(resort)));
  if (showField("night")) {
    const nl = nightLine(resort);
    if (nl) link.append(metaLine("夜滑", nl));
  }
  article.append(link, fav);
  return article;
}
function nightLine(resort) {
  const h = resort.hours;
  if (!h || !h.night) return null;
  if (h.night === "daily") return h.night_until ? `每日至 ${h.night_until}` : "每日";
  if (h.night === "weekends") return "週末限定";
  if (h.night === "none") return "無";
  return null;
}
function metaLine(label, value) {
  const p = document.createElement("p");
  p.className = "meta";
  const strong = document.createElement("b");
  strong.textContent = label + " ";
  p.append(strong, document.createTextNode(value));
  return p;
}
function stat(value, unit, label, raw, hotSnow) {
  const node = document.createElement("div");
  const hot = hotSnow && Number(raw) >= 5;
  const zero = Number(raw) === 0;
  node.className = "stat" + (hot ? " hot" : "") + (zero ? " zero" : "");
  const strong = document.createElement("b");
  strong.textContent = unit ? `${value} ${unit}` : value;
  const span = document.createElement("span");
  span.textContent = label;
  node.append(strong, span);
  return node;
}

function hrefFor(next) {
  const params = new URLSearchParams();
  if (next.q) params.set("q", next.q);
  if (next.prefs && next.prefs.length) params.set("pref", next.prefs.join(","));
  else if (next.region && next.region !== "all") params.set("region", next.region);
  if (next.sort && next.sort !== "size") params.set("sort", next.sort);
  const qs = params.toString();
  const path = next.id ? `/r/${encodeURIComponent(next.id)}` : "/";
  return "#" + path + (qs ? `?${qs}` : "");
}

function renderList(visible) {
  listEl.replaceChildren();
  const favRows = visible.filter((resort) => favs.has(resort.id));
  const rest = visible.filter((resort) => !favs.has(resort.id));
  if (!visible.length) {
    const p = document.createElement("p");
    p.className = "empty";
    p.textContent = "找不到符合的雪場。換個關鍵字，或把地區改回全部。";
    listEl.append(p);
    return;
  }
  if (favRows.length) {
    const label = document.createElement("p");
    label.className = "group-label";
    label.textContent = "收藏";
    listEl.append(label);
    for (const resort of favRows) listEl.append(card(resort));
  }
  if (rest.length) {
    if (favRows.length) {
      const label = document.createElement("p");
      label.className = "group-label";
      label.textContent = "全部結果";
      listEl.append(label);
    }
    for (const resort of rest) listEl.append(card(resort));
  }
}

function renderDetail() {
  const resort = resorts.find((item) => item.id === state.id);
  const wide = window.matchMedia("(min-width: 960px)").matches;
  detailEl.classList.toggle("open", Boolean(resort) && !wide);
  detailEl.replaceChildren();
  if (!resort) {
    if (!wide) return;
    const box = document.createElement("div");
    box.className = "detail-empty";
    const p = document.createElement("p");
    p.textContent = "選一個雪場，看積雪、新雪和未來幾天的降雪。";
    const top = [...resorts].sort((a, b) => (cond[b.id]?.depth || 0) - (cond[a.id]?.depth || 0))[0];
    if (top) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = `看積雪最多的${top.zh}`;
      button.addEventListener("click", () => {
        state.id = top.id;
        writeHash(false);
      });
      box.append(p, button);
    } else {
      box.append(p);
    }
    detailEl.append(box);
    document.title = "日本雪場｜積雪與降雪預報";
    return;
  }

  const row = cond[resort.id] || {};
  const today = (row.fc && row.fc[0] && row.fc[0][0]) || "";
  const wrap = document.createElement("article");
  wrap.className = "detail";
  const back = document.createElement("button");
  back.type = "button";
  back.className = "back";
  back.textContent = "← 返回列表";
  back.addEventListener("click", () => {
    state.id = null;
    writeHash(false);
  });

  const h1 = document.createElement("h1");
  h1.textContent = resort.zh;
  const names = document.createElement("p");
  names.className = "names";
  const region = regionName(resort.region);
  const place = region && region !== resort.pref ? `${resort.pref} · ${region}` : resort.pref;
  names.textContent = [resort.ja, resort.en, place].filter(Boolean).join(" · ");

  const hero = document.createElement("div");
  hero.className = "hero";
  const depth = document.createElement("div");
  depth.className = "depth";
  depth.append(document.createTextNode(cm(row.depth)));
  const unit = document.createElement("small");
  unit.textContent = "cm";
  depth.append(unit);
  const badge = document.createElement("span");
  badge.className = "kind " + (row.depth_kind === "est" ? "est" : "obs");
  badge.textContent = kindText(row.depth_kind || "est");
  const explain = document.createElement("p");
  explain.className = "explain";
  explain.textContent = depthExplain(row);
  if (row.depth_kind === "resort" && row.rep?.source) {
    explain.append(document.createTextNode(" 來源："));
    explain.append(extLink(row.rep.source, "官網詳細雪況"));
  }
  hero.append(depth, badge, explain);

  const grid = document.createElement("div");
  grid.className = "grid";
  grid.append(
    cell(`${cm(row.d24)} cm`, `24 小時新雪 · ${kindText(row.d24_kind)}`),
    cell(`${cm(row.d48)} cm`, `48 小時新雪 · ${kindText(row.d48_kind)}`),
    cell(tempText(row.temp), `氣溫 · ${kindText(row.temp_kind)}`),
    cell(wxText(row.wx) || "—", "現在天氣")
  );

  wrap.append(back, h1, names, hero, grid, factsBox(resort));
  const accBox = accessBox(resort);
  if (accBox) wrap.append(accBox);
  if (resort.note) {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = resort.note;
    wrap.append(note);
  }
  if (row.obs) wrap.append(obsBox(row));
  wrap.append(forecastBlock(row, today));

  const actions = document.createElement("div");
  actions.className = "actions";
  const fav = document.createElement("button");
  fav.type = "button";
  fav.textContent = favs.has(resort.id) ? "★ 已收藏" : "☆ 收藏";
  fav.addEventListener("click", () => {
    if (favs.has(resort.id)) favs.delete(resort.id);
    else favs.add(resort.id);
    saveFavs();
    render();
  });
  const share = document.createElement("button");
  share.type = "button";
  share.textContent = "分享";
  share.addEventListener("click", () => shareResort(resort));
  actions.append(fav, share);
  const links = resort.links || {};
  if (links.webcam) actions.append(extLink(links.webcam, "即時影像"));
  if (links.status) actions.append(extLink(links.status, "纜車即時運行狀態"));
  if (links.ticket) actions.append(extLink(links.ticket, "纜車票價"));
  if (resort.web) {
    const site = document.createElement("a");
    site.href = resort.web;
    site.target = "_blank";
    site.rel = "noopener";
    site.textContent = "官方網站";
    actions.append(site);
  }
  const map = document.createElement("a");
  map.href = `https://www.openstreetmap.org/?mlat=${resort.lat}&mlon=${resort.lon}#map=13/${resort.lat}/${resort.lon}`;
  map.target = "_blank";
  map.rel = "noopener";
  map.textContent = "在地圖上打開";
  actions.append(map);
  wrap.append(actions);

  const foot = document.createElement("p");
  foot.className = "extra";
  foot.textContent = updated ? `雪況更新於 ${formatStamp(updated)}` : "";
  wrap.append(foot);
  detailEl.append(wrap);
  if (!wide) detailEl.scrollTop = 0;
  document.title = `${resort.zh}｜日本雪場`;
}

function factsBox(resort) {
  const box = document.createElement("div");
  box.className = "obs-box";
  const row = cond[resort.id] || {};
  const h2 = document.createElement("h2");
  h2.textContent = "雪道、票價與營業時間";
  const size = document.createElement("p");
  size.textContent = `雪道規模：${sizeLine(resort, row)}`;
  const sizeNote = document.createElement("p");
  sizeNote.className = "extra";
  sizeNote.textContent = resort.size
    ? `${resort.size.note} 統計日 ${resort.size.as_of}。`
    : "OpenStreetMap 還沒畫到足夠的雪道，所以是未知。";
  const price = document.createElement("p");
  price.textContent = resort.ticket
    ? `一日券：${yenText(resort.ticket.jpy)}，${resort.ticket.season}。`
    : "一日券：未知。";
  box.append(h2, size, sizeNote, price);
  if (resort.ticket) {
    const note = document.createElement("p");
    note.className = "extra";
    const bits = [`查閱日 ${resort.ticket.as_of}`];
    if (resort.ticket.note) bits.push(resort.ticket.note);
    note.append(document.createTextNode(bits.join("。") + "。來源："));
    note.append(extLink(resort.ticket.source, "官網頁面"));
    box.append(note);
  }
  const hrs = resort.hours;
  if (hrs) {
    if (hrs.open || hrs.period) {
      const hp = document.createElement("p");
      const bits = [];
      if (hrs.open) bits.push(`營業時間：${hrs.open}`);
      if (hrs.period) bits.push(`期間：${hrs.period}`);
      hp.textContent = bits.join("｜");
      box.append(hp);
    }
    if (hrs.night) {
      const nightMap = { daily: "每日", weekends: "週末限定", none: "無" };
      let nt = nightMap[hrs.night] || hrs.night;
      if (hrs.night === "daily" && hrs.night_until) nt += `至 ${hrs.night_until}`;
      const np = document.createElement("p");
      np.textContent = `夜滑：${nt}${hrs.night_detail ? `（${hrs.night_detail}）` : ""}`;
      box.append(np);
    }
    if (hrs.note) {
      const ep = document.createElement("p");
      ep.className = "extra";
      ep.textContent = hrs.note;
      box.append(ep);
    }
    if (hrs.source) {
      const sp = document.createElement("p");
      sp.className = "extra";
      sp.append(document.createTextNode(`營業時間查閱日 ${hrs.as_of || "？"}。來源：`));
      sp.append(extLink(hrs.source, "官網頁面"));
      box.append(sp);
    }
  }
  return box;
}
function accessBox(resort) {
  const acc = resort.access;
  if (!acc || !Array.isArray(acc.items) || !acc.items.length) return null;
  const det = document.createElement("details");
  det.className = "access-box";
  const sum = document.createElement("summary");
  sum.textContent = `交通接駁・${acc.items.length} 條路線`;
  det.append(sum);
  for (const it of acc.items) {
    const card = document.createElement("div");
    card.className = "shuttle-card";
    const title = document.createElement("div");
    title.className = "st-title";
    const from = document.createElement("span");
    from.className = "st-from";
    from.textContent = it.from || "接駁";
    title.append(from);
    if (it.name) {
      const chip = document.createElement("span");
      chip.className = "st-name";
      chip.textContent = it.name;
      title.append(chip);
    }
    card.append(title);
    const row = (label, node) => {
      const r = document.createElement("div");
      r.className = "st-row";
      const l = document.createElement("span");
      l.className = "st-label";
      l.textContent = label;
      r.append(l);
      if (typeof node === "string") r.append(document.createTextNode(node));
      else r.append(node);
      card.append(r);
    };
    if (it.schedule) row("運行", it.schedule);
    if (it.fare) row("收費", it.fare);
    if (it.timetable) row("時刻表", linkGroup(it.timetable, "時刻表"));
    if (it.booking) row("預約", linkGroup(it.booking, "預約"));
    if (it.note) row("備註", it.note);
    det.append(card);
  }
  if (acc.source) {
    const sp = document.createElement("p");
    sp.className = "extra";
    const srcs = Array.isArray(acc.source) ? acc.source : [acc.source];
    sp.append(document.createTextNode(`接駁資訊查閱日 ${acc.as_of || "？"}。來源：`));
    srcs.forEach((u, i) => {
      if (i) sp.append(document.createTextNode("、"));
      sp.append(extLink(u, srcs.length > 1 ? `來源${i + 1}` : "官網頁面"));
    });
    det.append(sp);
  }
  return det;
}
function linkGroup(val, label) {
  const wrap = document.createElement("span");
  wrap.className = "st-links";
  const arr = Array.isArray(val) ? val : [val];
  arr.forEach((u, i) => {
    const a = extLink(u, arr.length > 1 ? `${label}${i + 1} ↗` : `${label} ↗`);
    a.className = "st-pill";
    wrap.append(a);
  });
  return wrap;
}
function extLink(href, text) {
  const a = document.createElement("a");
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener";
  a.textContent = text;
  return a;
}
function cell(value, label) {
  const node = document.createElement("div");
  node.className = "cell";
  const strong = document.createElement("b");
  strong.textContent = value;
  const span = document.createElement("span");
  span.textContent = label;
  node.append(strong, span);
  return node;
}
function depthExplain(row) {
  const ele = row.ele != null ? `格點標高約 ${row.ele} 公尺。` : "";
  if (row.depth_kind === "resort" && row.rep) {
    const parts = [];
    if (row.rep.summit != null) parts.push(`${row.rep.label || "山頂"} ${cm(row.rep.summit)} cm`);
    if (row.rep.base != null) parts.push(`山麓 ${cm(row.rep.base)} cm`);
    return `雪場官方自報的雪況（${parts.join("／") || "數值見官網"}），以雪場官網更新時間為準。`;
  }
  if (row.depth_kind === "obs" && row.obs) {
    return `氣象廳測站「${row.obs.zh}」的積雪實測，直線距離 ${row.obs.dist} 公里、測站標高 ${row.obs.ele} 公尺。${ele}`;
  }
  let text = `Open-Meteo 天氣模式的估計，不是實測。${ele}`;
  if (row.model_depth != null && row.depth_kind === "obs" && row.model_depth !== row.depth) {
    text += `同一地點的模式估計是 ${row.model_depth} cm。`;
  }
  return text;
}
function obsBox(row) {
  const obs = row.obs;
  const box = document.createElement("div");
  box.className = "obs-box";
  const h2 = document.createElement("h2");
  h2.textContent = "鄰近的氣象廳測站";
  const p = document.createElement("p");
  const bits = [`${obs.zh}（${obs.ja}）`, `直線 ${obs.dist} 公里`, `標高 ${obs.ele} 公尺`];
  let body = bits.join("，") + "。";
  if (row.depth_kind === "resort" && row.rep?.source) {
    body += "列表上的積雪採雪場官網自報，不採用此測站值。";
  } else if (obs.depth == null) {
    body += "這個時段沒有積雪實測。積雪觀測通常要到雪季才會恢復，所以現在的積雪用模式估計。";
  } else if (row.depth_kind !== "obs") {
    body += `測站積雪 ${obs.depth} cm。距離或標高差比較大，列表上的數字仍用模式估計。`;
  } else {
    body += `積雪實測 ${obs.depth} cm。`;
  }
  if (obs.d24 != null) body += ` 24 小時新雪實測 ${cm(obs.d24)} cm。`;
  if (obs.temp != null) body += ` 測站氣溫 ${tempText(obs.temp)}，那是測站高度，不一定等於雪場。`;
  if (obs.time) body += ` 觀測時間 ${formatStamp(obs.time)}。`;
  p.textContent = body;
  box.append(h2, p);
  return box;
}
function forecastBlock(row, today) {
  const section = document.createElement("section");
  section.className = "forecast";
  const h2 = document.createElement("h2");
  h2.textContent = "未來幾天的降雪（估計）";
  const days = document.createElement("div");
  days.className = "days";
  const fc = row.fc || [];
  const max = Math.max(5, ...fc.map((day) => day[1] || 0));
  for (const day of fc) {
    const node = document.createElement("div");
    node.className = "day";
    const bar = document.createElement("div");
    bar.className = "bar" + ((day[1] || 0) > 0 ? " on" : "");
    bar.style.height = Math.max(4, Math.round(((day[1] || 0) / max) * 64)) + "px";
    const strong = document.createElement("strong");
    strong.textContent = `${cm(day[1])} cm`;
    const when = document.createElement("em");
    when.textContent = dayLabel(day[0], today);
    const range = document.createElement("small");
    range.textContent = `${tempText(day[3]).replace("°", "")}–${tempText(day[2])} ${wxText(day[4])}`.trim();
    node.append(bar, strong, when, range);
    days.append(node);
  }
  if (!fc.length) {
    const p = document.createElement("p");
    p.textContent = "這幾天的預報暫時沒有。";
    section.append(h2, p);
    return section;
  }
  section.append(h2, days);
  return section;
}

async function shareResort(resort) {
  const url = new URL(hrefFor(state), location.href).href;
  const payload = { title: `${resort.zh}｜日本雪場`, text: `${resort.zh}的積雪`, url };
  if (navigator.share) {
    try {
      await navigator.share(payload);
      return;
    } catch (error) {
      if (error && error.name === "AbortError") return;
    }
  }
  try {
    await navigator.clipboard.writeText(url);
  } catch {
    const box = document.createElement("textarea");
    box.value = url;
    document.body.append(box);
    box.select();
    document.execCommand("copy");
    box.remove();
  }
  toast("已複製連結");
}
let toastTimer = 0;
function toast(message) {
  let node = document.querySelector(".toast");
  if (!node) {
    node = document.createElement("div");
    node.className = "toast";
    document.body.append(node);
  }
  node.textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.remove(), 1800);
}

function render() {
  const visible = resorts.filter(matches).sort(bySort);
  countEl.textContent = resorts.length ? `顯示 ${visible.length} 座` : "正在讀取雪況…";
  renderList(visible);
  renderDetail();
}

function renderChrome() {
  const counts = new Map();
  for (const resort of resorts) counts.set(resort.pref, (counts.get(resort.pref) || 0) + 1);
  const prefs = [...counts.keys()].sort((a, b) => {
    const byCount = (counts.get(b) || 0) - (counts.get(a) || 0);
    if (byCount !== 0) return byCount;
    const ia = PREF_ORDER.indexOf(a);
    const ib = PREF_ORDER.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b, "zh-Hant");
  });
  regionBox.replaceChildren();
  const all = document.createElement("button");
  all.type = "button";
  all.textContent = `全部 ${resorts.length}`;
  regionBox.append(all);
  for (const pref of prefs) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.pref = pref;
    button.textContent = `${pref} ${counts.get(pref)}`;
    regionBox.append(button);
  }
  regionBox.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    state.region = "all";
    if (!button.dataset.pref) {
      state.prefs = [];
    } else {
      const pref = button.dataset.pref;
      state.prefs = state.prefs.includes(pref)
        ? state.prefs.filter((item) => item !== pref)
        : [...state.prefs, pref];
    }
    writeHash(false);
  });
  const season = seasonCopy();
  if (season) {
    seasonEl.hidden = false;
    seasonEl.replaceChildren();
    const strong = document.createElement("strong");
    strong.textContent = season[0];
    seasonEl.append(strong, document.createTextNode(season[1]));
  } else {
    seasonEl.hidden = true;
  }
  colophon.replaceChildren();
  const p1 = document.createElement("p");
  p1.textContent = updated ? `雪況更新於 ${formatStamp(updated)}。` : "";
  const p2 = document.createElement("p");
  p2.append(
    document.createTextNode("積雪若標示雪場實測，是直接抓該雪場官網運行情報頁自報的雪況；標示實測則是氣象廳 AMeDAS 鄰近測站的觀測，並依距離與標高篩過；其餘積雪、新雪和預報是 "),
    link("https://open-meteo.com/", "Open-Meteo"),
    document.createTextNode(" 天氣模式的估計（CC BY 4.0）。雪場位置 © "),
    link("https://www.openstreetmap.org/copyright", "OpenStreetMap"),
    document.createTextNode(" 貢獻者。雪道長度是同一份地圖裡 downhill 雪道的加總。一日券只收錄從雪場官網讀到的成人價，並寫上適用期間。測站資料來源："),
    link("https://www.jma.go.jp/bosai/amedas/", "氣象廳"),
    document.createTextNode("，內容有整理，不是原始畫面。這不是正式預報，出發前請再跟雪場確認。")
  );
  const versionLine = document.createElement("p");
  versionLine.className = "version-line";
  versionLine.append(document.createTextNode(`版本 ${versionLabel(APP_VERSION)} · `));
  const logButton = document.createElement("button");
  logButton.type = "button";
  logButton.className = "linkish";
  logButton.dataset.openChangelog = "1";
  logButton.textContent = "更新紀錄";
  versionLine.append(logButton);
  colophon.append(p1, p2, versionLine);
}
function link(href, text) {
  const a = document.createElement("a");
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener";
  a.textContent = text;
  return a;
}

function semverParts(value) {
  const match = String(value || "").trim().replace(/^v/i, "").match(/^(\d+)\.(\d+)\.(\d+)$/);
  return match ? [Number(match[1]), Number(match[2]), Number(match[3])] : null;
}
function semverCmp(left, right) {
  const a = semverParts(left);
  const b = semverParts(right);
  if (!a || !b) return null;
  for (let i = 0; i < 3; i += 1) {
    if (a[i] !== b[i]) return a[i] - b[i];
  }
  return 0;
}
function versionLabel(value) {
  return "v" + String(value || "").replace(/^v/i, "");
}
async function fetchManifest() {
  const response = await fetch(`version.json?t=${Date.now()}`, { cache: "no-cache" });
  if (!response.ok) throw new Error("version");
  return response.json();
}
function showUpdate(remote) {
  const banner = document.querySelector("#update");
  document.querySelector("#update-title").textContent = `有新版本 ${versionLabel(remote.version)}`;
  const list = document.querySelector("#update-notes");
  list.replaceChildren();
  const entry = (remote.history || []).find((item) => item.version === remote.version);
  const notes = entry && Array.isArray(entry.notes) && entry.notes.length ? entry.notes : ["這個版本有新的頁面。"];
  for (const note of notes) {
    const item = document.createElement("li");
    item.textContent = note;
    list.append(item);
  }
  banner.dataset.version = remote.version;
  banner.hidden = false;
}
async function checkForUpdate() {
  try {
    const fresh = await fetchManifest();
    manifest = fresh;
    const cmp = semverCmp(fresh.version, APP_VERSION);
    if (cmp == null || cmp <= 0) return;
    if (sessionStorage.getItem(SKIP_KEY) === fresh.version) return;
    showUpdate(fresh);
  } catch {
    /* 版本檔讀不到就維持現在這版，不要擋雪況。 */
  }
}
function scheduleCheck() {
  clearTimeout(checkTimer);
  checkTimer = setTimeout(checkForUpdate, 400);
}
async function updateNow() {
  const urls = new Set(["index.html", "version.json", "favicon.svg"]);
  for (const node of document.querySelectorAll("script[src], link[rel='stylesheet']")) {
    const src = node.getAttribute("src") || node.getAttribute("href");
    if (src) urls.add(new URL(src, location.href).href);
  }
  await Promise.all([...urls].map((url) => fetch(url, { cache: "reload" }).catch(() => {})));
  const next = new URL(location.href);
  const version = document.querySelector("#update").dataset.version || "";
  if (version) next.searchParams.set("v", version);
  location.replace(next.href);
}
async function openChangelog() {
  const panel = document.querySelector("#changelog");
  const body = document.querySelector("#changelog-body");
  if (!manifest) {
    try {
      manifest = await fetchManifest();
    } catch {
      manifest = null;
    }
  }
  body.replaceChildren();
  const history = (manifest && manifest.history) || [];
  if (!history.length) {
    const empty = document.createElement("p");
    empty.textContent = `更新紀錄暫時讀不到。目前這個頁面是 ${versionLabel(APP_VERSION)}。`;
    body.append(empty);
  } else {
    const wrap = document.createElement("div");
    wrap.className = "releases";
    for (const entry of history) {
      const block = document.createElement("section");
      block.className = "release";
      const heading = document.createElement("h3");
      const date = String(entry.date || "").replace(/-/g, "/");
      heading.textContent = versionLabel(entry.version) + (date ? `　${date}` : "");
      const list = document.createElement("ul");
      for (const note of entry.notes || []) {
        const item = document.createElement("li");
        item.textContent = note;
        list.append(item);
      }
      block.append(heading, list);
      wrap.append(block);
    }
    body.append(wrap);
  }
  document.querySelector("#settings").hidden = true;
  panel.hidden = false;
}
function bindVersion() {
  const settingsVersion = document.querySelector("#settings-version");
  if (settingsVersion) settingsVersion.textContent = versionLabel(APP_VERSION);
  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-open-changelog]")) openChangelog();
  });
  document.querySelector("#changelog-close").addEventListener("click", () => {
    document.querySelector("#changelog").hidden = true;
  });
  document.querySelector("#changelog").addEventListener("click", (event) => {
    if (event.target.id === "changelog") document.querySelector("#changelog").hidden = true;
  });
  document.querySelector("#update-later").addEventListener("click", () => {
    const version = document.querySelector("#update").dataset.version || "";
    if (version) sessionStorage.setItem(SKIP_KEY, version);
    document.querySelector("#update").hidden = true;
  });
  document.querySelector("#update-now").addEventListener("click", () => {
    updateNow();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") scheduleCheck();
  });
  window.addEventListener("focus", scheduleCheck);
  setInterval(scheduleCheck, CHECK_MS);
  checkForUpdate();
}

const THEME_KEY = "jsnow-theme";

function currentTheme() {
  try {
    const t = localStorage.getItem(THEME_KEY);
    return t === "light" || t === "dark" ? t : "auto";
  } catch {
    return "auto";
  }
}

function applyTheme(t) {
  const root = document.documentElement;
  if (t === "light" || t === "dark") root.setAttribute("data-theme", t);
  else root.removeAttribute("data-theme");
  for (const btn of document.querySelectorAll("[data-theme-set]")) {
    const on = btn.getAttribute("data-theme-set") === t;
    btn.classList.toggle("on", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  }
}

function initTheme() {
  applyTheme(currentTheme());
  for (const btn of document.querySelectorAll("[data-theme-set]")) {
    btn.addEventListener("click", () => {
      const value = btn.getAttribute("data-theme-set");
      try {
        localStorage.setItem(THEME_KEY, value);
      } catch {}
      applyTheme(value);
    });
  }
}

async function main() {
  readHash();
  initTheme();
  bindVersion();
  try {
    const [resortRes, condRes] = await Promise.all([
      fetch("data/resorts.json", { cache: "no-cache" }),
      fetch("data/conditions.json", { cache: "no-cache" }),
    ]);
    if (!resortRes.ok || !condRes.ok) throw new Error("bad status");
    const resortJson = await resortRes.json();
    const condJson = await condRes.json();
    regions = resortJson.regions || [];
    resorts = resortJson.resorts || [];
    cond = condJson.resorts || {};
    updated = condJson.updated || "";
    obsTime = condJson.obs_time || "";
    for (const resort of resorts) {
      const region = regionName(resort.region);
      resort._q = fold([resort.zh, resort.ja, resort.en, resort.pref, region, resort.roma, ...(resort.aliases || [])].join(" "));
    }
  } catch {
    countEl.textContent = "雪況暫時讀不到。";
    listEl.textContent = "請稍後再整理頁面。";
    return;
  }
  renderChrome();
  bindSettings();
  syncControls();
  render();
}

function bindSettings() {
  const panel = document.querySelector("#settings");
  const fieldsBox = document.querySelector("#settings-fields");
  const paint = () => {
    fieldsBox.replaceChildren();
    for (const [id, label] of FIELD_DEFS) {
      const row = document.createElement("label");
      row.className = "field";
      const input = document.createElement("input");
      input.type = "checkbox";
      input.checked = showField(id);
      input.addEventListener("change", () => {
        fields[id] = input.checked;
        saveFields();
        render();
      });
      row.append(input, document.createTextNode(label));
      fieldsBox.append(row);
    }
  };
  paint();
  document.querySelector("#settings-open").addEventListener("click", () => {
    panel.hidden = false;
  });
  document.querySelector("#settings-close").addEventListener("click", () => {
    panel.hidden = true;
  });
  document.querySelector("#settings-reset").addEventListener("click", () => {
    fields = defaultFields();
    saveFields();
    paint();
    render();
  });
  panel.addEventListener("click", (event) => {
    if (event.target === panel) panel.hidden = true;
  });
}

main();
