import { reactive } from "vue";

export const taskFollowStateKey = Symbol("task-follow-state");

// Shared by both panes, keyed by effective login/proxy identity. Follow writes
// never change a task version, so stale task responses must not undo a click.
export function createTaskFollowState(save) {
  const states = reactive(new Map());
  const key = (context, taskId) => JSON.stringify([context, String(taskId)]);
  let sequence = 0;
  return {
    beginRead: () => ++sequence,
    observe(context, task, readToken) {
      const identity = key(context, task.taskId || task.id);
      const current = states.get(identity);
      if (!readToken || current?.pending || readToken <= (current?.fence || 0)
        || readToken < (current?.readToken || 0)) return;
      states.set(identity, { followed: task.isFollowed === true, pending: false,
        fence: current?.fence || 0, readToken });
    },
    get(context, task) {
      const current = states.get(key(context, task.taskId || task.id));
      return { followed: current ? current.followed : task.isFollowed === true, pending: current?.pending === true };
    },
    async toggle(context, task) {
      const taskId = String(task.taskId || task.id);
      const identity = key(context, taskId);
      const previous = states.get(identity) || { followed: task.isFollowed === true, pending: false };
      if (previous.pending) return;
      const followed = !previous.followed;
      states.set(identity, { followed, pending: true, fence: ++sequence });
      try {
        const response = await save(taskId, followed);
        if (String(response.taskId) !== taskId || response.isFollowed !== followed) {
          throw new Error("关注状态保存结果异常，请重试");
        }
        states.set(identity, { followed, pending: false, fence: ++sequence });
      } catch (error) {
        states.set(identity, { followed: previous.followed, pending: false, fence: ++sequence });
        throw error;
      }
    },
  };
}
