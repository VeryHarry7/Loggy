// A small Markdown renderer that builds DOM nodes and never parses HTML.
// Answers can quote log lines written by strangers, so markup in them has to stay text.
// Links are shown as plain text for the same reason.

const el = (tag, ...children) => {
  const node = document.createElement(tag);
  node.append(...children);
  return node;
};

function inline(text) {
  const out = [];
  const pattern = /(`+)(.+?)\1(?!`)|\*\*(.+?)\*\*|(?<![\w*])\*([^\s*](?:[^*]*[^\s*])?)\*(?![\w*])|\[([^\]]+)\]\((https?:[^)\s]+)\)/gs;
  let end = 0;
  for (const m of text.matchAll(pattern)) {
    out.push(text.slice(end, m.index));
    if (m[2] != null) out.push(el("code", m[2]));
    else if (m[3] != null) out.push(el("strong", ...inline(m[3])));
    else if (m[4] != null) out.push(el("em", ...inline(m[4])));
    else out.push(m[5] === m[6] ? m[6] : `${m[5]} (${m[6]})`);
    end = m.index + m[0].length;
  }
  out.push(text.slice(end));
  return out.filter((x) => x !== "");
}

function codeBlock(text) {
  const button = el("button", "Copy");
  button.className = "copy";
  button.addEventListener("click", async () => {
    button.textContent = (await copy(text)) ? "Copied" : "Select it by hand";
    setTimeout(() => (button.textContent = "Copy"), 2000);
  });
  return el("pre", button, el("code", text));
}

/** navigator.clipboard only exists on https, and most home servers are plain http. */
async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = el("textarea");
    area.value = text;
    document.body.append(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  }
}

const FENCE = /^(\s*)(`{3,}|~{3,})/;
const ITEM = /^(\s*)(?:([-*+])|(\d+)[.)])\s+(.*)$/;
const cells = (line) => line.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map((c) => c.trim().replaceAll("\\|", "|"));

export function markdown(source) {
  const root = document.createDocumentFragment();
  blocks(source.replaceAll("\r", "").split("\n"), root);
  return root;
}

function blocks(lines, root) {
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    let m;
    if (!line.trim()) {
      i++;
    } else if ((m = FENCE.exec(line))) {
      const body = [];
      for (i++; i < lines.length && !lines[i].trim().startsWith(m[2]); i++) {
        body.push(lines[i].startsWith(m[1]) ? lines[i].slice(m[1].length) : lines[i]);
      }
      i++;
      root.append(codeBlock(body.join("\n")));
    } else if ((m = /^(#{1,6})\s+(.*?)\s*#*$/.exec(line))) {
      root.append(el(`h${Math.min(4, Math.max(2, m[1].length))}`, ...inline(m[2])));
      i++;
    } else if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
      root.append(el("hr"));
      i++;
    } else if (/^\s*>/.test(line)) {
      const body = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) body.push(lines[i++].replace(/^\s*>\s?/, ""));
      const quote = el("blockquote");
      blocks(body, quote);
      root.append(quote);
    } else if (line.includes("|") && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(lines[i + 1] ?? "") && lines[i + 1].includes("|")) {
      const row = (text, tag) => el("tr", ...cells(text).map((c) => el(tag, ...inline(c))));
      const table = el("table", row(line, "th"));
      for (i += 2; i < lines.length && lines[i].includes("|"); i++) table.append(row(lines[i], "td"));
      root.append(table);
    } else if (ITEM.test(line)) {
      i = list(lines, i, root);
    } else {
      const body = [line];
      for (i++; i < lines.length && lines[i].trim() && !FENCE.test(lines[i]) && !ITEM.test(lines[i]) && !/^(#{1,6}\s|\s*>)/.test(lines[i]); i++) body.push(lines[i]);
      root.append(el("p", ...inline(body.join("\n"))));
    }
  }
}

function list(lines, i, root) {
  const [, lead, , number] = ITEM.exec(lines[i]);
  const node = el(number ? "ol" : "ul");
  if (number && number !== "1") node.start = Number(number);
  while (i < lines.length) {
    const m = ITEM.exec(lines[i]);
    if (!m || m[1].length !== lead.length || !!m[3] !== !!number) break;
    const indent = m[0].length - m[4].length;
    const body = [m[4]];
    for (i++; i < lines.length; i++) {
      const next = lines[i];
      const depth = next.length - next.trimStart().length;
      if (!next.trim()) {
        // A blank line only continues the item if indented text follows.
        const after = lines.slice(i + 1).find((l) => l.trim());
        if (after && after.length - after.trimStart().length > lead.length) body.push("");
        else break;
      } else if (depth > lead.length) body.push(next.slice(Math.min(depth, indent)));
      else break;
    }
    const item = el("li");
    blocks(body, item);
    if (item.childNodes.length && item.firstChild.nodeName === "P") item.firstChild.replaceWith(...item.firstChild.childNodes);
    node.append(item);
    // Skip blank lines between items of the same list.
    let j = i;
    while (j < lines.length && !lines[j].trim()) j++;
    if (j > i && j < lines.length && ITEM.exec(lines[j])?.[1].length === lead.length) i = j;
  }
  root.append(node);
  return i;
}
