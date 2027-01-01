export function server(value, desktop) {
  const url = new URL(value.trim());
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if ((url.protocol !== "https:" && !(desktop && local && url.protocol === "http:")) ||
      url.href !== url.origin + "/" || url.port === "0") throw Error("Invalid server");
  return url.origin;
}
