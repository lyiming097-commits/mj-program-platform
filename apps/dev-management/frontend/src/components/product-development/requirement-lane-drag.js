export const REQUIREMENT_FINE_POINTER_QUERY = "(hover: hover) and (pointer: fine)";
export const DRAGGABLE_REQUIREMENT_STAGE_LANES = Object.freeze(["待审核", "未排期", "待讨论", "排期中"]);
export const REQUIREMENT_OTHER_TYPE_LANE = "__other__";

export function groupRequirementsByType(requirements = [], types = []) {
  const standardTypes = [...new Set(types.filter(Boolean))];
  const standardTypeSet = new Set(standardTypes);
  const groups = standardTypes.map((type) => ({
    key: type,
    label: type,
    items: requirements.filter((item) => item?.requirementType === type),
  }));
  const otherItems = requirements.filter(
    (item) => !standardTypeSet.has(item?.requirementType),
  );
  if (otherItems.length) {
    groups.push({
      key: REQUIREMENT_OTHER_TYPE_LANE,
      label: "其他/未指定",
      items: otherItems,
    });
  }
  return groups;
}

export function orderRequirementStageLanes(stages = [], workflow = {}) {
  const ordered = [...stages];
  const discussionIndex = ordered.indexOf(workflow.discussionStage);
  if (discussionIndex < 0 || !ordered.includes(workflow.unscheduledStage)) return ordered;
  const [discussion] = ordered.splice(discussionIndex, 1);
  ordered.splice(ordered.indexOf(workflow.unscheduledStage) + 1, 0, discussion);
  return ordered;
}

export function groupRequirementsByStage(requirements = [], stages = []) {
  return [...new Set(stages.filter(Boolean))].map((stage) => ({
    key: stage,
    label: stage,
    items: requirements.filter((item) => item?.stage === stage),
  }));
}

export function canDragRequirementForView({
  view,
  finePointer,
  canEdit,
  canManage,
  canReview,
  stage,
}) {
  if (!finePointer) return false;
  if (view === "priority") return Boolean(canEdit);
  if (view === "type") return Boolean(canEdit);
  if (view === "month") return Boolean(canManage);
  if (view === "stage") {
    return Boolean(
      canManage
      && canReview
      && DRAGGABLE_REQUIREMENT_STAGE_LANES.includes(stage),
    );
  }
  return false;
}

export function canDropRequirementInLane(view, originLane, targetLane) {
  if (!originLane || !targetLane || originLane === targetLane) return false;
  if (view === "priority" || view === "month") return true;
  if (view === "type") return targetLane !== REQUIREMENT_OTHER_TYPE_LANE;
  const planningStages = ["未排期", "待讨论", "排期中"];
  if (view !== "stage" || !planningStages.includes(targetLane)) return false;
  if (originLane === "待审核") return targetLane !== "待讨论";
  return planningStages.includes(originLane);
}

export function requirementLaneMutation(view, lane, workflow = {}) {
  if (view === "priority") return { kind: "priority", field: "priority", value: lane };
  if (view === "month") return { kind: "month", field: "targetMonth", value: lane };
  if (view === "type" && lane !== REQUIREMENT_OTHER_TYPE_LANE) {
    return { kind: "type", field: "requirementType", value: lane };
  }
  if (view !== "stage") return null;
  if (lane === "未排期" && workflow.unscheduledStage) {
    return { kind: "stage", field: "stage", value: workflow.unscheduledStage };
  }
  if (lane === "待讨论" && workflow.discussionStage) {
    return { kind: "stage", field: "stage", value: workflow.discussionStage };
  }
  if (lane === "排期中" && workflow.scheduledStage) {
    return { kind: "stage", field: "stage", value: workflow.scheduledStage };
  }
  return null;
}

export function horizontalEdgeScrollDelta(clientX, bounds, threshold = 56, maxDelta = 18) {
  if (!bounds || !Number.isFinite(clientX)) return 0;
  const leftDistance = clientX - bounds.left;
  const rightDistance = bounds.right - clientX;
  if (leftDistance >= 0 && leftDistance < threshold) {
    return -Math.max(1, Math.ceil(maxDelta * (1 - leftDistance / threshold)));
  }
  if (rightDistance >= 0 && rightDistance < threshold) {
    return Math.max(1, Math.ceil(maxDelta * (1 - rightDistance / threshold)));
  }
  return 0;
}
