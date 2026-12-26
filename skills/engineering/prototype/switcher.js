// Prototype switcher: the floating bar that flips between UI variants.
// The variant lives in `?variant=`, so the page reads it there and renders that one.
//
// mountSwitcher({ variants, frames?, go? }) returns a function that removes the bar.
// Mounting again replaces the bar, so an effect that runs twice leaves only one.
//   variants: ["A", "B", "C"], or [{ key: "A", name: "Sidebar layout" }, ...]
//   frames:   true, or a list out of "phone" and "desktop", to add buttons that
//             show the page inside a frame of that width
//   go:       (url) => void, the framework's router, e.g. router.replace
//             (default: a full page load)

const FRAMES = { phone: [390, 844], desktop: [1440, 900] };
const FRAME_NAME = "prototype-frame";
let removeMounted;

export function mountSwitcher({ variants, frames = false, go = (url) => location.assign(url) }) {
  // The page inside a frame must not grow a second bar.
  if (window.name === FRAME_NAME) return () => {};
  removeMounted?.();

  const list = variants.map((v) => (typeof v === "string" ? { key: v } : v));
  const offered = frames === true ? Object.keys(FRAMES) : frames || [];
  const params = new URLSearchParams(location.search);
  let index = Math.max(0, list.findIndex((v) => v.key === params.get("variant")));
  let frame = offered.includes(params.get("frame")) ? params.get("frame") : null;

  const element = (tag, css) => {
    const el = document.createElement(tag);
    el.style.cssText = css;
    el.setAttribute("data-prototype-chrome", "");
    return el;
  };
  const stage = element("div",
    "position:fixed;inset:0;z-index:2147483645;background:#333;display:flex;justify-content:center;" +
    "align-items:flex-start;padding:16px;overflow:hidden");
  const iframe = element("iframe", "border:0;background:#fff;flex:none;transform-origin:top center");
  iframe.name = FRAME_NAME;
  stage.append(iframe);

  const bar = element("div",
    "position:fixed;bottom:16px;left:50%;transform:translateX(-50%);z-index:2147483646;display:flex;" +
    "gap:8px;align-items:center;background:#111;color:#fff;font:13px/1 system-ui,sans-serif;" +
    "padding:8px 10px;border-radius:999px;box-shadow:0 6px 24px rgba(0,0,0,.4);white-space:nowrap");
  const button = (text, onClick) => {
    const b = element("button",
      "background:#333;color:#fff;border:0;border-radius:999px;padding:5px 10px;cursor:pointer;font:inherit");
    b.textContent = text;
    b.onclick = onClick;
    return b;
  };
  const label = element("span", "min-width:80px;text-align:center");
  const frameButtons = offered.length
    ? [null, ...offered].map((name) => [name, button(name || "full", () => { frame = name; update(); })])
    : [];
  bar.append(button("←", () => step(-1)), label, button("→", () => step(1)),
    ...frameButtons.map(([, b]) => b));

  function address(framed) {
    const url = new URL(location.href);
    url.searchParams.set("variant", list[index].key);
    url.searchParams.delete("frame");
    if (framed && frame) url.searchParams.set("frame", frame);
    return url;
  }

  function fit() {
    if (!frame) return;
    const [width, height] = FRAMES[frame];
    const scale = Math.min(1, (innerWidth - 32) / width, (innerHeight - 90) / height);
    Object.assign(iframe.style, { width: `${width}px`, height: `${height}px`, transform: `scale(${scale})` });
  }

  function render() {
    const { key, name } = list[index];
    label.textContent = name ? `${key} (${name})` : key;
    for (const [option, b] of frameButtons) b.style.background = option === frame ? "#666" : "#333";
    stage.style.display = frame ? "flex" : "none";
    if (frame) {
      fit();
      const src = address(false).href;
      if (iframe.getAttribute("src") !== src) iframe.src = src;
    }
  }

  function update() {
    const url = address(true);
    render();
    go(url.pathname + url.search + url.hash);
  }

  function step(by) {
    index = (index + by + list.length) % list.length;
    update();
  }

  function onKey(event) {
    const typing = event.target.closest?.("input, textarea, select, [contenteditable]");
    if (typing || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.key === "ArrowLeft") step(-1);
    if (event.key === "ArrowRight") step(1);
  }

  addEventListener("keydown", onKey);
  addEventListener("resize", fit);
  document.body.append(stage, bar);
  render();
  removeMounted = () => {
    removeEventListener("keydown", onKey);
    removeEventListener("resize", fit);
    stage.remove();
    bar.remove();
  };
  return removeMounted;
}
