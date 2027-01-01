import { Browser } from "@capacitor/browser";
import {server} from "./www/origin.mjs";

const form = document.querySelector("form");
const input = document.querySelector("#address");
const status = document.querySelector("[role=status]");
const local = document.querySelector("#local");
const forget = document.querySelector("#forget");
const desktop = !!window.__TAURI__;
input.value = localStorage.getItem("server") || "";
forget.hidden = !input.value;
local.hidden = !desktop;
local.onclick = () => {
  input.value = "http://127.0.0.1:7777";
  form.requestSubmit();
};
forget.onclick = () => {
  localStorage.removeItem("server");
  input.value = status.textContent = "";
  forget.hidden = true;
  input.focus();
};
form.onsubmit = async event => {
  event.preventDefault();
  let address;
  try {
    address = server(input.value, desktop);
  } catch {
    status.textContent = "Nhập địa chỉ HTTPS gốc, không kèm tài khoản, đường dẫn hoặc mã truy cập.";
    return;
  }
  status.textContent = "";
  const buttons = form.querySelectorAll("button");
  buttons.forEach(b => b.disabled = true);
  try {
    if (desktop) await window.__TAURI__.core.invoke("connect", {address});
    else await Browser.open({url:address, toolbarColor:"#00675e"});
    localStorage.setItem("server", address);
    input.value = address;
    forget.hidden = false;
  } catch {
    status.textContent = "Không mở được cửa sổ. Hãy kiểm tra trình duyệt và thử lại.";
  } finally {
    buttons.forEach(b => b.disabled = false);
  }
};
