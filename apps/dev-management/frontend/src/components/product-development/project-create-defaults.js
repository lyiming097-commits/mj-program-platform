export function resolveInitialProjectType(initialProjectType, activeProjectTypes) {
  const types = Array.isArray(activeProjectTypes)
    ? activeProjectTypes.filter((type) => typeof type === "string" && type)
    : [];
  const requestedType = String(initialProjectType || "");
  return types.includes(requestedType) ? requestedType : types[0] || "";
}
