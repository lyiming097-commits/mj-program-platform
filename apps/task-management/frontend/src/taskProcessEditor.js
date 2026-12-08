import { nextTick } from "vue";

let activeEditor = null;

export const taskProcessDraftScopeKey = Symbol("task-process-draft-scope");

export function requestActiveTaskProcessClose(resume) {
  return activeEditor?.requestClose(resume ? () => nextTick(resume) : undefined) ?? true;
}

export function continueAfterTaskProcessClose(resume) {
  if (!activeEditor) return true;
  if (requestActiveTaskProcessClose(resume)) nextTick(resume);
  return false;
}

export function createTaskProcessEditor(requestClose) {
  const editor = { requestClose };
  return {
    reserve(retry) {
      if (activeEditor && activeEditor !== editor) {
        if (retry) continueAfterTaskProcessClose(retry);
        return false;
      }
      activeEditor = editor;
      return true;
    },
    release() {
      if (activeEditor === editor) activeEditor = null;
    },
  };
}
