export function regionOptionsWithLegacy(options, region, city = "") {
  const isProvince = (options || []).some((option) => option.label === region);
  if (!region || (isProvince && !city)) {
    return options || [];
  }
  return [
    { id: "legacy-region", label: [region, city].filter(Boolean).join(" / "), value: region },
    ...(options || []),
  ];
}

export function selectedProvince(region) {
  return { region, city: "" };
}
