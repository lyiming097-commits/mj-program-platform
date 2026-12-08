import { isPersonalFallbackRole, personalFallbackNames, withoutAutomaticMemoBranches } from "./taskPersonalFallback.js";
import { unfinishedDescendantTaskCounts } from "./treeLayout.js";

// Apply after collection filtering: real memo content remains independent of
// task membership, while the inboxes keep their original timeline namespaces.
export function nestPersonalMasterMemo(root) {
  if (!root) return root;
  if (root.timelineCalendar && root.timelineMasterSelected) {
    const memo = root.children?.find((node) => node.id === "scope-root:memo");
    const master = root.children?.[0];
    if (!memo || !master || master === memo) return root;
    const ordinary = [], fallbacks = [];
    for (const child of master.children || []) {
      (isPersonalFallbackRole(child.timelineDefaultRole) && !child.timelineContentTaskId
        ? fallbacks : ordinary).push(child);
    }
    const roles = Object.keys(personalFallbackNames);
    fallbacks.sort((a, b) => roles.indexOf(a.timelineDefaultRole) - roles.indexOf(b.timelineDefaultRole));
    const nestedMemo = { ...memo, fixedRoot: true, canRenameRoot: false,
      timelineSelectionRoot: false, collapsible: true,
      children: [...(memo.children || []), ...fallbacks.map((node) => ({ ...node, relativeDropDisabled: true }))] };
    return { ...root, children: [{ ...master, children: [...ordinary, nestedMemo] },
      ...root.children.slice(1).filter((node) => node !== memo)] };
  }
  if (!root.children?.some((node) => node.timelineCalendar && node.timelineMasterSelected)) return root;
  const children = root.children.map(nestPersonalMasterMemo);
  return children.some((child, index) => child !== root.children[index]) ? { ...root, children } : root;
}

export function selectedTodoTimelineDay(days, { date = "", monthKey = "", collapsedIds = new Set(), today = "" } = {}) {
  return days.find((day) => day.date === date)
    || days.find((day) => !collapsedIds.has(`todo-timeline:day:${monthKey}:${day.date}`))
    || days.find((day) => day.date === today)
    || days[0]
    || null;
}

