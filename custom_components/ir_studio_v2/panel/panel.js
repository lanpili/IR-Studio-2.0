import { translate } from "./i18n.js";

const domain = "ir_studio_v2";
const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (character) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[character]);

class IRStudioPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.snapshot = null;
    this.selected = "";
    this.pending = false;
    this.root.addEventListener("click", (event) => this.click(event));
    this.root.addEventListener("input", (event) => {
      if (event.target.id === "search") this.renderCommands();
    });
    this.root.addEventListener("change", (event) => {
      if (event.target.id === "file") this.upload(event.target);
      if (event.target.name === "kind" && this.snapshot) this.renderVirtual();
    });
    this.root.addEventListener("submit", (event) => this.submit(event));
  }

  set hass(value) {
    this.client = value;
    const language = value.locale?.language || value.language || "en";
    if (this.language !== language) {
      this.language = language;
      this.build();
      if (this.snapshot) this.render();
    }
    this.connect();
  }

  connectedCallback() { this.connect(); }

  disconnectedCallback() {
    this.connectionKey = null;
    this.unsubscribe?.();
    this.unsubscribe = null;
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

  t(key) { return translate(this.language, key); }
  get root() { return this.shadowRoot; }
  get device() { return this.snapshot?.devices.find(({ id }) => id === this.selected); }
  get canSend() { return this.device?.available && this.device.send && !this.device.excluded; }

  build() {
    const t = (key) => this.t(key);
    this.root.innerHTML = `
      <link rel="stylesheet" href="/ir_studio_v2_assets/panel.css">
      <header><h1>IR Studio 2.0</h1></header>
      <main>
        <div class="bar">
          <span id="broker" class="muted">${t("loading")}</span>
          <div class="actions"><a href="/config/integrations">${t("setup")}</a>
            <button data-action="refresh">${t("refresh")}</button></div>
        </div>
        <p id="notice" role="status" aria-live="polite"></p>
        <div class="grid">
          <div class="stack">
            <section class="card">
              <h2>${t("devices")}</h2><div id="devices"></div>
              <p class="muted">${t("manageHint")}</p>
              <details id="device-identity" hidden>
                <summary>${t("deviceId")}</summary><code></code>
              </details>
              <div id="learning" hidden>
                <p id="learn-status" role="status"></p>
                <div class="actions">
                  <button data-action="learn" class="primary">${t("learn")}</button>
                  <button data-action="cancel_learning">${t("cancel")}</button>
                </div>
                <form id="save-form" hidden>
                  <div class="fields">
                    <label>${t("name")}<input name="name" maxlength="100" required></label>
                    <label>${t("group")}<input name="group" maxlength="100" required value="${t("defaultGroup")}"></label>
                  </div>
                  <div><button class="primary">${t("save")}</button></div>
                </form>
              </div>
            </section>
            <section class="card">
              <h2>${t("catalogs")}</h2><div id="catalogs"></div>
            </section>
          </div>
          <div class="stack">
            <section class="card">
              <div class="heading">
                <h2>${t("library")}</h2>
                <div class="actions">
                  <button data-action="import">${t("import")}</button>
                  <button data-action="export">${t("export")}</button>
                  <input id="file" type="file" accept=".json,application/json" hidden>
                </div>
              </div>
              <p class="muted"><small>${t("importHint")}</small></p>
              <input id="search" type="search" aria-label="${t("search")}" placeholder="${t("search")}">
              <p id="selected" class="muted"></p><div id="commands"></div>
            </section>
            <section class="card">
              <h2>${t("virtual")}</h2>
              <div id="virtual"></div>
              <form id="virtual-form">
                <div class="fields">
                  <label>${t("name")}<input name="name" maxlength="100" required></label>
                  <label>${t("type")}<select name="kind">
                    <option value="climate">${t("climate")}</option><option value="cover">${t("cover")}</option>
                  </select></label>
                </div>
                <div id="climate-fields"><label>${t("profile")}<select name="catalog"></select></label></div>
                <div id="cover-fields" class="fields">
                  <label>${t("open")}<select name="open"></select></label>
                  <label>${t("close")}<select name="close"></select></label>
                  <label>${t("stop")}<select name="stop"></select></label>
                </div>
                <div><button class="primary" id="create">${t("create")}</button></div>
              </form>
            </section>
          </div>
        </div>
      </main>
      <dialog id="edit-dialog">
        <form id="edit-form">
          <label>${t("name")}<input required maxlength="100" name="name"></label>
          <label>${t("group")}<input required maxlength="100" name="group"></label>
          <div class="actions"><button class="primary">${t("save")}</button><button type="button" data-action="close_dialog">${t("cancel")}</button></div>
        </form>
      </dialog>`;
  }

  async refresh() {
    if (this.refreshing) {
      this.refreshQueued = true;
      return;
    }
    this.refreshing = true;
    try {
      this.snapshot = await this.client.callWS({ type: domain + "/state" });
      const active = this.snapshot.devices.filter(({ excluded }) => !excluded);
      if (!active.some(({ id }) => id === this.selected)) {
        this.selected = (active.find(({ available, send }) => available && send) || active[0])?.id || "";
      }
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
    const node = this.root.querySelector(selector);
    if (node.renderedMarkup !== html) {
      node.innerHTML = html;
      node.renderedMarkup = html;
    }
  }

  render() {
    if (!this.snapshot) return;
    const { devices, connected, networks, catalogs } = this.snapshot;
    const t = (key) => this.t(key);
    const selected = this.device;
    this.root.querySelector("#broker").textContent =
      `${t(connected ? "mqttOnline" : "mqttOffline")} · ${t("networks")} ${Object.keys(networks).length}`;
    this.update("#devices", devices.length ? devices.map((device) => {
      const title = `<strong>${escape(device.name)}</strong>
        <small>${escape(device.network)} · ${escape(device.model || device.address)}</small>`;
      if (device.excluded) {
        return `<div class="row"><div>${title}<small>${t("removed")}</small></div>
          <button data-action="readd" data-id="${device.id}" ${device.present ? "" : "disabled"}>${t("readd")}</button></div>`;
      }
      return `<button class="device" data-action="select" data-id="${device.id}" aria-pressed="${device.id === this.selected}">
        ${title}<small class="status ${device.available ? "online" : ""}">${t(device.available ? "online" : "offline")}</small></button>`;
    }).join("") : `<p class="muted">${t("noDevices")}</p>`);
    const identity = this.root.querySelector("#device-identity");
    identity.hidden = !selected;
    identity.querySelector("code").textContent = selected?.id || "";
    this.root.querySelector("#learning").hidden = !selected?.learn;
    this.root.querySelector("#learn-status").textContent = selected?.learning ? t("waiting")
      : selected?.learned ? t("learned") : selected?.timed_out ? t("timedOut") : "";
    this.root.querySelector('[data-action="learn"]').disabled = !selected?.available || selected.learning;
    this.root.querySelector('[data-action="cancel_learning"]').hidden = !selected?.learning;
    this.root.querySelector("#save-form").hidden = !selected?.learned || !selected.available;
    this.root.querySelector("#selected").textContent = this.canSend
      ? `${t("selected")} · ${selected.name}` : t("unavailable");
    this.update("#catalogs", catalogs.map(({ id, name }) =>
      `<div class="row"><div>${escape(name)}</div>${id === "smartir-1000"
        ? `<small>${t("builtIn")}</small>`
        : `<button data-action="delete_catalog" data-id="${id}" class="danger">${t("remove")}</button>`}</div>`).join(""));
    this.renderCommands();
    this.renderVirtual();
  }

  renderCommands() {
    if (!this.snapshot) return;
    const commands = this.snapshot.commands;
    const filter = this.root.querySelector("#search").value.trim().toLocaleLowerCase();
    const matches = commands.filter(({ name, group }) => `${name} ${group}`.toLocaleLowerCase().includes(filter))
      .sort((a, b) => a.group.localeCompare(b.group) || a.name.localeCompare(b.name));
    this.update("#commands", matches.length ? matches.map(({ id, name, group }) =>
      `<div class="row"><div><strong>${escape(name)}</strong><br><small>${escape(group)}</small></div>
        <div class="actions">
          <button data-action="send" data-id="${id}" ${this.canSend ? "" : "disabled"}>${this.t("send")}</button>
          <button data-action="edit" data-id="${id}">${this.t("edit")}</button>
          <button class="danger" data-action="delete" data-id="${id}">${this.t("remove")}</button>
        </div></div>`).join("") : `<p class="muted">${this.t(filter ? "noMatch" : "empty")}</p>`);
  }

  renderVirtual() {
    const { virtual, catalogs, commands } = this.snapshot;
    const items = Object.values(virtual);
    this.update("#virtual", items.length ? items.map(({ name, kind }) =>
      `<div class="row"><div>${escape(name)} <small>${this.t(kind)}</small></div></div>`).join("")
      : `<p class="muted">${this.t("noneVirtual")}</p>`);
    const options = (selector, values) => {
      const control = this.root.querySelector(selector);
      const previous = control.value;
      this.update(selector, `<option value="">${this.t("choose")}</option>` + values.map(({ id, name, group }) =>
        `<option value="${id}">${escape(group ? `${group} / ${name}` : name)}</option>`).join(""));
      if (values.some(({ id }) => id === previous)) control.value = previous;
    };
    options('[name="catalog"]', catalogs);
    for (const action of ["open", "close", "stop"]) options(`[name="${action}"]`, commands);
    const climate = this.root.querySelector('[name="kind"]').value === "climate";
    this.root.querySelector("#climate-fields").hidden = !climate;
    this.root.querySelector("#cover-fields").hidden = climate;
    for (const field of ["catalog", "open", "close", "stop"]) {
      const control = this.root.querySelector(`[name="${field}"]`);
      control.disabled = field === "catalog" ? !climate : climate;
      control.required = field !== "stop" && !control.disabled;
    }
    this.root.querySelector("#create").disabled = !this.canSend;
  }

  click(event) {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const { action, id } = button.dataset;
    if (action === "refresh") return this.refresh();
    if (action === "select") {
      this.selected = id;
      this.root.querySelector("#save-form").reset();
      return this.render();
    }
    if (action === "import") return this.root.querySelector("#file").click();
    if (action === "export") return this.download();
    if (action === "close_dialog") return this.root.querySelector("#edit-dialog").close();
    if (action === "edit") {
      const item = this.snapshot.commands.find((command) => command.id === id);
      if (!item) return;
      const form = this.root.querySelector("#edit-form");
      form.dataset.id = id;
      form.elements.name.value = item.name;
      form.elements.group.value = item.group;
      return this.root.querySelector("#edit-dialog").showModal();
    }
    if (["delete", "delete_catalog"].includes(action) && !window.confirm(this.t("deleteConfirm"))) return;
    const data = {
      learn: { device: this.selected }, cancel_learning: { device: this.selected },
      readd: { device: id }, send: { device: this.selected, command: id },
      delete: { command: id }, delete_catalog: { catalog: id },
    }[action];
    if (data) this.mutate(action, data);
  }

  async submit(event) {
    event.preventDefault();
    const form = event.target;
    const data = Object.fromEntries(new FormData(form));
    if (form.id === "edit-form") {
      if (await this.mutate("update", { ...data, command: form.dataset.id })) this.root.querySelector("#edit-dialog").close();
      return;
    }
    data.device = this.selected;
    if (!data.stop) delete data.stop;
    if (await this.mutate(form.id === "save-form" ? "save" : "create_virtual", data)) {
      form.elements.name.value = "";
    }
  }

  notice(message, error = false) {
    const notice = this.root.querySelector("#notice");
    notice.textContent = this.t(message);
    notice.toggleAttribute("data-error", error);
  }

  async mutate(action, data) {
    if (this.pending) return false;
    this.pending = true;
    try {
      await this.client.callWS({ type: domain + "/mutate", action, data });
      this.notice(this.t("notice"));
      await this.refresh();
      return true;
    } catch (error) {
      this.notice(error.message, true);
      return false;
    } finally {
      this.pending = false;
    }
  }

  async upload(input) {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    if (file.size > 2_000_000) return this.notice("import_too_large", true);
    try {
      await this.mutate("import", { source: await file.text() });
    } catch (error) {
      this.notice(error.message, true);
    }
  }

  async download() {
    try {
      const data = await this.client.callWS({ type: domain + "/export" });
      const href = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: "application/json" }));
      Object.assign(document.createElement("a"), { href, download: "ir-studio-v2-library.json" }).click();
      setTimeout(() => URL.revokeObjectURL(href), 1000);
    } catch (error) {
      this.notice(error.message, true);
    }
  }
}

customElements.define("ir-studio-v2-panel", IRStudioPanel);
