import { encodeAssetPath } from "./archive";

const LATEX_MAP: Record<string, string> = {
  "\\alpha": "α", "\\beta": "β", "\\gamma": "γ", "\\delta": "δ", "\\theta": "θ",
  "\\lambda": "λ", "\\mu": "μ", "\\sigma": "σ", "\\Sigma": "Σ", "\\pi": "π",
  "\\sum": "∑", "\\int": "∫", "\\prod": "∏", "\\infty": "∞", "\\sqrt": "√",
  "\\le": "≤", "\\leq": "≤", "\\ge": "≥", "\\geq": "≥", "\\neq": "≠",
  "\\approx": "≈", "\\times": "×", "\\cdot": "·", "\\div": "÷", "\\pm": "±",
  "\\leftarrow": "←", "\\rightarrow": "→", "\\to": "→", "\\implies": "⇒",
  "\\ln": "ln", "\\log": "log", "\\sin": "sin", "\\cos": "cos", "\\tan": "tan",
};

export function escHtml(s: unknown): string {
  return String(s ?? "").replace(/[&<>"]/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c] || c)
  );
}

export function formatRichText(text: string): string {
  let s = escHtml(text);
  s = s.replace(/\$([^$]+)\$/g, (_m, expr: string) => {
    let e = expr;
    for (const [k, v] of Object.entries(LATEX_MAP)) {
      e = e.split(k).join(v);
    }
    e = e.replace(/\\frac\{([^}]+)\}\{([^}]+)\}/g, "$1/$2");
    e = e.replace(/\_\{([^}]+)\}/g, "<sub>$1</sub>").replace(/\_([A-Za-z0-9])/g, "<sub>$1</sub>");
    e = e.replace(/\^\{([^}]+)\}/g, "<sup>$1</sup>").replace(/\^([A-Za-z0-9+\-])/g, "<sup>$1</sup>");
    return `<span class="math-inline">${e.replace(/[{}]/g, "")}</span>`;
  });
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  return s;
}

export function renderMdTable(md: string): string {
  const lines = String(md || "")
    .split("\n")
    .map((x) => x.trim())
    .filter((x) => x.includes("|"));
  if (!lines.length) return "";
  const rows: string[][] = [];
  for (const ln of lines) {
    if (/^[\|\s:\-]+$/.test(ln) && ln.includes("-")) continue;
    const cells = ln.replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
    rows.push(cells);
  }
  if (!rows.length) return "";
  const maxCols = Math.max(...rows.map((r) => r.length));
  const indexCols = Array.from({ length: maxCols }, (_, ci) => {
    const vals = rows.map((r) => (r[ci] || "").trim()).filter(Boolean);
    return vals.length > 0 && vals.every((v) => /^(?:\d{1,2}|[A-Za-z])[.)]?$/.test(v));
  });
  const hasContentCol = indexCols.some((x) => !x);
  const narrowCols = indexCols.map((x) => hasContentCol && x);
  const numericHeader = rows[0].some((c) => /^\d+$/.test(c));
  let out = '<table class="exam-table">';
  if (narrowCols.some(Boolean)) {
    out += `<colgroup>${narrowCols.map((n) => (n ? '<col class="col-narrow">' : "<col>")).join("")}</colgroup>`;
  }
  rows.forEach((r, idx) => {
    const tag = idx === 0 && !numericHeader ? "th" : "td";
    out += "<tr>";
    r.forEach((c, ci) => {
      const span = ci === r.length - 1 && r.length < maxCols ? ` colspan="${maxCols - r.length + 1}"` : "";
      out += `<${tag}${span}>${c ? formatRichText(c) : "&nbsp;"}</${tag}>`;
    });
    out += "</tr>";
  });
  return out + "</table>";
}

export function cleanQuestionStem(stem: string, subqs: Array<{ label?: string; text?: string }>): string {
  if (!subqs.length) return stem;
  const idx = stem.search(/(?:\s|^)[a-h]\)\s+/i);
  if (idx > 12) {
    const subTxt = subqs.map((s) => s.text || "").join(" ").toLowerCase();
    const tail = stem.slice(idx).toLowerCase();
    if (subTxt && tail.includes((subqs[0].text || "").slice(0, 12).toLowerCase())) {
      return stem.slice(0, idx).trim();
    }
  }
  return stem;
}

