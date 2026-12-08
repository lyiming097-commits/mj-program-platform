import { apiGet } from "@/api";
import { normalizeEmployee } from "@/lib/reward";

const DIRECTORY_PAGE_SIZE = 100;
const MAX_SNAPSHOT_ATTEMPTS = 2;

async function loadDirectorySnapshot() {
  const rows = [];
  let offset = 0;
  let total = 0;
  let orgRevision = "";

  do {
    const data = await apiGet("/api/reward/directory/employees", {
      keyword: "",
      limit: DIRECTORY_PAGE_SIZE,
      offset,
    });
    const nextRevision = String(data?.orgRevision || "");
    if (orgRevision && nextRevision !== orgRevision) {
      const error = new Error("读取员工目录时组织架构发生变化");
      error.code = "DIRECTORY_SNAPSHOT_CHANGED";
      throw error;
    }
    orgRevision = nextRevision;
    const page = Array.isArray(data?.items) ? data.items : [];
    rows.push(...page);
    offset += page.length;
    total = Math.max(0, Number(data?.total || rows.length));
    if (!page.length) break;
  } while (offset < total);

  const employeesById = new Map();
  rows.map(normalizeEmployee).filter((employee) => employee.userId).forEach((employee) => {
    employeesById.set(employee.userId, employee);
  });
  return { items: [...employeesById.values()], total, orgRevision };
}

export async function loadRewardEmployeeDirectory() {
  for (let attempt = 1; attempt <= MAX_SNAPSHOT_ATTEMPTS; attempt += 1) {
    try {
      return await loadDirectorySnapshot();
    } catch (error) {
      if (error?.code !== "DIRECTORY_SNAPSHOT_CHANGED" || attempt === MAX_SNAPSHOT_ATTEMPTS) throw error;
    }
  }
  throw new Error("员工目录加载失败");
}
