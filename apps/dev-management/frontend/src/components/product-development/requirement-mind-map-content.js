export const REQUIREMENT_MIND_MAP_CONTENT_OPTIONS = Object.freeze([
  { value: "all", label: "全部信息" },
  { value: "proposal", label: "只看建议" },
  { value: "requirement", label: "只看需求" },
  { value: "comment", label: "只看留言" },
]);

export function normalizeRequirementMindMapContent(value) {
  return REQUIREMENT_MIND_MAP_CONTENT_OPTIONS.some((option) => option.value === value) ? value : "all";
}

export function readRequirementMindMapContent(search = "") {
  return normalizeRequirementMindMapContent(new URLSearchParams(search).get("mindMapContent"));
}

export function isRequirementMindMapProposal(item, pendingReviewStage = "待审核") {
  return item?.originApp === "maijie-mall" && item.stage === pendingReviewStage;
}

export function matchesRequirementMindMapContent(item, mode, pendingReviewStage) {
  if (mode === "comment") return false;
  if (item?.isReadOnlySoftwareRequirement || item?.recordKind === "software") return mode !== "proposal";
  if (mode === "proposal") return isRequirementMindMapProposal(item, pendingReviewStage);
  if (mode === "requirement") return !isRequirementMindMapProposal(item, pendingReviewStage);
  return true;
}

// Project information only. Catalog identities/order and expansion keys never change.
export function projectRequirementMindMapContent(source, mode, pendingReviewStage) {
  if (!source) return source;
  const catalogChildren = (source.catalogChildren || []).map((child) => (
    projectRequirementMindMapContent(child, mode, pendingReviewStage)
  ));
  const requirementChildren = (source.requirementChildren || [])
    .filter((child) => matchesRequirementMindMapContent(child.item, mode, pendingReviewStage))
    .map((child) => {
      const software = child.isReadOnlySoftwareRequirement
        || child.item?.isReadOnlySoftwareRequirement
        || child.item?.recordKind === "software";
      const proposal = !software && isRequirementMindMapProposal(child.item, pendingReviewStage);
      return {
        ...child,
        proposalCount: proposal ? 1 : 0,
        requirementCount: proposal || software ? 0 : 1,
        softwareRequirementCount: software ? 1 : 0,
      };
    });
  const proposalCount = requirementChildren.reduce((sum, child) => sum + child.proposalCount, 0);
  const requirementCount = requirementChildren.reduce((sum, child) => sum + child.requirementCount, 0);
  const softwareRequirementCount = requirementChildren.reduce((sum, child) => sum + child.softwareRequirementCount, 0);
  return {
    ...source,
    catalogChildren,
    requirementChildren,
    children: [...requirementChildren, ...catalogChildren],
    proposalCount: proposalCount + catalogChildren.reduce((sum, child) => sum + child.proposalCount, 0),
    requirementCount: requirementCount + catalogChildren.reduce((sum, child) => sum + child.requirementCount, 0),
    softwareRequirementCount: softwareRequirementCount + catalogChildren.reduce((sum, child) => sum + (child.softwareRequirementCount || 0), 0),
    directProposalCount: proposalCount,
    directRequirementCount: requirementCount,
  };
}
