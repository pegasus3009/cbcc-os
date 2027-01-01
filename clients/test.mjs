import {test} from "node:test";
import assert from "node:assert/strict";
import {server} from "./www/origin.mjs";
import {runInNewContext} from "node:vm";
import {buildSync} from "esbuild";

test("only accept server origins, never credentials or tokens", () => {
  for (const value of ["javascript:alert(1)", "file:///private", "https://user:pw@host",
    "https://host/path", "https://host?token=1", "https://host/#secret", "http://localhost.example", "https://host:0"]) {
    assert.throws(() => server(value,true));
  }
  assert.equal(server("https://EXAMPLE.org:8443/",false),"https://example.org:8443");
  assert.throws(() => server("http://127.0.0.1:7777",false));
  assert.equal(server("http://127.0.0.1:7777",true),"http://127.0.0.1:7777");
});

const js = buildSync({entryPoints:["launcher.mjs"],bundle:true,write:false,format:"iife",
  external:["@capacitor/browser"]}).outputFiles[0].text;
for (const desktop of [false,true]) test(desktop ? "desktop client" : "mobile client", async () => {
  const nodes = {};
  const calls = [];
  const storage = new Map();
  const invoke = (name, args) => calls.push([name,args.address]);
  const open = args => calls.push(["browser",args.url]);
  runInNewContext(js,{
    URL, window: desktop ? {__TAURI__:{core:{invoke}}} : {},
    require: () => ({Browser:{open}}),
    document:{querySelector:key => nodes[key] = {querySelectorAll:()=>[]}},
    localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)}
  });
  const submit = () => nodes.form.onsubmit({preventDefault(){}});
  nodes["#address"].value = "https://example.org?secret=1";
  await submit();
  assert.equal(calls.length,0);
  nodes["#address"].value = "https://example.org/";
  await submit();
  assert.deepEqual(calls,[[desktop?"connect":"browser","https://example.org"]]);
  assert.equal(storage.get("server"),"https://example.org");
  nodes["#address"].focus = () => {};
  nodes["#forget"].onclick();
  assert.equal(storage.size,0);
  assert.equal(nodes["#local"].hidden,!desktop);
});
