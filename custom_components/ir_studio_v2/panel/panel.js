import { local, guess } from "./remote.js?v=2.0.0-beta.10";
import { translate } from "./i18n.js";

const domain = "ir_studio_v2";
const pages = ["overview", "devices", "library", "catalogs", "virtual", "settings"];
const kinds = ["climate", "thermal", "cover", "fan", "light", "media_player", "switch", "button", "remote", "custom"];
const standard = {
  cover: ["open", "close", "stop"], fan: ["on", "off", "power_toggle", "oscillate_on", "oscillate_off", "fan_up", "fan_down", "temperature_up", "temperature_down", "cool", "auto", "oscillate_toggle", "night_toggle", "info"],
  light: ["on", "off"], switch: ["on", "off"],
  media_player: ["on", "off", "mute", "volume_up", "volume_down", "play", "pause", "stop", "next", "previous"],
  remote: ["on", "off"],
};
standard.thermal = ["power_toggle","cool","heat","fan_up","fan_down","temperature_up","temperature_down","auto","oscillate_toggle","night_toggle","info"];
const required = { cover: ["open", "close"], light: ["on", "off"], switch: ["on", "off"] };
const catalogKinds = ["climate", "general", "tv", "fan", "projector", "audio", "light", "cover", "set_top_box", "other"];
const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (character) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[character]);
const toData = (form) => Object.fromEntries(new FormData(form));

class IRStudioPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.page = "overview";
    this.snapshot = null;
    this.catalogResults = null;
    this.folded = new Set();
    this.root.addEventListener("click", (event) => this.click(event));
    this.root.addEventListener("input", (event) => {
      event.target.form?.querySelector("[data-preview]")?.replaceChildren();
      if (event.target.id === "search") this.renderLibrary();
    });
    this.root.addEventListener("change", (event) => {
      if (event.target.id === "file") this.upload(event.target);
      if (event.target.id === "backup-file") this.previewBackup(event.target);
      if (event.target.id === "mapping-preset") this.updatePresetField();
      if (event.target.id === "quick-emitter") {
        this.quickEmitter = event.target.value;
        this.renderLibrary();
      }
      if (event.target.name === "emitter" && this.learning?.mode === "match" && this.learning.results.length) {
        this.renderMatches();
      }
      if (event.target.name === "kind" && event.target.form?.id === "virtual-wizard") {
        this.virtualOptions(event.target.form);
      }
    });
    this.root.addEventListener("submit", (event) => this.submit(event));
    this.root.addEventListener("toggle", (event) => {
      if (!(event.target instanceof HTMLDetailsElement) || !event.target.dataset.group) return;
      const group = event.target.dataset.group;
      if (event.target.open) this.folded.delete(group);
      else this.folded.add(group);
    }, true);
  }

  set hass(value) {
    this.client = value;
    const card = this.q("#live-remote");
    if (card) card.hass = value;
    const language = value.locale?.language || value.language || "en";
    if (this.language !== language) {
      this.language = language;
      this.build();
      if (this.snapshot) this.render();
    }
    this.connect();
  }

  get root() { return this.shadowRoot; }
  q(selector) { return this.root.querySelector(selector); }
  t(key) { return translate(this.language, local(this.language,key) === key ? key : local(this.language,key)); }

  connectedCallback() { this.connect(); }

  disconnectedCallback() {
    this.connectionKey = null;
    this.unsubscribe?.();
    this.unsubscribe = null;
    clearInterval(this.clock);
  }

  async connect() {
    if (!this.isConnected || !this.client || this.connectionKey) return;
    const key = Symbol();
    this.connectionKey = key;
    try {
      const off = await this.client.connection.subscribeMessage(
        () => this.refresh(), { type: domain + "/subscribe" },
      );
      if (this.connectionKey !== key) {
        off();
        return;
      }
      this.unsubscribe = off;
      await this.refresh();
    } catch (error) {
      if (this.connectionKey === key) this.notice(error.message, true);
    }
  }

  button(action, label, id = "", className = "", disabled = false) {
    return `<button type="button" data-action="${action}" data-id="${escape(id)}" class="${className}" ${disabled ? "disabled" : ""}>${escape(this.t(label))}</button>`;
  }

  build() {
    const t = (key) => this.t(key);
    const b = (...args) => this.button(...args);
    this.root.innerHTML = `
      <link rel="stylesheet" href="/ir_studio_v2_assets/panel.css">
      <header class="studio-header"><div class="inner">
        <div class="heading"><h1>IR Studio 2.0</h1><span class="muted" id="broker">${t("loading")}</span></div>
        <nav aria-label="IR Studio">${pages.map((page) => b("page", page, page)).join("")}</nav>
      </div></header>
      <main>
        <p id="notice" role="status" aria-live="polite" hidden></p>
        <section data-page="overview" hidden><div class="overview-grid" id="overview"></div></section>
        <section data-page="devices" hidden>
          <div class="heading"><h2>${t("devices")}</h2>${b("refresh", "refresh")}</div>
          <div class="card" id="devices"></div>
        </section>
        <section data-page="library" hidden>
          <div class="heading"><h2>${t("library")}</h2>
            <div class="actions">${b("new_group", "newGroup", "", "primary")}${b("import", "importFile")}${b("export", "export")}</div>
          </div>
          <div class="fields filters">
            <label>${t("search")}<input id="search" type="search" placeholder="${t("search")}"></label>
            <label>${t("emitter")}<select id="quick-emitter"></select></label>
          </div>
          <div class="stack" id="commands"></div>
        </section>
        <section data-page="catalogs" hidden>
          <div class="heading"><h2>${t("catalogs")}</h2><div class="actions">
            ${b("match", "matchAC", "climate", "primary")}${b("match", "matchGeneral", "general")}${b("import", "importFile")}
          </div></div>
          <form id="catalog-search" class="fields filters">
            <label>${t("catalogSearch")}<input name="query" type="search" maxlength="200" placeholder="${t("catalogSearch")}"></label>
            <label>${t("type")}<select name="kind"><option value="">${t("allTypes")}</option>
              ${catalogKinds.map((kind) => `<option value="${kind}">${t(kind)}</option>`).join("")}
            </select></label>
            <div><button type="submit">${t("searchButton")}</button></div>
          </form>
          <div class="card" id="catalog-results"></div>
          <h3>${t("downloaded")}</h3><div class="card" id="catalogs"></div>
        </section>
        <section data-page="virtual" hidden>
          <div class="heading"><h2>${t("virtual")}</h2>${b("virtual", "create", "", "primary")}</div>
          <div class="card" id="virtual"></div>
        </section>
        <section data-page="settings" hidden>
          <h2>${t("settings")}</h2>
          <div class="card stack">
            <div class="actions"><a href="/config/integrations">${t("setup")}</a>${b("import", "importFile")}${b("export", "export")}</div>
            <div class="actions">${b("backup_export", "backupExport", "", "primary")}${b("backup_restore", "backupRestore")}</div>
            <div id="readd-device" hidden>${b("readd_dialog", "readd")}</div>
          </div>
        </section>
        <input id="file" type="file" multiple accept=".json,.ir,.txt,.hex,.pronto,.b64,.base64,.yaml,.yml,.raw,application/json,text/plain" hidden>
        <input id="backup-file" type="file" accept=".gz,.json,application/gzip,application/json" hidden>
      </main>
      <dialog id="dialog"></dialog>`;
    this.q("#dialog").addEventListener("close", () => this.closeDialog());
  }

  async refresh() {
    if (this.refreshing) {
      this.refreshQueued = true;
      return;
    }
    this.refreshing = true;
    try {
      this.snapshot = await this.client.callWS({ type: domain + "/state" });
      this.render();
    } catch (error) {
      this.notice(error.message, true);
    } finally {
      this.refreshing = false;
      if (this.refreshQueued && this.isConnected) {
        this.refreshQueued = false;
        this.refresh();
      }
    }
  }

  update(selector, html) {
    const node = this.q(selector);
    if (node && node.renderedMarkup !== html) {
      node.innerHTML = html;
      node.renderedMarkup = html;
    }
  }

  visibleDevices() {
    return (this.snapshot?.devices || []).filter(({ present, excluded }) => present && !excluded);
  }

  readdableDevices() {
    return this.snapshot.devices.filter(({ present, excluded }) => present && excluded);
  }

  selectable(capability) {
    return this.visibleDevices().filter((device) => device[capability])
      .sort((a, b) => Number(b.available) - Number(a.available) || a.name.localeCompare(b.name));
  }

  deviceOptions(capability, selected = "") {
    const devices = this.selectable(capability);
    return this.options(devices.map((device) => ({
      id: device.id,
      name: `${device.name} · ${device.network}${device.available ? "" : ` · ${this.t("offline")}`}`,
    })), selected);
  }

  options(items, selected = "") {
    return `<option value="">${this.t("choose")}</option>${items.map(({ id, name }) =>
      `<option value="${escape(id)}"${id === selected ? " selected" : ""}>${escape(name)}</option>`).join("")}`;
  }

  render() {
    if (!this.snapshot) return;
    this.root.querySelectorAll("[data-page]").forEach((view) => { view.hidden = view.dataset.page !== this.page; });
    this.root.querySelectorAll('nav button').forEach((button) => button.setAttribute("aria-pressed", button.dataset.id === this.page));
    const { connected, networks, groups, virtual } = this.snapshot;
    this.q("#broker").textContent =
      `${this.t(connected ? "mqttOnline" : "mqttOffline")} · ${this.t("networks")} ${Object.keys(networks).length}`;
    if (this.page === "overview") {
      this.update("#overview", [["devices", this.visibleDevices().length],
        ["library", groups.length], ["virtual", Object.keys(virtual).length]].map(([key, count]) =>
        `<article class="card metric"><h2>${this.t(key)}</h2><strong>${count}</strong>
          ${this.button("page", "view", key)}</article>`).join(""));
    } else if (this.page === "devices") {
      this.renderDevices();
    } else if (this.page === "library") {
      this.renderLibrary();
    } else if (this.page === "catalogs") {
      this.renderCatalogs();
    } else if (this.page === "virtual") {
      this.renderVirtual();
    } else if (this.page === "settings") {
      this.q("#readd-device").hidden = !this.readdableDevices().length;
    }
    this.tick();
  }

  renderDevices() {
    const devices = this.visibleDevices();
    this.update("#devices", devices.length ? devices.map((device) =>
      `<div class="row"><div><strong>${escape(device.name)}</strong>
        <small>${escape(device.network)} · ${escape(device.model || device.address)}</small>
        <details><summary>${this.t("deviceId")}</summary><code>${device.id}</code></details>
        ${device.last_send ? `<small>${escape(this.t(device.last_send.status))} · ${escape(device.last_send.topic)}
          · ${escape(new Date(device.last_send.timestamp * 1000).toLocaleTimeString(this.language))}
          ${device.last_send.error ? ` · ${escape(this.t(device.last_send.error))}` : ""}</small>` : ""}
        </div><span class="status ${device.available ? "online" : ""}">${this.t(device.available ? "online" : "offline")}</span></div>`
    ).join("") : `<p class="muted">${this.t("noDevices")}</p>`);
  }

  readdDialog() {
    const devices = this.readdableDevices();
    if (!devices.length) return;
    this.showDialog("readd", devices.map((device) =>
      `<div class="row"><div><strong>${escape(device.name)}</strong><small>${escape(device.network)}</small></div>
        ${this.button("readd", "readd", device.id)}</div>`
    ).join(""));
  }

  renderLibrary() {
    if (!this.snapshot) return;
    const select = this.q("#quick-emitter");
    const emitters = this.selectable("send");
    const previous = this.quickEmitter ?? emitters.find((device) => device.available)?.id;
    this.quickEmitter = emitters.some(({ id }) => id === previous) ? previous : "";
    this.update("#quick-emitter", this.deviceOptions("send", this.quickEmitter));
    select.value = this.quickEmitter;
    const canSend = this.selectable("send").some((device) => device.id === previous && device.available);
    const query = this.q("#search").value.trim().toLocaleLowerCase();
    const { groups, commands } = this.snapshot;
    const b = (...args) => this.button(...args);
    const html = [...groups].sort((a, b) => a.name.localeCompare(b.name)).map((group) => {
      const groupCommands = commands.filter((command) => command.group_id === group.id);
      const matches = groupCommands.filter((command) =>
        `${group.name}.${command.name}`.toLocaleLowerCase().includes(query)).sort((a, b) => a.name.localeCompare(b.name));
      if (query && !matches.length && !group.name.toLocaleLowerCase().includes(query)) return "";
      return `<details class="card group" data-group="${group.id}" ${query || !this.folded.has(group.id) ? "open" : ""}>
        <summary><strong>${escape(group.name)}</strong> <small>${groupCommands.length}</small></summary>
        <div class="actions group-actions">
          ${b("learn", "newCommand", group.id, "primary")}${b("edit_group", "edit", group.id)}
          ${b("copy_group", "copy", group.id)}${b("import", "importFile", group.id)}${b("export", "export", group.id)}
          ${b("delete_group", "remove", group.id, "danger")}
        </div>
        ${matches.length ? matches.map(({ id, name }) => `
          <div class="row"><div><strong>${escape(name)}</strong><small>${escape(group.name)}.${escape(name)}</small></div>
            <div class="actions">${b("send", "send", id, "", !canSend)}${b("edit", "edit", id)}
              ${b("copy_command", "copy", id)}${b("relearn", "relearn", id)}${b("delete", "remove", id, "danger")}</div></div>`
        ).join("") : `<p class="muted">${this.t(query ? "noMatch" : "empty")}</p>`}
      </details>`;
    }).join("");
    this.update("#commands", html || `<p class="muted">${this.t(query ? "noMatch" : "noGroups")}</p>`);
  }

  renderCatalogs() {
    const b = (...args) => this.button(...args);
    const result = this.catalogResults;
    if (result) {
      this.update("#catalog-results", result.profiles.map((profile) => `
        <div class="row"><div><strong>${escape(profile.brand)} · ${escape(profile.models.join(", "))}</strong>
        <small>${this.t(profile.kind)} · ${escape(profile.remote || profile.source)} · ${escape(profile.id)}</small></div>
        ${b("profile", "openProfile", profile.id)}</div>`).join("") +
        (result.total ? `<div class="actions pager">
          ${b("catalog_prev", "previous", "", "", this.catalogOffset === 0)}
          <small>${this.catalogOffset + 1}–${Math.min(result.total, this.catalogOffset + 35)} / ${result.total}</small>
          ${b("catalog_next", "next", "", "", this.catalogOffset + 35 >= result.total)}</div>` :
          `<p class="muted">${this.t("noProfiles")}</p>`));
    } else {
      this.update("#catalog-results", `<p class="muted">${this.t("searchHelp")}</p>`);
    }
    this.update("#catalogs", this.snapshot.catalogs.map(({ id, name, source, swings }) =>
      `<div class="row"><div><strong>${escape(name)}</strong>
      ${swings.length ? `<small>${escape(swings.join(", "))}</small>` : ""}</div><div class="actions">
      ${source ? b("catalog_update", "updateProfile", source) : ""}
      ${id === "smartir-1000" ? `<small>${this.t("builtIn")}</small>` : b("delete_catalog", "remove", id, "danger")}
      </div></div>`).join(""));
  }

  renderVirtual() {
    const devices = new Map(this.visibleDevices().map((device) => [device.id, device]));
    this.update("#virtual", Object.entries(this.snapshot.virtual).map(([id, item]) => {
      const device = devices.get(item.device);
      return `<div class="row"><div><strong>${escape(item.name)}</strong>
      <small>${this.t(item.kind)} · ${escape(device ? `${device.name} · ${device.network}` : this.t("offline"))}</small></div>
      ${item.kind === "thermal" ? this.button("calibrate","calibrate",id) : ""}
      ${item.kind === "button" ? "" : this.button("open_remote","remoteTitle",id)}
      ${this.button("virtual", "edit", id)}</div>`;
    }).join("") || `<p class="muted">${this.t("noneVirtual")}</p>`);
  }

  thermalFields(item={}) {
    const sensors = Object.entries(this.client.states)
      .filter(([id,state])=>id.startsWith("sensor.") && ["°C","°F","K"].includes(state.attributes.unit_of_measurement))
      .map(([id,state])=>({id,name:(state.attributes.friendly_name || id)+" · "+id}));
    if(item.sensor&&!sensors.some(s=>s.id===item.sensor))sensors.push({id:item.sensor,name:item.sensor});
    return `<div data-thermal hidden class="stack">
      <label>${this.t("roomSensor")}<select name="sensor">${this.options(sensors,item.sensor)}</select></label>
      <label><input type="checkbox" name="homekit_modes" ${item.homekit_modes?"checked":""}> ${this.t("enhancedModes")}</label>
      <small>${this.t("enhancedHint")}</small>
      <label><input type="checkbox" name="heat_step" ${item.heat_step?"checked":""}> ${this.t("heatStep")}</label>
      <small>${this.t("thermalHint")}</small></div>`;
  }

  calibration(id) {
    const record=this.snapshot.virtual[id];
    const state=Object.values(this.client.states).find(s=>s.attributes.ir_studio_id===id);
    const a=state?.attributes||{};
    const field=(name,key,values,value,required=false)=>`<label>${this.t(key)}<select name="${name}" ${required?"required":""}>
      ${this.options(values.map(([id,k])=>({id,name:this.t(k)})),value)}</select></label>`;
    const temp=a.temperature==null?"":Math.round(this.client.config.unit_system.temperature==="°F"?(a.temperature-32)*5/9:a.temperature);
    this.showDialog("calibrate",`<form class="stack" id="calibration" data-id="${id}">
      <small>${this.t("observed")}</small>
      ${field("mode","observedMode",[["off","off"],[record.homekit_modes?"cool":"fan_only","cool"],["heat","heat"],...(record.homekit_modes&&record.actions.auto?[["auto","auto"]]:[])],state?.state,true)}
      <label>${this.t("observedTemp")}<input name="temperature" type="number" min="1" max="37" step="1" value="${temp}"></label>
      ${field("speed","observedFan",Array.from({length:10},(_,i)=>[String(i+1),String(i+1)]).concat(record.actions.auto?[["auto","auto"]]:[]),a.estimated_fan_level?String(a.estimated_fan_level):a.fan_mode)}
      ${record.actions.oscillate_toggle?field("swing","oscillate_toggle",[["on","on"],["off","off"]],a.swing_mode):""}
      ${record.actions.night_toggle?field("night","night_toggle",[["sleep","on"],["none","off"]],a.preset_mode):""}
      <button class="primary" type="submit">${this.t("calibrate")}</button></form>`);
  }

  openRemote(id) {
    const entity = Object.keys(this.client.states).find(key => this.client.states[key].attributes.ir_studio_id === id);
    if (!entity) return this.notice("device_unavailable",true);
    this.showDialog("remoteTitle", `<ir-studio-remote id="live-remote"></ir-studio-remote>
      <textarea readonly rows="2"></textarea>
      <div class="actions">${this.button("copy_card","copyCard")}${this.button("add_card","addCard")}</div>`);
    const card=this.q("#live-remote");
    card.setConfig({entity});
    card.hass=this.client;
    this.q("#dialog textarea").value="type: custom:ir-studio-remote\nentity: "+entity;
  }

  async dashboard() {
    const entity=this.q("#live-remote").config.entity;
    try {
      const boards=await this.client.callWS({type:"lovelace/dashboards/list"});
      const targets=[{url_path:null,title:"Lovelace"},...boards.filter(b=>b.mode==="storage")];
      const node=this.q("#dialog");
      const select=document.createElement("select");
      for (const board of targets) {
        let config;
        try { config=await this.client.callWS({type:"lovelace/config",url_path:board.url_path}); }
        catch { continue; }
        for (const [index,view] of (config.views||[]).entries()) {
          if (view.panel || view.type==="panel" || !(Array.isArray(view.cards)||view.type==="sections")) continue;
          const option=new Option(board.title+" · "+(view.title||index+1),String(index));
          option.board=board;option.snapshot=JSON.stringify(config);
          select.add(option);
        }
      }
      if(!select.length) return this.notice("manualCard",true);
      const save=document.createElement("button");
      save.type="button";save.textContent=this.t("saveChanges");
      save.onclick=async()=>{
        save.disabled=true;
        try {
          const opt=select.selectedOptions[0],url_path=opt.board.url_path;
          const config=await this.client.callWS({type:"lovelace/config",url_path});
          if(JSON.stringify(config)!==opt.snapshot)return this.notice("backup_preview_changed",true);
          const view=config.views[Number(opt.value)], card={type:"custom:ir-studio-remote",entity};
          if(view.type==="sections")(view.sections ||= []).push({type:"grid",cards:[card]});
          else view.cards.push(card);
          await this.client.callWS({type:"lovelace/config/save",url_path,config});
          this.notice("notice");
        } catch(error){this.notice(error.message,true)}
      };
      node.querySelector('[data-action="add_card"]').remove();
      node.append(select,save);
    }catch(error){this.notice(error.message,true)}
  }

  async searchCatalog(offset, filter) {
    if (filter) this.catalogFilter = filter;
    const result = await this.mutate("catalog_search", { ...this.catalogFilter, offset }, false);
    if (!result) return;
    this.catalogOffset = offset;
    this.catalogResults = result;
    this.renderCatalogs();
  }

  showDialog(title, body) {
    const node = this.q("#dialog");
    node.innerHTML = `<div class="heading dialog-heading"><h2>${escape(this.t(title))}</h2>${this.button("close_dialog", "cancel")}</div>
       <p class="dialog-notice" role="status" hidden></p>${body}`;
    if (!node.open) node.showModal();
  }

  closeDialog() {
    this.batch = null;
    clearInterval(this.clock);
    this.q("#dialog")?.querySelectorAll("ir-studio-remote").forEach(card=>card.remove());
    const session = this.learning;
    this.learning = null;
    if (session?.token && session.learner) {
      const record = this.snapshot?.devices.find(({ id }) => id === session.learner);
      if (record?.capture === session.token && record.learning) {
        this.client.callWS({ type: domain + "/mutate", action: "cancel_learning",
          data: { device: session.learner, capture: session.token } }).catch(() => {});
      }
    }
  }

  editDialog(action, id) {
    const isGroup = action.includes("group");
    const item = (isGroup ? this.snapshot.groups : this.snapshot.commands).find((row) => row.id === id);
    const name = action.startsWith("copy") ? `${item.name} ${this.t("copySuffix")}`.slice(0, 100) : item?.name || "";
    const title = { new_group: "newGroup", edit_group: "editGroup", copy_group: "copyGroup",
      edit: "editCommand", copy_command: "copyCommand" }[action];
    this.showDialog(title, `<form id="edit-form" data-operation="${action}" data-id="${escape(id)}">
      <label>${this.t("name")}<input name="name" required maxlength="100" value="${escape(name)}"></label>
      ${!isGroup ? `<label>${this.t("group")}<select name="group" required>${this.options(this.snapshot.groups, item.group_id)}</select></label>` : ""}
      <div><button class="primary">${this.t("saveChanges")}</button></div>
    </form>`);
  }

  learnDialog(mode, id) {
    const isMatch = mode === "match";
    const old = mode === "relearn" ? this.snapshot.commands.find((item) => item.id === id) : null;
    this.learning = { mode, group: old?.group_id || id, command: old?.id,
      climate: id === "climate", captures: [], results: [], tested: new Map(), token: null };
    const group = this.snapshot.groups.find((item) => item.id === this.learning.group);
    const emitter = this.selectable("send").find((device) => device.available)?.id || "";
    this.showDialog(isMatch ? (id === "climate" ? "matchAC" : "matchGeneral") : (old ? "relearn" : "learn"),
      `<form id="learn-form">
        ${group ? `<p class="muted">${escape(group.name)}</p>` : ""}
        ${isMatch ? `<p>${this.t(id === "climate" ? "matchACHint" : "matchGeneralHint")}</p>` :
          `<label>${this.t("functionName")}<input name="name" required maxlength="100" value="${escape(old?.name || "")}" ${old ? "readonly" : ""}></label>`}
        <div class="fields"><label>${this.t("learner")}<select name="learner" required>${this.deviceOptions("learn")}</select></label>
        <label>${this.t("testEmitter")}<select name="emitter">${this.deviceOptions("send", emitter)}</select></label></div>
        <p id="capture-status" role="status">${this.t("learningReady")}</p>
        <div class="actions">${this.button("start_learning", "start", "", "primary")}${this.button("stop_learning", "stopLearning")}
        ${this.button(isMatch ? "collect" : "test_capture", isMatch ? "addCapture" : "test")}
        ${isMatch ? this.button("find_matches", "findMatches") : `<button class="primary" id="save-capture">${this.t("save")}</button>`}</div>
      </form>${isMatch ? '<div id="matches"></div>' : ""}`);
    clearInterval(this.clock);
    this.clock = setInterval(() => this.tick(), 500);
    this.tick();
  }

  tick() {
    const session = this.learning;
    const form = this.q("#learn-form");
    if (!session || !form) return;
    const record = this.snapshot?.devices.find(({ id, capture }) => id === session.learner && capture === session.token);
    const active = record?.learning;
    const received = record?.learned;
    const seconds = Math.max(0, Math.ceil((record?.deadline || 0) - Date.now() / 1000));
    this.q("#capture-status").textContent = active ? `${this.t("waiting")} ${seconds} s`
      : received ? this.t("learned") : record?.timed_out ? this.t("timedOut") : this.t("learningReady");
    if (session.mode === "match") {
      this.q("#capture-status").textContent += ` · ${this.t("captured")} ${session.captures.length}/5`;
      this.q('[data-action="collect"]').disabled = !received || session.captures.length >= 5 || session.collected === session.token;
      this.q('[data-action="find_matches"]').disabled = session.captures.length === 0;
    } else {
      this.q('[data-action="test_capture"]').disabled = !received;
      this.q("#save-capture").disabled = !received;
    }
    this.q('[data-action="start_learning"]').disabled = Boolean(active);
    this.q('[data-action="stop_learning"]').disabled = !active;
    form.elements.learner.disabled = Boolean(active);
  }

  captureData() {
    return { device: this.learning.learner, capture: this.learning.token };
  }

  async startLearning() {
    const form = this.q("#learn-form");
    if (!form.elements.learner.reportValidity() || (form.elements.name && !form.elements.name.reportValidity())) return;
    const learner = form.elements.learner.value;
    const capture = await this.mutate("learn", { device: learner });
    if (capture && this.learning) {
      this.learning.learner = learner;
      this.learning.token = capture;
      this.tick();
    }
  }

  async findMatches() {
    const session = this.learning;
    if (!session?.captures.length) return;
    this.update("#matches", `<p class="muted" role="status">${this.t("matchChecking")}</p>`);
    const result = await this.mutate("catalog_match", { captures: session.captures, climate: session.climate, detailed: true }, false);
    if (result && this.learning === session) {
      session.matchStatus = result.status;
      session.results = result.matches;
      this.renderMatches();
    }
  }

  renderMatches() {
    const { results, tested, climate, matchStatus } = this.learning;
    const message = matchStatus && matchStatus !== "match_found" ? `<p role="status">${this.t(matchStatus)}</p>` : "";
    const selected = this.q("#learn-form").elements.emitter.value;
    this.update("#matches", message + results.map((item) => `<div class="row"><div>
      <strong>${escape(item.brand)} · ${escape(item.models.join(", "))}</strong>
      <small>${escape(item.remote || item.id)}</small>
      <small>${item.matches.map((match) => `${escape(match.command)} · ${Math.round(match.score * 100)}%`).join(" / ")}</small>
      </div><div class="actions">${this.button("test_match", "test", item.id)}
      ${this.button("use_match", climate ? "confirmCreate" : "confirmImport", item.id, "primary", !selected || tested.get(item.id) !== selected)}</div></div>`
    ).join(""));
  }

  profileDialog(id) {
    const item = this.catalogResults?.profiles.find((profile) => profile.id === id);
    if (!item) return;
    this.showDialog("profileDetails", `<p><strong>${escape(item.brand)} · ${escape(item.models.join(", "))}</strong></p>
      <p class="muted">${escape(item.remote || item.id)} · ${this.t(item.kind)}</p>
      <label>${this.t("testEmitter")}<select id="profile-emitter">${this.deviceOptions("send")}</select></label>
      <div class="actions group-actions">
        ${this.button("test_profile", item.kind === "climate" ? "testPowerOff" : "test", item.id)}
        ${this.button("install_profile", item.kind === "climate" ? "downloadProfile" : "importProfile", item.id, "primary")}
      </div>`);
  }

  virtualDialog(id, selectedCatalog = "", selectedEmitter = "") {
    const item = this.snapshot.virtual[id];
    const kind = item?.kind || "climate";
    this.virtualEdit = { id, record: item || { kind, catalog: selectedCatalog, device: selectedEmitter }, stage: 1 };
    this.showDialog(id ? "editVirtual" : "create", `<form id="virtual-wizard">
       <div id="virtual-identity" class="fields">
         <label>${this.t("name")}<input name="name" value="${escape(item?.name || "")}" maxlength="100" required></label>
         <label>${this.t("type")}<select name="kind" ${id ? "disabled" : ""}>${this.options(kinds.map((value) =>
            ({ id: value, name: this.t(value) })), kind)}</select></label>
         <label>${this.t("emitter")}<select name="device" required>${this.deviceOptions("send", item?.device || selectedEmitter)}</select></label>
         ${this.thermalFields(item||{})}
         <label id="virtual-group">${this.t("group")}<select name="group">${this.options(this.snapshot.groups, item?.group)}</select></label>
         <label id="virtual-catalog">${this.t("profile")}<select name="catalog">${this.options(this.snapshot.catalogs, item?.catalog || selectedCatalog)}</select></label>
         <label id="virtual-subtype">${this.t("subtype")}<select name="subtype"></select></label>
       </div>
       <div id="virtual-mapping" hidden></div>
       <div class="actions wizard-footer">
         ${this.button("virtual_back", "back")}
         <button type="submit" class="primary" id="virtual-submit">${this.t("next")}</button>
       </div>
    </form>`);
    this.q('[data-action="virtual_back"]').hidden = true;
    this.virtualOptions(this.q("#virtual-wizard"));
  }

  virtualOptions(form) {
    const kind = form.elements.kind.value;
    const climate = kind === "climate";
    form.querySelector("[data-thermal]").hidden=kind!=="thermal";
    this.q("#virtual-group").hidden = climate;
    this.q("#virtual-catalog").hidden = !climate;
    form.elements.group.disabled = climate;
    form.elements.catalog.disabled = !climate;
    form.elements.catalog.required = climate;
    const subtypes = kind === "cover" ? ["curtain", "blind"]
      : kind === "media_player" ? ["tv", "projector", "speaker", "receiver"] : [];
    this.q("#virtual-subtype").hidden = !subtypes.length;
    form.elements.subtype.disabled = !subtypes.length;
    form.elements.subtype.innerHTML = this.options(subtypes.map((value) => ({ id: value, name: this.t(value) })),
      this.virtualEdit.record.subtype || subtypes[0]);
  }

  mappingRow(action, command, group, fixed) {
    const prioritized = [...this.snapshot.commands].sort((a, b) =>
      Number(b.group_id === group) - Number(a.group_id === group) || a.group.localeCompare(b.group) || a.name.localeCompare(b.name));
    const options = prioritized.map((item) => ({ id: item.id, name: `${item.group}.${item.name}` }));
    return `<div class="row mapping">
      <label>${this.t("functionName")}<input data-mapping-name value="${escape(action)}" maxlength="100" ${fixed ? "readonly" : "required"}></label>
      <label>${this.t("command")}<select data-mapping-command ${required[this.virtualEdit.kind]?.includes(action) ? "required" : ""}>
        ${this.options(options, command)}</select></label>
      ${["button","thermal"].includes(this.virtualEdit.kind)?"":`<label><input type="checkbox" data-expose ${(this.virtualEdit.buttons || Object.keys(this.virtualEdit.record.button_ids||{})).includes(action)?"checked":""}> ${this.t("expose")}</label>`}
      ${this.button("test_mapping", "test")}
      ${fixed ? "" : this.button("remove_mapping", "remove", "", "danger")}
    </div>`;
  }

  virtualStage(form, stage) {
    const edit = this.virtualEdit;
    if (stage === 2) {
      edit.stage = stage;
      edit.kind = form.elements.kind.value;
      edit.group = form.elements.group.value;
      const mapping = this.q("#virtual-mapping");
      if (edit.kind === "climate") {
        mapping.innerHTML = `<p class="muted">${this.t("climateTestHint")}</p>
          <div class="actions">${this.button("test_virtual_climate", "testPowerOff")}</div>`;
      } else mapping.innerHTML = "";
      {
        const codes = Object.assign(Object.create(null),edit.draft || edit.record.actions || {});
        if (!edit.id && edit.group && edit.kind!=="climate" && edit.draftGroup!==edit.group) {
          for(const cmd of this.snapshot.commands.filter(c=>c.group_id===edit.group)){
            let action=guess(cmd.name);
            if(Object.hasOwn(codes,action))action=cmd.name;
            if(Object.hasOwn(codes,action))action="custom:"+cmd.id;
            codes[action]=cmd.id;
          }
        }
        const suggested = standard[edit.kind] || [];
        mapping.innerHTML += `<p class="muted">${this.t("mapHint")}</p>
          <div id="mapping-rows">${suggested.map((name) => this.mappingRow(name, codes[name], edit.group, true)).join("")}
          ${Object.entries(codes).filter(([key]) => !suggested.includes(key)).map(([name, code]) =>
            this.mappingRow(name, code, edit.group, false)).join("")}</div>
          ${this.mappingPresets(edit.kind)}
          ${this.button("preview_remote","previewRemote")}<div data-preview></div>`;
        this.updatePresetField();
      }
    } else {
      edit.draftGroup=edit.group;
      edit.buttons = this.exposed(form);
      edit.draft = this.readMappings(form, false);
      this.q("#virtual-mapping").replaceChildren();
      edit.stage = 1;
    }
    this.q("#virtual-identity").hidden = stage === 2;
    this.q("#virtual-mapping").hidden = stage === 1;
    this.q('[data-action="virtual_back"]').hidden = stage === 1;
    this.q("#virtual-submit").textContent = this.t(stage === 1 ? "next" : (edit.id ? "saveChanges" : "create"));
  }

  mappingPresets(kind) {
    const options = [];
    if (kind === "fan") options.push(["speed", "speedLevel"]);
    if (kind === "light") options.push(["brightness", "brightnessLevel"]);
    if (kind === "media_player") options.push(["source", "mediaInput"]);
    options.push(["button", "nativeButton"], ["custom", "customMapping"]);
    return `<div class="fields mapping-presets">
      <label>${this.t("functionType")}<select id="mapping-preset">
      ${options.map(([key, title]) => `<option value="${key}">${this.t(title)}</option>`).join("")}</select></label>
      <div id="mapping-preset-field"></div>
      <div>${this.button("add_mapping", "addFunction")}</div>
    </div>`;
  }

  updatePresetField() {
    const preset = this.q("#mapping-preset")?.value;
    const target = this.q("#mapping-preset-field");
    if (!target) return;
    const percent = preset === "speed" || preset === "brightness";
    target.innerHTML = preset === "custom" ? "" :
      `<label>${this.t(percent ? "percentLevel" : "name")}<input id="mapping-preset-value" ${percent
        ? 'type="number" min="1" max="100" step="1" value="50"' : 'maxlength="90"'}></label>`;
  }

  addMapping() {
    const preset = this.q("#mapping-preset").value;
    const field = this.q("#mapping-preset-value");
    if (field && (!field.value.trim() || !field.checkValidity())) {
      field.focus();
      this.notice("mappingValueRequired", true);
      return;
    }
    const action = field ? `${preset}:${field.value.trim()}` : "";
    const container = this.q("#mapping-rows");
    if (action && [...container.querySelectorAll("[data-mapping-name]")].some((input) =>
      input.value.toLocaleLowerCase() === action.toLocaleLowerCase())) {
      this.notice("command_exists", true);
      return;
    }
    container.insertAdjacentHTML("beforeend", this.mappingRow(action, "", this.virtualEdit.group, false));
    container.querySelector(".mapping:last-child select").focus();
  }

  readMappings(form, validate) {
    const actions = Object.create(null);
    for (const row of form.querySelectorAll(".mapping")) {
      const name = row.querySelector("[data-mapping-name]").value.trim();
      const command = row.querySelector("[data-mapping-command]").value;
      if (!command) continue;
      if (validate && (!name || Object.hasOwn(actions, name))) {
        this.notice("command_exists", true);
        return null;
      }
      if (name) actions[name] = command;
    }
    return actions;
  }

  exposed(form) {
    return [...form.querySelectorAll("[data-expose]:checked")].map(input=>input.closest(".mapping"))
      .filter(row=>row.querySelector("select").value).map(row=>row.querySelector("[data-mapping-name]").value.trim());
  }

  async saveVirtual(form) {
    if (this.virtualEdit.stage === 1) {
      this.virtualStage(form, 2);
      return;
    }
    const actions = this.readMappings(form, true);
    if (!actions) return;
    const data = toData(form);
    data.kind = this.virtualEdit.kind;
    if(data.kind!=="thermal" || !data.sensor)delete data.sensor;
    for(const key of ["heat_step","homekit_modes"]){
      if(data.kind==="thermal")data[key]=form.elements[key].checked;
      else delete data[key];
    }
    for (const key of ["group", "catalog", "subtype"]) if (!data[key]) delete data[key];
    data.actions = actions;
    data.buttons = data.kind==="button"?Object.keys(actions):this.exposed(form);
    if(Object.keys(this.virtualEdit.record.button_ids||{}).some(key=>!data.buttons.includes(key))){
      if(!confirm(this.t("confirm_remove")))return;
      data.confirm_remove=true;
    }
    if (this.virtualEdit.id) data.id = this.virtualEdit.id;
    if (await this.mutate("create_virtual", data)) {
      this.q("#dialog").close();
      this.page = "virtual";
      this.render();
    }
  }

  async click(event) {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const { action, id } = button.dataset;
    if (action === "page") {
      this.page = id;
      this.render();
      if (id === "catalogs" && !this.catalogResults) await this.searchCatalog(0, {});
      return;
    }
    if (action === "refresh") return this.refresh();
    if (action === "close_dialog") return this.q("#dialog").close();
    if (action === "readd_dialog") return this.readdDialog();
    if (action === "readd") {
      if (await this.mutate("readd", { device: id })) this.q("#dialog").close();
      return;
    }
    if (action === "import") {
      this.importGroup = id;
      return this.q("#file").click();
    }
    if (action === "preview_remote") {
      const form=button.form, fields=form.elements;
      const imported=form.id==="import-preview";
      const device=this.snapshot.virtual[fields.destination?.value]?.device||fields.device.value;
      if(!device)return this.notice("emitter_unavailable",true);
      const actions=imported?Object.fromEntries(this.importRows(form).map(r=>[r.action,r.signal])):this.readMappings(form,true);
      if(!actions)return;
      const card=document.createElement("ir-studio-remote");
      form.querySelector("[data-preview]").replaceChildren(card);
      card.setConfig({entity:"preview"});
      card.hass={language:this.language,states:{preview:{attributes:{friendly_name:this.t("previewRemote"),ir_actions:Object.keys(actions)}}},
        callService:async(_,__,{action:key})=>{
          const result=await this.mutate(imported?"test_import":"send",imported?{device,signal:actions[key]}:{device,command:actions[key]},false);
          if(!result)throw Error();
          this.showSend(result);
        }};
      card.scrollIntoView({block:"nearest"});
      return;
    }
    if (action === "calibrate") return this.calibration(id);
    if (action === "open_remote") return this.openRemote(id);
    if (action === "add_card") return this.dashboard();
    if (action === "copy_card") {
      const field=this.q("#dialog textarea");
      field.select();
      try {await navigator.clipboard.writeText(field.value);this.notice("notice")}
      catch {this.notice("manualCard")}
      return;
    }
    if (action === "try_import") {
      const section=button.closest("[data-file]"),form=button.form;
      const device=this.snapshot.virtual[form.elements.destination.value]?.device||form.elements.device.value;
      if (!device) return this.notice("emitter_unavailable",true);
      return this.mutate("test_import",{device,signal:this.batch[section.dataset.file].rows[button.closest("[data-code]").dataset.code].signal},false).then(result=>{if(result)this.showSend(result)});
    }
    if (action === "export") return this.download(id);
    if (action === "backup_export") return this.exportBackup();
    if (action === "backup_restore") return this.q("#backup-file").click();
    if (action === "backup_apply") return this.applyBackup();
    if (["new_group", "edit_group", "copy_group", "edit", "copy_command"].includes(action)) {
      return this.editDialog(action, id);
    }
    if (["learn", "relearn", "match"].includes(action)) return this.learnDialog(action, id);
    if (action === "start_learning") return this.startLearning();
    if (action === "stop_learning") return this.mutate("cancel_learning", this.captureData());
    if (action === "test_capture") {
      const emitter = this.q("#learn-form").elements.emitter.value;
      return emitter ? this.mutate("test_learned", { ...this.captureData(), emitter }) : this.notice("emitter_unavailable", true);
    }
    if (action === "collect") {
      const session = this.learning;
      const signal = await this.mutate("capture", this.captureData(), false);
      if (signal && this.learning === session) {
        session.captures.push(signal);
        session.collected = session.token;
        session.tested.clear();
        session.results = [];
        session.matchStatus = null;
        this.update("#matches", "");
        this.tick();
      }
      return;
    }
    if (action === "find_matches") return this.findMatches();
    if (action === "test_match") {
      const session = this.learning;
      const device = this.q("#learn-form").elements.emitter.value;
      if (!device) return this.notice("emitter_unavailable", true);
      const item = session.results.find((result) => result.id === id);
      const target = item.matches[0].command;
      if (await this.mutate("catalog_preview", { device, profile: id, action: target })) {
        session.tested.set(id, device);
        this.renderMatches();
      }
      return;
    }
    if (action === "use_match") {
      const session = this.learning;
      const device = this.q("#learn-form").elements.emitter.value;
      if (!device || session.tested.get(id) !== device || !window.confirm(this.t("confirmResponse"))) return;
      const result = await this.mutate("catalog_install", { profile: id });
      if (result?.catalog) {
        this.learning = null;
        return this.virtualDialog("", result.catalog, device);
      }
      if (result?.group) {
        this.q("#dialog").close();
        this.page = "library";
        this.render();
      }
      return;
    }
    if (action === "profile") return this.profileDialog(id);
    if (action === "test_profile") {
      const device = this.q("#profile-emitter").value;
      return device ? this.mutate("catalog_preview", { profile: id, device }) : this.notice("emitter_unavailable", true);
    }
    if (action === "install_profile" || action === "catalog_update") {
      const result = await this.mutate("catalog_install", { profile: id, refresh: action === "catalog_update" });
      if (result && action === "install_profile") this.q("#dialog").close();
      return;
    }
    if (action === "catalog_prev" || action === "catalog_next") {
      return this.searchCatalog(Math.max(0, this.catalogOffset + (action === "catalog_prev" ? -35 : 35)));
    }
    if (action === "virtual") return this.virtualDialog(id);
    if (action === "virtual_back") return this.virtualStage(this.q("#virtual-wizard"), 1);
    if (action === "add_mapping") return this.addMapping();
    if (action === "remove_mapping") {button.form.querySelector("[data-preview]")?.replaceChildren();return button.closest(".mapping").remove();}
    if (action === "test_mapping") {
      const command = button.closest(".mapping").querySelector("[data-mapping-command]").value;
      const device = this.q("#virtual-wizard").elements.device.value;
      return command ? this.mutate("send", { command, device }) : this.notice("command_unavailable", true);
    }
    if (action === "test_virtual_climate") {
      const fields = this.q("#virtual-wizard").elements;
      return this.mutate("catalog_preview", { catalog: fields.catalog.value, device: fields.device.value, action: "off" });
    }
    if (["delete", "delete_group", "delete_catalog"].includes(action) && !window.confirm(this.t("deleteConfirm"))) return;
    const data = { delete: { command: id }, delete_group: { group: id },
      delete_catalog: { catalog: id }, send: { device: this.q("#quick-emitter").value, command: id } }[action];
    if (data) await this.mutate(action, data);
  }

  async submit(event) {
    event.preventDefault();
    const form = event.target;
    const data = toData(form);
    if (form.id === "calibration") {
      for(const key of Object.keys(data))if(!data[key])delete data[key];
      if(data.temperature)data.temperature=Number(data.temperature);
      if(await this.mutate("calibrate",{...data,id:form.dataset.id}))this.q("#dialog").close();
      return;
    }
    if (form.id === "import-preview") return this.confirmImport(form);
    if (form.id === "catalog-search") return this.searchCatalog(0, data);
    if (form.id === "virtual-wizard") return this.saveVirtual(form);
    if (form.id === "learn-form") {
      if (this.learning.mode === "match") return this.findMatches();
      const session = this.learning;
      const next = session.command ? { command: session.command } : { group: session.group, name: data.name };
      if (await this.mutate(session.command ? "relearn" : "save", { ...next, ...this.captureData() })) {
        if (session.command) this.q("#dialog").close();
        else {
          session.token = null;
          form.elements.name.value = "";
          form.elements.name.focus();
          this.tick();
        }
      }
      return;
    }
    const id = form.dataset.id;
    const operation = form.dataset.operation;
    const action = operation === "new_group" ? "edit_group" : operation === "edit" ? "update" : operation;
    if (id) data[operation.includes("group") ? "group" : "command"] = id;
    if (await this.mutate(action, data)) this.q("#dialog").close();
  }

  notice(message, error = false) {
    const global = this.q("#notice");
    const local = this.q("#dialog")?.open ? this.q(".dialog-notice") : null;
    for (const notice of [global, local].filter(Boolean)) {
      notice.hidden = false;
      notice.textContent = this.t(message);
      notice.toggleAttribute("data-error", error);
      if (error && notice === local) notice.scrollIntoView({block:"nearest"});
    }
  }

  showSend(result) {
    this.notice(`${this.t(result.status)} · ${result.name} · ${result.network} · ${result.topic}`);
  }

  async backupRequest(action, file, token) {
    const headers = file ? { "Content-Type": "application/octet-stream", ...(token ? { "X-IR-Studio-Preview": token } : {}) } : {};
    const init = file ? { method: "POST", body: file, headers } : {};
    const path = `/api/${domain}/backup${action ? `?action=${action}` : ""}`;
    const response = this.client.fetchWithAuth
      ? await this.client.fetchWithAuth(path, init)
      : await fetch(path, { ...init, headers: { ...headers,
          Authorization: `Bearer ${this.client.auth.data.access_token}` } });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || "backupInvalid");
    }
    return response;
  }

  async exportBackup() {
    try {
      const response = await this.backupRequest();
      this.saveFile(await response.blob(), "ir-studio-backup.json.gz");
    } catch (error) {
      this.notice(error.message, true);
    }
  }

  async previewBackup(input) {
    const file = input.files[0];
    input.value = "";
    if (!file || this.pending) return;
    this.pending = true;
    try {
      const response = await this.backupRequest("preview", file);
      const report = await response.json();
      this.restoreBackup = { file, token: report.token };
      const counts = Object.entries(report.added).map(([key, count]) =>
        `<li>${escape(this.t(`backup_${key}`))} ${count}</li>`).join("");
      const conflicts = report.conflicts.map(({ kind, id }) =>
        `<li>${escape(this.t(`backup_${kind}`))} · <code>${escape(id)}</code></li>`).join("");
      const missing = report.missing_emitters.map(({ name, emitter }) =>
        `<li>${escape(name)} · <code>${escape(emitter)}</code></li>`).join("");
      this.showDialog("backupPreview", `<p>${this.t("backupMergeHint")}</p><ul>${counts}</ul>
        ${conflicts ? `<h3>${this.t("backupConflicts")} (${report.conflict_count})</h3><ul>${conflicts}</ul>` : ""}
        ${missing ? `<h3>${this.t("backupMissing")}</h3><ul>${missing}</ul>` : ""}
        <div class="actions">${this.button("backup_export", "backupExport")}${this.button("backup_apply", "backupApply", "", "primary", report.conflict_count > 0)}</div>`);
    } catch (error) {
      this.notice(error.message, true);
    } finally {
      this.pending = false;
    }
  }

  async applyBackup() {
    if (this.pending || !this.restoreBackup) return;
    this.pending = true;
    try {
      const { file, token } = this.restoreBackup;
      await this.backupRequest("restore", file, token);
      this.restoreBackup = null;
      this.q("#dialog").close();
      this.notice("backupApplied");
      await this.refresh();
    } catch (error) {
      this.notice(error.message, true);
    } finally {
      this.pending = false;
    }
  }

  saveFile(blob, name) {
    const href = URL.createObjectURL(blob);
    Object.assign(document.createElement("a"), { href, download: name }).click();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  }

  async mutate(action, data, refresh = true) {
    if (this.pending) return null;
    this.pending = true;
    this.setAttribute("aria-busy", "true");
    try {
      const result = await this.client.callWS({ type: domain + "/mutate", action, data });
      if (refresh) {
        if (result?.status === "mqtt_published") this.showSend(result);
        else this.notice("notice");
        await this.refresh();
      }
      return result ?? true;
    } catch (error) {
      this.notice(error.message, true);
      return null;
    } finally {
      this.pending = false;
      this.removeAttribute("aria-busy");
    }
  }

  async upload(input) {
    const files = Array.from(input.files);
    input.value = "";
    if (!files.length) return;
    if (files.reduce((size, file) => size + file.size, 0) > 3500000) return this.notice("import_too_large", true);
    const batch = [];
    const errors = [];
    for (const file of files) {
      try {
        const source = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
        const result = await this.client.callWS({ type: domain + "/mutate", action: "preview_file",
          data: { source, filename: file.name } });
        batch.push({ ...result, source, filename: file.name });
      } catch (error) {
        errors.push(file.name + " · " + this.t(error.message || "invalid_import"));
      }
    }
    if (!batch.length) return this.notice(errors.join(" / "), true);
    const t = key => this.t(key);
    const native = batch.find(file => file.native);
    if (batch.reduce((n,f) => n + f.rows.length, 0) > 1000 && !native) return this.notice("import_too_large", true);
    if (native && batch.length > 1) return this.notice("singleArchive", true);
    this.batch = batch;
    const group = this.snapshot.groups.find(item => item.id === this.importGroup);
    const kind = kinds.includes(batch[0].kind) ? batch[0].kind : "remote";
    const existing = Object.entries(this.snapshot.virtual).map(([id, item]) => ({ id, name: item.name }));
    this.showDialog("importFile", `<form id="import-preview" class="stack">
      ${errors.map(error => `<p data-error>${escape(error)}</p>`).join("")}
      ${native ? "" : `<label>${t("destination")}<select name="destination">
        <option value="library">${t("library")}</option><option value="new">${t("create")}</option>
        ${existing.map(item => `<option value="${item.id}">${escape(item.name)}</option>`).join("")}</select></label>
        <div class="fields" id="import-new" hidden>
        <label>${t("name")}<input name="deviceName" value="${escape(batch[0].group)}" maxlength="100"></label>
        <label>${t("type")}<select name="kind">${this.options(kinds.map(id => ({id,name:t(id)})),kind)}</select></label>
        <label>${t("emitter")}<select name="device">${this.deviceOptions("send")}</select></label>
        ${this.thermalFields()}
        <label id="import-catalog">${t("profile")}<select name="catalog">${this.options(this.snapshot.catalogs)}</select></label></div>
        <small>${t("importHint")}</small>`}
      ${batch.map((file, i) => `<section class="stack" data-file="${i}">
        <strong>${escape(file.filename)} · ${escape(file.format)} · ${file.rows.length} ${t("commandsCount")}</strong>
        ${file.native ? escape(file.catalogs.join(", ")) : `<small>${escape(file.brand || "—")} · ${escape(file.model || "—")} · ${escape(t(file.kind))}</small>
        <label>${t("group")}<input data-group-name maxlength="100" value="${escape(group?.name || file.group)}"></label>`}
        ${file.rows.map((row,j) => row.error ? `<p data-error>${escape(row.name)} · ${escape(t(row.error))}</p>` :
          file.native ? `<small>${escape(row.name)} · ${row.frequency} Hz</small>` :
          `<div class="row" data-code="${j}">
          <label><input type="checkbox" data-include checked> ${row.signal.modulation} Hz</label>
          <label>${t("command")}<input data-name maxlength="100" value="${escape(row.name)}"></label>
          <label>${t("functionName")}<input data-action-name maxlength="100" placeholder="${escape(guess(row.name))}"></label>
          <label data-extra><input type="checkbox" data-expose> ${t("expose")}</label>
          ${this.button("try_import","test")}
          <small data-repeated hidden>${t("batchDuplicate")}</small><label hidden><input type="checkbox" data-overwrite> ${t("overwrite")}</label></div>`).join("")}
      </section>`).join("")}
      ${native?"":this.button("preview_remote","previewRemote")}<div data-preview></div>
      <button class="primary" type="submit">${t("importFile")}</button></form>`);
    const form = this.q("#import-preview");
    if (!native) {
      form.oninput = () => this.importRows(form);
      this.importRows(form);
    }
  }

  importRows(form) {
    const destination = form.elements.destination.value;
    const record = this.snapshot.virtual[destination];
    this.q('[data-action="preview_remote"]').hidden = destination === "library";
    form.querySelector("[data-thermal]").hidden=form.elements.kind.value!=="thermal";
    this.q("#import-new").hidden = destination !== "new";
    this.q("#import-catalog").hidden = form.elements.kind.value !== "climate";
    const rows = [];
    const selected = new Set();
    const mappings = new Set();
    const names = new Set(this.snapshot.commands.map(item => JSON.stringify([item.group, item.name]).toLowerCase()));
    for (const section of form.querySelectorAll("[data-file]")) {
      const file = this.batch[section.dataset.file];
      const group = section.querySelector("[data-group-name]").value.trim();
      for (const div of section.querySelectorAll("[data-code]")) {
        const name = div.querySelector("[data-name]").value.trim();
        const field = div.querySelector("[data-action-name]");
        const suggested=guess(name);
        field.placeholder = !field.value.trim() && mappings.has(suggested.toLowerCase()) ? name : suggested;
        div.querySelector("[data-extra]").hidden = destination==="library" || ["button","thermal"].includes(record?.kind||form.elements.kind.value);
        div.querySelector("button").hidden = destination==="library";
        const action = field.value.trim() || field.placeholder;
        const id = JSON.stringify([group,name]).toLowerCase();
        const overwrite = div.querySelector("[data-overwrite]");
        const alias = action.toLowerCase();
        const repeated = selected.has(id) || (destination !== "library" && mappings.has(alias));
        const conflict = names.has(id) || Object.keys(record?.actions || {}).some(key => key.toLowerCase() === alias);
        div.querySelector("[data-repeated]").hidden = !repeated;
        overwrite.closest("label").hidden = !conflict || repeated;
        const identity = JSON.stringify([destination,id,action]);
        if (overwrite.dataset.identity !== identity) overwrite.checked = false;
        overwrite.dataset.identity = identity;
        if (repeated || !div.querySelector("[data-include]").checked || (conflict && !overwrite.checked)) continue;
        selected.add(id);
        mappings.add(alias);
        rows.push({group,name,action,button:!div.querySelector("[data-extra]").hidden && div.querySelector("[data-expose]").checked,overwrite:conflict,signal:file.rows[div.dataset.code].signal});
      }
    }
    return rows;
  }

  async confirmImport(form) {
    const file = this.batch[0];
    let result;
    if (file.native) {
      result = await this.mutate("import", {source:file.source, ...(this.importGroup ? {group:this.importGroup} : {})});
    } else {
      const rows = this.importRows(form);
      if (!rows.length) return this.notice("noSelection",true);
      const fields = form.elements;
      const destination = fields.destination.value;
      const data = {revision:file.revision,rows};
      if (destination === "new") {
        if (!fields.device.value) return this.notice("emitter_unavailable",true);
        data.target = {name:fields.deviceName.value,kind:fields.kind.value,device:fields.device.value};
        if(fields.kind.value==="thermal"){
          if(fields.sensor.value)data.target.sensor=fields.sensor.value;
          data.target.heat_step=fields.heat_step.checked;
          data.target.homekit_modes=fields.homekit_modes.checked;
        }
        if (fields.kind.value === "climate") data.target.catalog = fields.catalog.value;
      } else if (destination !== "library") data.existing = destination;
      result = await this.mutate("commit_import",data);
    }
    if (result) {
      this.q("#dialog").close();
      this.page = result.catalogs && !result.commands ? "catalogs" : "library";
      this.q("#search").value = "";
      this.render();
      this.notice(this.t("importedCount") + " " + result.commands);
    }
  }

  async download(group) {
    try {
      const data = await this.client.callWS({ type: domain + "/export", ...(group ? { group } : {}) });
      const name = group ? this.snapshot.groups.find((item) => item.id === group)?.name : "ir-studio-v2-library";
      this.saveFile(new Blob([JSON.stringify(data)], { type: "application/json" }), `${name || "ir-studio-v2"}.json`);
    } catch (error) {
      this.notice(error.message, true);
    }
  }
}

customElements.define("ir-studio-v2-panel", IRStudioPanel);
