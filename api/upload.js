import crypto from "node:crypto";

const MAX_RAW_PDF_BYTES = 3_400_000;
const STAGING_BRANCH = "intake-queue";

async function ghFetch(repo, token, endpoint, opts = {}) {
  const res = await fetch(`https://api.github.com/repos/${repo}${endpoint}`, {
    ...opts,
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "Content-Type": "application/json",
      ...(opts.headers || {}),
    },
  });
  const text = await res.text();
  let json = null;
  try { json = text ? JSON.parse(text) : null; } catch { json = { raw: text }; }
  return { ok: res.ok, status: res.status, data: json };
}

async function ensureStagingBranch(repo, token, baseBranch) {
  const check = await ghFetch(repo, token, `/git/ref/heads/${STAGING_BRANCH}`);
  if (check.ok) return;
  const baseRef = await ghFetch(repo, token, `/git/ref/heads/${baseBranch}`);
  if (!baseRef.ok) throw new Error(`Cannot locate base branch ${baseBranch}`);
  const sha = baseRef.data?.object?.sha;
  const created = await ghFetch(repo, token, `/git/refs`, {
    method: "POST",
    body: JSON.stringify({ ref: `refs/heads/${STAGING_BRANCH}`, sha }),
  });
  if (!created.ok && created.status !== 422) {
    throw new Error(created.data?.message || "Failed to initialize staging branch");
  }
}

async function putFileWithRetry(repo, token, path, bodyObj, maxAttempts = 4) {
  let last = null;
  for (let i = 0; i < maxAttempts; i++) {
    last = await ghFetch(repo, token, path, {
      method: "PUT",
      body: JSON.stringify(bodyObj),
    });
    if (last.ok) return last;
    if (last.status !== 409 && last.status !== 422 && last.status < 500) break;
    await new Promise((r) => setTimeout(r, 150 * (i + 1) + Math.floor(Math.random() * 120)));
  }
  return last;
}

function verifySignature(pubJwk, message, signatureB64) {
  if (!pubJwk || pubJwk.kty !== "EC" || pubJwk.crv !== "P-256") return false;
  try {
    const key = crypto.createPublicKey({ key: pubJwk, format: "jwk" });
    const sig = Buffer.from(String(signatureB64 || ""), "base64");
    const dsaEncoding = sig.length === 64 ? "ieee-p1363" : "der";
    return crypto.verify("sha256", Buffer.from(message, "utf8"), { key, dsaEncoding }, sig);
  } catch {
    return false;
  }
}

