export interface PaperRecord {
  id: string;
  t: string;
  sub: string;
  code: string;
  d: string;
  dSlug: string;
  p: string;
  s: string;
  dt: string;
  path: string;
  ext: string;
  oid?: string;
}

export interface DeptInfo {
  name: string;
  shortName: string;
  slug: string;
  count: number;
  ocrCount: number;
}

export interface ContributorEntry {
  id: string;
  alias: string;
  papersCount: number;
  anonymous: boolean;
  githubCredited: boolean;
  githubUsername?: string;
  lastAt: string;
}

export interface ArchiveData {
  total: number;
  ocrTotal: number;
  departments: DeptInfo[];
  papers: PaperRecord[];
  ocrDocs: Record<string, any>;
  contributors: ContributorEntry[];
  priorityQueue: string[];
}

export function withBase(path: string): string {
  const base = (import.meta.env.BASE_URL || "/").replace(/\/$/, "");
  const clean = String(path || "").replace(/^\/+/, "");
  return clean ? `${base}/${clean}` : `${base}/`;
}

export function encodeAssetPath(path: string): string {
  return withBase(
    String(path || "")
      .split("/")
      .map((seg) => encodeURIComponent(seg))
      .join("/")
  );
}

export function extractYear(dt: string): string {
  const m = String(dt || "").match(/20\d{2}/);
  return m ? m[0] : "";
}

export function shortDept(name: string): string {
  return String(name || "").replace(/^(?:Department of |School of )/, "");
}

export function shortSem(sem: string): string {
  return String(sem || "").replace(/^Semester\s+0?/i, "Sem ");
}
