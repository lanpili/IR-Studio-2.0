// Shared by the Lovelace card, its editor and the IR Studio wizard.
const labels = {
  enhancedModes:["Enhanced HomeKit modes","增强 HomeKit 兼容模式","增強 HomeKit 相容模式","HomeKit 互換モードを拡張"],
  enhancedHint:["Cool sends fan-only air. Auto uses automatic airflow if mapped. Recalibrate and reload HomeKit Bridge after saving.","制冷仅送风，自动对应自动风量（需映射 Auto）。保存后请重新校准并重新加载 HomeKit Bridge。","製冷僅送風，自動對應自動風量（需映射 Auto）。儲存後請重新校準並重新載入 HomeKit Bridge。","冷房は送風のみ、自動は自動風量です（Auto の設定が必要）。保存後に再校正し HomeKit Bridge を再読み込みしてください。"],
  invalid_mode:["Check the configured modes.","请检查设备模式设置。","請檢查裝置模式設定。","モード設定を確認してください。"],

  thermal: [
    "Hot & cool fan (Climate)",
    "冷暖风扇（Climate）",
    "冷暖風扇（Climate）",
    "冷暖房ファン（Climate）",
  ],
  heat: ["Heat", "暖风", "暖風", "暖房"],
  roomSensor: [
    "Room temperature sensor (optional)",
    "室温传感器（可选）",
    "室溫感測器（選填）",
    "室温センサー（任意）",
  ],
  heatStep: [
    "I verified that Temp + enters heating and raises the setpoint by 1 °C",
    "已确认升温键会进入制热并将设定值提高 1°C",
    "已確認升溫鍵會進入製熱並將設定值提高 1°C",
    "昇温キーで暖房に切り替わり設定温度が1°C上がることを確認済み",
  ],
  calibrate: ["Calibrate", "手动校准", "手動校準", "手動校正"],
  observed: [
    "Enter observed settings. No IR will be sent. Blank means unknown. Recalibrate after restart, offline events or physical remote use.",
    "按实机显示填写，留空表示未知。校准不会发送红外。重启、离线或使用实体遥控器后请重新校准。",
    "請依實機填寫，留空為未知。校準不發送紅外線。重啟、離線或使用實體遙控器後請重新校準。",
    "実機の設定を入力。空欄は不明です。赤外線は送信しません。再起動、切断、実機操作後は再校正してください。",
  ],
  observedMode: ["Current mode", "当前模式", "目前模式", "現在のモード"],
  observedTemp: [
    "Heating setpoint (°C)",
    "制热设定温度（°C）",
    "製熱設定溫度（°C）",
    "暖房設定温度（°C）",
  ],
  observedFan: ["Fan level", "当前风量", "目前風量", "風量"],
  thermal_required: [
    "Map power_toggle, cool, fan_up/down and temperature_up/down.",
    "请映射电源切换、冷风、风速加减和温度加减。",
    "請映射電源切換、冷風、風速加減和溫度加減。",
    "電源、涼風、風量と温度の増減を設定してください。",
  ],
  thermal_single: [
    "Only one climate entity is supported.",
    "冷暖风扇只创建一个温控实体。",
    "冷暖風扇僅建立一個溫控實體。",
    "温度調節エンティティのみ作成できます。",
  ],
  invalid_sensor: [
    "Invalid temperature sensor",
    "室温传感器无效",
    "室溫感測器無效",
    "無効な温度センサー",
  ],
  thermalHint: [
    "After saving, calibrate before using absolute controls. Only map heat to a dedicated heating key.",
    "保存后先校准再设置目标值。heat 只能映射独立暖风键。",
    "儲存後先校準再設定目標值。heat 僅映射獨立暖風鍵。",
    "保存後に校正してください。heat には専用の暖房キーのみを設定してください。",
  ],

  previewRemote: [
    "Preview & test",
    "预览与测试",
    "預覽與測試",
    "プレビューとテスト",
  ],
  manualCard: [
    "Paste the YAML into a manual dashboard card.",
    "请将 YAML 粘贴到仪表盘的手动卡片。",
    "請將 YAML 貼到儀表板手動卡片。",
    "手動カードに YAML を貼り付けてください。",
  ],
  remoteTitle: ["Remote control", "遥控器", "遙控器", "リモコン"],
  expose: ["Create HA button", "创建独立按钮", "建立獨立按鈕", "ボタンを作成"],
  confirm_remove: [
    "Removing selected button entities may break automations. Continue?",
    "将移除不再勾选的按钮实体，相关自动化可能失效。继续？",
    "將移除取消勾選的按鈕，相關自動化可能失效。繼續？",
    "選択解除したボタンを削除すると自動化が動かなくなる場合があります。続行しますか？",
  ],
  addCard: [
    "Add to dashboard",
    "添加到仪表盘",
    "新增至儀表板",
    "ダッシュボードに追加",
  ],
  copyCard: [
    "Copy card YAML",
    "复制卡片 YAML",
    "複製卡片 YAML",
    "カード YAML をコピー",
  ],
  entity: ["Device", "设备", "裝置", "デバイス"],
  icon: ["Icon", "图标", "圖示", "アイコン"],
  title: ["Label", "名称", "名稱", "名前"],
  fail: [
    "Cannot send. Check the device, mapping and permissions.",
    "发送失败，请检查设备、映射和权限。",
    "傳送失敗，請檢查裝置、映射與權限。",
    "送信できません。機器、設定、権限を確認してください。",
  ],
  empty: [
    "No mapped commands",
    "暂无映射指令",
    "尚無映射指令",
    "操作が未設定です",
  ],
  power_toggle: ["Power", "电源", "電源", "電源"],
  fan_up: ["Speed +", "风速＋", "風速＋", "風量＋"],
  fan_down: ["Speed −", "风速－", "風速－", "風量－"],
  temperature_up: ["Temp +", "温度＋", "溫度＋", "温度＋"],
  temperature_down: ["Temp −", "温度－", "溫度－", "温度－"],
  cool: ["Cool", "冷风", "冷風", "涼風"],
  auto: ["Auto", "自动", "自動", "自動"],
  oscillate_toggle: ["Swing", "摆风", "擺風", "首振り"],
  night_toggle: ["Night", "夜间", "夜間", "夜間"],
  info: ["Info", "信息", "資訊", "情報"],
  on: ["On", "开启", "開啟", "オン"],
  off: ["Off", "关闭", "關閉", "オフ"],
  open: ["Open", "打开", "打開", "開く"],
  close: ["Close", "关闭", "關閉", "閉じる"],
  stop: ["Stop", "停止", "停止", "停止"],
  volume_up: ["Volume +", "音量＋", "音量＋", "音量＋"],
  volume_down: ["Volume −", "音量－", "音量－", "音量－"],
  mute: ["Mute", "静音", "靜音", "消音"],
  play: ["Play", "播放", "播放", "再生"],
  pause: ["Pause", "暂停", "暫停", "一時停止"],
};
export function local(lang, key) {
  const i = /^zh-(hant|hk|tw|mo)/i.test(lang)
    ? 2
    : /^zh/i.test(lang)
      ? 1
      : /^ja/i.test(lang)
        ? 3
        : 0;
  return Object.hasOwn(labels, key)
    ? labels[key][i]
    : key.replace(/^button:/, "");
}
const aliases = {
  power_toggle: ["power", "pwr", "on/off", "toggle", "电源", "電源"],
  on: ["poweron"],
  off: ["poweroff"],
  fan_up: [
    "fan+",
    "speed+",
    "speedup",
    "fanspeedup",
    "wind+",
    "风速+",
    "風速+",
  ],
  fan_down: [
    "fan-",
    "speed-",
    "speeddown",
    "fanspeeddown",
    "wind-",
    "风速-",
    "風速-",
  ],
  temperature_up: [
    "heat+",
    "temp+",
    "tempup",
    "temperature+",
    "温度+",
    "溫度+",
  ],
  temperature_down: [
    "heat-",
    "temp-",
    "tempdown",
    "temperature-",
    "温度-",
    "溫度-",
  ],
  oscillate_toggle: ["oscillate", "osc", "swing", "摆风", "擺風"],
  night_toggle: ["night", "sleep", "夜间", "夜間"],
  cool: ["cooling", "冷风", "冷風"],
  auto: ["automatic", "自动", "自動"],
  info: ["display", "information"],
  volume_up: ["vol+", "volume+", "volup"],
  volume_down: ["vol-", "volume-", "voldown"],
  open: ["up", "打开", "打開"],
  close: ["down", "关闭", "關閉"],
  stop: [],
  mute: [],
  play: [],
  pause: [],
};
export function guess(name) {
  const key = name.normalize("NFKC").toLowerCase().replace(/[ _]/g, "");
  return (
    Object.keys(aliases).find(
      (k) => k.replaceAll("_", "") === key || aliases[k].includes(key),
    ) || name
  );
}
const icons = {
  power_toggle: "power",
  fan_up: "fan-plus",
  fan_down: "fan-minus",
  temperature_up: "thermometer-plus",
  temperature_down: "thermometer-minus",
  cool: "snowflake",
  auto: "auto-mode",
  night_toggle: "weather-night",
  info: "information-outline",
  oscillate_toggle: "swap-horizontal",
  on: "power",
  off: "power-off",
  open: "arrow-up",
  close: "arrow-down",
  stop: "stop",
};
const repeatable = new Set([
  "fan_up",
  "fan_down",
  "temperature_up",
  "temperature_down",
  "volume_up",
  "volume_down",
]);
const priority = [
  "power_toggle",
  "cool",
  "auto",
  "fan_down",
  "fan_up",
  "temperature_down",
  "temperature_up",
  "oscillate_toggle",
  "night_toggle",
  "info",
];
const el = (tag, text) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  return node;
};
function rows(cfg, state) {
  const actions = state?.attributes.ir_actions || [];
  const order = [
    ...new Set([
      ...(cfg.buttons || []).map((b) => b.action),
      ...priority,
      ...actions,
    ]),
  ];
  return order
    .filter((k) => actions.includes(k))
    .map((action) => ({
      action,
      ...cfg.buttons?.find((b) => b.action === action),
    }));
}
class Remote extends HTMLElement {
  static getConfigElement() {
    return el("ir-studio-editor");
  }
  static getStubConfig(hass) {
    return {
      entity:
        Object.keys(hass.states).find(
          (id) => hass.states[id].attributes.ir_studio_id,
        ) || "",
    };
  }
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.stop = () => {
      clearTimeout(this.timer);
      this.hold = null;
    };
  }
  connectedCallback() {
    window.addEventListener("blur", this.stop);
    document.addEventListener("visibilitychange", this.stop);
    this.draw();
  }
  disconnectedCallback() {
    this.stop();
    window.removeEventListener("blur", this.stop);
    document.removeEventListener("visibilitychange", this.stop);
  }
  setConfig(config) {
    this.config = config;
    this.signature = null;
    this.draw();
  }
  set hass(value) {
    this.client = value;
    this.draw();
  }
  draw() {
    if (!this.client || !this.config) return;
    const cfg = this.config,
      state = this.client.states[cfg.entity],
      lang = this.client.language;
    const list = rows(cfg, state),
      disabled = !state || state.state === "unavailable";
    const name = state?.attributes.friendly_name || cfg.entity;
    const signature = JSON.stringify([
      list,
      name,
      disabled,
      lang,
      state?.attributes.ir_route,
    ]);
    if (signature === this.signature) return;
    this.stop();
    this.signature = signature;
    const card = el("ha-card"),
      grid = el("div"),
      status = el("small");
    card.append(
      el(
        "style",
        `
      ha-card{display:block;padding:18px;color:var(--primary-text-color)}
      h3{margin:0 0 14px;overflow-wrap:anywhere;font-size:18px}
      div{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(105px,100%),1fr));gap:9px}
      button{background:var(--secondary-background-color);color:inherit;border:1px solid var(--divider-color);border-radius:16px;min-height:66px;font:inherit;touch-action:manipulation;overflow-wrap:anywhere;user-select:none;-webkit-touch-callout:none}
      button:active,button[data-key=power_toggle]{background:var(--primary-color);color:var(--text-primary-color,white)}
      button:disabled{opacity:.45}ha-icon{display:block;margin:0 auto 4px;width:24px}
      small{color:var(--error-color);display:block}`,
      ),
      el("h3", name),
      grid,
      status,
    );
    status.role = "status";
    if (!list.length) grid.textContent = local(lang, "empty");
    for (const b of list) {
      const key = b.action,
        type = guess(key.replace(/^button:/, "")),
        btn = el("button"),
        icon = el("ha-icon");
      icon.icon =
        b.icon ||
        "mdi:" + (Object.hasOwn(icons, type) ? icons[type] : "remote");
      btn.type = "button";
      btn.dataset.key = key;
      btn.disabled = disabled;
      btn.append(icon, b.name || local(lang, type));
      const send = async () => {
        if (this.busy || disabled || !this.isConnected) return;
        this.busy = true;
        status.textContent = "";
        try {
          await this.client.callService("ir_studio_v2", "send_action", {
            entity_id: cfg.entity,
            action: key,
          });
        } catch {
          this.stop();
          status.textContent = local(lang, "fail");
        } finally {
          this.busy = false;
        }
      };
      btn.onclick = send;
      if (repeatable.has(type)) {
        let repeated = false;
        btn.onclick = (e) => {
          if (!e.detail || !repeated) send();
        };
        btn.oncontextmenu = (e) => e.preventDefault();
        btn.onpointerdown = (e) => {
          if (!e.isPrimary || e.button !== 0) return;
          this.stop();
          repeated = false;
          btn.setPointerCapture(e.pointerId);
          const hold = (this.hold = { count: 0 });
          const next = async () => {
            if (this.hold !== hold) return;
            if (!this.isConnected || document.hidden) return this.stop();
            repeated = true;
            await send();
            if (this.hold === hold && ++hold.count < 12)
              this.timer = setTimeout(next, 400);
          };
          this.timer = setTimeout(next, 550);
        };
        btn.onpointermove = (e) => {
          const r = btn.getBoundingClientRect();
          if (
            this.hold &&
            (e.clientX < r.left ||
              e.clientX > r.right ||
              e.clientY < r.top ||
              e.clientY > r.bottom)
          ) {
            repeated = true;
            this.stop();
          }
        };
        btn.onpointerup =
          btn.onpointercancel =
          btn.onlostpointercapture =
            this.stop;
      }
      grid.append(btn);
    }
    this.shadowRoot.replaceChildren(card);
  }
}
class Editor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
  }
  setConfig(c) {
    this.cfg = c;
    this.render();
  }
  set hass(h) {
    this.client = h;
    if (!this.shadowRoot.childNodes.length) this.render();
  }
  render() {
    if (!this.cfg || !this.client) return;
    const states = this.client.states,
      t = (k) => local(this.client.language, k),
      select = el("select");
    select.append(new Option(t("entity"), ""));
    for (const [id, s] of Object.entries(states))
      if (s.attributes.ir_studio_id)
        select.append(new Option(s.attributes.friendly_name + " · " + id, id));
    select.value = this.cfg.entity || "";
    const update = (patch) => {
      this.cfg = { ...this.cfg, ...patch };
      this.dispatchEvent(
        new CustomEvent("config-changed", {
          detail: { config: this.cfg },
          bubbles: true,
          composed: true,
        }),
      );
      this.render();
    };
    select.onchange = () => update({ entity: select.value, buttons: [] });
    this.shadowRoot.replaceChildren(
      el(
        "style",
        "div{display:flex;gap:4px;margin-top:8px}input,select,button{min-width:0;padding:8px;background:var(--card-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color)}input{flex:1}select{width:100%}",
      ),
      select,
    );
    const buttons = rows(this.cfg, states[this.cfg.entity]);
    buttons.forEach((b, i) => {
      const row = el("div");
      for (const field of ["name", "icon"]) {
        const input = el("input");
        input.value = b[field] || "";
        input.placeholder = field === "name" ? b.action : "mdi:remote";
        input.ariaLabel = t(field);
        input.onchange = () => {
          b[field] = input.value;
          update({ buttons });
        };
        row.append(input);
      }
      for (const d of [-1, 1]) {
        const btn = el("button", d < 0 ? "↑" : "↓");
        btn.disabled = !buttons[i + d];
        btn.onclick = () => {
          [buttons[i], buttons[i + d]] = [buttons[i + d], buttons[i]];
          update({ buttons });
        };
        row.append(btn);
      }
      this.shadowRoot.append(row);
    });
  }
}
if (!customElements.get("ir-studio-remote")) {
  customElements.define("ir-studio-remote", Remote);
  customElements.define("ir-studio-editor", Editor);
  (window.customCards ||= []).push({
    type: "ir-studio-remote",
    name: "IR Studio 2.0",
    preview: true,
  });
}