// Keep the complete logical tree for search. The calendar is a stable navigator;
// its content roots retain the selected dates' identities and business actions.
export function todoTimelineDayPickerTree(root, { monthKey, weekKey, date, memoSelected = false, allSelected = false, masterSelected = false, incomingSelected = false, archivedSelected = false, weekSelected = false, memoAlongsideTasks = true, separateMemo = false, calendar = {}, searchResults = [] }) {
  const weekId = `todo-timeline:week:${monthKey}:${weekKey}`;
  const legacyMemo = root.children?.find((node) => node.id === "scope-root:memo");
  const visit = (node) => {
    if (node.id !== "todo-timeline:root") {
      return { ...node, children: (node.children || []).filter((child) => child !== legacyMemo).map(visit) };
    }
    const selector = node.children.find((child) => child.id === "todo-timeline:month-picker");
    const archived = node.children.find((child) => child.id === "todo-timeline:archived");
    const weekContents = selector?.children.find((week) => week.id === weekId)?.children || [];
    const days = weekContents.filter((child) => !child.dailyWorkGroup);
    const selectedDay = days.find((day) => day.timelineDate === date);
    // Older APIs keep automatic intake beside memo. Neither entry presents it;
    // the task pool remains its entry point without rewriting stored positions.
    const legacyIntake = separateMemo && legacyMemo ? (selectedDay?.children || []).filter((child) =>
      isPersonalFallbackRole(child.timelineDefaultRole) && !child.timelineContentTaskId) : [];
    const memoSource = legacyMemo || selectedDay?.children.find((child) => child.timelineMemoRoot);
    const memo = separateMemo ? withoutAutomaticMemoBranches(memoSource) : memoSource;
    const incoming = selectedDay?.children.find((child) => child.timelineUncategorized && child.timelineIncomingGroup);
    const selected = archivedSelected && archived ? archived : memoSelected && memo ? memo
      : incomingSelected && incoming ? incoming : selectedDay;
    if (!selected) return { ...node, children: [] };
    const showWeek = weekSelected && !memoSelected && !allSelected && !masterSelected && !incomingSelected && !archivedSelected;
    const showDates = !memoSelected && !allSelected && !masterSelected && !incomingSelected && !archivedSelected;
    const searchPathIds = new Set(searchResults.flatMap(result => [result.nodeId, ...result.ancestorIds]));
    const matchingDates = showDates && searchResults.length
      ? (selector?.children || []).flatMap(week => week.children || [])
        .filter(day => !day.dailyWorkGroup && searchPathIds.has(day.id)) : [];
    const contents = matchingDates.length ? matchingDates : showWeek ? days : [selected];
    const dailyInboxes = showDates
      ? contents.flatMap((content) => (content.children || []).filter((child) => child.timelineDailyInbox)) : [];
    const selections = contents.map((content) => ({
      ...content,
      children: showDates ? (content.children || []).filter((child) => !child.timelineDailyInbox)
        : separateMemo && masterSelected ? (content.children || []).filter((child) => !child.timelineMemoRoot && !legacyIntake.includes(child))
          : content.children,
      title: archivedSelected ? "任务归档" : content === memo ? memo.title : masterSelected ? "全部任务" : incomingSelected ? "他人交办我的" : allSelected ? "我的任务"
        : content.dailyWorkPlan ? content.title : `${content.title} ${Number(content.timelineDate.slice(5, 7))}月${Number(content.timelineDate.slice(8, 10))}日`,
      fixedRoot: true,
      minimalRoot: true,
      canRenameRoot: false,
      collapsible: showWeek || matchingDates.length > 0,
      timelineSelectionRoot: true,
      ...(separateMemo && memoSelected ? { timelinePersonalTaskRoot: true } : {}),
    }));
    if (searchResults.length && memo && searchPathIds.has(memo.id) && !contents.includes(memo)) {
      selections.push({ ...memo, fixedRoot: true, minimalRoot: true, canRenameRoot: false,
        collapsible: true, timelineSelectionRoot: true });
    }
    if (showDates) {
      // Today's live collaboration is a sibling after the dated plans. It is
      // absent on other days and appears once in a week containing today.
      selections.push(...weekContents.filter((child) => child.dailyWorkGroup
        && child.timelineDate === calendar.today
        && contents.some((content) => content.timelineDate === child.timelineDate)));
    }
    if (dailyInboxes.length) {
      // Only the canvas hierarchy changes. Keep dated task identities and the
      // selected day's inbox identity for actions, search and folding memory.
      const inbox = dailyInboxes.find((item) => item.timelineDate === date) || dailyInboxes[0];
      selections.push({ ...inbox, children: dailyInboxes.flatMap((item) => item.children || []) });
    }
    if (!separateMemo && memoAlongsideTasks && (allSelected || masterSelected) && legacyMemo) selections.push({
      ...memo, fixedRoot: true, minimalRoot: true, canRenameRoot: false, collapsible: true,
      timelineSelectionRoot: true,
    });
    return {
      ...node,
      collapsible: false,
      timelineNavigationTitle: node.title,
      timelineCalendar: true,
      timelinePersonId: calendar.personId || "",
      timelinePersonOptions: calendar.personOptions || [],
      timelineReadOnly: calendar.readOnly === true,
      timelineDate: selected.timelineDate || date,
      timelineSelectionId: showWeek ? weekId : selected.id,
      timelineWeekSelected: showWeek,
      timelineSelectedWeekKey: showWeek ? weekKey : "",
      timelineCalendarStart: calendar.start,
      timelineCalendarToday: calendar.today,
      timelineMonthOptions: selector.timelineMonthOptions,
      timelineCalendarYears: calendar.years,
      timelineCollectionCountsAvailable: calendar.collectionCountsAvailable !== false,
      timelineMemoOption: separateMemo || !memoAlongsideTasks ? (memo ? { id: memo.id, label: memo.title } : calendar.memoOption || null) : null,
      timelineMemoSelected: selected === memo,
      timelineMemoUnfinishedCount: legacyMemo
        ? unfinishedDescendantTaskCounts(memo).get(memo.id) || 0
        : calendar.unfinishedCounts?.memo ?? 0,
      timelineAllOption: !separateMemo,
      timelineMasterOption: true,
      timelineMasterSelected: masterSelected,
      timelineMasterUnfinishedCount: calendar.unfinishedCounts?.master ?? 0,
      timelineAllSelected: allSelected,
      timelineAllUnfinishedCount: calendar.unfinishedCounts?.all ?? 0,
      timelineIncomingOption: !separateMemo,
      timelineIncomingSelected: incomingSelected,
      timelineIncomingUnfinishedCount: calendar.unfinishedCounts?.incoming ?? 0,
      timelineArchiveOption: Boolean(archived),
      timelineArchiveSelected: archivedSelected,
      timelineArchiveCount: archived?.summaryCount ?? 0,
      timelineDayOptions: calendar.days || days.map((day) => ({
        id: day.id, date: day.timelineDate, label: day.title,
        current: day.timelineToday, taskCount: day.timelineTaskCount,
      })),
      children: selections,
    };
  };
  return visit(root);
}