export default async function handler(req, res) {
  if (req.method !== "POST") {
    return res.status(405).json({ ok: false, error: "Method not allowed" });
  }

  const token = process.env.GITHUB_TOKEN;
  const repo = process.env.GITHUB_REPO || "chandranshB/doon-university-pyqs";
  const baseBranch = process.env.GITHUB_BRANCH || "main";

  if (!token) {
    return res.status(503).json({
      ok: false,
      configured: false,
      error: "Upload relay token (GITHUB_TOKEN) is not configured in environment variables.",
    });
  }

  try {
    const body = typeof req.body === "string" ? JSON.parse(req.body) : (req.body || {});
    const { action, newAlias, department, program, semester, title, course_code, year, pdfBase64, contributor } = body;

    if (action === "rename") {
      const cleanNew = String(newAlias || contributor?.alias || "").trim().slice(0, 48);
      if (!cleanNew || !contributor?.pubJwk || !contributor?.signatureB64) {
        return res.status(400).json({ ok: false, error: "Missing new display name or contributor key signature." });
      }
      const signedMsg = `rename|${cleanNew}|${String(contributor.signedAt || "")}`;
      if (!verifySignature(contributor.pubJwk, signedMsg, contributor.signatureB64)) {
        return res.status(403).json({ ok: false, error: "Invalid contributor cryptographic signature for rename." });
      }
      const uploadId = `ren-${Date.now().toString(36)}-${crypto.randomBytes(4).toString("hex")}`;
      await ensureStagingBranch(repo, token, baseBranch);
      const renameMeta = {
        action: "rename",
        upload_id: uploadId,
        new_alias: cleanNew,
        contributor: {
          alias: cleanNew,
          pubJwk: contributor.pubJwk,
          signatureB64: contributor.signatureB64,
          signedAt: String(contributor.signedAt || ""),
        },
      };
      const putMeta = await putFileWithRetry(repo, token, `/contents/intake/${uploadId}/meta.json`, {
        message: `intake: stage rename ${uploadId}`,
        branch: STAGING_BRANCH,
        content: Buffer.from(JSON.stringify(renameMeta, null, 2), "utf8").toString("base64"),
      });
      if (!putMeta.ok) throw new Error(putMeta.data?.message || "Failed to stage rename request");
      const disp = await ghFetch(repo, token, `/dispatches`, {
        method: "POST",
        body: JSON.stringify({ event_type: "intake-paper", client_payload: { upload_id: uploadId } }),
      });
      if (!disp.ok) throw new Error(disp.data?.message || "Failed to trigger verification workflow");
      return res.status(202).json({
        ok: true,
        action: "rename",
        uploadId,
        newAlias: cleanNew,
        message: "Rename request verified and queued!",
      });
    }

    if (!department || !pdfBase64 || !contributor?.alias || !contributor?.pubJwk || !contributor?.signatureB64) {
      return res.status(400).json({ ok: false, error: "Missing required paper metadata, PDF file, or contributor signature." });
    }

    const pdfBuf = Buffer.from(String(pdfBase64), "base64");
    if (pdfBuf.length < 64 || !pdfBuf.subarray(0, 16).toString("latin1").trimStart().startsWith("%PDF-")) {
      return res.status(400).json({ ok: false, error: "Invalid PDF file header." });
    }
    if (pdfBuf.length > MAX_RAW_PDF_BYTES) {
      return res.status(413).json({ ok: false, error: "PDF exceeds direct upload limit (3.2 MB). Please compress or submit via GitHub Issue." });
    }

    const pdfSha = crypto.createHash("sha256").update(pdfBuf).digest("hex");
    const signedMsg = `${pdfSha}|${String(contributor.alias).trim()}|${String(contributor.signedAt || "")}`;
    if (!verifySignature(contributor.pubJwk, signedMsg, contributor.signatureB64)) {
      return res.status(403).json({ ok: false, error: "Invalid contributor cryptographic signature." });
    }

    const uploadId = `${Date.now().toString(36)}-${pdfSha.slice(0, 8)}`;
    await ensureStagingBranch(repo, token, baseBranch);

    const putPdf = await putFileWithRetry(repo, token, `/contents/intake/${uploadId}/paper.pdf`, {
      message: `intake: stage PDF ${uploadId}`,
      branch: STAGING_BRANCH,
      content: pdfBuf.toString("base64"),
    });
    if (!putPdf.ok) {
      throw new Error(putPdf.data?.message || "Failed to stage PDF on GitHub");
    }

    const metaPayload = {
      upload_id: uploadId,
      department: String(department).trim(),
      program: String(program || "").trim(),
      semester: String(semester || "").trim(),
      title: String(title).trim(),
      course_code: String(course_code || "").trim(),
      year: String(year || new Date().getFullYear()).trim(),
      pdf_sha256: pdfSha,
      contributor: {
        alias: String(contributor.alias).trim(),
        anonymous: Boolean(contributor.anonymous),
        email: contributor.anonymous ? "" : String(contributor.email || "").trim(),
        githubUsername: contributor.anonymous ? "" : String(contributor.githubUsername || "").trim(),
        pubJwk: contributor.pubJwk,
        signatureB64: contributor.signatureB64,
        signedAt: String(contributor.signedAt || ""),
      },
    };

    const putMeta = await ghFetch(repo, token, `/contents/intake/${uploadId}/meta.json`, {
      method: "PUT",
      body: JSON.stringify({
        message: `intake: stage metadata ${uploadId}`,
        branch: STAGING_BRANCH,
        content: Buffer.from(JSON.stringify(metaPayload, null, 2), "utf8").toString("base64"),
      }),
    });
    if (!putMeta.ok) {
      throw new Error(putMeta.data?.message || "Failed to stage metadata on GitHub");
    }

    const disp = await ghFetch(repo, token, `/dispatches`, {
      method: "POST",
      body: JSON.stringify({
        event_type: "intake-paper",
        client_payload: { upload_id: uploadId },
      }),
    });
    if (!disp.ok) {
      throw new Error(disp.data?.message || "Failed to trigger verification workflow");
    }

    return res.status(202).json({
      ok: true,
      uploadId,
      sha256: pdfSha,
      status: "queued",
      message: "Paper staged! Automated deduplication and Vision-OCR verification are now running on GitHub Actions.",
      actionsUrl: `https://github.com/${repo}/actions/workflows/intake-paper.yml`,
    });
  } catch (err) {
    return res.status(500).json({ ok: false, error: err?.message || "Upload relay error" });
  }
}
