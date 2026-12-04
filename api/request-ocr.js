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

    if (!path) {
      return res.status(400).json({ ok: false, error: "Missing paper path" });
    }

    const fallbackIssueUrl =
      `https://github.com/${repo}/issues/new?template=ocr-request.yml` +
      `&title=${encodeURIComponent(`[OCR Request] ${code ? code + " - " : ""}${title || path}`)}` +
      `&paper_path=${encodeURIComponent(path)}`;

    if (!token) {
      return res.status(200).json({
        ok: true,
        queued: false,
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

    const dispRes = await (async () => {
      for (let i = 0; i < 2; i++) {
        try {
          const r = await fetch(`https://api.github.com/repos/${repo}/dispatches`, {
            method: "POST",
            headers,
            signal: AbortSignal.timeout(12000),
            body: JSON.stringify({
              event_type: "ocr-request",
              client_payload: { path, title, code },
            }),
          });
          if (r.ok || r.status < 500 || i === 1) return r;
        } catch (err) {
          if (i === 1) throw err;
        }
        await new Promise((r) => setTimeout(r, 300));
      }
    })();

    if (!dispRes.ok) {
      const errTxt = await dispRes.text();
      return res.status(502).json({ ok: false, error: errTxt || "GitHub dispatch failed", fallbackIssueUrl });
    }

    return res.status(202).json({
      ok: true,
      queued: true,
      mode: "priority-dispatch",
      message: "Added to the Vision-OCR priority queue. It will be transcribed ahead of standard papers.",
      actionsUrl: `https://github.com/${repo}/actions/workflows/ocr-cron.yml`,
    });
  } catch (err) {
    return res.status(500).json({ ok: false, error: err?.message || "Request failed" });
  }
}
