export default async function handler(req, res) {
  if (req.method !== "POST") {
    return res.status(405).json({ ok: false, error: "Method not allowed" });
  }

  const repo = process.env.GITHUB_REPO || "chandranshB/doon-university-pyqs";
  const token = process.env.GITHUB_TOKEN;

  try {
    const body = typeof req.body === "string" ? JSON.parse(req.body) : (req.body || {});
    const path = String(body.path || "").trim();
    const title = String(body.title || "").trim();
    const code = String(body.code || "").trim();
    const category = String(body.category || "Text typo / missing question").trim();
    const notes = String(body.notes || "").trim();
    const paperId = String(body.paperId || "").trim();

    if (!path) {
      return res.status(400).json({ ok: false, error: "Missing paper path" });
    }

    const summaryTitle = `[OCR Bug] ${code ? code + " · " : ""}${title || path} (${category})`.slice(0, 120);
    const issueBody = [
      `### Paper Details`,
      `- **Archive Path:** \`${path}\``,
      paperId ? `- **Web Reader URL:** \`/paper/${paperId}/\`` : "",
      `- **Issue Type:** ${category}`,
      ``,
      `### Description vs Original PDF`,
      notes || "_No extra description provided._",
    ].filter(Boolean).join("\n");

    const fallbackIssueUrl =
      `https://github.com/${repo}/issues/new?template=ocr-report.yml` +
      `&title=${encodeURIComponent(summaryTitle)}` +
      `&paper_path=${encodeURIComponent(path)}` +
      `&category=${encodeURIComponent(category)}` +
      `&details=${encodeURIComponent(notes)}`;

    if (!token) {
      return res.status(200).json({
        ok: true,
        reported: false,
        mode: "issue-redirect",
        fallbackIssueUrl,
      });
    }

    const headers = {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "Content-Type": "application/json",
    };

    const issueRes = await fetch(`https://api.github.com/repos/${repo}/issues`, {
      method: "POST",
      headers,
      body: JSON.stringify({
        title: summaryTitle,
        body: issueBody,
        labels: ["ocr-bug", "needs-review"],
      }),
    });

    if (!issueRes.ok) {
      const errTxt = await issueRes.text();
      return res.status(502).json({ ok: false, error: errTxt || "Failed to create GitHub issue", fallbackIssueUrl });
    }
    const issueJson = await issueRes.json();

    await fetch(`https://api.github.com/repos/${repo}/dispatches`, {
      method: "POST",
      headers,
      body: JSON.stringify({
        event_type: "ocr-report",
        client_payload: { path, title, category, notes },
      }),
    }).catch(() => {});

    return res.status(201).json({
      ok: true,
      reported: true,
      issueNumber: issueJson.number,
      issueUrl: issueJson.html_url,
      message: "Issue logged for review and queued for priority re-check.",
    });
  } catch (err) {
    return res.status(500).json({ ok: false, error: err?.message || "Report submission failed" });
  }
}