export function renderCleanPaperHtml(doc: any, crestSrc: string): string {
  const cleanTime = String(doc.time_allowed || "").replace(/^time\s*allowed\s*[:\-]?\s*/i, "").trim();
  const cleanMarks = String(doc.max_marks || "").replace(/^(?:maximum|max\.?)\s*marks\s*[:\-]?\s*/i, "").trim();
  const cleanExam = String(doc.exam_title || "").replace(/(Semester\b[^,]*,\s*(\d{4}))\s+Semester,?\s*\2\b/i, "$1").trim();
  const cleanDept = String(doc.school_department || "").replace(/\bDepartment\s*Name\s*:\s*/i, "").trim();
  const cleanProg = String(doc.program || "").replace(/^Programme\s*Name\s*:\s*/i, "").trim();
  let cleanCode = String(doc.course_code || "").replace(/^Course\s*Code(?:\s*with\s*Title)?\s*:\s*/i, "").replace(/[-:\s]+$/, "").trim();
  let cleanCourseTitle = String(doc.course_title || "").trim();
  if (!cleanCourseTitle && cleanCode.includes(",")) {
    const idx = cleanCode.indexOf(",");
    cleanCourseTitle = cleanCode.slice(idx + 1).trim();
    cleanCode = cleanCode.slice(0, idx).replace(/[-:\s]+$/, "").trim();
  }
  const courseLine = [cleanCode, cleanCourseTitle].filter(Boolean).join(" — ");

  const secInsts = new Set(
    (doc.sections || []).map((s: any) => String(s.instructions || "").trim().replace(/[\s.:]+$/, "").toLowerCase()).filter(Boolean)
  );
  const numSecs = (doc.sections || []).length;
  const genInst = (doc.general_instructions || [])
    .map((x: unknown) => String(x || "").trim())
    .filter((x: string) => {
      if (!x) return false;
      if (numSecs >= 2 && /^(?:निम्नलिखितेषु|निम्नलिखित|attempt\s+any)\b/i.test(x)) return false;
      return !secInsts.has(x.replace(/[\s.:]+$/, "").toLowerCase());
    });
  const instHtml = genInst.length
    ? `<div class="exam-inst"><strong>Note / Instructions:</strong><ul>${genInst.map((x: string) => `<li>${formatRichText(x)}</li>`).join("")}</ul></div>`
    : "";

  let sectionsHtml = "";
  (doc.sections || []).forEach((sec: any) => {
    sectionsHtml += '<div style="margin-top:16px">';
    if (sec.heading) sectionsHtml += `<div class="exam-sec-head">${escHtml(sec.heading)}</div>`;
    if (sec.subheading) sectionsHtml += `<div class="exam-sec-sub">${escHtml(sec.subheading)}</div>`;
    if (sec.instructions) sectionsHtml += `<div class="exam-sec-inst">${escHtml(sec.instructions)}</div>`;
    (sec.questions || []).forEach((q: any) => {
      const qnum = String(q.num || "").trim();
      if (qnum.toUpperCase() === "OR") {
        sectionsHtml += `<div class="exam-or">OR</div>`;
        return;
      }
      const subqs = q.subquestions || [];
      const stem = cleanQuestionStem(q.text || "", subqs);
      const marksHtml = q.marks ? `<span class="exam-marks">${escHtml(q.marks)}</span>` : "";
      const orSplit = stem.split(/\s+OR\s+(Q\d+\.?\s*)/i);
      if (orSplit.length >= 3) {
        sectionsHtml += `<div class="exam-q"><div><strong>${escHtml(qnum)}</strong> ${formatRichText(orSplit[0])}</div>${marksHtml}</div>`;
        sectionsHtml += `<div class="exam-or">OR</div>`;
        sectionsHtml += `<div class="exam-q"><div><strong>${escHtml(orSplit[1])}</strong> ${formatRichText(orSplit.slice(2).join(" "))}</div></div>`;
      } else {
        sectionsHtml += `<div class="exam-q"><div><strong>${escHtml(qnum)}</strong> ${formatRichText(stem)}</div>${marksHtml}</div>`;
      }
      let sqHtml = "";
      if (subqs.length) {
        sqHtml = '<div class="exam-sq-col">' + subqs.map((sq: any) =>
          `<div class="exam-sq"><div><strong>${escHtml(sq.label || "")}</strong> ${formatRichText(sq.text || "")}</div>${sq.marks ? `<span class="exam-marks">${escHtml(sq.marks)}</span>` : ""}</div>`
        ).join("") + "</div>";
      }
      const tblHtml = q.table_markdown ? `<div class="exam-tbl-col">${renderMdTable(q.table_markdown)}</div>` : "";
      sectionsHtml += (sqHtml && tblHtml)
        ? `<div class="exam-q-split">${sqHtml}${tblHtml}</div>`
        : sqHtml + (q.table_markdown ? `<div class="exam-table-wrap">${renderMdTable(q.table_markdown)}</div>` : "");
      (q.figures || []).forEach((fg: any) => {
        if (!fg || !fg.path) return;
        const rel = String(fg.path).replace(/^data\//, "");
        sectionsHtml += `<figure class="exam-figure"><img src="${escHtml(encodeAssetPath(rel))}" alt="${escHtml(fg.caption || "Diagram from original scan")}" loading="lazy">${fg.caption ? `<figcaption>${escHtml(fg.caption)}</figcaption>` : ""}</figure>`;
      });
    });
    sectionsHtml += "</div>";
  });

  let diagHtml = "";
  (doc.unplaced_figures || []).forEach((fg: any) => {
    if (!fg || !fg.path) return;
    const rel = String(fg.path).replace(/^data\//, "");
    diagHtml += `<figure class="exam-figure"><img src="${escHtml(encodeAssetPath(rel))}" alt="${escHtml(fg.caption || "Diagram from original scan")}" loading="lazy">${fg.caption ? `<figcaption>${escHtml(fg.caption)}</figcaption>` : ""}</figure>`;
  });
  if (doc.has_diagrams && (doc.diagram_notes || []).length) {
    diagHtml += `<div class="scan-note"><strong>Figure / Diagram in Original Scan:</strong> ${escHtml(doc.diagram_notes.join("; "))}</div>`;
  }
  const integ = doc.integrity || {};
  if (integ.warnings && integ.warnings.length) {
    diagHtml += `<div class="scan-note"><strong>Scan Completeness / Integrity Alert:</strong> ${escHtml(integ.warnings.join("; "))}</div>`;
  }
  if (integ.header_errata && integ.header_errata.length) {
    diagHtml += `<div class="errata-note"><strong>Scan Errata / Pen Correction:</strong> ${escHtml(integ.header_errata.join("; "))}</div>`;
  }

  return `<article class="exam-sheet">
    <div class="exam-sheet-head">
      <img class="exam-sheet-crest" src="${escHtml(crestSrc)}" alt="Doon University Crest">
      <div class="exam-uni">${escHtml(doc.university || "DOON UNIVERSITY, DEHRADUN")}</div>
      ${cleanExam ? `<div class="exam-meta-line">${escHtml(cleanExam)}</div>` : ""}
      ${doc.academic_year ? `<div class="exam-meta-line">${escHtml(doc.academic_year)}</div>` : ""}
      ${cleanDept ? `<div class="exam-meta-line">${escHtml(cleanDept)}</div>` : ""}
      ${cleanProg ? `<div class="exam-meta-line">${escHtml(cleanProg)}</div>` : ""}
      ${courseLine ? `<div class="exam-course-line">${escHtml(courseLine)}</div>` : ""}
    </div>
    <div class="exam-rule">
      <span>${cleanTime ? "Time Allowed: " + escHtml(cleanTime) : ""}</span>
      <span>${cleanMarks ? "Maximum Marks: " + escHtml(cleanMarks) : ""}</span>
    </div>
    ${instHtml}
    ${sectionsHtml}
    ${diagHtml}
  </article>`;
}
