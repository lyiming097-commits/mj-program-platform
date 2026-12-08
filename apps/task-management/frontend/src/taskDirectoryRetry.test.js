import assert from "node:assert/strict";
import { register } from "node:module";
import test from "node:test";

const sourceRoot = new URL("./", import.meta.url).href;
const apiStubUrl = `data:text/javascript,${encodeURIComponent(`
  const unused = () => { throw new Error("Use an injected API client in directory retry tests"); };
  export const apiDelete = unused;
  export const apiFetchRaw = unused;
  export const apiGet = unused;
  export const apiPatch = unused;
  export const apiPost = unused;
  export const apiUpload = unused;
`)}`;
const loaderUrl = `data:text/javascript,${encodeURIComponent(`
  const sourceRoot = ${JSON.stringify(sourceRoot)};
  const apiStubUrl = ${JSON.stringify(apiStubUrl)};

  export async function resolve(specifier, context, nextResolve) {
    if (specifier === "@/api") return { url: apiStubUrl, shortCircuit: true };
    if (specifier.startsWith("@/")) {
      return {
        url: new URL(\`${"${specifier.slice(2)}"}.js\`, sourceRoot).href,
        shortCircuit: true,
      };
    }
    return nextResolve(specifier, context);
  }
`)}`;

register(loaderUrl, import.meta.url);

const { updateCategoryWithDirectoryRetry, updateTaskWithDirectoryRetry } = await import("./taskApi.js");

const taskId = "task-1";
const payload = { content: "保留正在编辑的内容" };
const context = {
  version: 3,
  revision: "7",
  orgRevision: "21",
};
const refreshedTask = {
  item: { id: taskId, version: 3, canEditTask: true },
  revision: "8",
  orgRevision: "22",
};
const categoryId = "category-1";
const categoryPayload = { name: "保留正在编辑的标签名" };
const categoryContext = {
  revision: "7",
  orgRevision: "21",
};
const refreshedCategory = {
  item: { id: categoryId, canManage: true },
  revision: "7",
  orgRevision: "22",
};

function revisionConflict(code = "ORG_REVISION_CONFLICT") {
  return Object.assign(new Error("组织架构已经发生变化，请刷新后重试"), { code, status: 409 });
}

test("business edit retains its receipt identity across directory conflict refresh", async () => {
  const operationId = crypto.randomUUID(), contexts = [];
  await updateTaskWithDirectoryRetry(taskId, payload, { ...context, operationId }, { client: {
    getTask: async () => refreshedTask,
    updateTask: async (_id, _payload, current) => { contexts.push(current);
      if (contexts.length === 1) throw revisionConflict(); return { item: { id: taskId, version: 4 } }; },
  } });
  assert.deepEqual(contexts.map(row => row.operationId), [operationId, operationId]);
  assert.equal(contexts[1].orgRevision, "22");
});

test("document text directory retry uses the verified document revision while preserving other source versions", async () => {
  const mapId = "11111111-1111-4111-8111-111111111111";
  const nodeId = `text:${mapId}:a`;
  const calls = [];
  const client = {
    updateTask: async (...args) => {
      calls.push(args);
      if (calls.length === 1) throw revisionConflict();
      assert.equal(args[2].mapVersions[mapId], 9);
      assert.equal(args[2].mapVersions.other, 4);
      return { item: { id: nodeId, version: 4 } };
    },
    getTask: async () => ({ item: { id: nodeId, version: 3, canEditTask: true },
      revision: "8", orgRevision: "22", mapVersions: { [mapId]: 9 } }),
  };
  await updateTaskWithDirectoryRetry(nodeId, payload, { ...context, documentStorageVersion: 1,
    mapVersions: { [mapId]: 8, other: 4 } }, { client });
  assert.equal(calls.length, 2);
});

test("refreshes a stale organization revision once and retains the same task edit and version", async (t) => {
  for (const conflictCode of ["ORG_REVISION_CONFLICT"]) {
    await t.test(conflictCode, async () => {
      const conflict = revisionConflict(conflictCode);
      const calls = [];
      const saved = { item: { id: taskId, version: 4 } };
      const client = {
        updateTask: async (...args) => {
          calls.push(args);
          if (calls.length === 1) throw conflict;
          return saved;
        },
        getTask: async (requestedId) => {
          assert.equal(requestedId, taskId);
          return refreshedTask;
        },
      };

      assert.equal(await updateTaskWithDirectoryRetry(taskId, payload, context, { client }), saved);
      assert.deepEqual(calls, [
        [taskId, payload, context],
        [taskId, payload, {
          version: 3,
          revision: "8",
          orgRevision: "22",
        }],
      ]);
      assert.deepEqual(context, {
        version: 3,
        revision: "7",
        orgRevision: "21",
      });
    });
  }
});

test("does not overwrite another user's task edit after refreshing the directory", async () => {
  let writes = 0;
  const client = {
    updateTask: async () => {
      writes += 1;
      throw revisionConflict();
    },
    getTask: async () => ({ ...refreshedTask, item: { ...refreshedTask.item, version: 4 } }),
  };

  await assert.rejects(
    updateTaskWithDirectoryRetry(taskId, payload, context, { client }),
    { code: "TASK_VERSION_CONFLICT", status: 409 },
  );
  assert.equal(writes, 1);
});

test("does not retry when editing permission has been revoked", async () => {
  let writes = 0;
  const client = {
    updateTask: async () => {
      writes += 1;
      throw revisionConflict();
    },
    getTask: async () => ({
      ...refreshedTask,
      item: { ...refreshedTask.item, canEditTask: false },
    }),
  };

  await assert.rejects(
    updateTaskWithDirectoryRetry(taskId, payload, context, { client }),
    { code: "TASK_EDIT_FORBIDDEN", status: 403 },
  );
  assert.equal(writes, 1);
});

test("does not retry if the refreshed task no longer confirms editing permission", async () => {
  let writes = 0;
  const client = {
    updateTask: async () => {
      writes += 1;
      throw revisionConflict();
    },
    getTask: async () => ({
      ...refreshedTask,
      item: { id: taskId, version: 3 },
    }),
  };

  await assert.rejects(
    updateTaskWithDirectoryRetry(taskId, payload, context, { client }),
    { code: "TASK_EDIT_FORBIDDEN", status: 403 },
  );
  assert.equal(writes, 1);
});

test("a second directory conflict is returned without another refresh or retry", async () => {
  const finalConflict = revisionConflict();
  let writes = 0;
  let reads = 0;
  const client = {
    updateTask: async () => {
      writes += 1;
      throw writes === 1 ? revisionConflict() : finalConflict;
    },
    getTask: async () => {
      reads += 1;
      return refreshedTask;
    },
  };

  await assert.rejects(
    updateTaskWithDirectoryRetry(taskId, payload, context, { client }),
    (error) => error === finalConflict,
  );
  assert.equal(writes, 2);
  assert.equal(reads, 1);
});

test("does not read the task if the originating editor is no longer active", async () => {
  const conflict = revisionConflict();
  let writes = 0;
  let reads = 0;
  const client = {
    updateTask: async () => {
      writes += 1;
      throw conflict;
    },
    getTask: async () => {
      reads += 1;
      return refreshedTask;
    },
  };

  await assert.rejects(
    updateTaskWithDirectoryRetry(taskId, payload, context, { client, shouldRetry: () => false }),
    (error) => error === conflict,
  );
  assert.equal(writes, 1);
  assert.equal(reads, 0);
});

test("an ordinary update failure is returned without a directory read", async () => {
  const conflict = Object.assign(new Error("任务冲突"), { code: "TASK_VERSION_CONFLICT" });
  let reads = 0;
  const client = {
    updateTask: async () => { throw conflict; },
    getTask: async () => { reads += 1; return refreshedTask; },
  };

  await assert.rejects(
    updateTaskWithDirectoryRetry(taskId, payload, context, { client }),
    (error) => error === conflict,
  );
  assert.equal(reads, 0);
});

test("retries a category edit once when only the organization revision changed", async (t) => {
  for (const conflictCode of ["ORG_REVISION_CONFLICT"]) {
    await t.test(conflictCode, async () => {
      const calls = [];
      let reads = 0;
      const saved = { item: { id: categoryId, name: categoryPayload.name } };
      const client = {
        updateCategory: async (...args) => {
          calls.push(args);
          if (calls.length === 1) throw revisionConflict(conflictCode);
          return saved;
        },
        getCategory: async (requestedId) => {
          reads += 1;
          assert.equal(requestedId, categoryId);
          return refreshedCategory;
        },
      };

      assert.equal(
        await updateCategoryWithDirectoryRetry(categoryId, categoryPayload, categoryContext, { client }),
        saved,
      );
      assert.equal(reads, 1);
      assert.deepEqual(calls, [
        [categoryId, categoryPayload, categoryContext],
        [categoryId, categoryPayload, {
          revision: "7",
          orgRevision: "22",
        }],
      ]);
      assert.deepEqual(categoryContext, {
        revision: "7",
        orgRevision: "21",
      });
    });
  }
});

test("a concurrent workspace change blocks the category retry", async () => {
  let writes = 0;
  const client = {
    updateCategory: async () => {
      writes += 1;
      throw revisionConflict();
    },
    getCategory: async () => ({ ...refreshedCategory, revision: "8" }),
  };

  await assert.rejects(
    updateCategoryWithDirectoryRetry(categoryId, categoryPayload, categoryContext, { client }),
    { code: "REVISION_CONFLICT", status: 409 },
  );
  assert.equal(writes, 1);
});

test("a changed category snapshot blocks the retry even when the workspace revision matches", async () => {
  let writes = 0;
  const client = {
    updateCategory: async () => {
      writes += 1;
      throw revisionConflict();
    },
    getCategory: async () => ({
      item: { id: "category-1", name: "另一位用户修改的名称", canManage: true },
      revision: context.revision,
      orgRevision: "22",
    }),
  };

  await assert.rejects(
    updateCategoryWithDirectoryRetry("category-1", { name: "我的修改" }, context, {
      client,
      isUnchanged: (category) => category.name === "原名称",
    }),
    { code: "REVISION_CONFLICT", status: 409 },
  );
  assert.equal(writes, 1);
});

test("a category edit cannot retry without current management permission", async (t) => {
  for (const canManage of [false, undefined]) {
    await t.test(`canManage=${String(canManage)}`, async () => {
      let writes = 0;
      const client = {
        updateCategory: async () => {
          writes += 1;
          throw revisionConflict();
        },
        getCategory: async () => ({
          ...refreshedCategory,
          item: { id: categoryId, canManage },
        }),
      };

      await assert.rejects(
        updateCategoryWithDirectoryRetry(categoryId, categoryPayload, categoryContext, { client }),
        { code: "CATEGORY_MANAGE_FORBIDDEN", status: 403 },
      );
      assert.equal(writes, 1);
    });
  }
});

test("a second category conflict fails without any further read or retry", async () => {
  const finalConflict = revisionConflict();
  let writes = 0;
  let reads = 0;
  const client = {
    updateCategory: async () => {
      writes += 1;
      throw writes === 1 ? revisionConflict() : finalConflict;
    },
    getCategory: async () => {
      reads += 1;
      return refreshedCategory;
    },
  };

  await assert.rejects(
    updateCategoryWithDirectoryRetry(categoryId, categoryPayload, categoryContext, { client }),
    (error) => error === finalConflict,
  );
  assert.equal(writes, 2);
  assert.equal(reads, 1);
});

test("a stale category editor does not trigger a category read", async () => {
  const conflict = revisionConflict();
  let writes = 0;
  let reads = 0;
  const client = {
    updateCategory: async () => {
      writes += 1;
      throw conflict;
    },
    getCategory: async () => {
      reads += 1;
      return refreshedCategory;
    },
  };

  await assert.rejects(
    updateCategoryWithDirectoryRetry(categoryId, categoryPayload, categoryContext, {
      client,
      shouldRetry: () => false,
    }),
    (error) => error === conflict,
  );
  assert.equal(writes, 1);
  assert.equal(reads, 0);
});
