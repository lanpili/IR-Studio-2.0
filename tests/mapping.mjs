import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
globalThis.HTMLElement=class {};
globalThis.window={};
const registry=new Map();
globalThis.customElements={get:k=>registry.get(k),define:(k,v)=>registry.set(k,v)};
const source=readFileSync(new URL("../custom_components/ir_studio_v2/panel/remote.js",import.meta.url));
const {guess,local}=await import("data:text/javascript;base64,"+source.toString("base64"));
const expected={Power:"power_toggle","Fan+":"fan_up","Fan-":"fan_down","Heat+":"temperature_up","Heat-":"temperature_down",Cool:"cool",Auto:"auto",Oscillate:"oscillate_toggle",Night:"night_toggle",Info:"info","Speed Up":"fan_up","風速＋":"fan_up","Temp-":"temperature_down","My Macro":"My Macro"};
for(const [name,value] of Object.entries(expected))assert.equal(guess(name),value);
for(const locale of ["en","zh-Hans","zh-Hant","ja"]) {
  for(const key of ["remoteTitle","previewRemote","expose","addCard","confirm_remove","temperature_up","fan_down"])assert.notEqual(local(locale,key),key);
}
assert.equal(registry.size,2);
