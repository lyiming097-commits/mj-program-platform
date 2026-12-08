// The API already resolves equal sort orders using the database's collation.
// Keep that order instead of applying a different browser name/ID tie-breaker.
export function sortCustomProductNodesByApiOrder(nodes = []) {
  return [...nodes].sort((left, right) => (
    Number(left.sortOrder || 0) - Number(right.sortOrder || 0)
  ));
}
