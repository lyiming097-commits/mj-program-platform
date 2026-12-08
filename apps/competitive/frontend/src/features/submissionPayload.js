export function submissionPatch(item) {
  const device = item.locationSource === "device"
    && item.latitude != null
    && item.longitude != null
    && Boolean(item.locatedAt);
  return {
    productId: item.productId,
    brand: item.brand,
    name: item.name,
    model: item.model,
    price: item.price,
    dealer: item.dealer,
    customer: item.customer,
    note: item.note,
    advantage: item.advantage,
    weakness: item.weakness,
    tactic: item.tactic,
    competitorParameterText: item.competitorParameterText || "",
    reviewComment: item.reviewComment || "",
    region: item.region,
    city: item.city,
    location: item.location,
    located: Boolean(device),
    latitude: device ? item.latitude : null,
    longitude: device ? item.longitude : null,
    locationAccuracy: device ? item.locationAccuracy : null,
    locatedAt: device ? item.locatedAt : null,
    locationSource: device ? "device" : "manual",
    validity: item.validity,
    expires: item.expires,
    reminderOwner: item.reminderOwner,
    attachments: (item.attachments || []).map((file) => ({ id: file.id, category: file.category })),
  };
}
